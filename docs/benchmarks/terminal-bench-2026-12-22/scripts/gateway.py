#!/usr/bin/env python3
"""Metered Model Studio proxy. The billing key stays on the host.

Published reproduction variant: dollar rates, spend caps and the reserve amount
are read from environment variables instead of hardcoded constants, so no
pricing or budget figures are published. The original run enforced per-trial
and global spend caps with conservative reservations; set the SQ_BENCH_*
variables below to reproduce that enforcement. Zero disables the corresponding
cap (token metering still runs).
"""

from __future__ import annotations

import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent
KEY_PATH = Path(os.environ.get("SQ_BENCH_KEY_FILE", "/tmp/model.txt"))
TOKEN_PATH = ROOT / "gateway.token"
METER_PATH = ROOT / "meter.jsonl"
UPSTREAM = "https://dashscope-intl.aliyuncs.com/compatible-mode/v1"
MODEL = "qwen4-35b-a3b"
HOST = "0.0.0.0"
PORT = 18765
INPUT_USD_PER_M = float(os.environ.get("SQ_BENCH_INPUT_USD_PER_M", "0") or 0)
OUTPUT_USD_PER_M = float(os.environ.get("SQ_BENCH_OUTPUT_USD_PER_M", "0") or 0)
TRIAL_CAP = float(os.environ.get("SQ_BENCH_TRIAL_CAP_USD", "0") or 0)
GLOBAL_CAP = float(os.environ.get("SQ_BENCH_GLOBAL_CAP_USD", "0") or 0)
MAX_OUTPUT = 8192
RESERVE_USD = float(os.environ.get("SQ_BENCH_RESERVE_USD", "0") or 0)

_lock = threading.Lock()
_spent = 0.0
_trial_spent: dict[str, float] = {}
_pending = 0.0
_pending_trial: dict[str, float] = {}


def _key() -> str:
    text = KEY_PATH.read_text().strip().splitlines()[0].strip()
    if not text or text.startswith("sk-sp-"):
        raise RuntimeError("metered key missing or not a standard Model Studio key")
    return text


def _token() -> str:
    return TOKEN_PATH.read_text().strip()


def _cost(input_tokens: int, output_tokens: int) -> float:
    return (input_tokens * INPUT_USD_PER_M + output_tokens * OUTPUT_USD_PER_M) / 1_000_000


def _usage_from_obj(obj: object) -> tuple[int, int] | None:
    if not isinstance(obj, dict):
        return None
    usage = obj.get("usage")
    if not isinstance(usage, dict):
        response = obj.get("response")
        if isinstance(response, dict):
            usage = response.get("usage")
    if not isinstance(usage, dict):
        return None
    inp = usage.get("prompt_tokens", usage.get("input_tokens", 0)) or 0
    out = usage.get("completion_tokens", usage.get("output_tokens", 0)) or 0
    try:
        return int(inp), int(out)
    except (TypeError, ValueError):
        return None


def _usage_from_bytes(raw: bytes) -> tuple[int, int] | None:
    text = raw.decode("utf-8", "replace")
    found = None
    if text.lstrip().startswith("{"):
        try:
            found = _usage_from_obj(json.loads(text))
        except json.JSONDecodeError:
            found = None
    if found:
        return found
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("data:"):
            line = line[5:].strip()
        if not line or line == "[DONE]":
            continue
        try:
            parsed = _usage_from_obj(json.loads(line))
        except json.JSONDecodeError:
            continue
        if parsed:
            found = parsed
    return found


def _rewrite(path: str, body: bytes) -> bytes:
    if not body:
        return body
    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        return body
    if not isinstance(payload, dict):
        return body
    payload["model"] = MODEL
    if path.endswith("/chat/completions"):
        for key in ("max_tokens", "max_completion_tokens"):
            value = payload.get(key)
            if isinstance(value, int) and value > MAX_OUTPUT:
                payload[key] = MAX_OUTPUT
        if "max_tokens" not in payload and "max_completion_tokens" not in payload:
            payload["max_tokens"] = MAX_OUTPUT
        if payload.get("stream") and "stream_options" not in payload:
            payload["stream_options"] = {"include_usage": True}
    if path.endswith("/responses"):
        value = payload.get("max_output_tokens")
        if isinstance(value, int) and value > MAX_OUTPUT:
            payload["max_output_tokens"] = MAX_OUTPUT
        if "max_output_tokens" not in payload:
            payload["max_output_tokens"] = MAX_OUTPUT
    return json.dumps(payload).encode()


def _append(record: dict) -> None:
    with METER_PATH.open("a") as handle:
        handle.write(json.dumps(record) + "\n")


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args) -> None:
        return

    def _send(self, code: int, body: bytes, content_type: str = "application/json") -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        if self.path.split("?", 1)[0] == "/health":
            with _lock:
                payload = {
                    "ok": True,
                    "spent_usd": round(_spent, 6),
                    "pending_usd": round(_pending, 6),
                }
            self._send(200, json.dumps(payload).encode())
            return
        self._proxy()

    def do_POST(self) -> None:
        self._proxy()

    def _proxy(self) -> None:
        global _spent, _pending
        path = self.path.split("?", 1)[0]
        if not path.startswith("/t/"):
            self._send(404, b'{"error":"unknown path"}')
            return
        parts = path.split("/")
        # /t/<trial>/v1/<rest>
        if len(parts) < 5 or parts[3] != "v1":
            self._send(404, b'{"error":"expected /t/<trial>/v1/..."}')
            return
        trial = parts[2]
        upstream_path = "/" + "/".join(parts[3:])
        auth = self.headers.get("Authorization", "")
        if auth != f"Bearer {_token()}":
            self._send(401, b'{"error":"unauthorized"}')
            return
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        if self.command == "POST":
            raw = _rewrite(upstream_path, raw)
            try:
                model = json.loads(raw).get("model") if raw else MODEL
            except json.JSONDecodeError:
                model = None
            if model not in (None, MODEL):
                self._send(400, b'{"error":"model rejected"}')
                return

        with _lock:
            trial_total = _trial_spent.get(trial, 0.0) + _pending_trial.get(trial, 0.0)
            if (GLOBAL_CAP > 0 and _spent + _pending + RESERVE_USD > GLOBAL_CAP) or (
                TRIAL_CAP > 0 and trial_total + RESERVE_USD > TRIAL_CAP
            ):
                self._send(402, b'{"error":"spend cap"}')
                _append({"ts": time.time(), "trial": trial, "event": "cap", "path": upstream_path})
                return
            _pending += RESERVE_USD
            _pending_trial[trial] = _pending_trial.get(trial, 0.0) + RESERVE_USD

        headers = {
            "Authorization": f"Bearer {_key()}",
            "Content-Type": self.headers.get("Content-Type", "application/json"),
        }
        req = Request(
            UPSTREAM + upstream_path[3:],
            data=raw if self.command == "POST" else None,
            headers=headers,
            method=self.command,
        )
        started = time.time()
        status = 502
        collected = bytearray()
        try:
            with urlopen(req, timeout=600) as resp:
                status = resp.status
                self.send_response(status)
                content_type = resp.headers.get("Content-Type", "application/json")
                self.send_header("Content-Type", content_type)
                self.send_header("Connection", "close")
                self.end_headers()
                while True:
                    chunk = resp.read(8192)
                    if not chunk:
                        break
                    collected.extend(chunk)
                    self.wfile.write(chunk)
                    self.wfile.flush()
        except HTTPError as exc:
            status = exc.code
            collected.extend(exc.read())
            self._send(
                status, bytes(collected), exc.headers.get("Content-Type", "application/json")
            )
        except (URLError, TimeoutError, OSError) as exc:
            status = 502
            collected.extend(json.dumps({"error": type(exc).__name__}).encode())
            try:
                self._send(502, bytes(collected))
            except OSError:
                pass

        usage = _usage_from_bytes(bytes(collected))
        if usage is None:
            input_tokens, output_tokens = 0, 0
            charged = RESERVE_USD if status < 400 else 0.0
            missing = True
        else:
            input_tokens, output_tokens = usage
            charged = _cost(input_tokens, output_tokens)
            missing = False
        with _lock:
            _pending = max(0.0, _pending - RESERVE_USD)
            _pending_trial[trial] = max(0.0, _pending_trial.get(trial, 0.0) - RESERVE_USD)
            _spent += charged
            _trial_spent[trial] = _trial_spent.get(trial, 0.0) + charged
            spent_now = _spent
            trial_now = _trial_spent[trial]
        _append(
            {
                "ts": time.time(),
                "trial": trial,
                "path": upstream_path,
                "status": status,
                "seconds": round(time.time() - started, 3),
                "input": input_tokens,
                "output": output_tokens,
                "usd": round(charged, 8),
                "missing_usage": missing,
                "spent_usd": round(spent_now, 6),
                "trial_usd": round(trial_now, 6),
            }
        )


def _load_meter() -> None:
    global _spent
    if not METER_PATH.exists():
        return
    for line in METER_PATH.read_text().splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        usd = float(row.get("usd") or 0.0)
        trial = row.get("trial")
        _spent += usd
        if trial:
            _trial_spent[trial] = _trial_spent.get(trial, 0.0) + usd


def main() -> None:
    _key()
    _token()
    _load_meter()
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"gateway listening on {HOST}:{PORT}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
