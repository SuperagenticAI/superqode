"""Gemini API integration contracts: offline by default; no paid API calls."""

import asyncio
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import tarfile
from concurrent.futures import ThreadPoolExecutor

import pytest

from superqode.codegem.api.config import resolve, set_enabled, skill_directories
from superqode.codegem.api.install import Installer, RELEASES, platform_asset
from superqode.codegem.api.runner import API, prepare, run_process
from superqode.codegem.api.store import Store


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("SUPERQODE_CODEGEM_API_HOME", str(tmp_path / "user"))
    monkeypatch.delenv("SUPERQODE_CODEGEM_API_CONTEXT", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)


@pytest.fixture
def binary(tmp_path, monkeypatch):
    script = tmp_path / "user/versions/v0.7.0/gemini-api"
    script.parent.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")
    monkeypatch.setenv("CODEGEM_FAKE_LOG", str(script.parent))
    script.write_text(
        f"#!{sys.executable}\n"
        + """
import json,os,sys,pathlib
args=sys.argv[1:]
log=os.environ.get('CODEGEM_FAKE_LOG')
if log:
 pathlib.Path(log,'last-args.json').write_text(json.dumps(args))
 pathlib.Path(log,'last-env.json').write_text(json.dumps({k:os.environ.get(k) for k in ('GEMINI_API_KEY','GOOGLE_API_KEY','GEMINI_ACCESS_TOKEN','GEMINI_NO_KEYRING')}))
if args==['version']:
 print('gemini-api 0.7.0');sys.exit()
if args and args[0]=='install-skill':
 p=pathlib.Path('.agents/skills/gemini-api-cli/SKILL.md');p.parent.mkdir(parents=True,exist_ok=True);p.write_text('---\\nname: gemini-api-cli\\ndescription: fixture\\n---\\nfixture');sys.exit()
if '--schema' in args:
 print('{"type":"object","properties":{"input":{"type":"string"}}}');sys.exit()
if args==['--usage'] or args[:1]==['--usage']:
 print('command generate');sys.exit()
if '--help' in args:
 print('Example help');sys.exit()
if '--dry-run' in args:
 print(json.dumps({'dry_run':True,'request':{'body':{'input':'test'}}}));sys.exit()
if 'fail-auth' in args:
 print(json.dumps({'error':'bad key'}),file=sys.stderr);sys.exit(3)
if 'fail-billing' in args:
 print('Free Tier quota is zero. Enable billing.',file=sys.stderr);sys.exit(1)
if args[:3]==['models','get','gemini-4-hydrogen']:
 print(json.dumps({'name':'gemini-4-hydrogen'}));sys.exit()
if args[0]=='video' and '--async' in args:
 print(json.dumps({'id':'remote-video','status':'in_progress'}));sys.exit()
if args[:2]==['agent','run']:
 print(json.dumps({'id':'remote-research','status':'in_progress'}));sys.exit()
if args[:2]==['agent','cancel']:
 print(json.dumps({'id':args[2],'status':'cancelled'}));sys.exit()
if args[:2]==['agent','status']:
 print(json.dumps({'id':args[2],'status':'completed','steps':[{'type':'model_output','content':[{'type':'text','text':'Research report'}]}]}));sys.exit()
if '--out' in args:
 out=pathlib.Path(args[args.index('--out')+1])
 out=out.with_suffix('.mp4' if args[0]=='video' else '.png' if args[0]=='image' else '.txt')
 out.parent.mkdir(parents=True,exist_ok=True);out.write_bytes(b'fixture-media')
 print(json.dumps({'kind':args[0],'path':str(out),'mime_type':'image/png','response_id':'remote-media','status':'completed'}));sys.exit()
print(json.dumps({'id':'resource','status':'completed','steps':[{'type':'model_output','content':[{'type':'text','text':'Hello'}]}]}))
"""
    )
    script.chmod(0o700)
    return script


class FixedInstaller:
    def __init__(self, binary):
        self.binary = binary
        self.calls = 0

    def ensure_latest(self):
        self.calls += 1
        return "v0.7.0", self.binary


def test_offline_defaults_and_disabled_no_download(tmp_path):
    api = API(tmp_path, installer=FixedInstaller(None))
    assert api.doctor()["status"] == "Not installed"
    assert not (tmp_path / "user").exists()
    set_enabled(tmp_path, False)
    with pytest.raises(ValueError, match="disabled"):
        api.submit(["image", "icon"])
    assert api.installer.calls == 0
    assert api.doctor()["status"] == "Disabled"


def test_precedence_and_skill_resolution(tmp_path):
    set_enabled(tmp_path, False)
    set_enabled(tmp_path, True, scope="project")
    assert resolve(tmp_path)["enabled"]
    assert not resolve(tmp_path, {"enabled": False})["enabled"]
    from superqode.pipy.skills import load_skills

    dirs = skill_directories(tmp_path, [".agents/skills"], enabled=True)
    assert dirs[0] == tmp_path / ".agents/skills"
    loaded = load_skills(list(dirs), cwd=tmp_path).skills
    skill = next(s for s in loaded if s.name == "codegem-gemini-api")
    assert skill.disable_model_invocation
    from superqode.pipy.skills import format_skills_for_prompt

    assert "codegem-gemini-api" not in format_skills_for_prompt(loaded)
    assert "SKILL.md" not in format_skills_for_prompt([skill])
    assert not any(
        s.name == "codegem-gemini-api"
        for s in load_skills(
            list(skill_directories(tmp_path, [], enabled=False)), cwd=tmp_path
        ).skills
    )


@pytest.mark.parametrize(
    "args",
    [
        ["image", "hi", "--api-key=secret"],
        ["image", "hi", "--server-url", "https://evil"],
        ["image", "hi", "--out", "../escape.png"],
        ["analyze", "-i", "../secret"],
        ["generate", "hi", "--body", '{"stream":true}'],
        ["image", "hi", "--raw-response"],
        ["files", "register", "gs://bucket/object"],
        ["research", "topic", "--agent", "antigravity-preview-09-2026"],
        ["agent", "run", "--agent", "antigravity-preview-09-2026", "task"],
        ["agent", "run", "--body", '{"agent":"antigravity-preview-09-2026"}'],
    ],
)
def test_managed_flag_and_path_validation(tmp_path, args):
    with pytest.raises(ValueError):
        prepare(args, tmp_path)


def test_symlink_output_rejected(tmp_path):
    outside = tmp_path.parent / (tmp_path.name + "-outside")
    outside.mkdir()
    (tmp_path / "escape").symlink_to(outside, target_is_directory=True)
    with pytest.raises(ValueError):
        prepare(["image", "icon", "--out", "escape/leak.png"], tmp_path)


@pytest.mark.parametrize("operation", ["image", "tts", "music", "transcribe"])
def test_media_uses_staging_and_records_artifacts(tmp_path, binary, operation):
    api = API(tmp_path, installer=FixedInstaller(binary))
    result = api.submit([operation, "test", "--out", "public/result.png"])
    assert result["status"] == "completed"
    assert len(result["artifacts"]) == 1
    assert (tmp_path / result["artifacts"][0]["path"]).read_bytes() == b"fixture-media"
    assert not result["args"]
    assert Store(tmp_path).get(result["job_id"])["version"] == "v0.7.0"


def test_latest_checked_before_each_new_job(tmp_path, binary):
    installer = FixedInstaller(binary)
    api = API(tmp_path, installer=installer)
    api.submit(["generate", "one"])
    api.submit(["generate", "two"])
    assert installer.calls == 2


def test_background_job_restart_disabled_collect_and_cancel(tmp_path, binary):
    api = API(tmp_path, installer=FixedInstaller(binary))
    job = api.submit(["research", "Compare CLI tools"])
    assert job["status"] == "running" and job["interaction_id"] == "remote-research"
    set_enabled(tmp_path, False)
    api = API(tmp_path, installer=FixedInstaller(None))
    collected = api.job("collect", job["job_id"])
    assert collected["status"] == "completed"
    assert "Research report" in (tmp_path / collected["result_path"]).read_text()
    assert api.installer.calls == 0
    assert api.job("cancel", job["job_id"])["status"] == "cancelled"


def test_video_collect_is_idempotent(tmp_path, binary):
    api = API(tmp_path, installer=FixedInstaller(binary))
    job = api.submit(["video", "sunrise", "--out", "public/video.mp4"])
    assert job["status"] == "running"
    complete = api.job("collect", job["job_id"])
    assert complete["status"] == "completed"
    assert api.job("collect", job["job_id"])["artifacts"] == complete["artifacts"]


def test_failure_and_unknown_submission_are_not_repeated(tmp_path, binary, monkeypatch):
    api = API(tmp_path, installer=FixedInstaller(binary))
    failed = api.submit(["image", "fail-auth"])
    assert failed["status"] == "failed" and failed["error"]["code"] == 3
    monkeypatch.setattr(
        "superqode.codegem.api.runner.run_process",
        lambda *a, **k: (_ for _ in ()).throw(TimeoutError("deadline")),
    )
    with pytest.raises(TimeoutError):
        api.submit(["image", "icon"])
    job = api.store.list()[0]
    assert job["status"] == "unknown"
    with pytest.raises(ValueError, match="uncertain"):
        api.job("collect", job["job_id"])


def test_admission_is_transactional(tmp_path):
    store = Store(tmp_path)
    settings = resolve(tmp_path, {"max_concurrent_jobs": 1})

    def submit(_):
        try:
            return store.admit("research", "v1", "/binary", "run", settings, [])
        except ValueError:
            return None

    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(submit, range(4)))
    assert sum(r is not None for r in results) == 1


def test_installer_checksum_atomic_update_and_no_stale_fallback(tmp_path, binary, monkeypatch):
    from superqode.codegem.api import install

    archive = io.BytesIO()
    with tarfile.open(fileobj=archive, mode="w:gz") as tar:
        data = binary.read_bytes()
        member = tarfile.TarInfo("gemini-api")
        member.size = len(data)
        tar.addfile(member, io.BytesIO(data))
    data = archive.getvalue()
    asset = platform_asset()
    release = dict(
        tag_name="v0.7.0",
        assets=[
            dict(name=n, browser_download_url=RELEASES + "v0.7.0/" + n)
            for n in (asset, "checksums.txt")
        ],
    )
    calls = []

    def fetch(url, **kwargs):
        calls.append(url)
        if url == install.REPOSITORY:
            return json.dumps(release).encode(), {"ETag": "test"}
        if url.endswith("checksums.txt"):
            return f"{hashlib.sha256(data).hexdigest()}  {asset}\n".encode(), {}
        return data, {}

    monkeypatch.setattr(install, "fetch", fetch)
    installer = Installer(tmp_path / "managed")
    version, path = installer.ensure_latest()
    assert version == "v0.7.0" and path.exists()
    assert path.read_bytes() == binary.read_bytes()
    installer.ensure_latest()
    assert calls.count(install.REPOSITORY) == 2
    monkeypatch.setattr(install, "fetch", lambda *a, **k: (_ for _ in ()).throw(OSError("offline")))
    with pytest.raises(OSError):
        installer.ensure_latest()
    assert json.loads((installer.root / "state.json").read_text())["status"] == "Offline"
    assert path.exists()


def test_process_timeout_and_secret_redaction(tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key-secret")
    code, out, err = run_process(
        sys.executable, ["-c", 'import os;print(os.environ["GEMINI_API_KEY"])'], tmp_path, 5
    )
    assert code == 0 and "test-key-secret" not in out and "[REDACTED]" in out
    with pytest.raises(TimeoutError):
        run_process(sys.executable, ["-c", "import time;time.sleep(10)"], tmp_path, 0.1)


def test_advanced_resources_require_explicit_capability(tmp_path, binary):
    api = API(tmp_path, installer=FixedInstaller(binary))
    with pytest.raises(ValueError, match="admin"):
        api.submit(["webhooks", "list"])
    api = API(tmp_path, installer=FixedInstaller(binary), overrides={"capabilities": ["admin"]})
    assert api.submit(["webhooks", "list"])["status"] == "completed"


def test_body_preview_rejects_silent_nested_drops(tmp_path, binary):
    api = API(tmp_path, installer=FixedInstaller(binary))
    with pytest.raises(ValueError, match="dropped"):
        api.submit(["generate", "hello", "--body", '{"generation_config":{"typo":true}}'])
    assert api.store.list() == []


def test_abandoned_submit_recovers_as_unknown(tmp_path):
    store = Store(tmp_path)
    job = store.admit("image", "v1", "/binary", "run", resolve(tmp_path), [])
    store.update(job["job_id"], owner_pid=2_000_000_000)
    assert store.list()[0]["status"] == "unknown"


def test_bash_names_the_image_command_when_api_tools_are_on(tmp_path):
    from superqode.codegem.tools import create_tools

    bash = next(
        tool
        for tool in create_tools(tmp_path, config={"gemini_api_tools": True})
        if tool.name == "bash"
    )
    assert 'superqode-codegem-api image "DESCRIPTION"' in bash.description
    assert "SKILL.md" in bash.description
    plain = next(tool for tool in create_tools(tmp_path) if tool.name == "bash")
    assert "superqode-codegem-api" not in plain.description


def test_codegem_shell_context_and_tools_remain_six(tmp_path):
    from superqode.codegem.tools import create_tools, TOOL_NAMES

    tools = create_tools(
        tmp_path, config={"gemini_api": {"enabled": False}, "api_session_id": "run-fixture"}
    )
    assert tuple(t.name for t in tools) == TOOL_NAMES
    bash = next(t for t in tools if t.name == "bash")
    command = (
        f"{sys.executable} -c 'import os;print(os.environ[\"SUPERQODE_CODEGEM_API_CONTEXT\"])'"
    )
    result = asyncio.run(bash.execute("check", {"command": command}))
    context = json.loads(result.text)
    assert context["cwd"] == str(tmp_path)
    assert context["session_id"] == "run-fixture"
    assert context["config"]["enabled"] is False


def test_desktop_controls_are_offline_and_scoped(tmp_path, monkeypatch):
    from superqode.desktop_service.codegem_api import handle
    from types import SimpleNamespace

    service = SimpleNamespace(
        project=lambda identity: tmp_path, credentials={"google": "AIza-session"}
    )
    monkeypatch.setattr(
        Installer, "ensure_latest", lambda *_: pytest.fail("offline settings installed a CLI")
    )
    status = handle(service, "codegem.api.status", {"project": "p"})
    assert status["enabled"]
    assert status["credential_source"] == "AI Studio API key"
    assert not handle(service, "codegem.api.settings", {"project": "p", "enabled": False})[
        "enabled"
    ]
    with pytest.raises(ValueError, match="recorded"):
        handle(service, "codegem.api.artifact", {"project": "p", "path": "anything.png"})


@pytest.mark.asyncio
async def test_tui_switch_saves_without_downloading(tmp_path, monkeypatch):
    from textual.app import App
    from superqode.widgets.codegem_api import CodeGemAPIScreen
    from textual.widgets import Switch

    monkeypatch.setattr(
        Installer, "ensure_latest", lambda *_: pytest.fail("screen installed a CLI")
    )

    class SettingsApp(App):
        def on_mount(self):
            self.push_screen(CodeGemAPIScreen(tmp_path))

    app = SettingsApp()
    async with app.run_test() as pilot:
        app.screen.query_one("#api-enabled", Switch).value = False
        await pilot.click("#api-save")
    assert not resolve(tmp_path)["enabled"]


def test_release_checksum_failure_never_promotes(tmp_path, monkeypatch):
    from superqode.codegem.api import install

    asset = platform_asset()
    release = {
        "tag_name": "v0.7.0",
        "assets": [
            {"name": n, "browser_download_url": RELEASES + "v0.7.0/" + n}
            for n in (asset, "checksums.txt")
        ],
    }

    def fetch(url, **kwargs):
        if url == install.REPOSITORY:
            return json.dumps(release).encode(), {}
        if url.endswith("checksums.txt"):
            return ("0" * 64 + "  " + asset + "\n").encode(), {}
        return b"corrupt archive", {}

    monkeypatch.setattr(install, "fetch", fetch)
    installer = Installer(tmp_path / "managed")
    with pytest.raises(ValueError, match="checksum mismatch"):
        installer.ensure_latest()
    assert not (installer.root / "current.json").exists()
    assert not (installer.root / "versions/v0.7.0/gemini-api").exists()


def test_private_bodies_are_not_process_arguments_and_are_removed(tmp_path):
    script = tmp_path / "inspect.py"
    script.write_text(
        'import json,sys,pathlib\np=sys.argv[2][1:]\nprint(json.dumps({"argument":sys.argv[2],"body":json.loads(pathlib.Path(p).read_text())}))'
    )
    _, output, _ = run_process(
        sys.executable, [str(script), "--body", '{"secret":"fixture"}'], tmp_path, 5
    )
    value = json.loads(output)
    assert "fixture" not in value["argument"]
    assert value["body"]["secret"] == "fixture"
    assert not Path(value["argument"][1:]).exists()


def test_resource_secrets_are_redacted():
    from superqode.codegem.api.runner import sanitized

    assert sanitized(
        {"credential": {"value": "secret"}, "signing_secret": "private", "name": "retained"}
    ) == {"credential": {"value": "[REDACTED]"}, "signing_secret": "[REDACTED]", "name": "retained"}


def test_project_cannot_select_arbitrary_recovery_executable(tmp_path, binary):
    api = API(tmp_path, installer=FixedInstaller(binary))
    job = api.submit(["research", "compare"])
    api.store.update(job["job_id"], binary="/tmp/untrusted-program")
    with pytest.raises(ValueError, match="managed CLI"):
        api.job("status", job["job_id"])


def test_submission_limits_reset_per_run(tmp_path, binary):
    overrides = {"max_submissions_per_run": 1}
    api = API(
        tmp_path,
        installer=FixedInstaller(binary),
        session="same-session",
        run_id="one",
        overrides=overrides,
    )
    api.submit(["generate", "first"])
    with pytest.raises(ValueError, match="submission limit"):
        api.submit(["generate", "second"])
    api = API(
        tmp_path,
        installer=FixedInstaller(binary),
        session="same-session",
        run_id="two",
        overrides=overrides,
    )
    assert api.submit(["generate", "new run"])["status"] == "completed"


@pytest.mark.skipif(
    not os.environ.get("CODEGEM_API_REAL_BINARY"),
    reason="Optional real CLI contract; no download in tests",
)
def test_real_cli_with_managed_runner_and_mock_http(tmp_path, monkeypatch):
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    import base64
    import threading
    from superqode.codegem.api import runner

    real = Path(os.environ["CODEGEM_API_REAL_BINARY"])
    png = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a/1sAAAAASUVORK5CYII="
    )

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            assert request["response_format"]["type"] == "image"
            body = json.dumps(
                {
                    "id": "mock-real-image",
                    "status": "completed",
                    "steps": [
                        {
                            "type": "model_output",
                            "content": [
                                {
                                    "type": "image",
                                    "mime_type": "image/png",
                                    "data": base64.b64encode(png).decode(),
                                }
                            ],
                        }
                    ],
                }
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    original = runner.run_process

    def mock_endpoint(binary, args, cwd, timeout, **kwargs):
        args = list(args)
        args[args.index("--server-url") + 1] = f"http://127.0.0.1:{server.server_port}"
        return original(binary, args, cwd, timeout, **kwargs)

    monkeypatch.setenv("GEMINI_API_KEY", "not-a-real-test-key")
    monkeypatch.setattr(runner, "run_process", mock_endpoint)
    try:
        api = API(tmp_path, installer=FixedInstaller(real))
        job = api.submit(["image", "A cloud icon", "--out", "public/cloud.png"])
        assert job["status"] == "completed" and job["interaction_id"] == "mock-real-image"
        assert (tmp_path / job["artifacts"][0]["path"]).read_bytes() == png
    finally:
        server.shutdown()
        server.server_close()


def test_default_on_harness_cannot_defeat_saved_toggle(tmp_path, binary):
    set_enabled(tmp_path, False, scope="project")
    api = API(tmp_path, overrides={"enabled": True}, installer=FixedInstaller(binary))
    assert not api.doctor()["enabled"]
    with pytest.raises(ValueError, match="disabled"):
        api.submit(["image", "icon"])
    assert api.installer.calls == 0


def test_premature_collect_on_running_research_allows_later_collect(tmp_path, binary, monkeypatch):
    api = API(tmp_path, installer=FixedInstaller(binary))
    job = api.submit(["research", "Compare CLI tools"])
    responses = iter(
        [
            {"id": "remote-research", "status": "in_progress"},
            {
                "id": "remote-research",
                "status": "completed",
                "steps": [
                    {"type": "model_output", "content": [{"type": "text", "text": "Final report"}]}
                ],
            },
        ]
    )
    monkeypatch.setattr(api, "invoke_read", lambda *a, **k: next(responses))
    still_running = api.job("collect", job["job_id"])
    assert still_running["status"] == "running"
    assert still_running["artifacts"] == []
    collected = api.job("collect", job["job_id"])
    assert collected["status"] == "completed"
    assert len(collected["artifacts"]) == 1
    assert "Final report" in (tmp_path / collected["result_path"]).read_text()


def test_doctor_clears_needs_api_key_when_credential_configured(tmp_path, binary, monkeypatch):
    from superqode.codegem.api.config import atomic_json, user_root

    monkeypatch.setenv("GEMINI_API_KEY", "rejected-key")
    api = API(tmp_path, installer=FixedInstaller(binary))
    failed = api.submit(["image", "fail-auth"])
    assert failed["status"] == "failed"
    assert api.doctor()["status"] == "Needs API key"
    assert api.doctor()["credential_source"] == "AI Studio API key"
    atomic_json(user_root() / "current.json", {"version": "v0.7.0", "binary": str(binary)})
    monkeypatch.setenv("GEMINI_API_KEY", "replacement-key")
    assert api.doctor()["status"] == "Ready"


def _last_json(binary, name):
    return json.loads((binary.parent / name).read_text())


def test_api_key_only_child_environment(tmp_path, binary, monkeypatch):
    monkeypatch.setenv("GEMINI_ACCESS_TOKEN", "ya29.should-not-pass")
    monkeypatch.setenv("GOOGLE_API_KEY", "should-not-win")
    api = API(tmp_path, installer=FixedInstaller(binary))
    api.submit(["generate", "ping"])
    env = _last_json(binary, "last-env.json")
    assert env["GEMINI_API_KEY"] == "test-gemini-key"
    assert env["GEMINI_ACCESS_TOKEN"] is None
    assert env["GOOGLE_API_KEY"] is None
    assert env["GEMINI_NO_KEYRING"] == "true"


def test_google_api_key_is_exported_as_gemini_api_key(tmp_path, binary, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY")
    monkeypatch.setenv("GOOGLE_API_KEY", "google-studio-key")
    api = API(tmp_path, installer=FixedInstaller(binary))
    api.submit(["generate", "ping"])
    env = _last_json(binary, "last-env.json")
    assert env["GEMINI_API_KEY"] == "google-studio-key"
    assert env["GOOGLE_API_KEY"] is None


def test_oauth_and_missing_key_are_rejected(tmp_path, binary, monkeypatch):
    from superqode.auth import ApiAuth, OAuthAuth

    monkeypatch.delenv("GEMINI_API_KEY")
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    api = API(tmp_path, installer=FixedInstaller(binary))
    with pytest.raises(ValueError, match="AI Studio API key"):
        api.submit(["generate", "ping"])
    monkeypatch.setattr("superqode.auth.get", lambda _provider: OAuthAuth(access="ya29.oauth"))
    with pytest.raises(ValueError, match="AI Studio API key"):
        api.submit(["generate", "ping"])
    monkeypatch.setattr("superqode.auth.get", lambda _provider: ApiAuth(key="stored-studio-key"))
    api.submit(["generate", "ping"])
    assert _last_json(binary, "last-env.json")["GEMINI_API_KEY"] == "stored-studio-key"


def test_official_model_and_research_pins(tmp_path, binary):
    api = API(tmp_path, installer=FixedInstaller(binary))
    api.submit(["decide", "Is the build green?"])
    assert "gemini-decision-2" in _last_json(binary, "last-args.json")
    api.submit(["music", "soft loop", "--out", "public/loop.mp3"])
    assert "lyria-4" in _last_json(binary, "last-args.json")
    api.submit(["music", "soft loop", "--model", "lyria-3.5", "--out", "public/loop2.mp3"])
    args = _last_json(binary, "last-args.json")
    assert "lyria-3.5" in args and "lyria-4" not in args
    job = api.submit(["research", "Compare onboarding"])
    args = _last_json(binary, "last-args.json")
    assert args[0:2] == ["agent", "run"]
    assert "deep-research-preview-04-2026" in args and "--background" in args
    assert job["interaction_id"] == "remote-research"
    with pytest.raises(ValueError, match="deep-research"):
        api.submit(["research", "topic", "--agent", "custom-agent"])


def test_schema_and_live_check_stay_small(tmp_path, binary):
    api = API(tmp_path, installer=FixedInstaller(binary))
    written = api.write_reference("schema", "image")
    path = tmp_path / written["path"]
    assert path.read_text().startswith("{")
    assert "properties" not in written
    usage = api.write_reference("usage", "")
    assert (tmp_path / usage["path"]).read_text() == "command generate\n" or (
        tmp_path / usage["path"]
    ).read_text().startswith("command")
    live = api.live_check()
    assert live["status"] == "Ready" and live["model"] == "gemini-4-hydrogen"
    assert _last_json(binary, "last-args.json")[:3] == ["models", "get", "gemini-4-hydrogen"]
    with pytest.raises(ValueError, match="Schema is available"):
        api.write_reference("schema", "files")


def test_billing_failure_includes_free_tier_hint(tmp_path, binary):
    api = API(tmp_path, installer=FixedInstaller(binary))
    job = api.submit(["generate", "fail-billing"])
    assert job["status"] == "failed"
    assert "gemini-4-hydrogen" in job["error"]["hint"]


def test_sanitized_preserves_non_credential_value_keys():
    from superqode.codegem.api.runner import sanitized

    payload = {
        "credential": {"value": "secret-1"},
        "credentials": [{"name": "c1", "value": "secret-2"}],
        "metrics": [{"name": "latency", "value": "120ms"}],
        "value": "top-level-ok",
    }
    assert sanitized(payload) == {
        "credential": {"value": "[REDACTED]"},
        "credentials": [{"name": "c1", "value": "[REDACTED]"}],
        "metrics": [{"name": "latency", "value": "120ms"}],
        "value": "top-level-ok",
    }


@pytest.mark.parametrize(
    "args",
    [
        ["image", "icon", "--out"],
        ["analyze", "-i"],
        ["generate", "hi", "--body"],
    ],
)
def test_missing_flag_value_raises_value_error(tmp_path, args):
    with pytest.raises(ValueError, match="requires a value"):
        prepare(args, tmp_path)


def test_installer_skips_redundant_validation_when_binary_unchanged(tmp_path, binary, monkeypatch):
    from superqode.codegem.api import install

    archive = io.BytesIO()
    with tarfile.open(fileobj=archive, mode="w:gz") as tar:
        data = binary.read_bytes()
        member = tarfile.TarInfo("gemini-api")
        member.size = len(data)
        tar.addfile(member, io.BytesIO(data))
    data = archive.getvalue()
    asset = platform_asset()
    release = dict(
        tag_name="v0.7.0",
        assets=[
            dict(name=n, browser_download_url=RELEASES + "v0.7.0/" + n)
            for n in (asset, "checksums.txt")
        ],
    )

    def fetch(url, **kwargs):
        if url == install.REPOSITORY:
            return json.dumps(release).encode(), {"ETag": "test"}
        if url.endswith("checksums.txt"):
            return f"{hashlib.sha256(data).hexdigest()}  {asset}\n".encode(), {}
        return data, {}

    monkeypatch.setattr(install, "fetch", fetch)
    installer = Installer(tmp_path / "managed")
    validate_calls = 0
    original_validate = installer.validate

    def counting_validate(bin_path, ver):
        nonlocal validate_calls
        validate_calls += 1
        return original_validate(bin_path, ver)

    monkeypatch.setattr(installer, "validate", counting_validate)
    installer.ensure_latest()
    assert validate_calls == 1
    installer.ensure_latest()
    assert validate_calls == 1
