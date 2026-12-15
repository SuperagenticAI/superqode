"""Private, Bring-Your-Own-Tailscale remote access controller for the TUI and CLI.

Reuses the exact same hardened DesktopService + RemoteAccess security boundary
as the macOS app:
- Loopback-only HTTP server behind Tailscale Serve HTTPS (no SuperQode cloud relay).
- Requires the user's own Tailscale account on both machines.
- 5-minute single-use pairing invitations + explicit local approval.
- Never prints or logs API keys, device bearer tokens, or private credentials.
"""

from __future__ import annotations

from pathlib import Path
import shutil
import subprocess
from typing import Any


def render_qr_unicode(payload: str) -> str:
    """Render a compact scannable UTF-8 QR code if qrcode or qrencode is available."""
    if not payload:
        return ""
    try:
        import qrcode  # type: ignore[import-untyped]

        qr = qrcode.QRCode(border=1)
        qr.add_data(payload)
        qr.make(fit=True)
        matrix = qr.get_matrix()
        lines: list[str] = []
        for y in range(0, len(matrix), 2):
            row_top = matrix[y]
            row_bot = matrix[y + 1] if y + 1 < len(matrix) else [False] * len(row_top)
            chars = []
            for top, bot in zip(row_top, row_bot):
                if top and bot:
                    chars.append("█")
                elif top:
                    chars.append("▀")
                elif bot:
                    chars.append("▄")
                else:
                    chars.append(" ")
            lines.append("".join(chars))
        return "\n".join(lines)
    except Exception:
        pass

    qrencode = shutil.which("qrencode")
    if qrencode:
        try:
            res = subprocess.run(
                [qrencode, "-t", "UTF8", "-m", "1", payload],
                capture_output=True,
                text=True,
                timeout=5,
            )
            if res.returncode == 0 and res.stdout.strip():
                return res.stdout.rstrip("\n")
        except (OSError, subprocess.SubprocessError):
            pass
    return ""


def _safe_device_view(row: dict[str, Any]) -> dict[str, Any]:
    """Expose only non-secret metadata for a paired device."""
    return {
        "id": str(row.get("id") or ""),
        "name": str(row.get("name") or "Device"),
        "revoked": bool(row.get("revoked")),
        "expires": row.get("expires"),
    }


def _safe_pairing_view(row: dict[str, Any]) -> dict[str, Any]:
    """Expose only non-secret fields for a pending pairing request."""
    return {
        "id": str(row.get("id") or ""),
        "name": str(row.get("name") or "Phone"),
        "state": str(row.get("state") or ""),
    }


class TuiRemoteController:
    """Thin, secret-safe facade over DesktopService.companion for TUI/CLI usage."""

    def __init__(self, service=None) -> None:
        self._service = service

    def _ensure_service(self):
        if self._service is None:
            import os
            from superqode.desktop_service.service import DesktopService

            state_root = os.environ.get("SUPERQODE_STATE_DIR") or str(
                Path.home() / ".superqode" / "remote"
            )
            self._service = DesktopService(state_root)
        return self._service

    def status(self) -> dict[str, Any]:
        svc = self._ensure_service()
        raw = svc.companion.handle("remote.status", {})
        net = svc.companion.handle("remote.network.check", {})
        return {
            "running": bool(raw.get("running")),
            "address": str(raw.get("address") or ""),
            "tailscale_ready": bool(
                net.get("ready") or net.get("connected") or net.get("dns_name")
            ),
            "tailscale_detail": str(net.get("detail") or net.get("error") or ""),
            "devices": [
                _safe_device_view(d) for d in (raw.get("devices") or []) if not d.get("revoked")
            ],
            "pending": [
                _safe_pairing_view(p)
                for p in (raw.get("pairings") or [])
                if p.get("state") == "pending"
            ],
            "profiles": [
                {"id": str(p.get("id") or ""), "name": str(p.get("name") or "")}
                for p in (raw.get("profiles") or [])
            ],
        }

    def start(self, project_path: Path | None = None) -> dict[str, Any]:
        svc = self._ensure_service()
        net = svc.companion.handle("remote.network.check", {})
        if not (net.get("ready") or net.get("connected") or net.get("dns_name")):
            raise RuntimeError(
                "Tailscale is required for private remote access (SuperQode uses zero cloud relays). "
                "Install and sign in to Tailscale on this machine and your iPhone, then run `:remote start` again."
            )
        svc.companion.handle("remote.start", {})
        if project_path is not None and project_path.is_dir():
            try:
                proj = svc.dispatch("projects.open", {"path": str(project_path.resolve())})
                pid = proj.get("id")
                if pid:
                    svc.companion.handle(
                        "remote.profiles.save",
                        {
                            "project": pid,
                            "name": project_path.resolve().name,
                            "harness": "workbench",
                            "provider": "",
                            "model": "",
                            "local_only": False,
                            "source": "tui",
                        },
                    )
            except Exception:
                pass
        return self.pair()

    def pair(self) -> dict[str, Any]:
        svc = self._ensure_service()
        st = svc.companion.handle("remote.status", {})
        if not st.get("running"):
            raise RuntimeError("Private remote access is not running. Run `:remote start` first.")
        inv = svc.companion.handle("remote.pairing.create", {"quick": True})
        qr_payload = str(inv.get("qr") or inv.get("url") or "")
        return {
            "id": str(inv.get("id") or ""),
            "code": str(inv.get("code") or ""),
            "address": str(inv.get("address") or st.get("address") or ""),
            "expires_in": int(inv.get("expires_in") or 300),
            "qr_ascii": render_qr_unicode(qr_payload),
        }

    def approve(self, pairing_id: str | None = None) -> dict[str, Any]:
        svc = self._ensure_service()
        st = self.status()
        pending = st["pending"]
        if not pending:
            raise ValueError("No pending pairing requests. Scan the QR code on your iPhone first.")
        target_id = pairing_id.strip() if pairing_id else ""
        if not target_id:
            if len(pending) > 1:
                raise ValueError(
                    "Multiple pending requests; pass the request ID: `:remote approve <id>`."
                )
            target_id = pending[0]["id"]
        svc.companion.handle("remote.pairing.approve", {"id": target_id})
        return {"approved": target_id}

    def deny(self, pairing_id: str | None = None) -> dict[str, Any]:
        svc = self._ensure_service()
        st = self.status()
        pending = st["pending"]
        if not pending:
            raise ValueError("No pending pairing requests.")
        target_id = pairing_id.strip() if pairing_id else pending[0]["id"]
        svc.companion.handle("remote.pairing.deny", {"id": target_id})
        return {"denied": target_id}

    def revoke(self, device_id: str) -> dict[str, Any]:
        svc = self._ensure_service()
        if not device_id.strip():
            raise ValueError("Usage: `:remote revoke <device-id>`")
        svc.companion.handle("remote.devices.revoke", {"id": device_id.strip()})
        return {"revoked": device_id.strip()}

    def stop(self) -> dict[str, Any]:
        svc = self._ensure_service()
        svc.companion.handle("remote.stop", {})
        return {"running": False}

    def mirror_turn(
        self,
        project_path: Path,
        prompt: str,
        response: str = "",
        harness: str = "workbench",
        status: str = "completed",
    ) -> dict[str, Any] | None:
        """Mirror a TUI coding turn into the shared DesktopService store when remote is running."""
        svc = self._ensure_service()
        st = svc.companion.handle("remote.status", {})
        if not st.get("running"):
            return None
        proj = svc.dispatch("projects.open", {"path": str(project_path.resolve())})
        pid = proj.get("id")
        if not pid:
            return None
        import json
        import time
        import uuid

        job_id = "tui-" + uuid.uuid4().hex[:12]
        now = time.time()
        title = (prompt.strip().splitlines()[0] if prompt.strip() else "Terminal session")[:90]
        request_json = json.dumps(
            {
                "prompt": prompt[:4000],
                "harness": harness or "workbench",
                "interaction_mode": "code",
                "source": "tui",
            }
        )
        svc._write(
            "INSERT INTO jobs(id,project,kind,title,status,created,updated,request) VALUES(?,?,?,?,?,?,?,?)",
            (job_id, pid, "task", title, status, now, now, request_json),
        )
        if response.strip():
            payload = json.dumps({"type": "answer", "data": {"text": response[:8000]}})
            svc._write(
                "INSERT INTO events(job,seq,created,payload) VALUES(?,?,?,?)",
                (job_id, 1, now, payload),
            )
        return {"id": job_id, "project": pid, "status": status}
