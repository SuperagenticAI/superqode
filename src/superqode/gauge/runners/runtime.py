"""App/service lifecycle manager for loopback live verification."""

from __future__ import annotations

import os
import signal
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

from .config import TargetConfig


class AppRuntime:
    """Starts an optional local target app and waits for its health endpoint."""

    def __init__(self, root: Path, target: TargetConfig) -> None:
        self.root = Path(root).resolve()
        self.target = target
        self._proc: subprocess.Popen[bytes] | None = None

    def __enter__(self) -> "AppRuntime":
        if not self.target.start_command.strip():
            return self

        env = os.environ.copy()
        env.update(self.target.env)
        self._proc = subprocess.Popen(
            self.target.start_command,
            shell=True,
            cwd=str(self.root),
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )

        health_url = self.target.health_url or self.target.base_url
        if health_url:
            self._wait_for_health(health_url, self.target.startup_timeout_s)
        return self

    def _wait_for_health(self, url: str, timeout_s: int) -> None:
        deadline = time.monotonic() + max(1, timeout_s)
        last_err: str = ""
        while time.monotonic() < deadline:
            if self._proc is not None and self._proc.poll() is not None:
                stderr = ""
                if self._proc.stderr is not None:
                    stderr = self._proc.stderr.read().decode("utf-8", errors="replace")[:500]
                raise RuntimeError(
                    f"Target app exited early (code {self._proc.returncode}): {stderr}"
                )
            try:
                with urllib.request.urlopen(url, timeout=2) as resp:
                    if resp.status < 500:
                        return
            except urllib.error.HTTPError as exc:
                if exc.code < 500:
                    return
                last_err = f"HTTP {exc.code}"
            except Exception as exc:
                last_err = str(exc)
            time.sleep(0.3)

        self._stop()
        raise TimeoutError(
            f"Target app healthcheck timed out after {timeout_s}s at {url}: {last_err}"
        )

    def _stop(self) -> None:
        if self._proc is None:
            return
        if self._proc.poll() is None:
            try:
                os.killpg(self._proc.pid, signal.SIGTERM)
                self._proc.wait(timeout=5)
            except Exception:
                try:
                    os.killpg(self._proc.pid, signal.SIGKILL)
                except Exception:
                    pass
        self._proc = None

    def __exit__(self, exc_type, exc, tb) -> None:
        self._stop()
