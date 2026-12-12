from __future__ import annotations

import asyncio
import json
import shutil
import socket
import subprocess
import threading
import time
from pathlib import Path

import httpx
import pytest
from click.testing import CliRunner

# `a2a` imports from an older a2a-sdk that lacks a2a.server.routes, so guarding
# on the bare package let these run against a build without the API they need.
pytest.importorskip("a2a.server.routes", reason="A2A tests require the optional a2a extra")
pytest.importorskip("fastapi", reason="A2A tests require FastAPI")

pytest.importorskip("a2a", reason="A2A tests require the optional a2a extra")
pytest.importorskip("fastapi", reason="A2A tests require FastAPI")

from fastapi.testclient import TestClient

from superqode.a2a.client import A2AClient, A2AClientError
from superqode.a2a.server import A2AServer, A2AServerConfig
from superqode.a2a.types import TaskStatusValue
from superqode.commands.serve import serve
from superqode.harness import DirectPythonHarnessAdapter, HarnessProtocolController
from superqode.harness.store import MemoryHarnessStore


def _server(
    tmp_path: Path,
    *,
    token: str | None = None,
    url: str = "http://127.0.0.1:8000",
) -> tuple[A2AServer, list[str]]:
    session_ids: list[str] = []

    async def handler(message, session):
        session_ids.append(session.session_id)
        return f"echo:{message.content}"

    controller = HarnessProtocolController(
        [DirectPythonHarnessAdapter("test", handler)],
        store=MemoryHarnessStore(),
    )
    return (
        A2AServer(
            controller,
            A2AServerConfig(
                provider="test",
                model="test",
                url=url,
                working_directory=Path("."),
                task_store_path=tmp_path / "tasks.sqlite3",
                bearer_token=token,
            ),
        ),
        session_ids,
    )


def _request(message: str, *, context_id: str | None = None) -> dict:
    payload = {
        "message": {
            "messageId": f"message-{message}",
            "role": "ROLE_USER",
            "parts": [{"text": message}],
        },
        "configuration": {"acceptedOutputModes": ["text/plain"]},
    }
    if context_id:
        payload["message"]["contextId"] = context_id
    return payload


def test_a2a_card_task_lifecycle_and_context_session_reuse(tmp_path: Path):
    server, session_ids = _server(tmp_path)
    client = TestClient(server.app)

    card_response = client.get("/.well-known/agent-card.json")
    assert card_response.status_code == 200
    card = card_response.json()
    assert card == json.loads(server.agent_card_json())
    assert card["supportedInterfaces"] == [
        {
            "url": "http://127.0.0.1:8000",
            "protocolBinding": "JSONRPC",
            "protocolVersion": "1.0",
        },
        {
            "url": "http://127.0.0.1:8000",
            "protocolBinding": "JSONRPC",
            "protocolVersion": "0.3",
        },
        {
            "url": "http://127.0.0.1:8000",
            "protocolBinding": "HTTP+JSON",
            "protocolVersion": "1.0",
        },
    ]
    assert card["iconUrl"]
    assert client.post("/message:send", json=_request("no-version")).status_code == 400

    first = client.post(
        "/message:send",
        headers={"A2A-Version": "1.0"},
        json=_request("first"),
    )
    assert first.status_code == 200
    first_task = first.json()["task"]
    assert first_task["status"]["state"] == "TASK_STATE_COMPLETED"
    assert first_task["artifacts"][0]["parts"][0]["text"] == "echo:first"

    fetched = client.get(f"/tasks/{first_task['id']}", headers={"A2A-Version": "1.0"})
    assert fetched.status_code == 200
    assert fetched.json()["id"] == first_task["id"]

    with client.stream(
        "GET",
        f"/tasks/{first_task['id']}:subscribe",
        headers={"A2A-Version": "1.0"},
    ) as subscribed:
        subscription_body = "\n".join(subscribed.iter_lines())
    assert subscribed.status_code == 400
    assert "terminal state" in subscription_body

    second = client.post(
        "/message:send",
        headers={"A2A-Version": "1.0"},
        json=_request("second", context_id=first_task["contextId"]),
    )
    assert second.status_code == 200
    assert session_ids[0] == session_ids[1]
    assert session_ids[0] == f"a2a-{first_task['contextId']}"


def test_a2a_serves_jsonrpc_for_both_1_0_and_0_3_clients(tmp_path: Path):
    """Host platforms reach A2A over JSON-RPC, and several still speak 0.3.

    The card advertises JSONRPC first because that is the default binding for
    A2A clients; the 0.3 entry is what keeps the agent registrable where only
    0.3 is accepted.  Both must actually execute the harness, not just appear
    on the card.
    """
    server, _ = _server(tmp_path)
    client = TestClient(server.app)

    modern = client.post(
        "/",
        headers={"A2A-Version": "1.0"},
        json={
            "jsonrpc": "2.0",
            "id": "rpc-1",
            "method": "SendMessage",
            "params": _request("modern"),
        },
    )
    assert modern.status_code == 200
    body = modern.json()
    assert "error" not in body, body
    task = body["result"]["task"]
    assert task["status"]["state"] == "TASK_STATE_COMPLETED"
    assert task["artifacts"][0]["parts"][0]["text"] == "echo:modern"

    legacy = client.post(
        "/",
        json={
            "jsonrpc": "2.0",
            "id": "rpc-2",
            "method": "message/send",
            "params": {
                "message": {
                    "messageId": "message-legacy",
                    "role": "user",
                    "parts": [{"kind": "text", "text": "legacy"}],
                }
            },
        },
    )
    assert legacy.status_code == 200
    legacy_body = legacy.json()
    assert "error" not in legacy_body, legacy_body
    legacy_task = legacy_body["result"]
    assert legacy_task["kind"] == "task"
    assert legacy_task["artifacts"][0]["parts"][0]["text"] == "echo:legacy"


def test_a2a_routes_shortlist_questions_away_from_the_harness(tmp_path: Path):
    """The shortlist skill must be answerable without a repository.

    A caller on a chat surface has no checkout on the server, so a question
    about which harness to pick has to be served from the Hub rather than
    handed to the coding harness, which would have nothing to act on.
    """
    server, session_ids = _server(tmp_path)
    client = TestClient(server.app)

    card = client.get("/.well-known/agent-card.json").json()
    assert [skill["id"] for skill in card["skills"]] == [
        "superqode-harness",
        "factory-blueprint",
        "factory-validate",
        "supergauge-audit",
        "harness-shortlist",
    ]

    answered = client.post(
        "/message:send",
        headers={"A2A-Version": "1.0"},
        json=_request("Which harness should we use for a Python monorepo?"),
    )
    assert answered.status_code == 200
    task = answered.json()["task"]
    text = task["artifacts"][0]["parts"][0]["text"]
    assert "Third-party harnesses from the Harness Hub" in text
    assert "HarnessBench" in text
    assert "Disclosure: the native harnesses are ours" in text, (
        "our own harnesses must be disclosed"
    )
    assert session_ids == [], "the coding harness must not run for a shortlist question"

    coded = client.post(
        "/message:send",
        headers={"A2A-Version": "1.0"},
        json=_request("Refactor the parser module."),
    )
    assert coded.status_code == 200
    assert coded.json()["task"]["artifacts"][0]["parts"][0]["text"].startswith("echo:")
    assert len(session_ids) == 1, "ordinary work still reaches the harness"


def test_a_shortlist_only_deployment_answers_any_phrasing(tmp_path: Path):
    """Phrase matching must not gate the only skill on offer.

    Routing exists to choose between skills. When the harness is not served
    there is nothing to choose, and refusing a caller for describing their
    situation in their own words rather than saying "which harness" is the
    opposite of what a shortlist is for.
    """
    server, session_ids = _server(tmp_path)
    shortlist_only = A2AServer(
        server.controller,
        A2AServerConfig(
            provider="test",
            model="test",
            url="http://127.0.0.1:8000",
            working_directory=Path("."),
            task_store_path=None,
            harness_skill_enabled=False,
        ),
    )
    client = TestClient(shortlist_only.app)

    for text in (
        "We are a Rust shop with a large monorepo and need sandboxing.",
        "hello",
        "our team runs local models only",
    ):
        response = client.post("/message:send", headers={"A2A-Version": "1.0"}, json=_request(text))
        task = response.json()["task"]
        assert task["status"]["state"] == "TASK_STATE_COMPLETED", text
        assert "Harness Hub" in task["artifacts"][0]["parts"][0]["text"]

    assert session_ids == [], "the harness must still never run"


def test_a2a_shortlist_honours_an_explicit_skill_id(tmp_path: Path):
    """A calling agent that names the skill is not second-guessed."""
    server, session_ids = _server(tmp_path)
    client = TestClient(server.app)

    payload = _request("anything at all")
    payload["message"]["metadata"] = {"superqode_skill": "harness-shortlist"}
    response = client.post("/message:send", headers={"A2A-Version": "1.0"}, json=payload)

    assert response.status_code == 200
    text = response.json()["task"]["artifacts"][0]["parts"][0]["text"]
    assert "Third-party harnesses from the Harness Hub" in text
    assert session_ids == []


def test_a2a_can_drop_the_legacy_interface(tmp_path: Path):
    """Operators serving only modern clients should not advertise 0.3."""
    server, _ = _server(tmp_path)
    server.config.legacy_v0_3 = False
    rebuilt = A2AServer(
        server.controller,
        A2AServerConfig(
            provider="test",
            model="test",
            url="http://127.0.0.1:8000",
            working_directory=Path("."),
            task_store_path=tmp_path / "tasks-modern.sqlite3",
            legacy_v0_3=False,
        ),
    )
    card = TestClient(rebuilt.app).get("/.well-known/agent-card.json").json()
    versions = {item["protocolVersion"] for item in card["supportedInterfaces"]}
    assert versions == {"1.0"}


def test_remote_serving_does_not_expose_the_harness_by_default():
    """A remote bind must not hand every token holder a shell.

    One bearer token is shared by every caller, so the harness skill would
    give all of them the same working directory under whatever the bound spec
    permits. The default coding template allows shell and writes with sandbox
    "local", which is no isolation, so remote binds serve the shortlist only.
    """
    runner = CliRunner()
    with runner.isolated_filesystem():
        result = runner.invoke(
            serve,
            [
                "a2a",
                "--host",
                "0.0.0.0",
                "--allow-remote",
                "--token",
                "secret",
                "--public-url",
                "https://example.com",
                "--harness-store",
                "harness.sqlite3",
                "--task-store",
                "tasks.sqlite3",
                "--export-agent-card",
                "card.json",
            ],
        )
        assert result.exit_code == 0, result.output
        card = json.loads(Path("card.json").read_text())

    assert [skill["id"] for skill in card["skills"]] == [
        "factory-blueprint",
        "factory-validate",
        "supergauge-audit",
        "harness-shortlist",
    ]
    assert "public Factory, SuperGauge, and shortlist skills only" in result.output


def test_exposing_the_harness_remotely_requires_an_explicit_spec():
    """Opting back in must be a deliberate policy choice, not just a flag."""
    result = CliRunner().invoke(
        serve,
        [
            "a2a",
            "--host",
            "0.0.0.0",
            "--allow-remote",
            "--token",
            "secret",
            "--expose-harness",
            "--export-agent-card",
            "card.json",
        ],
    )
    assert result.exit_code != 0
    assert "--expose-harness requires --spec" in result.output


def test_disabled_harness_skill_refuses_work_rather_than_running_it(tmp_path: Path):
    """The card stops advertising it, and the executor stops performing it."""
    server, session_ids = _server(tmp_path)
    rebuilt = A2AServer(
        server.controller,
        A2AServerConfig(
            provider="test",
            model="test",
            url="http://127.0.0.1:8000",
            working_directory=Path("."),
            task_store_path=tmp_path / "tasks-locked.sqlite3",
            harness_skill_enabled=False,
        ),
    )
    client = TestClient(rebuilt.app)

    card = client.get("/.well-known/agent-card.json").json()
    assert [skill["id"] for skill in card["skills"]] == [
        "factory-blueprint",
        "factory-validate",
        "supergauge-audit",
        "harness-shortlist",
    ]

    # Free text is answered by the only skill on offer rather than refused.
    answered = client.post(
        "/message:send",
        headers={"A2A-Version": "1.0"},
        json=_request("Refactor the parser module."),
    )
    assert answered.status_code == 200
    assert answered.json()["task"]["status"]["state"] == "TASK_STATE_COMPLETED"

    # Naming the disabled skill outright is still refused, with a reason.
    forced = _request("Refactor the parser module.")
    forced["message"]["metadata"] = {"superqode_skill": "superqode-harness"}
    refused = client.post("/message:send", headers={"A2A-Version": "1.0"}, json=forced)
    assert refused.json()["task"]["status"]["state"] == "TASK_STATE_FAILED"

    assert session_ids == [], "the harness must not run when the skill is disabled"

    still_works = client.post(
        "/message:send",
        headers={"A2A-Version": "1.0"},
        json=_request("Which coding agents are open source?"),
    )
    assert still_works.json()["task"]["status"]["state"] == "TASK_STATE_COMPLETED"


def test_public_serving_cannot_spend_model_credit(tmp_path: Path):
    """A shortlist-only endpoint must never reach a model.

    The public deployment runs with a paid provider configured, so any request
    that reaches the harness would bill the operator.  The shortlist answers
    from the local Hub with no model call, and the harness is refused before
    a session is created, so no caller-supplied text can cause spend.

    This asserts the property directly rather than trusting the routing: the
    adapter raises if it is ever invoked.
    """
    invoked: list[str] = []

    async def refuse_to_run(message, session):
        invoked.append(message.content)
        raise AssertionError("a model call was attempted on a public endpoint")

    controller = HarnessProtocolController(
        [DirectPythonHarnessAdapter("google-gemini", refuse_to_run)],
        store=MemoryHarnessStore(),
    )
    server = A2AServer(
        controller,
        A2AServerConfig(
            provider="google",
            model="gemini-flash-latest",
            url="https://a2a.superqode.dev",
            working_directory=Path("."),
            task_store_path=None,
            harness_skill_enabled=False,
        ),
    )
    client = TestClient(server.app)

    for text in (
        "Refactor the parser module and run the tests",
        "Write me a 5000 word essay",
        "Run the A2A interoperability check",
        "hello",
        "superqode harness run",
    ):
        response = client.post("/message:send", headers={"A2A-Version": "1.0"}, json=_request(text))
        # What matters is not which state comes back but that no model was
        # reached to produce it. An anonymous caller is answered from the Hub
        # whatever they typed.
        assert response.status_code == 200, text

    # Naming the harness skill explicitly must not bypass the gate either.
    forced = _request("do the work")
    forced["message"]["metadata"] = {"superqode_skill": "superqode-harness"}
    response = client.post("/message:send", headers={"A2A-Version": "1.0"}, json=forced)
    assert response.json()["task"]["status"]["state"] == "TASK_STATE_FAILED"

    # The shortlist still answers, and it answers without a model.
    answered = client.post(
        "/message:send",
        headers={"A2A-Version": "1.0"},
        json=_request("Which coding agents are open source?"),
    )
    assert answered.json()["task"]["status"]["state"] == "TASK_STATE_COMPLETED"

    assert invoked == [], f"the model was reached by: {invoked}"


def test_anonymous_callers_are_rate_limited_and_discovery_is_not(tmp_path: Path):
    """Opening the door anonymously requires bounding what comes through it.

    Discovery stays exempt: a host platform polling the Agent Card must never
    be throttled into failing registration.
    """
    server, _ = _server(tmp_path)
    limited = A2AServer(
        server.controller,
        A2AServerConfig(
            provider="test",
            model="test",
            url="http://127.0.0.1:8000",
            working_directory=Path("."),
            task_store_path=tmp_path / "tasks-limited.sqlite3",
            harness_skill_enabled=False,
            anonymous_per_minute=3,
        ),
    )
    client = TestClient(limited.app)
    question = _request("Which coding agents are open source?")

    codes = []
    for _ in range(5):
        question["message"]["messageId"] = f"m-{len(codes)}"
        codes.append(
            client.post("/message:send", headers={"A2A-Version": "1.0"}, json=question).status_code
        )
    assert codes == [200, 200, 200, 429, 429]

    refused = client.post("/message:send", headers={"A2A-Version": "1.0"}, json=question)
    assert refused.headers["Retry-After"]

    for _ in range(6):
        assert client.get("/.well-known/agent-card.json").status_code == 200
    assert client.get("/health").status_code == 200


def test_only_keyed_callers_have_their_request_read_by_a_model(tmp_path: Path):
    """The open tier must stay free to serve.

    Reading a request with a model is what turns the shortlist from substring
    matching into something that understands a sentence, and it is also the
    only part that costs money. Anonymous callers therefore keep the keyword
    parser, and a key is what buys the model.
    """
    from unittest.mock import patch

    from superqode.a2a.keys import mint_key

    secret = "signing-secret-for-this-test"
    calls: list[str] = []

    def spy(provider, model, messages, **kwargs):
        calls.append(provider)
        return '{"terms": ["rust"], "capabilities": ["sandbox"]}'

    server, _ = _server(tmp_path)
    configured = A2AServer(
        server.controller,
        A2AServerConfig(
            provider="google",
            model="gemini-flash-latest",
            url="http://127.0.0.1:8000",
            working_directory=Path("."),
            task_store_path=None,
            key_secret=secret,
            harness_skill_enabled=False,
        ),
    )
    client = TestClient(configured.app)
    question = _request("Which harness suits a Rust monorepo needing a sandbox?")

    with patch("superqode.providers.ProviderManager.chat_completion", staticmethod(spy)):
        anonymous = client.post(
            "/message:send", headers={"A2A-Version": "1.0"}, json=question
        ).json()["task"]
        assert anonymous["status"]["state"] == "TASK_STATE_COMPLETED"
        assert calls == [], "an anonymous request must not reach a model"

        key, _ = mint_key("Acme Corp", tier="one-off", secret=secret)
        question["message"]["messageId"] = "keyed-message"
        keyed = client.post(
            "/message:send",
            headers={"A2A-Version": "1.0", "Authorization": f"Bearer {key}"},
            json=question,
        ).json()["task"]

    assert keyed["status"]["state"] == "TASK_STATE_COMPLETED"
    assert calls == ["google"], "a keyed request should be read by the model once"
    assert keyed["status"]["message"]["metadata"]["superqodeUnderstood"] is True


def test_a2a_serving_requires_at_least_one_skill(tmp_path: Path):
    server, _ = _server(tmp_path)
    with pytest.raises(ValueError, match="at least one enabled skill"):
        A2AServer(
            server.controller,
            A2AServerConfig(
                url="http://127.0.0.1:8000",
                task_store_path=None,
                harness_skill_enabled=False,
                shortlist_enabled=False,
                factory_skills_enabled=False,
            ),
        )


def test_discovery_stays_open_and_a_closed_deployment_still_gates_operations(tmp_path: Path):
    """Discovery must never be gated, whatever the access policy.

    Host platforms fetch the Agent Card before they hold any credential, so a
    protected card path makes the agent unregistrable. Operations are a
    separate question, and a deployment that turns off anonymous access must
    still refuse an unauthenticated call.
    """
    server, _ = _server(tmp_path, token="secret")
    server_closed = A2AServer(
        server.controller,
        A2AServerConfig(
            provider="test",
            model="test",
            url="http://127.0.0.1:8000",
            working_directory=Path("."),
            task_store_path=tmp_path / "tasks-closed.sqlite3",
            bearer_token="secret",
            allow_anonymous=False,
        ),
    )
    client = TestClient(server_closed.app)

    card = client.get("/.well-known/agent-card.json")
    assert card.status_code == 200
    assert card.json()["securitySchemes"]["bearer"]["httpAuthSecurityScheme"]["scheme"] == "bearer"
    assert card.json().get("securityRequirements"), "a closed deployment must require Bearer"
    assert client.get("/health").status_code == 200

    refused = client.post("/message:send", headers={"A2A-Version": "1.0"}, json=_request("blocked"))
    assert refused.status_code == 401

    allowed = client.post(
        "/message:send",
        headers={"A2A-Version": "1.0", "Authorization": "Bearer secret"},
        json=_request("allowed"),
    )
    assert allowed.status_code == 200


def test_an_open_card_advertises_bearer_without_requiring_it(tmp_path: Path):
    """Host platforms that treat securityRequirements as mandatory cannot register
    an anonymous agent. Schemes stay on the card so a key can still be sent.
    """
    server, _ = _server(tmp_path, token="secret")
    card = TestClient(server.app).get("/.well-known/agent-card.json").json()
    assert card["securitySchemes"]["bearer"]["httpAuthSecurityScheme"]["scheme"] == "bearer"
    assert not card.get("securityRequirements")
    assert not card.get("security")


def test_anonymous_callers_are_served_and_bad_keys_are_not(tmp_path: Path):
    """Presenting no key and presenting a broken one are different answers.

    An anonymous caller gets the tier that costs nothing to serve, which is
    what keeps the agent registrable where a bearer field does not exist.
    Someone holding a key that does not work is told so rather than quietly
    downgraded, because silently serving them hides an expired or revoked key.
    """
    from superqode.a2a.keys import mint_key

    secret = "signing-secret-for-this-test"
    server, _ = _server(tmp_path)
    configured = A2AServer(
        server.controller,
        A2AServerConfig(
            provider="test",
            model="test",
            url="http://127.0.0.1:8000",
            working_directory=Path("."),
            task_store_path=tmp_path / "tasks-keys.sqlite3",
            key_secret=secret,
            bearer_token="operator-token",
            harness_skill_enabled=False,
        ),
    )
    client = TestClient(configured.app)
    question = _request("Which coding agents are open source?")

    anonymous = client.post("/message:send", headers={"A2A-Version": "1.0"}, json=question)
    assert anonymous.status_code == 200

    key, _ = mint_key("Acme Corp", tier="one-off", secret=secret)
    keyed = client.post(
        "/message:send",
        headers={"A2A-Version": "1.0", "Authorization": f"Bearer {key}"},
        json=question,
    )
    assert keyed.status_code == 200

    for bad in ("sqk_live_forged.signature", "garbage", "sqk_live_"):
        rejected = client.post(
            "/message:send",
            headers={"A2A-Version": "1.0", "Authorization": f"Bearer {bad}"},
            json=question,
        )
        assert rejected.status_code == 401, bad


def test_a2a_streams_harness_deltas_as_artifact_updates(tmp_path: Path):
    async def handler(message, session):
        del message, session

        async def chunks():
            yield "one"
            yield "-two"

        return chunks()

    controller = HarnessProtocolController(
        [DirectPythonHarnessAdapter("stream", handler)],
        store=MemoryHarnessStore(),
    )
    server = A2AServer(
        controller,
        A2AServerConfig(
            provider="test",
            model="test",
            working_directory=Path("."),
            task_store_path=tmp_path / "stream-tasks.sqlite3",
        ),
    )
    client = TestClient(server.app)

    with client.stream(
        "POST",
        "/message:stream",
        headers={"A2A-Version": "1.0"},
        json=_request("stream"),
    ) as response:
        body = "\n".join(response.iter_lines())

    assert response.status_code == 200
    assert "one" in body
    assert "-two" in body
    assert "artifactUpdate" in body
    assert "TASK_STATE_COMPLETED" in body


@pytest.mark.asyncio
async def test_superqode_client_uses_a2a_1_0_shapes(tmp_path: Path):
    server, _ = _server(tmp_path)
    transport = httpx.ASGITransport(app=server.app)
    async with httpx.AsyncClient(transport=transport, base_url="http://agent") as http_client:
        client = A2AClient("http://agent", http_client=http_client)
        card = await client.get_agent_card()
        task = await client.send_message("from-client")

    assert card.url == "http://127.0.0.1:8000"
    assert card.skills[0].id == "superqode-harness"
    assert task.status.state == TaskStatusValue.COMPLETED
    assert task.artifacts[0].parts[0].text == "echo:from-client"


@pytest.mark.asyncio
async def test_client_routes_operations_to_the_discovered_path(tmp_path: Path):
    from fastapi import FastAPI
    from fastapi.responses import JSONResponse

    server, _ = _server(tmp_path, url="http://agent/superqode/a2a")
    outer = FastAPI()

    @outer.get("/.well-known/agent-card.json")
    async def public_card():
        return JSONResponse(content=json.loads(server.agent_card_json()))

    outer.mount("/superqode/a2a", server.app)
    transport = httpx.ASGITransport(app=outer)
    async with httpx.AsyncClient(transport=transport, base_url="http://agent") as http_client:
        client = A2AClient("http://agent", http_client=http_client)
        task = await client.send_message("path-aware")
        fetched = await client.get_task(task.task_id)

    assert task.status.state == TaskStatusValue.COMPLETED
    assert fetched.task_id == task.task_id
    assert fetched.artifacts[0].parts[0].text == "echo:path-aware"


@pytest.mark.asyncio
async def test_client_strips_whitespace_from_interface_url(tmp_path: Path):
    from fastapi import FastAPI
    from fastapi.responses import JSONResponse

    server, _ = _server(tmp_path, url="http://agent/superqode/a2a")
    outer = FastAPI()

    @outer.get("/.well-known/agent-card.json")
    async def public_card():
        payload = json.loads(server.agent_card_json())
        # Mimic a hand-edited static card with accidental leading whitespace.
        payload["supportedInterfaces"][0]["url"] = "  http://agent/superqode/a2a  "
        return JSONResponse(content=payload)

    outer.mount("/superqode/a2a", server.app)
    transport = httpx.ASGITransport(app=outer)
    async with httpx.AsyncClient(transport=transport, base_url="http://agent") as http_client:
        client = A2AClient("http://agent", http_client=http_client)
        card = await client.get_agent_card()
        task = await client.send_message("trim-url")

    assert card.url == "http://agent/superqode/a2a"
    assert task.status.state == TaskStatusValue.COMPLETED
    assert task.artifacts[0].parts[0].text == "echo:trim-url"


def test_client_accepts_a_jsonrpc_only_card():
    """JSON-RPC is the default A2A binding. HTTP+JSON must not be required."""
    client = A2AClient("http://agent")
    card, binding, version = client._parse_agent_card(
        {
            "name": "RpcOnly",
            "description": "jsonrpc only",
            "version": "1.0",
            "skills": [],
            "supportedInterfaces": [
                {
                    "url": "https://rpc.example",
                    "protocolBinding": "JSONRPC",
                    "protocolVersion": "1.0",
                }
            ],
        }
    )
    assert card.url == "https://rpc.example"
    assert binding == "JSONRPC"
    assert version == "1.0"
    assert any(
        event.kind == "auth" and "none advertised" in event.summary
        for event in client.inspect.events
    )


def test_inspect_reports_bearer_advertised_and_not_required():
    client = A2AClient("http://agent")
    client._parse_agent_card(
        {
            "name": "Open",
            "version": "1.0",
            "skills": [],
            "url": "https://rpc.example",
            "supportedInterfaces": [
                {
                    "url": "https://rpc.example",
                    "protocolBinding": "JSONRPC",
                    "protocolVersion": "1.0",
                }
            ],
            "securitySchemes": {"bearer": {"type": "http", "scheme": "bearer"}},
        }
    )
    assert any(
        event.kind == "auth" and event.summary == "Auth: bearer advertised, not required"
        for event in client.inspect.events
    )


@pytest.mark.asyncio
async def test_client_falls_back_to_agent_json_when_agent_card_is_missing():
    from fastapi import FastAPI
    from fastapi.responses import JSONResponse

    app = FastAPI()

    @app.get("/.well-known/agent.json")
    async def legacy_card():
        return JSONResponse(
            {
                "name": "Legacy",
                "version": "1.0",
                "skills": [],
                "supportedInterfaces": [
                    {
                        "url": "http://agent",
                        "protocolBinding": "JSONRPC",
                        "protocolVersion": "0.3",
                    }
                ],
            }
        )

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://agent") as http:
        client = A2AClient("http://agent", http_client=http)
        card = await client.get_agent_card()
    assert card.name == "Legacy"
    urls = [event.summary for event in client.inspect.events if event.kind == "request"]
    assert any("agent-card.json" in line for line in urls)
    assert any("agent.json" in line for line in urls)


@pytest.mark.asyncio
async def test_client_sends_extra_headers_and_redacts_secrets():
    from fastapi import FastAPI
    from fastapi.responses import JSONResponse

    app = FastAPI()
    seen: dict[str, str] = {}

    @app.middleware("http")
    async def capture(request, call_next):
        seen["tenant"] = request.headers.get("x-tenant", "")
        seen["key"] = request.headers.get("x-api-key", "")
        return await call_next(request)

    @app.get("/.well-known/agent-card.json")
    async def card():
        return JSONResponse(
            {
                "name": "Keyed",
                "version": "1.0",
                "skills": [],
                "url": "http://agent",
            }
        )

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://agent") as http:
        client = A2AClient(
            "http://agent",
            http_client=http,
            extra_headers={"X-Tenant": "acme", "X-Api-Key": "secret"},
        )
        await client.get_agent_card()
    assert seen == {"tenant": "acme", "key": "secret"}
    request = next(event for event in client.inspect.events if event.kind == "request")
    recorded = {key.lower(): value for key, value in request.detail["headers"].items()}
    assert recorded["x-tenant"] == "acme"
    assert recorded["x-api-key"] == "***"


@pytest.mark.asyncio
async def test_client_sends_query_api_keys_and_redacts_them():
    from fastapi import FastAPI
    from fastapi.responses import JSONResponse

    app = FastAPI()
    seen: dict[str, str] = {}

    @app.middleware("http")
    async def capture(request, call_next):
        seen["api_key"] = request.query_params.get("api_key", "")
        return await call_next(request)

    @app.get("/.well-known/agent-card.json")
    async def card():
        return JSONResponse(
            {
                "name": "QueryKeyed",
                "version": "1.0",
                "skills": [],
                "url": "http://agent",
            }
        )

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://agent") as http:
        client = A2AClient("http://agent", http_client=http)
        client.add_query_params({"api_key": "secret"})
        await client.get_agent_card()
    assert seen["api_key"] == "secret"
    request = next(event for event in client.inspect.events if event.kind == "request")
    assert "api_key=***" in request.summary
    assert "secret" not in request.summary


def test_inspect_reports_required_schemes():
    from superqode.a2a.inspect import auth_summary

    assert (
        auth_summary(
            {
                "securitySchemes": {"oauth2": {"type": "oauth2"}},
                "securityRequirements": [{"oauth2": []}],
            }
        )
        == "Auth: oauth2 required"
    )


def test_client_prefers_the_first_speakable_interface():
    client = A2AClient("http://agent")
    card, binding, version = client._parse_agent_card(
        {
            "name": "Ordered",
            "description": "prefers jsonrpc",
            "version": "1.0",
            "skills": [],
            "supportedInterfaces": [
                {
                    "url": "https://rpc.example",
                    "protocolBinding": "JSONRPC",
                    "protocolVersion": "1.0",
                },
                {
                    "url": "https://rest.example",
                    "protocolBinding": "HTTP+JSON",
                    "protocolVersion": "1.0",
                },
            ],
        }
    )
    assert card.url == "https://rpc.example"
    assert binding == "JSONRPC"
    assert version == "1.0"


def test_client_rejects_a_card_with_only_unknown_bindings():
    client = A2AClient("http://agent")
    with pytest.raises(A2AClientError, match="unsupported binding GRPC") as raised:
        client._parse_agent_card(
            {
                "name": "Grpc",
                "description": "grpc only",
                "version": "1.0",
                "skills": [],
                "supportedInterfaces": [
                    {
                        "url": "https://grpc.example",
                        "protocolBinding": "GRPC",
                        "protocolVersion": "1.0",
                    }
                ],
            }
        )
    assert "JSON-RPC 1.0" in str(raised.value)
    choice = client.inspect.events[-1]
    assert choice.kind == "choice"
    assert choice.detail["skipped"][0]["reason"] == "unsupported binding GRPC"


def test_inspect_records_later_interfaces_as_skipped():
    client = A2AClient("http://agent")
    client._parse_agent_card(
        {
            "name": "Ordered",
            "version": "1.0",
            "skills": [],
            "supportedInterfaces": [
                {
                    "url": "https://rpc.example",
                    "protocolBinding": "JSONRPC",
                    "protocolVersion": "1.0",
                },
                {
                    "url": "https://rest.example",
                    "protocolBinding": "HTTP+JSON",
                    "protocolVersion": "1.0",
                },
            ],
        }
    )
    choice = client.inspect.events[-1]
    assert "Chose JSONRPC 1.0" in choice.summary
    assert choice.detail["skipped"][0]["reason"] == "later in preference"
    assert choice.detail["skipped"][0]["binding"] == "HTTP+JSON"


def test_inspect_redacts_authorization_and_clips_bodies():
    from superqode.a2a.inspect import InspectLog, clip, redact_headers

    log = InspectLog()
    log.request(
        "POST",
        "https://agent.example",
        headers={"Authorization": "Bearer sqk_live_secret", "A2A-Version": "1.0"},
        body="x" * 2000,
    )
    event = log.events[0]
    assert event.detail["headers"]["Authorization"] == "Bearer ***"
    assert event.detail["headers"]["A2A-Version"] == "1.0"
    assert event.detail["body"].endswith("...")
    assert len(event.detail["body"]) == 800
    assert clip("short") == "short"
    assert redact_headers({"Cookie": "session=abc"})["Cookie"] == "***"


@pytest.mark.asyncio
async def test_a2a_can_list_and_cancel_a_running_task(tmp_path: Path):
    started = asyncio.Event()

    async def handler(message, session):
        del message, session
        started.set()
        await asyncio.sleep(30)
        return "too late"

    controller = HarnessProtocolController(
        [DirectPythonHarnessAdapter("cancel", handler)],
        store=MemoryHarnessStore(),
    )
    server = A2AServer(
        controller,
        A2AServerConfig(
            provider="test",
            model="test",
            task_store_path=tmp_path / "cancel-tasks.sqlite3",
        ),
    )
    transport = httpx.ASGITransport(app=server.app)
    headers = {"A2A-Version": "1.0"}
    async with httpx.AsyncClient(transport=transport, base_url="http://agent") as client:
        send = asyncio.create_task(
            client.post("/message:send", headers=headers, json=_request("wait"))
        )
        try:
            await asyncio.wait_for(started.wait(), timeout=2)
            for _ in range(40):
                listed = await client.get("/tasks", headers=headers)
                if listed.json()["tasks"]:
                    break
                await asyncio.sleep(0.05)
            task_id = listed.json()["tasks"][0]["id"]
            subscribed = asyncio.create_task(
                client.get(f"/tasks/{task_id}:subscribe", headers=headers)
            )
            await asyncio.sleep(0)
            canceled = await client.post(f"/tasks/{task_id}:cancel", headers=headers, json={})
            sent = await asyncio.wait_for(send, timeout=2)
            subscription = await asyncio.wait_for(subscribed, timeout=2)
        finally:
            if not send.done():
                send.cancel()

    assert listed.status_code == 200
    assert canceled.status_code == 200
    assert canceled.json()["status"]["state"] == "TASK_STATE_CANCELED"
    assert sent.status_code == 200
    assert subscription.status_code == 200
    assert "TASK_STATE_CANCELED" in subscription.text


def test_a2a_task_records_survive_server_restart(tmp_path: Path):
    task_store = tmp_path / "durable-tasks.sqlite3"
    first_server, _ = _server_with_task_store(task_store)
    with TestClient(first_server.app) as client:
        response = client.post(
            "/message:send",
            headers={"A2A-Version": "1.0"},
            json=_request("durable"),
        )
        task_id = response.json()["task"]["id"]

    second_server, _ = _server_with_task_store(task_store)
    with TestClient(second_server.app) as client:
        restored = client.get(f"/tasks/{task_id}", headers={"A2A-Version": "1.0"})

    assert restored.status_code == 200
    assert restored.json()["id"] == task_id
    assert restored.json()["status"]["state"] == "TASK_STATE_COMPLETED"


def _server_with_task_store(path: Path) -> tuple[A2AServer, list[str]]:
    session_ids: list[str] = []

    async def handler(message, session):
        session_ids.append(session.session_id)
        return f"echo:{message.content}"

    controller = HarnessProtocolController(
        [DirectPythonHarnessAdapter("test", handler)],
        store=MemoryHarnessStore(),
    )
    return (
        A2AServer(
            controller,
            A2AServerConfig(
                provider="test",
                model="test",
                working_directory=Path("."),
                task_store_path=path,
            ),
        ),
        session_ids,
    )


def test_exported_agent_card_matches_checked_in_publication(tmp_path: Path):
    exported = tmp_path / "agent-card.json"
    result = CliRunner().invoke(
        serve,
        [
            "a2a",
            # Generate the artifact the way the public deployment runs, so the
            # published card promises exactly what that server answers.  A
            # remote bind serves the shortlist skill only.
            "--host",
            "0.0.0.0",
            "--allow-remote",
            # The checked-in publication advertises this opt-in profile.
            "--supergauge-extension",
            "--public-url",
            # The operational endpoint, not the discovery origin.  These
            # differ by design in A2A, and pointing the card at the static
            # discovery host would advertise an interface that 404s.
            "https://a2a.superqode.dev",
            "--harness-store",
            str(tmp_path / "harness.sqlite3"),
            "--task-store",
            str(tmp_path / "tasks.sqlite3"),
            "--export-agent-card",
            str(exported),
        ],
    )

    expected = Path(__file__).parents[1] / "examples" / "a2a" / "agent-card.json"
    assert result.exit_code == 0, result.output
    assert json.loads(exported.read_text()) == json.loads(expected.read_text())


def test_agent_card_version_does_not_track_the_package_version(tmp_path: Path):
    """A PyPI release must not invalidate the published Agent Card.

    The card lives on a separately deployed static host. Tying its version to
    the package version meant the release cadence set the republication
    cadence, which is how the published card fell behind.
    """
    from superqode import __version__
    from superqode.a2a.server import AGENT_CARD_VERSION

    server, _ = _server(tmp_path)
    card = TestClient(server.app).get("/.well-known/agent-card.json").json()

    assert card["version"] == AGENT_CARD_VERSION
    assert card["version"] != __version__, "the card version must not follow the package version"

    health = TestClient(server.app).get("/health").json()
    assert health["superqode_version"] == __version__
    assert health["agent_card_version"] == AGENT_CARD_VERSION


def _snake_field_names(value: object, path: str = "") -> list[str]:
    """JSON object keys that look like snake_case protocol fields."""
    found: list[str] = []
    if isinstance(value, dict):
        for key, child in value.items():
            here = f"{path}.{key}" if path else str(key)
            if isinstance(key, str) and "_" in key and key.islower():
                found.append(here)
            found.extend(_snake_field_names(child, here))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            found.extend(_snake_field_names(child, f"{path}[{index}]"))
    return found


def test_discovery_answers_head_and_cors_preflight(tmp_path: Path):
    """Registries probe the card with HEAD; browsers preflight with OPTIONS."""
    server, _ = _server(tmp_path)
    client = TestClient(server.app)

    for path in ("/.well-known/agent-card.json", "/.well-known/agent.json"):
        get = client.get(path)
        head = client.head(path)
        assert get.status_code == 200, path
        assert head.status_code == 200, path
        assert head.content == b""
        assert head.headers["ETag"] == get.headers["ETag"]
        assert head.headers["Content-Length"] == str(len(get.content))

        preflight = client.options(
            path,
            headers={
                "Origin": "https://superqode.dev",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert preflight.status_code in {200, 204}, path
        assert preflight.headers.get("access-control-allow-origin") == "*"

        from_browser = client.get(path, headers={"Origin": "https://superqode.dev"})
        assert from_browser.headers.get("access-control-allow-origin") == "*"

    health_head = client.head("/health")
    assert health_head.status_code == 200


def test_shortlist_reply_metadata_is_camel_case(tmp_path: Path):
    """The public skill is the one callers actually receive.

    DM-SERIAL-001 rejects snake_case keys anywhere in a response. The harness
    path already emits superqodeSessionId; the shortlist has to match.
    """
    server, _ = _server(tmp_path)
    client = TestClient(
        A2AServer(
            server.controller,
            A2AServerConfig(
                provider="test",
                model="test",
                url="http://127.0.0.1:8000",
                working_directory=Path("."),
                task_store_path=None,
                harness_skill_enabled=False,
            ),
        ).app
    )
    payload = _request("Which coding agents are open source?")
    response = client.post("/message:send", headers={"A2A-Version": "1.0"}, json=payload)
    assert response.status_code == 200
    body = response.json()
    assert _snake_field_names(body) == []
    metadata = body["task"]["status"]["message"]["metadata"]
    assert metadata["superqodeSkill"] == "harness-shortlist"
    assert metadata["superqodeUnderstood"] is False
    assert metadata["superqodeShortlist"]["kind"] == "superqode.harness-shortlist"


def test_independent_node_typescript_client_interoperates(tmp_path: Path):
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node is not installed")

    version = subprocess.run([node, "--version"], check=False, capture_output=True, text=True)
    major = 0
    if version.returncode == 0 and version.stdout.startswith("v"):
        try:
            major = int(version.stdout[1:].split(".", 1)[0])
        except ValueError:
            major = 0
    if major < 22:
        pytest.skip("Node 22+ is required for --experimental-strip-types")

    import uvicorn

    with socket.socket() as listener:
        try:
            listener.bind(("127.0.0.1", 0))
        except PermissionError:
            pytest.skip("Loopback sockets are unavailable in this sandbox")
        port = listener.getsockname()[1]
    base_url = f"http://127.0.0.1:{port}"
    server, _ = _server(tmp_path, token="interop-secret", url=base_url)
    uvicorn_server = uvicorn.Server(
        uvicorn.Config(server.app, host="127.0.0.1", port=port, log_level="error")
    )
    thread = threading.Thread(target=uvicorn_server.run, daemon=True)
    thread.start()

    try:
        for _ in range(50):
            try:
                if httpx.get(f"{base_url}/health", timeout=0.2).status_code == 200:
                    break
            except httpx.HTTPError:
                time.sleep(0.05)
        else:
            pytest.fail("Local A2A interoperability server did not start")

        script = (
            Path(__file__).parents[1]
            / "examples"
            / "qm-deployment-layer"
            / "interop"
            / "a2a-client.mts"
        )
        completed = subprocess.run(
            [
                node,
                "--experimental-strip-types",
                str(script),
                base_url,
                "interop-secret",
                "from-typescript",
            ],
            check=False,
            capture_output=True,
            text=True,
            timeout=10,
        )
    finally:
        uvicorn_server.should_exit = True
        thread.join(timeout=5)

    assert completed.returncode == 0, completed.stderr
    result = json.loads(completed.stdout)
    assert result["agent"] == "SuperQode"
    assert result["state"] == "TASK_STATE_COMPLETED"
    assert result["fetchedState"] == "TASK_STATE_COMPLETED"
    assert result["artifactText"] == "echo:from-typescript"


def test_a2a_cli_gates_remote_binding_by_what_it_exposes():
    """Authentication is required in proportion to what a bind serves.

    Binding outside loopback still needs an explicit flag. Beyond that the
    rule follows exposure rather than reachability: the shortlist reads a
    public catalogue and costs nothing to answer, so it may be served
    anonymously, which is what makes the agent registrable on platforms whose
    registration has no field for a bearer token. The harness runs work and
    spends money, so it always needs a credential.
    """
    runner = CliRunner()

    refused = runner.invoke(serve, ["a2a", "--host", "0.0.0.0"])
    assert refused.exit_code == 1
    assert "Use --allow-remote" in refused.output

    with runner.isolated_filesystem():
        anonymous = runner.invoke(
            serve,
            [
                "a2a",
                "--host",
                "0.0.0.0",
                "--allow-remote",
                "--public-url",
                "https://example.com",
                "--harness-store",
                "harness.sqlite3",
                "--task-store",
                "tasks.sqlite3",
                "--export-agent-card",
                "card.json",
            ],
        )
        assert anonymous.exit_code == 0, anonymous.output
        assert "public Factory, SuperGauge, and shortlist skills only" in anonymous.output
        assert [skill["id"] for skill in json.loads(Path("card.json").read_text())["skills"]] == [
            "factory-blueprint",
            "factory-validate",
            "supergauge-audit",
            "harness-shortlist",
        ]

    spec = Path(__file__).parents[1] / "examples" / "harnesses" / "coding.yaml"
    harness_without_token = runner.invoke(
        serve,
        [
            "a2a",
            "--host",
            "0.0.0.0",
            "--allow-remote",
            "--expose-harness",
            "--spec",
            str(spec),
        ],
    )
    assert harness_without_token.exit_code == 1
    assert "requires --token" in harness_without_token.output


def test_context_id_reuse_is_bound_to_the_caller(tmp_path: Path):
    """Same API key may resume a context. A different key may not (A2ABreak)."""
    from superqode.a2a.keys import mint_key

    secret = "context-ownership-secret"
    key_a, _ = mint_key("Alice", secret=secret)
    key_b, _ = mint_key("Bob", secret=secret)
    server, session_ids = _server(tmp_path)
    configured = A2AServer(
        server.controller,
        A2AServerConfig(
            provider="test",
            model="test",
            url="http://127.0.0.1:8000",
            working_directory=Path("."),
            task_store_path=tmp_path / "tasks-owners.sqlite3",
            key_secret=secret,
        ),
    )
    client = TestClient(configured.app)
    first = client.post(
        "/message:send",
        headers={"A2A-Version": "1.0", "Authorization": f"Bearer {key_a}"},
        json=_request("first", context_id="shared-context"),
    )
    assert first.status_code == 200, first.text
    assert first.json()["task"]["status"]["state"] == "TASK_STATE_COMPLETED"

    reuse = client.post(
        "/message:send",
        headers={"A2A-Version": "1.0", "Authorization": f"Bearer {key_a}"},
        json=_request("second", context_id="shared-context"),
    )
    assert reuse.status_code == 200, reuse.text
    assert session_ids[0] == session_ids[1]

    stolen = client.post(
        "/message:send",
        headers={"A2A-Version": "1.0", "Authorization": f"Bearer {key_b}"},
        json=_request("steal", context_id="shared-context"),
    )
    assert stolen.status_code == 200, stolen.text
    body = stolen.json()
    state = body["task"]["status"]["state"]
    assert state == "TASK_STATE_FAILED"
    blob = json.dumps(body)
    assert "bound to another caller" in blob
    assert len(session_ids) == 2


def test_get_task_is_scoped_to_the_caller_principal(tmp_path: Path):
    """Official SDK List/Get/Cancel/Subscribe key tasks by call-context user."""
    from superqode.a2a.keys import mint_key

    secret = "task-scope-secret"
    key_a, _ = mint_key("Alice", secret=secret)
    key_b, _ = mint_key("Bob", secret=secret)
    server, _ = _server(tmp_path)
    configured = A2AServer(
        server.controller,
        A2AServerConfig(
            provider="test",
            model="test",
            url="http://127.0.0.1:8000",
            working_directory=Path("."),
            task_store_path=tmp_path / "tasks-scope.sqlite3",
            key_secret=secret,
        ),
    )
    client = TestClient(configured.app)
    created = client.post(
        "/message:send",
        headers={"A2A-Version": "1.0", "Authorization": f"Bearer {key_a}"},
        json=_request("owned"),
    )
    assert created.status_code == 200, created.text
    task_id = created.json()["task"]["id"]
    own = client.get(
        f"/tasks/{task_id}", headers={"A2A-Version": "1.0", "Authorization": f"Bearer {key_a}"}
    )
    assert own.status_code == 200
    other = client.get(
        f"/tasks/{task_id}", headers={"A2A-Version": "1.0", "Authorization": f"Bearer {key_b}"}
    )
    assert other.status_code == 404
    assert "Task not found" in other.text
