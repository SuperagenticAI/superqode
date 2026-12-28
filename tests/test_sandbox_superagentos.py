"""Exercise real subprocess boundaries with small stand-ins for both host CLIs."""

import json
import os
import shutil
import sys
import threading

import pytest

from superqode.sandbox import (
    SuperagentOSBackend,
    get_sandbox_capabilities,
    supported_sandbox_backends,
    run_in_sandbox,
)
from superqode.sandbox.superagentos import Cancelled, project_bundle
from test_quorum_workflow import _init_repo


@pytest.fixture
def vm(tmp_path, monkeypatch):
    if not shutil.which("timeout"):
        shim = tmp_path / "timeout"
        shim.write_text(
            "#!"
            + sys.executable
            + "\n"
            + "import subprocess, sys\n"
            + "try:\n"
            + "    sys.exit(subprocess.call(sys.argv[2:], timeout=float(sys.argv[1])))\n"
            + "except subprocess.TimeoutExpired:\n"
            + "    sys.exit(124)\n"
        )
        shim.chmod(0o700)
        monkeypatch.setenv("PATH", str(tmp_path) + os.pathsep + os.environ["PATH"])
    script = tmp_path / "saos-vm"
    script.write_text(
        "#!"
        + sys.executable
        + "\n"
        + r"""
import sys,json,os,subprocess,shlex,pathlib,time
root=pathlib.Path(__file__).parent
with (root/"calls").open("a") as stream:
    stream.write(json.dumps([sys.argv[1:],list(os.environ)])+"\n")
op,name,*tail=sys.argv[1:]
if op=="status":
    print(json.dumps(dict(power="running",network="offline")))
elif op=="ssh":
    command=tail[0]
    if "sleep-test" in command:
        time.sleep(30)
    elif command.startswith("python3 -I -c"):
        argv=shlex.split(command)
        tree=root/"work"/argv[-1]
        tree.mkdir(parents=True)
        argv[3]=argv[3].replace("'/work'",repr(str(root/"work")))
        sys.exit(subprocess.call([sys.executable,*argv[1:]]))
    else:
        # Simulate the remote shell with the isolated test filesystem.
        command=command.replace("/work/",str(root/"work")+"/")
        sys.exit(subprocess.call(["sh","-c",command]))
"""
    )
    script.chmod(0o700)
    monkeypatch.setenv("SAOS_TRANSPORT", "saos-vm")
    monkeypatch.setenv("SAOS_VM_CLI", str(script))
    monkeypatch.setenv("SAOS_MACHINE", "test")
    monkeypatch.setenv("OPENAI_API_KEY", "secret")
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "token")
    monkeypatch.setenv("SSH_AUTH_SOCK", "no")
    return SuperagentOSBackend()


def test_vm_adapter(vm, tmp_path):
    root = _init_repo(tmp_path / "repo")
    vm.start("test")
    assert vm.discover()["machines"][0]["power"] == "running"
    vm.push_bundle("test", "dev", project_bundle(root))
    text = "this is an argument; $(exit 123) '"
    result = vm.exec(
        "test",
        ["python3", "-c", "import sys;print(sys.argv[1]);open('app.py','w').write('edit')", text],
        space="dev",
    )
    assert result["stdout"].strip() == text
    assert "+edit" in vm.pull_diff("test", "dev")["diff"]
    assert "a - b" in (root / "app.py").read_text()
    disposable = vm.ephemeral_create()
    vm.ephemeral_destroy(disposable["machine"])
    vm.stop("test")
    calls = [json.loads(row) for row in (tmp_path / "calls").read_text().splitlines()]
    assert calls[0][0] == ["up", "test"] and calls[-1][0] == ["down", "test"]
    assert not any(
        {"OPENAI_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN", "SSH_AUTH_SOCK"} & set(env)
        for _, env in calls
    )


def test_sandbox_registration(vm, tmp_path):
    assert "superagentos" in supported_sandbox_backends(include_experimental=True)
    assert not get_sandbox_capabilities("superagentos").can_network
    root = _init_repo(tmp_path / "repo")
    result = run_in_sandbox("superagentos", "cat app.py", root)
    assert result.success and "return a - b" in result.stdout


def test_vm_cancel_and_timeout(vm):
    with pytest.raises(TimeoutError):
        vm.exec("test", ["sleep-test"], timeout_sec=0.15)
    stop = threading.Event()
    timer = threading.Timer(0.15, stop.set)
    timer.start()
    with pytest.raises(Cancelled):
        SuperagentOSBackend(cancel_event=stop).exec("test", ["sleep-test"])
    timer.join()


def test_explicit_mac_cli(tmp_path, monkeypatch):
    cli = tmp_path / "saos-mac"
    cli.write_text(
        "#!"
        + sys.executable
        + "\n"
        + r"""
import json,sys
assert sys.argv[1:]==["control"]
request=json.loads(sys.stdin.readline())
print(json.dumps(dict(id=request["id"],ok=True,result={"protocol":request["protocol"]})))
"""
    )
    cli.chmod(0o700)
    monkeypatch.setenv("PATH", str(tmp_path) + os.pathsep + os.environ["PATH"])
    assert SuperagentOSBackend(transport="saos-mac").ping()["protocol"] == "saos-control/v1"
