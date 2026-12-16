"""Bounded, noninteractive execution of the real Gemini API CLI."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import tempfile
import time

from .config import atomic_json, resolve, user_root, read_json
from .install import Installer, install_lock
from .store import Store

GROUPS = {
    "generate": "create",
    "image": "create",
    "tts": "create",
    "music": "create",
    "video": "create",
    "analyze": "understand",
    "transcribe": "understand",
    "decide": "understand",
    "files": "files",
    "models": "files",
    "research": "research",
    "agent": "admin",
    "voices": "admin",
    "environments": "admin",
    "webhooks": "admin",
    "triggers": "admin",
    "credentials": "admin",
}
MEDIA = {"image", "tts", "music", "video", "transcribe"}
BLOCKED = {
    "--api-key",
    "--access-token",
    "--server-url",
    "--debug",
    "-d",
    "--raw-response",
    "--interactive",
    "--output-format",
    "-o",
    "--jq",
    "-q",
    "--header",
    "--headers",
    "--no-interactive",
    "--agent-mode",
    "--schema",
    "--usage",
    "--no-retries",
    "--timeout",
    "--config",
    "--config-file",
}
# Official pins from Google's API announcements. The CLI's own defaults lag:
# decide is gemini-decision-1 and music is lyria-3.5 in gemini-api v0.7.0.
PINNED_MODELS = {"decide": "gemini-decision-2", "music": "lyria-4"}
DEEP_RESEARCH_AGENT = "deep-research-preview-04-2026"
LIVE_CHECK_MODEL = "gemini-4-hydrogen"
SCHEMA_COMMANDS = ("generate", "image", "music", "video", "decide", "agent")
MISSING_KEY = (
    "Set an AI Studio API key as GEMINI_API_KEY or in SuperQode's Google provider. "
    "CodeGem does not use Antigravity, Google One, OAuth access tokens, or the "
    "Gemini API CLI keychain."
)


def api_key():
    """AI Studio API key only. OAuth, Antigravity sign-in, and keychain are ignored."""
    gemini = os.environ.get("GEMINI_API_KEY", "").strip()
    if gemini:
        return gemini
    google = os.environ.get("GOOGLE_API_KEY", "").strip()
    if google:
        return google
    from superqode.auth import ApiAuth, get as local_auth

    stored = local_auth("google")
    if isinstance(stored, ApiAuth):
        return (stored.key or "").strip()
    return ""


def secret_environment():
    key = api_key()
    env = {k: v for k, v in os.environ.items() if not k.startswith(("GEMINI_", "GOOGLE_"))}
    # Exact string "true": the CLI skips the OS keychain. An exported API key
    # also wins over ~/.config/gemini-api/config.yaml.
    env["GEMINI_NO_KEYRING"] = "true"
    if key:
        env["GEMINI_API_KEY"] = key
    return env, key


def credential_fingerprint(secret):
    if not secret:
        return ""
    return hashlib.sha256(secret.encode()).hexdigest()[:16]


def billing_hint(message):
    text = (message or "").lower()
    if any(token in text for token in ("free tier", "free-tier", "billing", "prepay", "paid api")):
        return (
            "Free-tier text needs --model gemini-4-hydrogen. "
            "Gemini 4 Neon, images, video, and music need a paid AI Studio API key."
        )
    return ""


def _has_model(args):
    return any(item.split("=", 1)[0] in {"-m", "--model"} for item in args)


def _flag_values(args, flag_name):
    values = []
    for index, item in enumerate(args):
        flag = item.split("=", 1)[0]
        if flag == flag_name:
            values.append(_flag_value(args, index, item))
    return values


def _strip_flag(args, flag_name):
    result = []
    skip = False
    for arg in args:
        if skip:
            skip = False
            continue
        flag = arg.split("=", 1)[0]
        if flag == flag_name:
            if "=" not in arg:
                skip = True
            continue
        result.append(arg)
    return result


def _body_agents(value):
    found = []
    if isinstance(value, dict):
        for key, item in value.items():
            if key.lower() in {"agent", "agent_id"} and isinstance(item, str):
                found.append(item)
            else:
                found.extend(_body_agents(item))
    elif isinstance(value, list):
        for item in value:
            found.extend(_body_agents(item))
    return found


def _reject_blocked_use(args):
    if args[:2] == ["files", "register"]:
        raise ValueError(
            "files register uses OAuth and is disabled. Upload local files with files upload and an AI Studio API key."
        )
    agents = list(_flag_values(args, "--agent"))
    for index, item in enumerate(args):
        flag = item.split("=", 1)[0]
        if flag in {"--body", "-b"}:
            raw = _flag_value(args, index, item)
            try:
                body = json.loads(raw)
            except json.JSONDecodeError:
                body = None
            if isinstance(body, dict):
                agents.extend(_body_agents(body))
    for agent in agents:
        if "antigravity" in agent.lower():
            raise ValueError(
                "Antigravity agents are not available. Use an AI Studio API key with model, media, or Deep Research commands."
            )


def redact(value, secret):
    return value.replace(secret, "[REDACTED]") if secret else value


def sanitized(value, *, _parent_key=""):
    sensitive = {
        "api_key",
        "access_token",
        "refresh_token",
        "secret",
        "token",
        "password",
        "authorization",
        "private_key",
        "bearer_token",
        "signing_secret",
        "sample_audio",
    }
    credential_parents = {"credential", "credentials", "secret", "secrets"}
    if isinstance(value, dict):
        if value.get("type") in {"image", "audio", "video"} and "data" in value:
            value = {**value, "data": "[MEDIA OMITTED: use a media task to write files]"}
        parent_norm = _parent_key.lower().replace("-", "_")
        return {
            k: "[REDACTED]"
            if (
                k.lower().replace("-", "_") in sensitive
                or (k.lower().replace("-", "_") == "value" and parent_norm in credential_parents)
            )
            else sanitized(v, _parent_key=k)
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [sanitized(v, _parent_key=_parent_key) for v in value]
    return value


def _flag_value(args, index, item):
    if "=" in item:
        return item.split("=", 1)[1]
    if index + 1 >= len(args):
        raise ValueError(f"{item} requires a value")
    return args[index + 1]


def run_process(binary, args, cwd, timeout, *, env=None):
    """Spool both pipes independently; never retain unbounded output in memory."""
    child_env, secret = secret_environment() if env is None else (env, "")
    args = list(args)
    bodies = []
    for i, arg in enumerate(args):
        if arg.split("=", 1)[0] in {"--body", "-b"}:
            value = _flag_value(args, i, arg)
            handle = tempfile.NamedTemporaryFile(
                mode="w", prefix="codegem-body-", suffix=".json", delete=False
            )
            try:
                handle.write(value)
                handle.close()
            except BaseException:
                Path(handle.name).unlink(missing_ok=True)
                raise
            bodies.append(Path(handle.name))
            if "=" in arg:
                args[i] = arg.split("=", 1)[0] + "=@" + handle.name
            else:
                args[i + 1] = "@" + handle.name
    try:
        return _run_process(binary, args, cwd, timeout, child_env, secret)
    finally:
        for path in bodies:
            path.unlink(missing_ok=True)


def _run_process(binary, args, cwd, timeout, child_env, secret):
    with tempfile.TemporaryFile() as stdout, tempfile.TemporaryFile() as stderr:
        proc = subprocess.Popen(
            [str(binary), *args],
            cwd=cwd,
            env=child_env,
            stdin=subprocess.DEVNULL,
            stdout=stdout,
            stderr=stderr,
            start_new_session=os.name != "nt",
        )
        deadline = time.monotonic() + timeout
        try:
            while proc.poll() is None:
                if time.monotonic() > deadline:
                    raise TimeoutError(
                        "CLI request deadline exceeded; inspect job before submitting again"
                    )
                if (
                    os.fstat(stdout.fileno()).st_size + os.fstat(stderr.fileno()).st_size
                    > 8_000_000
                ):
                    raise ValueError("CLI output exceeded the managed limit")
                time.sleep(0.03)
            if os.fstat(stdout.fileno()).st_size + os.fstat(stderr.fileno()).st_size > 8_000_000:
                raise ValueError("CLI output exceeded the managed limit")
            stdout.seek(0)
            stderr.seek(0)
            out = redact(stdout.read(4_000_001).decode(errors="replace"), secret)
            err = redact(stderr.read(4_000_001).decode(errors="replace"), secret)
            if len(out.encode()) > 4_000_000:
                raise ValueError("CLI JSON exceeded the managed limit")
            return proc.returncode, out, err
        finally:
            if proc.poll() is None:
                if os.name != "nt":
                    os.killpg(proc.pid, signal.SIGKILL)
                else:
                    proc.kill()
                proc.wait()


def safe_path(cwd, value):
    root = Path(cwd).resolve()
    path = (root / value).resolve()
    if not path.is_relative_to(root):
        raise ValueError("API input/output must remain inside the project")
    return path


def prepare(args, cwd):
    if not args or args[0] not in GROUPS:
        raise ValueError("Choose a supported Gemini API task or resource")
    args = list(args)
    if (
        args[:2] == ["environments", "connect"]
        or args[:2] == ["environments", "serve"]
        or args[:2] == ["environments", "poll"]
    ):
        raise ValueError(
            "Self-hosted workers must be launched in an isolated deployment; use the worker guide"
        )
    _reject_blocked_use(args)
    output = None
    dry_run = False
    for index, item in enumerate(args):
        flag = item.split("=", 1)[0]
        if item.startswith("-") and not item.startswith("--") and len(flag) > 2:
            raise ValueError("Use separate short flags or long flags in managed API commands")
        if flag in BLOCKED or flag.startswith(("--api-key", "--access-token", "--server-url")):
            raise ValueError(f"{flag} is managed by CodeGem")
        if flag in {"--stream", "--async", "--background"} and args[0] in {
            "generate",
            "agent",
            "video",
        }:
            raise ValueError("Streaming and background behavior are managed by CodeGem")
        if flag == "--dry-run":
            dry_run = True
        if flag == "--out":
            value = _flag_value(args, index, item)
            output = safe_path(cwd, value)
        if flag in {"--input", "-i", "--file", "-f", "--mask"}:
            value = _flag_value(args, index, item)
            if not value.startswith(("files/", "https://")):
                safe_path(cwd, value)
        if flag in {"--body", "-b"}:
            value = _flag_value(args, index, item)
            if value == "@-":
                import sys

                value = sys.stdin.read(1_000_001)
            elif value.startswith("@"):
                value = safe_path(cwd, value[1:]).read_text()
            if len(value) > 1_000_000:
                raise ValueError("Request body exceeds the managed limit")
            body = json.loads(value)
            if not isinstance(body, dict):
                raise ValueError("--body requires a JSON object")
            if body.get("stream") is True:
                raise ValueError("Streaming request bodies are unsupported by managed jobs")
            for agent in _body_agents(body):
                if "antigravity" in agent.lower():
                    raise ValueError(
                        "Antigravity agents are not available. Use an AI Studio API key with model, media, or Deep Research commands."
                    )
            if "=" in item:
                args[index] = flag + "=" + json.dumps(body)
            else:
                args[index + 1] = json.dumps(body)
    if args[:2] == ["files", "upload"] and len(args) > 2:
        safe_path(cwd, args[2])
    return args, output, dry_run


def flags():
    return [
        "--agent-mode",
        "--no-interactive",
        "--output-format",
        "json",
        "--no-retries",
        "--server-url",
        "https://generativelanguage.googleapis.com",
    ]


def provider_status(value):
    state = value.get("status")
    return {"in_progress": "running", "pending": "queued", "canceled": "cancelled"}.get(
        state, state
    )


def artifacts(value, cwd, stage, destination):
    entries = value.get("artifacts") or value.get("results") or []
    if not entries:
        entries = [{"path": p, "mime_type": value.get("mime_type")} for p in value.get("paths", [])]
    if not entries and value.get("path"):
        entries = [value]
    if not entries:
        raise ValueError("Completed media response did not contain file references")
    result = []
    for entry in entries:
        source = Path(entry["path"]).resolve()
        if not source.is_relative_to(stage.resolve()) or not source.is_file():
            raise ValueError("CLI returned an artifact outside its staging directory")
        if not 0 < source.stat().st_size <= 1_073_741_824:
            raise ValueError("CLI artifact is empty or exceeds the managed size limit")
        directory = destination if not destination.suffix else destination.parent
        directory = safe_path(cwd, directory)
        directory.mkdir(parents=True, exist_ok=True)
        name = (
            source.name
            if not destination.suffix
            else destination.stem + ("-" + str(len(result) + 1) if result else "") + source.suffix
        )
        target = safe_path(cwd, directory / name)
        os.replace(source, target)
        result.append(
            dict(
                path=str(target.relative_to(Path(cwd).resolve())),
                mime_type=entry.get("mime_type")
                or value.get("mime_type")
                or "application/octet-stream",
                size_bytes=target.stat().st_size,
            )
        )
    return result


class API:
    def __init__(self, cwd, *, overrides=None, session="manual", installer=None, run_id=None):
        self.cwd = Path(cwd).resolve()
        self.overrides = overrides or {}
        self.session = session
        self.run_id = run_id or session
        self.installer = installer or Installer()
        self.store = Store(self.cwd)

    def settings(self):
        return resolve(self.cwd, self.overrides)

    def doctor(self):
        settings = self.settings()
        current = read_json(user_root() / "current.json")
        state = read_json(user_root() / "state.json")
        _, secret = secret_environment()
        raw_status = state.get("status", "Ready" if current else "Not installed")
        stored_fp = state.get("credential_fingerprint")
        fingerprint = credential_fingerprint(secret)
        if raw_status == "Needs API key" and secret and stored_fp and stored_fp == fingerprint:
            pass
        elif raw_status == "Needs API key" and secret:
            raw_status = "Ready" if current else "Not installed"
        return dict(
            enabled=settings["enabled"],
            status="Disabled" if not settings["enabled"] else raw_status,
            version=current.get("version"),
            credential_source="AI Studio API key" if secret else "missing",
            settings=settings,
            error=state.get("error"),
            jobs=self.store.list(),
        )

    def require_api_key(self):
        _, secret = secret_environment()
        if not secret:
            raise ValueError(MISSING_KEY)
        return secret

    def write_reference(self, kind, command):
        """Write a large CLI discovery document to disk and return its path."""
        if kind not in {"schema", "usage"}:
            raise ValueError("Use schema or usage")
        if kind == "schema" and command not in SCHEMA_COMMANDS:
            raise ValueError(
                "Schema is available for generate, image, music, video, decide, and agent"
            )
        _version, binary = self.installer.ensure_latest()
        argv = ["--usage"] if kind == "usage" else [command, "--schema"]
        code, stdout, stderr = run_process(binary, argv, self.cwd, 20)
        if code:
            raise ValueError(stderr[:2000] or "CLI discovery command failed")
        directory = self.cwd / ".superqode/codegem/api" / kind
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / ("usage.kdl" if kind == "usage" else f"{command}.json")
        path.write_text(stdout)
        return dict(
            path=str(path.relative_to(self.cwd)),
            bytes=path.stat().st_size,
            command=command or "usage",
        )

    def live_check(self):
        """Official low-cost check: models get on the free-tier text model."""
        settings = self.settings()
        if not settings["enabled"]:
            raise ValueError("Gemini API tools are disabled in CodeGem settings")
        self.require_api_key()
        version, binary = self.installer.ensure_latest()
        code, stdout, stderr = run_process(
            binary, ["models", "get", LIVE_CHECK_MODEL, *flags()], self.cwd, 30
        )
        hint = billing_hint(stderr)
        if code:
            if code == 3:
                atomic_json(
                    user_root() / "state.json",
                    {
                        "status": "Needs API key",
                        "version": version,
                        "credential_fingerprint": credential_fingerprint(api_key()),
                    },
                )
            return dict(
                enabled=True,
                status="Needs API key" if code == 3 else "Offline",
                version=version,
                model=LIVE_CHECK_MODEL,
                credential_source="AI Studio API key",
                error=dict(code=code, message=stderr[:2000], **({"hint": hint} if hint else {})),
            )
        try:
            payload = json.loads(stdout)
        except json.JSONDecodeError:
            payload = {}
        name = payload.get("name") or payload.get("id") or LIVE_CHECK_MODEL
        return dict(
            enabled=True,
            status="Ready",
            version=version,
            model=LIVE_CHECK_MODEL,
            name=name,
            credential_source="AI Studio API key",
        )

    def submit(self, argv):
        settings = self.settings()
        if not settings["enabled"]:
            raise ValueError("Gemini API tools are disabled in CodeGem settings")
        args, output, dry_run = prepare(argv, self.cwd)
        secret = self.require_api_key()
        operation = args[0]
        group = GROUPS[operation]
        if operation == "voices" and len(args) > 1 and args[1] in {"list", "get"}:
            group = "create"
        if group not in settings["capabilities"]:
            raise ValueError(f"Enable the {group} capability in CodeGem API settings")
        if operation in PINNED_MODELS and not _has_model(args):
            args.extend(["--model", PINNED_MODELS[operation]])
        if operation == "research":
            specified = _flag_values(args, "--agent")
            if any(agent != DEEP_RESEARCH_AGENT for agent in specified):
                raise ValueError(
                    "research runs deep-research-preview-04-2026. "
                    "Omit --agent, or pass that id. Antigravity agents are not available."
                )
            args = ["agent", "run", *_strip_flag(args[1:], "--agent")]
            args.extend(["--agent", DEEP_RESEARCH_AGENT, "--background"])
        elif operation == "video":
            args.append("--async")
        elif operation == "generate":
            args.append("--stream=false")
        elif args[:2] == ["agent", "run"]:
            args.append("--background")
        if args[:2] == ["files", "delete"] and "admin" not in settings["capabilities"]:
            owned = {j.get("resource_name") for j in self.store.list() if j.get("resource_name")}
            if len(args) < 3 or args[2] not in owned:
                raise ValueError("Managed cleanup only deletes files uploaded by this project")
        asynchronous = operation in {"research", "video"} or args[:2] == ["agent", "run"]
        version, binary = self.installer.ensure_latest()
        if dry_run:
            code, stdout, stderr = run_process(binary, [*args, *flags()], self.cwd, 30)
            if code:
                raise ValueError(stderr[:2000])
            return json.loads(stdout)
        # Resource reads don't consume billable submission slots but still verify freshness.
        resource_read = (
            len(args) > 1
            and args[0] not in MEDIA | {"generate", "analyze", "decide"}
            and args[1] in {"list", "get", "status", "generated-files-list", "list-executions"}
        )
        if resource_read:
            return self.invoke_read(binary, args)
        if "--body" in args or "-b" in args or any(a.startswith(("--body=", "-b=")) for a in args):
            code, preview, error = run_process(binary, [*args, "--dry-run", *flags()], self.cwd, 30)
            if code:
                raise ValueError(error[:2000])
            resolved_body = json.loads(preview).get("request", {}).get("body", {})
            for i, arg in enumerate(args):
                if arg.split("=", 1)[0] in {"--body", "-b"}:
                    requested = json.loads(arg.split("=", 1)[1] if "=" in arg else args[i + 1])

                    def retained(expected, actual):
                        if isinstance(expected, dict):
                            return isinstance(actual, dict) and all(
                                k in actual and retained(v, actual[k]) for k, v in expected.items()
                            )
                        return expected == actual

                    if not retained(requested, resolved_body):
                        raise ValueError(
                            "CLI dropped or changed request body fields; inspect help/schema before submitting"
                        )
        job = self.store.admit(
            operation, version, binary, self.session, settings, [], run_id=self.run_id
        )
        identity = job["job_id"]
        stage = self.cwd / ".superqode/codegem/api/staging" / identity
        stage.mkdir(parents=True, exist_ok=True)
        output = output or safe_path(self.cwd, settings["output_dir"]) / identity
        self.store.update(
            identity,
            output=str(output.relative_to(self.cwd)),
            request_hash=hashlib.sha256(json.dumps(args).encode()).hexdigest(),
            asynchronous=asynchronous,
        )
        # The CLI writes only to staging in managed media operations.
        if operation in MEDIA:
            stripped = []
            skip = False
            for arg in args:
                if skip:
                    skip = False
                    continue
                if arg == "--out":
                    skip = True
                    continue
                if arg.startswith("--out="):
                    continue
                stripped.append(arg)
            args = [*stripped, "--out", str(stage / (output.name if output.suffix else "output"))]
        try:
            code, stdout, stderr = run_process(
                binary, [*args, *flags()], self.cwd, settings["foreground_timeout_seconds"]
            )
            if code:
                hint = billing_hint(stderr)
                if code == 3:
                    atomic_json(
                        user_root() / "state.json",
                        {
                            "status": "Needs API key",
                            "version": version,
                            "credential_fingerprint": credential_fingerprint(secret),
                        },
                    )
                error = dict(code=code, message=stderr[:2000])
                if hint:
                    error["hint"] = hint
                return self.store.update(
                    identity,
                    status="failed" if code in {2, 3} or hint else "unknown",
                    error=error,
                )
            value = json.loads(stdout)
            if not isinstance(value, dict):
                raise ValueError("CLI returned a non-object JSON result")
            interaction = value.get("id") or value.get("response_id") or value.get("interaction_id")
            state = provider_status(value) or ("queued" if asynchronous else "completed")
            if state not in {
                "queued",
                "running",
                "completed",
                "failed",
                "cancelled",
                "requires_action",
            }:
                state = "unknown"
            self.store.update(identity, interaction_id=interaction)
            asset_list = (
                artifacts(value, self.cwd, stage, output)
                if operation in MEDIA and state == "completed"
                else []
            )
            text = "\n".join(
                c.get("text", "")
                for step in value.get("steps", [])
                if step.get("type") == "model_output"
                for c in step.get("content", [])
                if c.get("type") == "text"
            )
            result_path = stage / "result.json"
            atomic_json(result_path, sanitized(value))
            return self.store.update(
                identity,
                status=state,
                artifacts=asset_list,
                usage=value.get("usage"),
                resource_name=value.get("name"),
                error=sanitized(value.get("error")) if state == "failed" else None,
                text=text[:6000],
                result_path=str(result_path.relative_to(self.cwd)),
            )
        except BaseException as exc:
            self.store.update(
                identity,
                status="unknown",
                error=dict(message=type(exc).__name__ + ": " + str(exc)[:1000]),
            )
            raise

    def invoke_read(self, binary, args, *, timeout=30):
        code, stdout, stderr = run_process(binary, [*args, *flags()], self.cwd, timeout)
        if code:
            raise ValueError(stderr[:2000])
        value = sanitized(json.loads(stdout))
        # Keep large resource responses on disk and return a compact reference.
        if len(stdout) > 12_000:
            path = (
                self.cwd
                / ".superqode/codegem/api/results"
                / (hashlib.sha256(stdout.encode()).hexdigest() + ".json")
            )
            atomic_json(path, value)
            return dict(result_path=str(path.relative_to(self.cwd)), status=value.get("status"))
        return value

    def job(self, action, identity):
        self.store.get(identity)
        lock_name = hashlib.sha256(identity.encode()).hexdigest()
        with install_lock(self.cwd / ".superqode/codegem/api/locks" / lock_name):
            return self._job(action, identity)

    def _job(self, action, identity):
        job = self.store.get(identity)
        binary = Path(job["binary"])
        import re

        name = "gemini-api.exe" if os.name == "nt" else "gemini-api"
        version = job.get("version", "")
        expected = user_root() / "versions" / version / name
        if not re.fullmatch(r"v?\d+\.\d+\.\d+", version) or binary.resolve() != expected.resolve():
            raise ValueError("Job binary is not a recorded managed CLI installation")
        if not binary.is_file():
            raise ValueError("The job's CLI version is missing; restore that version to resume")
        interaction = job.get("interaction_id")
        if job["status"] == "completed" and not job.get(
            "asynchronous", job["operation"] in {"video", "research"}
        ):
            if action in {"status", "collect"}:
                return job
            raise ValueError(
                "This operation already completed; use explicit resource cleanup if needed"
            )
        if not interaction:
            raise ValueError(
                "No provider ID was returned; the submission is uncertain and must not be repeated automatically"
            )
        if action == "collect" and job["artifacts"]:
            return job
        stage = None
        read_timeout = 30
        if action == "cancel":
            self.store.update(identity, status="cancel_requested")
            args = ["agent", "cancel", interaction]
        elif action == "collect" and job["operation"] == "video":
            stage = self.cwd / ".superqode/codegem/api/staging" / identity
            stage.mkdir(parents=True, exist_ok=True)
            read_timeout = 90
            args = [
                "video",
                "--resume",
                interaction,
                "--out",
                str(stage / "output.mp4"),
                "--poll-timeout",
                "25s",
            ]
        elif action in {"status", "collect"}:
            args = ["agent", "status", interaction]
        else:
            raise ValueError("Choose status, collect or cancel")
        value = self.invoke_read(binary, args, timeout=read_timeout)
        if value.get("result_path") and value.get("status"):
            value = read_json(self.cwd / value["result_path"])
        state = provider_status(value) or (
            "cancel_requested" if action == "cancel" else job["status"]
        )
        changes = dict(status=state)
        if action == "collect" and state == "completed":
            if job["operation"] == "video" and stage is not None:
                changes["artifacts"] = artifacts(
                    value, self.cwd, stage, safe_path(self.cwd, job["output"])
                )
            path = self.cwd / ".superqode/codegem/api/results" / (identity + ".json")
            atomic_json(path, value)
            changes["result_path"] = str(path.relative_to(self.cwd))
            if job["operation"] != "video":
                changes["artifacts"] = [
                    dict(
                        path=str(path.relative_to(self.cwd)),
                        mime_type="application/json",
                        size_bytes=path.stat().st_size,
                    )
                ]
        return self.store.update(identity, **changes)
