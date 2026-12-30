"""Opt-in remote control over the existing engine, with local-only administration.

Device grants contain hashes, not bearer credentials. Pairing is short-lived,
requires a Mac-created invitation and must be approved over the local pipe.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import threading
import time
import uuid
from pathlib import Path

from . import remote_network
from .redaction import redact

PERMISSIONS = {
    "read",
    "tasks",
    "evaluate",
    "optimize",
    "approve",
    "superagents",
    "cancel",
    "steer",
    "review",
    "edit",
    "queue",
    "restore",
    "harness",
    "manage",
    "terminal",
    "git",
    "notifications",
}
DEFAULT_PERMISSIONS = ["read", "tasks", "approve", "cancel", "steer", "evaluate"]
PORT = 47831
PAIR_TTL = 300
DEVICE_TTL = 30 * 24 * 3600


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def text(value, label, maximum=200):
    if not isinstance(value, str) or not value.strip() or len(value) > maximum:
        raise ValueError(f"Enter {label} using at most {maximum} characters")
    return value.strip()


# Same ladder as Connect on the Mac: subscription, bring your own model,
# SuperQode harnesses, ACP agents, then remote agent protocols.
_CONNECTION_GROUPS = ("subscription", "model", "harness", "acp", "protocol")
_RUNTIME_ICONS = {
    "codex-cli": "codex",
    "codex-sdk": "codex",
    "claude-agent-sdk": "claude",
    "claude-code": "claude",
    "copilot-sdk": "copilot",
    "gemini-cli": "gemini",
    "factory": "factory-droid",
    "droid": "factory-droid",
    "opencode": "opencode",
    "antigravity-cli": "antigravity",
    "grok-cli": "grok",
    "antigravity-acp": "antigravity",
    "antigravity-sdk": "antigravity",
    "antigravity-managed": "antigravity",
}
_BUILTIN_HARNESSES = {"core", "pipy", "codegem", "systemone", "no-tool"}
# SuperQode's own harnesses, in the order phones list them. Workbench is the
# recommended default. Optional third-party integrations (DeepAgents, Strands,
# Tau, UHP, DeepSeek) and RLM variants (Docker, Monty, Hybrid, ...) stay on the
# Mac and are not offered on paired devices.
PHONE_NATIVE_HARNESSES = (
    "workbench",
    "systemone",
    "core",
    "pipy",
    "rlm",
    "no-tool",
    "apple-local",
    "codegem",
    "silicon",
)
RECOMMENDED_HARNESS = "workbench"


def connection_group(row, source):
    """Which Connect section a phone row belongs in."""
    if source == "harnesses.list":
        return "harness"
    identity = str(row.get("id") or "")
    kind = str(row.get("desktop_kind") or "")
    protocol = str(row.get("kind") or "")
    if (
        identity.startswith("remote:")
        or protocol in {"a2a", "uhp"}
        or kind in {"a2a", "uhp", "remote"}
    ):
        return "protocol"
    if kind == "attached" or identity.startswith("attach:"):
        return "model"
    if identity.startswith("connection:") or kind == "connection" or row.get("subscription_vendor"):
        return "subscription"
    if kind == "acp" or identity.startswith("acp:"):
        return "acp"
    return "harness"


def connection_icon_key(row):
    for key in ("icon_key", "agent_id", "subscription_vendor"):
        value = row.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    identity = str(row.get("id") or "")
    for prefix in ("acp:", "connection:", "attach:", "vendor-key:", "remote:"):
        if identity.startswith(prefix):
            identity = identity[len(prefix) :]
            break
    runtime = str(row.get("runtime") or "")
    if runtime in _RUNTIME_ICONS:
        return _RUNTIME_ICONS[runtime]
    if identity in _RUNTIME_ICONS:
        return _RUNTIME_ICONS[identity]
    if identity in _BUILTIN_HARNESSES:
        return "superqode"
    return identity


def connection_choice(row, source):
    """Fields the phone may show. Launch commands and environment stay on the Mac."""
    identity = row["id"]
    description = row.get("description") if isinstance(row.get("description"), str) else ""
    provider = row.get("provider") if isinstance(row.get("provider"), str) else ""
    model = row.get("model") if isinstance(row.get("model"), str) else ""
    kind = row.get("desktop_kind") if isinstance(row.get("desktop_kind"), str) else ""
    return {
        "id": identity,
        "name": row.get("name")
        if isinstance(row.get("name"), str) and row.get("name")
        else identity,
        "provider": provider or "agent",
        "model": model,
        "group": connection_group(row, source),
        "desktop_kind": kind,
        "icon_key": connection_icon_key(row),
        "description": description.strip()[:240],
        "available": bool(row.get("available")),
    }


def order_connection_choices(choices):
    rank = {name: index for index, name in enumerate(_CONNECTION_GROUPS)}
    return sorted(
        choices,
        key=lambda row: (rank.get(row["group"], len(rank)), str(row["name"]).casefold(), row["id"]),
    )


def phone_native_only(choices, native_ids=None):
    """Limit native harness rows to SuperQode's own list; other rows pass through.

    ``native_ids`` names rows that came from ``harnesses.list``. A route that only
    falls back to the harness group is not a native harness and is kept.
    """
    rank = {identity: index for index, identity in enumerate(PHONE_NATIVE_HARNESSES)}
    native = []
    rest = []
    for row in choices:
        is_native = row.get("group") == "harness" and (
            native_ids is None or row["id"] in native_ids
        )
        if not is_native:
            rest.append(row)
        elif row["id"] in rank:
            native.append({**row, "recommended": row["id"] == RECOMMENDED_HARNESS})
    native.sort(key=lambda row: rank[row["id"]])
    return [*native, *rest]


def _usable_model(provider, model):
    """A provider and model the Mac can run. Agent-managed routes have neither."""
    return (
        isinstance(provider, str)
        and isinstance(model, str)
        and bool(provider.strip())
        and provider.strip().lower() != "agent"
        and bool(model.strip())
        and len(provider) <= 80
        and len(model) <= 200
    )


class RemoteAccess:
    def __init__(self, service):
        self.service = service
        self.lock = threading.RLock()
        self.invitations = {}
        self.pairings = {}
        self.server = None
        self.stopping = False
        self.issue = ""
        service.db.executescript(
            """CREATE TABLE IF NOT EXISTS companion_devices(
              id TEXT PRIMARY KEY,name TEXT,token_hash TEXT UNIQUE,profiles TEXT,
              permissions TEXT,created REAL,expires REAL,revoked REAL,principal TEXT);
            CREATE TABLE IF NOT EXISTS companion_contact(
              device TEXT PRIMARY KEY, last_seen REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS companion_factories(
              device TEXT,project TEXT,revision TEXT,name TEXT,stages INTEGER,mode TEXT,
              PRIMARY KEY(device,project));
            CREATE TABLE IF NOT EXISTS companion_audit(
              seq INTEGER PRIMARY KEY AUTOINCREMENT,device TEXT,action TEXT,project TEXT,
              job TEXT,created REAL);
            CREATE TABLE IF NOT EXISTS companion_commands(
              device TEXT,key TEXT,signature TEXT,result TEXT,created REAL,
              PRIMARY KEY(device,key));"""
        )
        service.db.commit()
        rows = service._all("SELECT value FROM settings WHERE key='companion'")
        self.config = json.loads(rows[0]["value"]) if rows else {"profiles": [], "enabled": False}

    def _save(self):
        self.service._write(
            "INSERT OR REPLACE INTO settings VALUES('companion',?)", (json.dumps(self.config),)
        )

    def _audit(self, device, action, project="", job=""):
        self.service._write(
            "INSERT INTO companion_audit(device,action,project,job,created) VALUES(?,?,?,?,?)",
            (device, action, project, job, time.time()),
        )

    def _expire(self):
        now = time.time()
        self.invitations = {k: v for k, v in self.invitations.items() if v["expires"] > now}
        self.pairings = {k: v for k, v in self.pairings.items() if v["expires"] > now}

    def resume(self):
        if self.config.get("enabled"):
            try:
                self.start()
            except (ValueError, OSError, RuntimeError):
                self.issue = "Private remote access could not resume. Open Remote Access settings and verify Tailscale."

    def status(self):
        with self.lock:
            self._expire()
            return {
                "running": self.server is not None and self.server.running,
                "enabled": self.config.get("enabled", False),
                "private_url": self.config.get("private_url", ""),
                "port": PORT,
                # A status read stays cheap and never saves. Only a list saved from
                # the Mac toggles is narrow; every other share follows Connect.
                "profiles": [
                    p if p.get("allowed_mode") == "custom" else {**p, "allowed_mode": "all"}
                    for p in self.config.get("profiles", [])
                ],
                "issue": self.issue,
                "factory_grants": self.service._all("SELECT * FROM companion_factories"),
                "pairings": [
                    {
                        k: v
                        for k, v in p.items()
                        if k
                        in {
                            "id",
                            "name",
                            "principal",
                            "expires",
                            "state",
                            "profiles",
                            "choose_on_approval",
                            "permissions",
                        }
                    }
                    for p in self.pairings.values()
                    if p["state"] == "pending"
                ],
                "pending_shares": self._pending_shares(),
                "devices": [
                    {
                        **row,
                        "profiles": json.loads(row["profiles"] or "[]"),
                        "permissions": json.loads(row["permissions"] or "[]"),
                        "auto_share": row["id"] in self._auto_share_ids(),
                        "excluded_projects": [
                            key.split("\n", 1)[1]
                            for key in self.config.get("unshared_grants", [])
                            if key.startswith(row["id"] + "\n")
                        ],
                        "all_sessions": row["id"] in self.config.get("session_devices", []),
                    }
                    for row in self.service._all(
                        "SELECT id,name,created,expires,revoked,principal,profiles,permissions,last_seen FROM companion_devices LEFT JOIN companion_contact ON device=id ORDER BY created DESC"
                    )
                ],
            }

    def validate_profile(self, raw):
        if not isinstance(raw, dict):
            raise ValueError("Choose an existing Mac connection")
        project = text(raw.get("project"), "a project")
        root = self.service.project(project)
        harness = text(raw.get("harness"), "a harness", 500)
        provider = text(raw.get("provider"), "a provider")
        model = raw.get("model") or ""
        if not isinstance(model, str) or len(model) > 500:
            raise ValueError("Choose a model on the Mac")
        local_only = raw.get("local_only") is not False
        native = next(
            (
                h
                for h in self.service.dispatch("harnesses.list", {"project": project})
                if h["id"] == harness and h.get("available")
            ),
            None,
        )
        route = next(
            (
                h
                for h in self.service.dispatch("routes.list", {"project": project})
                if h["id"] == harness and h.get("available")
            ),
            None,
        )
        if not native and not route:
            raise ValueError("Set up this harness or connection on the Mac first")
        if local_only:
            # Opaque agents own their routing; they cannot promise local inference.
            if (
                harness not in {"core", "no-tool"}
                or not native
                or native.get("runtime") != "builtin"
            ):
                raise ValueError(
                    "Local only currently requires Core or No-tool with a verified local model binding"
                )
            from .local_models import binding

            bindings = binding(self.service, project, harness, provider, model)
            endpoint = bindings[0]["endpoint"] if bindings else ""
            from urllib.parse import urlsplit

            if (
                provider not in {"ollama", "lmstudio", "mlx", "llamacpp", "ds4"}
                or not endpoint
                or urlsplit(endpoint).hostname not in {"localhost", "127.0.0.1", "::1"}
            ):
                raise ValueError(
                    "Use Local AI on the Mac to bind this model to a verified loopback engine first"
                )
        elif not route and not model:
            raise ValueError("Choose a model for this harness on the Mac")
        # Resolve native specs now; an invalid/missing spec must never fall back.
        if native:
            from superqode.harness.catalog import resolve_harness

            resolve_harness(harness, root=root)
        saved = next(
            (p for p in self.config.get("profiles", []) if p.get("project") == project), None
        )
        return {
            "id": text(raw.get("id") or uuid.uuid4().hex, "a connection ID"),
            "name": text(raw.get("name") or harness, "a connection name", 80),
            "project": project,
            "harness": harness,
            "provider": provider,
            "model": model,
            "local_only": local_only,
            "evaluation": bool(native),
            "reflection_model": str(raw.get("reflection_model") or "")[:500],
            "optimizer_model": str(raw.get("optimizer_model") or "")[:500],
            "native": bool(native),
            "enforces_controls": bool(native and native.get("enforces_session_controls")),
            # Mac-chosen permission level for tasks started from a phone.
            "companion_permission": (saved or {}).get("companion_permission") or "ask",
        }

    def handle(self, method, params):
        """Only reachable through the app's authenticated local management pipe."""
        if method == "remote.stop":
            with self.lock:
                self.config["enabled"] = False
                self._save()
            self.stop()
            return self.status()
        with self.lock:
            if method == "remote.status":
                return self.status()
            if method == "remote.network.check":
                return remote_network.inspect(PORT)
            if method == "remote.network.setup":
                return remote_network.setup(PORT)
            if method == "remote.network.connect":
                return remote_network.connect(PORT)
            if method == "remote.profiles.save":
                return self._save_project_profile(params, "mac")
            if method == "remote.profiles.choices":
                project = text(params.get("project"), "a project")
                return {"choices": self.connection_choices(project)}
            if method == "remote.factory.grant":
                from .remote_factory import configure

                return configure(self, params)
            if method == "remote.factory.grant_all":
                from .remote_factory import enable_all_for_device

                return enable_all_for_device(self, params)
            if method == "remote.devices.grant":
                return self._set_device_grant(params)
            if method == "remote.devices.permissions":
                return self._set_device_permissions(params)
            if method == "remote.devices.sessions":
                device = text(params.get("id"), "a device")
                if (
                    device not in self._active_device_ids()
                    or type(params.get("enabled")) is not bool
                ):
                    raise ValueError("Choose an active device and session access")
                if "project" in params:
                    project = text(params["project"], "a project")
                    self.service.project(project)
                    if params["enabled"]:
                        self._clear_device_unshare(device, project)
                    else:
                        self._remember_device_unshare(device, project)
                    self._save()
                else:
                    self._set_session_access(device, params["enabled"])
                return {"ok": True}
            if method == "remote.devices.auto_share":
                return self._set_auto_share(params)
            if method == "remote.projects.share":
                return self.auto_share_project(
                    text(params.get("project"), "a project"),
                    force=True,
                    devices=self._active_device_ids(),
                )
            if method == "remote.profiles.remove":
                removed = next(
                    (
                        item
                        for item in self.config.get("profiles", [])
                        if item["id"] == params.get("id")
                    ),
                    None,
                )
                for item in self.config.get("profiles", []):
                    if item["id"] == params["id"]:
                        self.service._write(
                            "DELETE FROM companion_factories WHERE project=?", (item["project"],)
                        )
                self.config["profiles"] = [
                    p for p in self.config.get("profiles", []) if p["id"] != params["id"]
                ]
                if removed:
                    self._remember_unshared_project(removed["project"])
                # Sharing the same project again must not restore old phone access.
                self._rename_grant(params["id"], None)
                self._save()
                return {"ok": True}
            if method == "remote.start":
                return self.start()
            if method == "remote.pairing.cancel":
                self.invitations.pop(
                    digest(text(params.get("code"), "the pairing code", 100)), None
                )
                return {"ok": True}
            if method == "remote.pairing.create":
                if not self.server or not self.server.running:
                    raise ValueError("Enable private remote access before pairing a phone")
                self._expire()
                profiles = params.get("profiles")
                allowed = {p["id"] for p in self.config.get("profiles", [])}
                permissions = params.get("permissions", DEFAULT_PERMISSIONS)
                deferred = params.get("choose_on_approval") is True
                if deferred and profiles != []:
                    raise ValueError("Quick pairing starts without project access")
                if profiles == [] and not deferred:
                    raise ValueError("Share a project and choose it for this phone before pairing")
                if (
                    not isinstance(profiles, list)
                    or len(profiles) > 20
                    or not all(isinstance(p, str) and p in allowed for p in profiles)
                ):
                    raise ValueError("Choose the Mac connections this phone may use")
                if (
                    not isinstance(permissions, list)
                    or not permissions
                    or not all(p in PERMISSIONS for p in permissions)
                ):
                    raise ValueError("Choose supported remote permissions")
                if len(self.invitations) >= 5:
                    raise ValueError("Finish or wait for existing pairing invitations to expire")
                code = secrets.token_urlsafe(24)
                invitation = {
                    "profiles": profiles,
                    "choose_on_approval": deferred,
                    "permissions": sorted(set(permissions) | {"read"}),
                    "expires": time.time() + PAIR_TTL,
                }
                self.invitations[digest(code)] = invitation
                return {
                    "code": code,
                    "private_url": self.config["private_url"],
                    "expires": invitation["expires"],
                }
            if method in {"remote.pairing.approve", "remote.pairing.deny"}:
                self._expire()
                pairing = self.pairings.get(params.get("id"))
                if not pairing or pairing["state"] != "pending":
                    raise ValueError("This pairing request has expired or was already handled")
                # Only the local approval can attach a project to a quick invitation.
                # No project is a valid choice, including on an empty Mac.
                if method.endswith("approve") and "profile" in params:
                    profile = params["profile"]
                    if not pairing.get("choose_on_approval") or profile not in {
                        p["id"] for p in self.config.get("profiles", [])
                    }:
                        raise ValueError("Choose a shared project for quick pairing")
                    pairing["profiles"] = [profile]
                pairing["state"] = "denied"
                if method.endswith("approve"):
                    identity = uuid.uuid4().hex
                    credential = "sqrc_" + secrets.token_urlsafe(32)
                    now = time.time()
                    self.service._write(
                        "INSERT INTO companion_devices VALUES(?,?,?,?,?,?,?,NULL,?)",
                        (
                            identity,
                            pairing["name"],
                            digest(credential),
                            json.dumps(pairing["profiles"]),
                            json.dumps(pairing["permissions"]),
                            now,
                            now + DEVICE_TTL,
                            pairing["principal"],
                        ),
                    )
                    pairing.update(state="approved", token=credential, device=identity)
                    self._audit(identity, "paired")
                    if params.get("all_sessions") is True and pairing.get("choose_on_approval"):
                        self._set_session_access(identity, True)
                    elif params.get("auto_share") is True:
                        saved = [item for item in self._auto_share_ids() if item != identity]
                        self.config["auto_share_devices"] = [*saved, identity]
                        self._save()
                        # No project on the invitation means the user did not pick the
                        # Mac's current connection. Share the open project on Workbench.
                        project = params.get("project")
                        if (
                            not pairing.get("profiles")
                            and isinstance(project, str)
                            and project.strip()
                        ):
                            self.auto_share_project(project.strip(), force=True)
                return {"ok": True}
            if method == "remote.devices.revoke":
                self.service._write(
                    "DELETE FROM companion_factories WHERE device=?", (params["id"],)
                )
                self.service._write(
                    "UPDATE companion_devices SET revoked=? WHERE id=?", (time.time(), params["id"])
                )
                for pairing in self.pairings.values():
                    if pairing.get("device") == params["id"]:
                        pairing.pop("token", None)
                        pairing["state"] = "denied"
                self._set_session_access(params["id"], False)
                self._forget_auto_share(params["id"])
                self._audit(params["id"], "revoked")
                return {"ok": True}
            if method == "remote.audit":
                return self.service._all(
                    "SELECT * FROM companion_audit ORDER BY seq DESC LIMIT 100"
                )
            if method == "remote.roots.status":
                from . import remote_workspaces

                return remote_workspaces.roots_status(self)
            if method == "remote.roots.set":
                from . import remote_workspaces

                return remote_workspaces.configure_roots(self, params)
        raise ValueError("Unknown remote management action")

    def start(self):
        with self.lock:
            if self.stopping:
                raise ValueError(
                    "Private remote access is still closing. Wait before restarting it."
                )
            network = remote_network.inspect(PORT)
            if not network["ready"]:
                raise ValueError(network["issue"])
            if self.service._closing:
                raise ValueError("The Mac engine is shutting down")
            if self.server and self.server.running:
                return self.status()
            from .remote_http import RemoteServer

            self.config.update(private_url=network["private_url"], enabled=True)
            self.server = RemoteServer(self, PORT)
            try:
                self.server.start()
            except BaseException:
                self.server = None
                self.config["enabled"] = False
                raise
            self.issue = ""
            self._save()
            return self.status()

    def stop(self):
        with self.lock:
            server = self.server
            self.stopping = True
            self.invitations.clear()
            self.pairings.clear()
        if server:
            server.stop()
        with self.lock:
            self.server = None
            self.stopping = False

    def request_pairing(self, code, name, principal):
        with self.lock:
            self._expire()
            invitation = self.invitations.pop(digest(text(code, "the pairing code", 100)), None)
            if not invitation:
                raise PermissionError(
                    "Pairing code expired or was already used. Create a new code on your Mac."
                )
            identity, claim = uuid.uuid4().hex, secrets.token_urlsafe(32)
            self.pairings[identity] = {
                **invitation,
                "id": identity,
                "name": text(name, "a device name", 80),
                "principal": principal,
                "claim_hash": digest(claim),
                "state": "pending",
            }
            return {"id": identity, "claim": claim, "expires": invitation["expires"]}

    def claim_pairing(self, identity, claim, principal):
        with self.lock:
            self._expire()
            pairing = self.pairings.get(identity)
            if (
                not pairing
                or pairing["principal"] != principal
                or not isinstance(claim, str)
                or not hmac.compare_digest(pairing["claim_hash"], digest(claim))
            ):
                raise PermissionError("Pairing expired. Create a new code on your Mac.")
            return {k: pairing[k] for k in ("state", "token", "device", "expires") if k in pairing}

    def authenticate(self, credential, principal):
        if (
            not isinstance(credential, str)
            or not credential.startswith("sqrc_")
            or len(credential) > 100
        ):
            raise PermissionError("Pair this device with the Mac to continue")
        rows = self.service._all(
            "SELECT * FROM companion_devices WHERE token_hash=? AND revoked IS NULL AND expires>?",
            (digest(credential), time.time()),
        )
        if not rows or not hmac.compare_digest(rows[0]["principal"].encode(), principal.encode()):
            raise PermissionError(
                "Device authorization expired or was revoked. Pair again on the Mac."
            )
        return rows[0]

    def profiles(self, device):
        allowed = json.loads(device["profiles"])
        return [p for p in self.config.get("profiles", []) if p["id"] in allowed]

    def _save_project_profile(self, params, source):
        """One shared connection per project. Later harness changes replace it in place.

        Saving never grants the project to a phone. Phones get a project only when it
        is chosen in the pairing invitation or granted to that device on the Mac.
        """
        profile = self.validate_profile(params)
        project = profile["project"]
        profile["id"] = "project:" + project
        existing = next(
            (p for p in self.config.get("profiles", []) if p["project"] == project), None
        )
        if source == "phone":
            # The phone can only move within the list the Mac allowed.
            if existing:
                self._effective_allowed(existing)
            allowed = list(
                (existing or {}).get("allowed_harnesses")
                or ([existing["harness"]] if existing else [])
            )
            if existing and existing.get("allowed_mode") in {"all", "custom"}:
                profile["allowed_mode"] = existing["allowed_mode"]
        else:
            requested = params.get("allowed_harnesses")
            if requested is None:
                if existing:
                    self._effective_allowed(existing)
                allowed = list(
                    (existing or {}).get("allowed_harnesses")
                    or self._default_allowed_harnesses(project, profile["harness"])
                )
                explicit = False
            elif isinstance(requested, list) and all(
                isinstance(item, str) and 0 < len(item) <= 500 for item in requested
            ):
                # A full Connect catalog is larger than the old installed-only list.
                allowed = requested[:500]
                explicit = True
            else:
                raise ValueError("Choose the harnesses this phone may switch to")
            if profile["harness"] not in allowed:
                allowed = [profile["harness"], *allowed]
            if explicit:
                full = list(
                    dict.fromkeys(self._default_allowed_harnesses(project, profile["harness"]))
                )
                if set(allowed) == set(full):
                    profile["allowed_mode"] = "all"
                    allowed = full
                else:
                    profile["allowed_mode"] = "custom"
            elif not existing:
                profile["allowed_mode"] = "all"
            elif existing.get("allowed_mode") in {"all", "custom"}:
                profile["allowed_mode"] = existing["allowed_mode"]
        profile["allowed_harnesses"] = list(dict.fromkeys(allowed))
        # Companion task permissions are a Mac-only choice. A phone can never
        # raise its own permission level; saves from the phone keep the Mac's.
        if source == "phone":
            profile["companion_permission"] = (existing or {}).get("companion_permission") or "ask"
        else:
            requested_permission = params.get("companion_permission")
            if requested_permission is None:
                profile["companion_permission"] = (existing or {}).get(
                    "companion_permission"
                ) or "ask"
            elif requested_permission in {"ask", "auto-edit", "full"}:
                profile["companion_permission"] = requested_permission
            else:
                raise ValueError("Choose Ask, Auto-edit or Full for tasks started from a phone")
        unchanged = existing and all(
            existing.get(key) == profile[key]
            for key in (
                "harness",
                "provider",
                "model",
                "local_only",
                "allowed_harnesses",
                "allowed_mode",
                "companion_permission",
            )
        )
        if unchanged:
            return existing
        if profile["local_only"]:
            self.service._write("DELETE FROM companion_factories WHERE project=?", (project,))
        profile["source"] = source
        profile["revision"] = int((existing or {}).get("revision") or 0) + 1
        if existing:
            profile["reflection_model"] = profile["reflection_model"] or existing.get(
                "reflection_model", ""
            )
            profile["optimizer_model"] = profile["optimizer_model"] or existing.get(
                "optimizer_model", ""
            )
        others = [p for p in self.config.get("profiles", []) if p["project"] != project]
        if len(others) >= 20:
            raise ValueError("Use up to 20 remote connections")
        self.config["profiles"] = [*others, profile]
        if existing and existing["id"] != profile["id"]:
            # Older shares used random IDs. Keep the same phones on the same project.
            self._rename_grant(existing["id"], profile["id"])
        if source == "mac":
            for device in params.get("devices") or []:
                if isinstance(device, str):
                    self._grant(device, profile["id"], True)
        self._save()
        return profile

    def _catalog(self, project, *, ready_only=False):
        """Connect's routes and harnesses. Ready-only is the old installed snapshot."""
        rows = []
        seen = set()
        for method in ("routes.list", "harnesses.list"):
            for row in self.service.dispatch(method, {"project": project}):
                if not isinstance(row, dict):
                    continue
                if ready_only and not row.get("available"):
                    continue
                identity = row.get("id")
                if not isinstance(identity, str) or not identity or identity in seen:
                    continue
                seen.add(identity)
                rows.append((row, method))
        return rows

    def _default_allowed_harnesses(self, project, harness):
        """Every harness Connect shows, including ones that still need setup."""
        identities = [row["id"] for row, _source in self._catalog(project)]
        return [harness, *[item for item in identities if item != harness]]

    def _effective_allowed(self, profile):
        """Follow the full Connect catalog unless the Mac saved an explicit shorter list."""
        saved = list(dict.fromkeys(profile.get("allowed_harnesses") or [profile["harness"]]))
        harness = profile.get("harness") or ""
        # Only a list saved from the Mac toggles stays narrow. Older automatic
        # lists named a handful of installed harnesses and have no mode.
        if profile.get("allowed_mode") == "custom":
            return set(saved)
        rows = self._catalog(profile["project"])
        full = list(
            dict.fromkeys([harness, *[row["id"] for row, _source in rows if row["id"] != harness]])
        )
        if profile.get("allowed_harnesses") != full or profile.get("allowed_mode") != "all":
            profile["allowed_harnesses"] = full
            profile["allowed_mode"] = "all"
            self._save()
        return set(full)

    def connection_choices(self, project, allowed=None):
        """Harness list in the same order as Connect on the Mac, limited to ``allowed``."""
        choices = []
        for row, method in self._catalog(project):
            if allowed is not None and row["id"] not in allowed:
                continue
            choices.append(connection_choice(row, method))
        return order_connection_choices(choices)

    def phone_connection_choices(self, device, project):
        grant = next((p for p in self.profiles(device) if p["project"] == project), None)
        if not grant:
            raise PermissionError("This project is not shared with this device")
        allowed = self._effective_allowed(grant)
        rows = self._catalog(project)
        choices = order_connection_choices(
            [connection_choice(row, source) for row, source in rows if row["id"] in allowed]
        )
        native_ids = {row["id"] for row, source in rows if source == "harnesses.list"}
        return phone_native_only(choices, native_ids)

    def model_choices(self, project):
        """Models the Mac can already run. Credentials stay on the Mac."""
        from .connections import list_connections

        profile = next(
            (p for p in self.config.get("profiles", []) if p.get("project") == project), None
        )
        local_only = bool(profile and profile.get("local_only"))
        catalog = list_connections(self.service.credentials)
        by_id = {row["id"]: row for row in catalog}
        choices = []
        seen = set()

        def known(provider):
            row = by_id.get(provider)
            if row and (row.get("local") or row.get("credential_configured")):
                return row
            return None

        def add(provider, model, name, local, provider_name="", configured=True):
            if local_only and not local:
                return
            if not _usable_model(provider, model):
                return
            key = (provider, model)
            if key in seen:
                return
            seen.add(key)
            choices.append(
                {
                    "id": provider + "/" + model,
                    "provider": provider,
                    "provider_name": provider_name or provider.replace("-", " ").title(),
                    "model": model,
                    "name": name,
                    "local": bool(local),
                    "configured": bool(configured),
                }
            )

        for source in (profile,):
            if not source:
                continue
            row = known(source.get("provider") or "")
            if row:
                add(
                    row["id"],
                    source.get("model") or "",
                    row["name"] + " · " + str(source.get("model") or ""),
                    row["local"],
                    row["name"],
                )
        settings = {
            row["key"]: json.loads(row["value"])
            for row in self.service._all(
                "SELECT key,value FROM settings WHERE key IN ('provider','model')"
            )
        }
        saved_provider = (
            settings.get("provider") if isinstance(settings.get("provider"), str) else ""
        )
        saved = known(saved_provider)
        if saved:
            add(
                saved["id"],
                settings.get("model") or "",
                saved["name"] + " · " + str(settings.get("model") or ""),
                saved["local"],
                saved["name"],
            )
        ollama = known("ollama")
        if ollama and ollama.get("local"):
            try:
                from superqode.local.inventory import list_ollama_models

                for item in list_ollama_models():
                    name = item.bare_id
                    if not name or any(word in name.lower() for word in ("embed", "rerank")):
                        continue
                    add("ollama", name, "Ollama · " + name, True, "Ollama (Local)")
                    if len(choices) >= 32:
                        break
            except (OSError, ValueError):
                pass
        if not local_only:
            from superqode.providers.models import MODELS

            for row in catalog:
                if row.get("local"):
                    continue
                pid = row["id"]
                is_configured = bool(row.get("credential_configured"))
                registry_models = list((MODELS.get(pid) or {}).keys())
                example_models = [
                    m for m in (row.get("example_models") or []) if isinstance(m, str)
                ]
                combined = []
                for m in registry_models + example_models:
                    if m not in combined:
                        combined.append(m)
                if is_configured:
                    for model in combined[:12]:
                        add(pid, model, row["name"] + " · " + model, False, row["name"], True)
                elif combined:
                    # Include unconfigured Mac providers as read-only discovery entries
                    add(
                        pid,
                        combined[0],
                        row["name"] + " · " + combined[0],
                        False,
                        row["name"],
                        False,
                    )
                if len(choices) >= 240:
                    return choices
        return choices[:240]

    def _builtin_route(self, grant, params):
        """A SuperQode harness runs a model the Mac already connected."""
        requested_provider = (
            params.get("provider") if isinstance(params.get("provider"), str) else ""
        )
        requested_model = params.get("model") if isinstance(params.get("model"), str) else ""
        grant_provider, grant_model = grant.get("provider"), grant.get("model")
        if _usable_model(grant_provider, grant_model) and (
            not _usable_model(requested_provider, requested_model)
            or (requested_provider == grant_provider and requested_model == grant_model)
        ):
            return grant_provider, grant_model
        if _usable_model(requested_provider, requested_model):
            match = next(
                (
                    choice
                    for choice in self.model_choices(grant["project"])
                    if choice["provider"] == requested_provider
                    and choice["model"] == requested_model
                    and choice.get("configured", True)
                ),
                None,
            )
            if match:
                return match["provider"], match["model"]
        if _usable_model(grant_provider, grant_model):
            return grant_provider, grant_model
        raise ValueError(
            "Choose a model already connected on the Mac. SuperQode harnesses use that model."
        )

    def update_connection(self, device, params):
        return self._save_project_profile(self.resolve_connection(device, params), "phone")

    def resolve_connection(self, device, params):
        """The phone changes the harness inside a project that was already shared."""
        project = text(params.get("project"), "a project")
        grant = next((p for p in self.profiles(device) if p["project"] == project), None)
        if not grant:
            raise PermissionError("This project is not shared with this device")
        harness = text(params.get("harness"), "a harness", 500)
        if harness not in self._effective_allowed(grant):
            raise PermissionError("Allow this harness for the phone on the Mac first")
        if harness in _BUILTIN_HARNESSES:
            provider, model = self._builtin_route(grant, params)
        else:
            # Routes use the Mac's own record, never a provider or model sent by the phone.
            choice = next((c for c in self.connection_choices(project) if c["id"] == harness), None)
            if not choice or not choice.get("available"):
                raise ValueError("Set up this harness or connection on the Mac first")
            provider, model = choice["provider"] or "agent", choice["model"]
        return {**grant, "harness": harness, "provider": provider, "model": model}

    def _grant(self, device_id, profile_id, allow):
        rows = self.service._all(
            "SELECT id, profiles FROM companion_devices WHERE id=? AND revoked IS NULL",
            (device_id,),
        )
        if not rows:
            raise ValueError("This phone is not paired or was revoked")
        current = json.loads(rows[0]["profiles"] or "[]")
        updated = (
            list(dict.fromkeys([*current, profile_id]))
            if allow
            else [item for item in current if item != profile_id]
        )
        if not allow:
            for item in self.config.get("profiles", []):
                if item["id"] == profile_id:
                    self.service._write(
                        "DELETE FROM companion_factories WHERE device=? AND project=?",
                        (device_id, item["project"]),
                    )
        if updated != current:
            self.service._write(
                "UPDATE companion_devices SET profiles=? WHERE id=?",
                (json.dumps(updated), device_id),
            )
            self._audit(device_id, "granted" if allow else "ungranted")

    def _set_device_permissions(self, params):
        """Change one active pairing from the Mac, without modifying project grants."""
        device = text(params.get("id"), "a device")
        selected = params.get("permissions")
        if not isinstance(selected, list) or any(
            not isinstance(p, str) or p not in PERMISSIONS for p in selected
        ):
            raise ValueError("Choose supported remote permissions.")
        permissions = sorted({"read", *selected})
        with self.service.lock, self.service.db as db:
            row = db.execute(
                "SELECT id,name,expires,permissions FROM companion_devices "
                "WHERE id=? AND revoked IS NULL AND expires>?",
                (device, time.time()),
            ).fetchone()
            if not row:
                raise ValueError("Choose an active paired device.")
            current = sorted(json.loads(row["permissions"]))
            if params.get("expected_permissions", current) != current:
                raise ValueError(
                    "Device permissions changed. Refresh Remote settings and try again."
                )
            if permissions != current:
                db.execute(
                    "UPDATE companion_devices SET permissions=? WHERE id=?",
                    (json.dumps(permissions), device),
                )
                db.execute(
                    "INSERT INTO companion_audit(device,action,project,job,created) VALUES(?,?,?,?,?)",
                    (device, "permissions", "", "", time.time()),
                )
        return {**dict(row), "permissions": permissions}

    def _set_device_grant(self, params):
        device = text(params.get("id"), "a device")
        profile = text(params.get("profile"), "a shared project")
        if profile not in {p["id"] for p in self.config.get("profiles", [])}:
            raise ValueError("Share this project before choosing phones for it")
        if type(params.get("allow")) is not bool:
            raise ValueError("Choose whether this phone may use the project")
        self._grant(device, profile, params["allow"])
        project_id = next(
            item["project"] for item in self.config.get("profiles", []) if item["id"] == profile
        )
        if params["allow"]:
            self._clear_device_unshare(device, project_id)
        else:
            self._remember_device_unshare(device, project_id)
        self._save()
        return {"ok": True}

    def _rename_grant(self, old, new):
        for row in self.service._all("SELECT id, profiles FROM companion_devices"):
            current = json.loads(row["profiles"] or "[]")
            if old in current:
                renamed = (new if item == old else item for item in current)
                updated = list(dict.fromkeys(item for item in renamed if item))
                self.service._write(
                    "UPDATE companion_devices SET profiles=? WHERE id=?",
                    (json.dumps(updated), row["id"]),
                )

    def _set_session_access(self, device, enabled):
        devices = set(self.config.get("session_devices", []))
        if enabled:
            devices.add(device)
        else:
            devices.discard(device)
        self.config["session_devices"] = sorted(devices)
        self._save()

    def _auto_share_ids(self):
        raw = self.config.get("auto_share_devices") or []
        if not isinstance(raw, list):
            return []
        return [item for item in raw if isinstance(item, str)]

    def _forget_auto_share(self, device_id):
        saved = self.config.get("auto_share_devices") or []
        if isinstance(saved, list) and device_id in saved:
            self.config["auto_share_devices"] = [item for item in saved if item != device_id]
            self._save()

    def _active_device_ids(self):
        return [
            row["id"]
            for row in self.service._all(
                "SELECT id FROM companion_devices WHERE revoked IS NULL AND expires>?",
                (time.time(),),
            )
        ]

    def _auto_share_device_ids(self):
        active = set(self._active_device_ids())
        return [item for item in self._auto_share_ids() if item in active]

    def _unshared_projects(self):
        raw = self.config.get("unshared_projects") or []
        if not isinstance(raw, list):
            return set()
        return {item for item in raw if isinstance(item, str)}

    def _remember_unshared_project(self, project_id):
        self.config["unshared_projects"] = sorted(self._unshared_projects() | {project_id})

    def _clear_unshared_project(self, project_id):
        self.config["unshared_projects"] = sorted(self._unshared_projects() - {project_id})

    def _unshare_key(self, device_id, project_id):
        return device_id + "\n" + project_id

    def _device_unshared(self, device_id, project_id):
        raw = self.config.get("unshared_grants") or []
        return isinstance(raw, list) and self._unshare_key(device_id, project_id) in raw

    def _remember_device_unshare(self, device_id, project_id):
        raw = list(self.config.get("unshared_grants") or [])
        key = self._unshare_key(device_id, project_id)
        if key not in raw:
            raw.append(key)
        self.config["unshared_grants"] = raw

    def _clear_device_unshare(self, device_id, project_id):
        key = self._unshare_key(device_id, project_id)
        self.config["unshared_grants"] = [
            item for item in (self.config.get("unshared_grants") or []) if item != key
        ]

    def _pending_shares(self):
        raw = self.config.get("pending_shares") or {}
        if not isinstance(raw, dict):
            return {}
        return {
            key: value
            for key, value in raw.items()
            if isinstance(key, str) and isinstance(value, str) and value
        }

    def _set_pending(self, project_id, message):
        pending = dict(self._pending_shares())
        if message:
            pending[project_id] = message[:240]
        else:
            pending.pop(project_id, None)
        self.config["pending_shares"] = pending

    def _share_issue(self, exc):
        message = str(exc).strip() or "This project could not be shared"
        if "20 remote" in message:
            return (
                "This Mac already shares 20 projects. Remove one in Remote Access to add this one."
            )
        if (
            message == "Connect a model on the Mac to share this project"
            or "model" in message.lower()
            and "harness" in message.lower()
        ):
            return "Connect a model on the Mac to share this project"
        return message[:240]

    def _set_auto_share(self, params):
        device = text(params.get("id"), "a device")
        enabled = params.get("enabled")
        if type(enabled) is not bool:
            raise ValueError("Choose whether new projects are added to this phone")
        rows = self.service._all(
            "SELECT id FROM companion_devices WHERE id=? AND revoked IS NULL",
            (device,),
        )
        if not rows:
            raise ValueError("This phone is not paired or was revoked")
        saved = [item for item in self._auto_share_ids() if item != device]
        if enabled:
            saved.append(device)
        self.config["auto_share_devices"] = saved
        self._save()
        shared = None
        project = params.get("project")
        if enabled and isinstance(project, str) and project.strip():
            shared = self.auto_share_project(project.strip(), force=True)
        return {"ok": True, "enabled": enabled, "share": shared}

    def _default_share(self, project_id):
        """Workbench plus a model the Mac can already run. Credentials stay on the Mac."""
        root = self.service.project(project_id)
        rows = {
            row["key"]: json.loads(row["value"])
            for row in self.service._all(
                "SELECT key,value FROM settings WHERE key IN ('provider','model')"
            )
        }
        provider = rows.get("provider") if isinstance(rows.get("provider"), str) else ""
        model = rows.get("model") if isinstance(rows.get("model"), str) else ""
        if not _usable_model(provider, model):
            for profile in reversed(self.config.get("profiles") or []):
                if _usable_model(profile.get("provider"), profile.get("model")):
                    provider = profile["provider"]
                    model = profile["model"]
                    break
        if not _usable_model(provider, model):
            raise ValueError("Connect a model on the Mac to share this project")
        listed = self.service.dispatch("harnesses.list", {"project": project_id})
        available = {
            row["id"]
            for row in listed
            if isinstance(row, dict) and row.get("available") and isinstance(row.get("id"), str)
        }
        harness = RECOMMENDED_HARNESS if RECOMMENDED_HARNESS in available else ""
        if not harness and "core" in available:
            harness = "core"
        if not harness:
            raise ValueError("Connect a model on the Mac to share this project")
        name = root.name.strip() or "Project"
        return {
            "project": project_id,
            "name": name[:80],
            "harness": harness,
            "provider": provider.strip(),
            "model": model.strip(),
            "local_only": False,
        }

    def note_opened_project(self, opened):
        """Share a project the Mac just opened. This never raises."""
        try:
            if not isinstance(opened, dict):
                return
            project_id = opened.get("id")
            path = opened.get("path")
            if not isinstance(project_id, str) or not project_id:
                return
            if not isinstance(path, str) or not path:
                return
            if opened.get("source_project") or opened.get("branch"):
                return
            folder = Path(path).resolve()
            state = Path(self.service.root).resolve()
            if folder == state or state in folder.parents:
                return
            self.auto_share_project(project_id)
        except Exception:
            return

    def auto_share_project(self, project_id, *, force=False, devices=None):
        """Grant a project to phones that accept new projects.

        Automatic opens leave both flags unset. ``force`` shares a project the
        user removed earlier. ``devices`` grants that list instead of the phones
        with automatic sharing on.
        """
        with self.lock:
            if not self.config.get("enabled"):
                return {"ok": False, "skipped": "disabled"}
            if devices is None:
                targets = self._auto_share_device_ids()
            else:
                active = set(self._active_device_ids())
                targets = [item for item in devices if isinstance(item, str) and item in active]
            if not targets:
                return {
                    "ok": False,
                    "skipped": "no-devices",
                    "issue": "Pair an iPhone to share this project",
                }
            if project_id in self._unshared_projects() and not force:
                return {"ok": False, "skipped": "unshared"}
            if not force:
                targets = [
                    device for device in targets if not self._device_unshared(device, project_id)
                ]
                if not targets:
                    return {"ok": False, "skipped": "unshared"}
            try:
                existing = next(
                    (
                        item
                        for item in self.config.get("profiles", [])
                        if item.get("project") == project_id
                    ),
                    None,
                )
                if existing:
                    profile = existing
                    for device in targets:
                        self._grant(device, profile["id"], True)
                else:
                    profile = self._save_project_profile(
                        {**self._default_share(project_id), "devices": targets},
                        "mac",
                    )
                if force:
                    self._clear_unshared_project(project_id)
                for device in targets:
                    self._clear_device_unshare(device, project_id)
                self._set_pending(project_id, "")
                self._save()
                return {
                    "ok": True,
                    "profile": profile["id"],
                    "harness": profile.get("harness", ""),
                    "devices": targets,
                }
            except Exception as exc:
                message = self._share_issue(exc)
                try:
                    self._set_pending(project_id, message)
                    self._save()
                except Exception:
                    pass
                return {"ok": False, "issue": message}

    def clean(self, result):
        credentials = [*self.service.credentials.values(), *self.service.vendor_keys.values()]
        return redact(result, tuple(c for c in credentials if c))

    def rpc(self, device, method, params, key=""):
        from .remote_rpc import dispatch

        # Serialize authorization and execution against local revocation/profile changes.
        with self.lock:
            current = self.service._all(
                "SELECT * FROM companion_devices WHERE id=? AND revoked IS NULL AND expires>?",
                (device["id"], time.time()),
            )
            if not current:
                raise PermissionError("This device is no longer authorized")
            result = self.clean(dispatch(self, current[0], method, params, key))
            self.service._write(
                "INSERT INTO companion_contact VALUES(?,?) ON CONFLICT(device) DO UPDATE SET last_seen=excluded.last_seen WHERE last_seen < excluded.last_seen - 30",
                (device["id"], time.time()),
            )
            return result
