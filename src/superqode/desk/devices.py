"""Private HTTPS companion client and project-scoped secret references."""

import hashlib
import http.client
import json
import os
import platform
import re
import subprocess
import time
from pathlib import Path
from urllib.parse import urlsplit

from superqode.desktop_service.remote_network import private_origin
from superqode.quorum.engine import default_quorum_state_root

from .store import directory, ident, read, save, digest


def _post(origin, route, payload, token="", key=""):
    target = urlsplit(private_origin(origin))
    connection = http.client.HTTPSConnection(target.hostname, target.port, timeout=20)
    try:
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = "Bearer " + token
        if key:
            headers["Idempotency-Key"] = ident(key)
        connection.request("POST", route, json.dumps(payload), headers)
        response = connection.getresponse()
        if response.status in (401, 403):
            raise PermissionError("Device grant was refused. Check sharing on the host.")
        if response.status != 200:
            raise ValueError(
                "Host request was not confirmed. Check the original request ID before retrying."
            )
        data = json.loads(response.read(2000000))
        return data["result"]
    finally:
        connection.close()


def _credential(operation, account, secret=None):
    """Use the Mac login Keychain. Never put bearer material in argv or local JSON."""
    import ctypes as c
    import sys

    if sys.platform != "darwin":
        raise ValueError("Pair from a Mac with Keychain access.")
    service = b"dev.superqode.project-desk"
    name = account.encode("ascii")
    arguments = [None, len(service), service, len(name), name]
    api = c.CDLL("/System/Library/Frameworks/Security.framework/Security")
    if operation == "store":
        data = secret.encode("utf8")
        code = api.SecKeychainAddGenericPassword(*arguments, len(data), data, None)
        if code:
            raise PermissionError(
                "Unable to save this pairing in Keychain. Check access and pair again."
            )
        return
    size = c.c_uint32()
    data = c.c_void_p()
    item = c.c_void_p()
    code = api.SecKeychainFindGenericPassword(
        *arguments, c.byref(size), c.byref(data), c.byref(item)
    )
    if code:
        if operation == "forget" and code == -25300:
            return
        raise PermissionError("Unable to read the pairing. Check Keychain or pair again.")
    try:
        if operation == "forget":
            if api.SecKeychainItemDelete(item):
                raise PermissionError("Keychain could not remove this pairing.")
        else:
            return c.string_at(data, size.value).decode("utf8")
    finally:
        api.SecKeychainItemFreeContent(None, data)
        c.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation").CFRelease(item)


def host(p):
    folder = default_quorum_state_root().parent / "hosts"
    op = p.get("op", "list")
    if op == "list":
        return dict(
            items=[
                dict(id=f.stem, origin=read(f)["origin"], last=read(f).get("last"))
                for f in folder.glob("*.json")
            ]
        )
    path = folder / (ident(p["id"]) + ".json")
    if op == "forget":
        existing = read(path, {})
        if "account" in existing:
            _credential("forget", digest([existing["origin"], p["id"], existing["account"]]))
        path.unlink(missing_ok=True)
        return dict(forgotten=True)
    if op == "pair":
        origin = private_origin(p["origin"])
        if path.exists():
            raise ValueError("Use a new device name.")
        challenge = _post(
            origin, "/v1/pair", dict(code=p["code"], name=platform.node()[:60] or "SuperQode Mac")
        )
        save(path, dict(origin=origin, challenge=challenge))
        return dict(pending=True, origin=origin)
    info = read(path)
    origin = private_origin(info["origin"])
    if op == "claim":
        challenge = info["challenge"]
        grant = _post(origin, "/v1/pair/claim", dict(id=challenge["id"], claim=challenge["claim"]))
        if "token" not in grant:
            return dict(pending=True)
        account = ident(challenge["id"])
        _credential("store", digest([origin, p["id"], account]), grant["token"])
        save(path, dict(origin=origin, account=account, last=time.time()))
        return dict(paired=True, origin=origin)
    if "account" not in info:
        raise ValueError("Approve the device on the other Mac and finish pairing.")
    method = {
        "catalog": "companion.catalog",
        "files": "files.list",
        "preview": "files.read",
        "run": "tasks.start",
        "status": "jobs.get",
        "decisions": "quorum.activity",
        "stop": "quorum.stop",
        "request": "companion.request_status",
    }.get(op)
    if not method:
        raise ValueError("Unsupported host action.")
    fields = {
        "files": ["project"],
        "preview": ["project", "path"],
        "run": ["profile", "prompt"],
        "status": ["job"],
        "decisions": ["project"],
        "stop": ["project", "run_id"],
        "request": ["key"],
    }.get(op, [])
    params = {k: p[k] for k in fields}
    if op == "status":
        params = {"id": p["job"]}
    key = ident(p["key"]) if op in ("stop", "run") else ""
    bearer = _credential("read", digest([origin, p["id"], info["account"]]))
    response = _post(origin, "/v1/rpc", dict(method=method, params=params), bearer, key)
    if read(path, {}) == info:
        save(path, dict(info, last=time.time()))
    return dict(host=origin, received=time.time(), result=response)


def secret(root, p):
    """Authorize a specific existing Keychain item and executable, never a secret value."""
    path = directory(root) / "grants" / (ident(p["id"]) + ".json")
    if p["op"] == "revoke":
        path.unlink(missing_ok=True)
        return dict(revoked=True)
    if p["op"] == "grant":
        tool = Path(p["tool"]).resolve(strict=True)
        if (
            not p.get("confirm")
            or not Path(p["tool"]).is_absolute()
            or tool.is_relative_to(root)
            or not tool.is_file()
            or not os.access(tool, os.X_OK)
        ):
            raise ValueError("Confirm a specific trusted executable outside the project.")
        if not re.fullmatch("[A-Z][A-Z0-9_]{0,60}_(TOKEN|KEY|PASSWORD)", p["variable"]):
            raise ValueError("Use a dedicated variable ending in _TOKEN, _KEY or _PASSWORD.")
        data = dict(
            service=ident(p["service"]),
            account=ident(p["account"]),
            host=platform.node(),
            tool=str(tool),
            sha=hashlib.sha256(tool.read_bytes()).hexdigest(),
            variable=p["variable"],
        )
        save(path, data)
        return dict(granted=True, tool=str(tool), host=data["host"])
    if p["op"] != "run" or not p.get("confirm"):
        raise ValueError("Approve this tool invocation first.")
    item = read(path)
    tool = Path(item["tool"])
    if (
        item["host"] != platform.node()
        or tool.resolve() != tool
        or hashlib.sha256(tool.read_bytes()).hexdigest() != item["sha"]
    ):
        raise PermissionError("Tool or host changed. Review the grant again.")
    value = (
        subprocess.check_output(
            [
                "/usr/bin/security",
                "find-generic-password",
                "-s",
                item["service"],
                "-a",
                item["account"],
                "-w",
            ],
            timeout=30,
            stderr=subprocess.DEVNULL,
        )
        .decode()
        .rstrip("\n")
    )
    if not value:
        raise ValueError("Empty Keychain item.")
    result = subprocess.run(
        [str(tool)],
        cwd=root,
        env={"PATH": "/usr/bin:/bin", item["variable"]: value},
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=120,
    )
    return dict(exit=result.returncode)
