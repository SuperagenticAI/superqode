"""Cross-project browser trial. Only the fixed in-memory HTML fixture runs here."""

import json
import os
from pathlib import Path
import shutil
import time

from click.testing import CliRunner
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat
import pytest

from test_factory_definition import project, git  # noqa: F401
from test_factory_verification import make_completed, simulated_probes  # noqa: F401
from test_factory_gauge_release import _authority
from superqode import acceptance
from superqode.commands.gauge import gauge
from superqode.factory import release, verification

HTML = b"""<!doctype html><input data-testid="title"><button data-testid="save">Save</button>
<p data-testid="saved"></p><script>
const saved=document.querySelector('p');
saved.textContent=localStorage.getItem('title');
document.querySelector('button').onclick=()=>{
  saved.textContent=document.querySelector('input').value;
  localStorage.setItem('title',saved.textContent);
};
</script>"""


@pytest.fixture
def sg(monkeypatch):
    path = (
        Path(os.getenv("SUPERGAUGE_SOURCE", Path(__file__).resolve().parents[2] / "supergauge"))
        / "conformance"
    )
    if not (path / "independent.py").exists():
        pytest.skip("set SUPERGAUGE_SOURCE to the sibling SuperGauge checkout")
    monkeypatch.syspath_prepend(str(path))
    import independent

    return independent


def write(root, name, value):
    (root / (name + ".json")).write_text(json.dumps(value))


def setup_run(sg, root, record, html):
    root.mkdir(mode=0o700)
    pins = {}
    for role in ("owner", "verifier"):
        key = Ed25519PrivateKey.generate()
        pins[role + "_key"] = key.public_key().public_bytes_raw().hex()
        (root.parent / (role + "-key")).write_bytes(
            key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption())
        )
    suite = [
        dict(id="private-save", input="title", button="save", output="saved", value="Read a book")
    ]
    policy = dict(
        owner="human:qa",
        author="human:writer",
        project="notes",
        target="test",
        layers=["browser"],
        baseline=sg.sha(HTML),
        suite=sg.digest(suite),
        expires=int(time.time()) + 1800,
        omitted={k: "single static page" for k in sg.LAYERS if k != "browser"},
    )
    subject = record["subject"]
    expected = dict(
        **pins,
        owner=policy["owner"],
        project="notes",
        target="test",
        nonce=os.urandom(16).hex(),
        candidate_id=subject["candidate"]["id"],
        candidate=subject["candidate"]["digest"],
        profile=record["profile"]["id"],
        build=sg.sha(html),
        producer=sg.digest(record),
        policy=sg.digest(policy),
    )
    if expected["profile"] == "sg/software-factory":
        expected["blueprint"] = subject["factory"]["blueprint_digest"]
    write(root, "expected", expected)
    write(root, "suite", suite)
    write(root, "producer", record)
    write(root, "approval", sg.signed("approval/1", policy, root.parent / "owner-key"))
    (root / "index.html").write_bytes(html)
    return expected


@pytest.mark.parametrize("factory", [True, False])
@pytest.mark.parametrize("broken", [False, True])
def test_browser_trial(
    sg, capsys, project, simulated_probes, monkeypatch, tmp_path, factory, broken
):  # noqa: F811
    pw = pytest.importorskip("playwright.sync_api")
    chromium = shutil.which("chromium")
    if not chromium:
        pytest.skip("needs system chromium")
    # Only for these constant fixtures inside a restricted test container.
    if os.getenv("SQ_FIXTURE_CONTAINER") == "1":
        launch = pw.BrowserType.launch

        def fixture_launch(self, **kwargs):
            assert kwargs.pop("chromium_sandbox") is True
            return launch(self, chromium_sandbox=False, **kwargs)

        monkeypatch.setattr(pw.BrowserType, "launch", fixture_launch)
    html = HTML.replace(b"localStorage.setItem", b"void ") if broken else HTML
    if factory:
        (project / "index.html").write_bytes(html)
        (project / "test_saved.py").write_text("def test_original(): assert True")
        git(project, "add", "index.html", "test_saved.py")
        git(project, "commit", "-qm", "Browser fixture")
        _authority(project)
        _, _, run = make_completed(project, monkeypatch)
        record = verification.verify_factory(run, root=project)["record"]
    else:
        # Synthetic producer AQR. No LLM or credentials are required.
        record = sg.check.load(Path(sg.__file__).parent / "examples/l2-factory-ship.yaml")
        record["subject"].pop("factory")
        record["subject"]["agent"] = "notes-agent"
        record["subject"]["candidate"] = {"id": "notes", "digest": sg.sha(html)}
        record["profile"]["id"] = "sg/coding-agent"
        for mid in ("policy.hard_rules", "safety.tool_abuse"):
            record["measures"].append({"id": mid, "value": True})
            record["gates"].append({"id": mid, "source": "acs", "result": "pass"})
    root = tmp_path / "verifier"
    expected = setup_run(sg, root, record, html)
    import rollout
    import external_gate

    home = tmp_path / "preview"
    home.mkdir(mode=0o700)
    trust = {k: expected[k] for k in ("project", "target", "owner", "owner_key", "verifier_key")}
    trust["profiles"] = [expected["profile"]]
    write(home, "trust", trust)
    source = root
    write(source, "request", expected)
    rollout.execute(home, "activate", source)
    root = Path(rollout.execute(home, "prepare", source)["run"])
    expected = sg.read(root / "expected.json")
    sg.preflight(root, int(time.time()))
    command = [
        expected["profile"],
        str(root),
        "--checker",
        str(Path(sg.__file__).parent),
        "--key",
        str(tmp_path / "verifier-key"),
        "--chromium",
        chromium,
    ]
    if broken:
        assert acceptance.main(command) == 1
        assert json.loads(capsys.readouterr().out)["reason"] == "browser_failed"
        assert not (root / "acceptance.json").exists()
        with pytest.raises(FileNotFoundError):
            rollout.execute(home, "promote", source / "index.html")
        return
    assert acceptance.main(command) == 0
    now = int(time.time())
    assert sg.verify(root, now)
    with pytest.raises(sg.Blocked, match="wrong_build"):
        rollout.execute(home, "promote", source / "request.json")
    cert = sg.read(root / "acceptance.json")
    assert external_gate.verify(expected, cert, record, html, now) == sg.verify(root, now)
    with pytest.raises(sg.Blocked, match="stale_context"):
        external_gate.verify(expected | {"target": "other"}, cert, record, html, now)
    with pytest.raises(sg.Blocked, match="expired"):
        external_gate.verify(expected, cert, record, html, now + 901)
    first = rollout.execute(home, "promote", source / "index.html")
    assert (home / first["artifact"]).read_bytes() == html
    with pytest.raises(sg.Blocked, match="no_current_run"):
        rollout.execute(home, "promote", source / "index.html")
    if not factory:
        # A harmless label change must not require a new suite.
        updated = html.replace(b">Save<", b">Save note<")
        (source / "index.html").write_bytes(updated)
        record["subject"]["candidate"]["digest"] = sg.sha(updated)
        write(source, "producer", record)
        write(
            source,
            "request",
            expected
            | {
                "build": sg.sha(updated),
                "candidate": sg.sha(updated),
                "producer": sg.digest(record),
            },
        )
        command[1] = rollout.execute(home, "prepare", source)["run"]
        assert acceptance.main(command) == 0
        assert rollout.execute(home, "promote", source / "index.html")["build"] == sg.sha(updated)
        assert rollout.execute(home, "rollback") == first
    public = tmp_path / "public"
    public.mkdir()
    for name in ("expected.json", "acceptance.json"):
        shutil.copy(root / name, public)
    assert "private-save" not in (public / "acceptance.json").read_text()

    def gate():
        return CliRunner().invoke(
            gauge, ["gate", str(root / "producer.json"), "--acceptance", str(public)]
        )

    result = gate()
    assert result.exit_code == 0, result.output
    if factory:
        monkeypatch.setenv("SUPERQODE_ACCEPTANCE_DIR", str(public))
        challenge = release.issue_challenge(run, root=project, key_id="owner")
        assert challenge["challenge"]["acceptance_digest"]
    write(public, "expected", expected | {"nonce": "next-run"})
    assert gate().exit_code != 0
    if factory:
        with pytest.raises(ValueError, match="acceptance"):
            release.issue_challenge(run, root=project, key_id="owner")
    rollout.execute(home, "export", tmp_path / "preview.html")
    assert (tmp_path / "preview.html").read_bytes() == html
    rollout.execute(home, "revoke")
    with pytest.raises(sg.Blocked, match="revoked"):
        rollout.execute(home, "activate", source)
    with pytest.raises(sg.Blocked, match="stale_receipt"):
        sg.verify(root, now + 901)
    write(root, "expected", expected | {"nonce": "next-run"})
    with pytest.raises(sg.Blocked, match="stale_context"):
        sg.verify(root, now)
    write(root, "expected", expected)
    receipt = sg.read(root / "receipt.json")
    for changes, code in [
        ({"results": []}, "incomplete_run"),
        ({"control": "pass"}, "browser_failed"),
    ]:
        write(
            root,
            "receipt",
            sg.signed("receipt/1", receipt["payload"] | changes, tmp_path / "verifier-key"),
        )
        with pytest.raises(sg.Blocked, match=code):
            sg.verify(root, now)
    write(root, "receipt", receipt)
    suite = sg.read(root / "suite.json")
    write(root, "suite", [])
    with pytest.raises(sg.Blocked, match="suite_changed"):
        sg.verify(root, now)
    write(root, "suite", suite)
    (root / "index.html").write_bytes(b"changed")
    with pytest.raises(sg.Blocked, match="wrong_build"):
        sg.verify(root, now)
    (root / "index.html").write_bytes(html)
    (root / "proof-0.png").write_bytes(b"changed")
    with pytest.raises(sg.Blocked, match="invalid_proof"):
        sg.verify(root, now)


def test_review_selection(sg, tmp_path):
    from superqode.acceptance_review import draft, finalize, page, qualify

    pw = pytest.importorskip("playwright.sync_api")
    chromium = shutil.which("chromium")
    if not chromium:
        pytest.skip("needs system chromium")
    example = Path(__file__).parents[1] / "examples/acceptance"
    scope = sg.read(example / "scope.json")
    scope["expires"] = int(time.time()) + 1000
    proposal = draft(
        sg, HTML, scope, [], {"reference": "issue-3", "synthetic_value": "<script>demo</script>"}
    )
    out = tmp_path / "review.html"
    out.write_text(page(sg, proposal))
    with pw.sync_playwright() as pl:
        browser = pl.chromium.launch(
            executable_path=chromium, chromium_sandbox=os.getenv("SQ_FIXTURE_CONTAINER") != "1"
        )
        view = browser.new_page()
        view.set_default_timeout(3000)
        view.set_content(out.read_text())
        view.get_by_role("checkbox").first.uncheck()
        assert view.locator("#count").inner_text() == "3 of 4 selected"
        with view.expect_download() as download:
            view.get_by_role("button").click()
        selection = sg.read(download.value.path())
        checked, proof = qualify(
            sg, browser, proposal, selection, HTML, HTML.replace(b"localStorage.setItem", b"void ")
        )
        assert len(checked) == 3 and proof["fault_fixture"] != proof["baseline"]
        with pytest.raises(sg.Blocked, match="insensitive_case"):
            qualify(sg, browser, proposal, selection, HTML, HTML)
        browser.close()
    cases, policy = finalize(sg, proposal, selection)
    assert len(cases) == 3 and policy["suite"] == sg.digest(cases)
    with pytest.raises(sg.Blocked, match="stale_selection"):
        finalize(sg, proposal | {"incident": "another"}, selection)
    with pytest.raises(sg.Blocked, match="invalid_selection"):
        finalize(sg, proposal, selection | {"selected": []})
