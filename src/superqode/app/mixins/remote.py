"""Private Bring-Your-Own-Tailscale :remote TUI command mixin."""

from __future__ import annotations

from pathlib import Path
import shlex

from superqode.app.remote_tui import TuiRemoteController


class RemoteTuiMixin:
    """Control private Tailscale remote access for iPhone, iPad & Watch from the TUI."""

    def _ensure_remote_controller(self) -> TuiRemoteController:
        ctrl = getattr(self, "_remote_controller", None)
        if ctrl is None:
            ctrl = TuiRemoteController()
            self._remote_controller = ctrl
        return ctrl

    def _dispatch_remote(self, args: str, log, cmd: str = "", c: str = "") -> None:
        ctrl = self._ensure_remote_controller()
        try:
            tokens = shlex.split(args) if args.strip() else []
        except ValueError:
            tokens = args.strip().split()
        sub = tokens[0].lower() if tokens else "status"
        rest = tokens[1:]

        if sub in {"help", "-h", "--help"}:
            log.add_info(
                "Private Remote Access (:remote) · Bring Your Own Tailscale (zero cloud relay)\n"
                "  :remote status           Show Tailscale status, paired devices & pending requests\n"
                "  :remote start            Start private Tailscale listener & show pairing QR code\n"
                "  :remote pair             Generate a fresh 5-minute single-use pairing code\n"
                "  :remote approve [id]     Approve a pending iPhone/iPad pairing request\n"
                "  :remote deny [id]        Deny a pending pairing request\n"
                "  :remote revoke <id>      Immediately revoke a paired device\n"
                "  :remote stop             Stop the private remote listener"
            )
            return

        try:
            if sub == "status":
                st = ctrl.status()
                ts = (
                    "Connected"
                    if st["tailscale_ready"]
                    else "Not ready (install & sign in to Tailscale)"
                )
                lines = [
                    "Private Remote Access (Bring Your Own Tailscale · zero cloud relay)",
                    f"  Listener : {'Running' if st['running'] else 'Stopped'}"
                    + (f" ({st['address']})" if st["address"] else ""),
                    f"  Tailscale: {ts}",
                    f"  Devices  : {len(st['devices'])} paired",
                ]
                for dev in st["devices"]:
                    lines.append(f"    • {dev['name']}  [id: {dev['id'][:8]}]")
                if st["pending"]:
                    lines.append("  Pending approval:")
                    for req in st["pending"]:
                        lines.append(
                            f"    ✋ {req['name']}  [id: {req['id']}] · run `:remote approve {req['id']}`"
                        )
                if not st["running"]:
                    lines.append("  Run `:remote start` to pair your iPhone, iPad, or Apple Watch.")
                log.add_info("\n".join(lines))
                return

            if sub == "start":
                inv = ctrl.start(Path.cwd())
                self._render_pairing_output(inv, log)
                return

            if sub == "pair":
                inv = ctrl.pair()
                self._render_pairing_output(inv, log)
                return

            if sub == "approve":
                res = ctrl.approve(rest[0] if rest else None)
                log.add_info(
                    f"Approved device pairing ({res['approved']}). Your iPhone is now connected privately over Tailscale."
                )
                return

            if sub == "deny":
                res = ctrl.deny(rest[0] if rest else None)
                log.add_info(f"Denied pairing request ({res['denied']}).")
                return

            if sub == "revoke":
                if not rest:
                    log.add_info(
                        "Usage: `:remote revoke <device-id>` (run `:remote status` to see IDs)"
                    )
                    return
                res = ctrl.revoke(rest[0])
                log.add_info(f"Revoked device ({res['revoked']}).")
                return

            if sub == "stop":
                ctrl.stop()
                log.add_info("Stopped private remote access listener.")
                return

            log.add_error(f"Unknown :remote subcommand '{sub}'. Try `:remote help`.")
        except Exception as exc:
            log.add_error(str(exc))

    @staticmethod
    def _render_pairing_output(inv: dict, log) -> None:
        lines = [
            "Private Remote Pairing Ready (expires in 5 minutes · single-use · Bring Your Own Tailscale)",
            "  1. Ensure Tailscale is signed in to the same account on your iPhone.",
            "  2. Open SuperQode on iPhone → Scan QR code (or enter address + code manually).",
            "  3. Run `:remote approve` here to authorize the device.",
        ]
        if inv.get("address"):
            lines.append(f"  Tailscale host: {inv['address']}")
        if inv.get("code"):
            lines.append(f"  One-time code : {inv['code']}")
        if inv.get("qr_ascii"):
            lines.append("")
            lines.append(inv["qr_ascii"])
        log.add_info("\n".join(lines))
