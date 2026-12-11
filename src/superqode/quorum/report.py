"""Rich terminal output, self-contained HTML Quality Report, and GitHub PR Markdown summary."""

from __future__ import annotations

import base64
import html
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from superqode.gauge.runners.emitter import VerificationRun
    from superqode.quorum.engine import QuorumRunResult

_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif"}


def render_pr_markdown(
    *,
    verification: "VerificationRun | None" = None,
    quorum_result: "QuorumRunResult | None" = None,
) -> str:
    """Render a clean GitHub PR comment Markdown summary with Quorum ballots & SuperGauge gates."""
    verdict = "UNKNOWN"
    if verification and verification.record:
        verdict = str(
            (verification.record.get("decision") or {}).get("verdict") or "unknown"
        ).upper()
    elif quorum_result and quorum_result.decision:
        verdict = quorum_result.decision.verdict.upper()

    badge = {
        "SHIP": "🟢 SHIP",
        "APPROVE": "🟢 APPROVE",
        "HOLD": "🟡 HOLD",
        "REJECT": "🔴 REJECT",
    }.get(verdict, f"⚪ {verdict}")

    lines: list[str] = [
        f"## SuperGauge Verification Gate — **{badge}**",
        "",
    ]
    if quorum_result:
        lines.append(
            f"- **Quorum Run:** `{quorum_result.run_id}` ({quorum_result.rounds_executed} round(s))"
        )
    if verification and verification.record:
        from superqode.gauge.levels import highest_level

        level = highest_level(verification.record) or "none"
        prof = verification.record.get("profile") or {}
        lines.append(
            f"- **SuperGauge Profile:** `{prof.get('id', 'sg/app-verification')}` "
            f"(Tier `{prof.get('tier', 'T1')}`, Conformance `{level}`)"
        )
    lines.append("")

    if verification and verification.layers:
        lines.extend(
            [
                "### Deterministic Verification Gates",
                "",
                "| Gate | Status | Summary |",
                "| :--- | :---: | :--- |",
            ]
        )
        for layer in verification.layers:
            icon = "✅ PASS" if layer.passed else "❌ FAIL"
            lines.append(f"| `{layer.measure_id}` | {icon} | {layer.summary} |")
        lines.append("")

    if quorum_result and quorum_result.ballots_by_round:
        lines.extend(
            [
                "### Cross-Model Quorum Ballots *(Advisory)*",
                "",
                "| Member | Verdict | Issues | Summary |",
                "| :--- | :---: | :---: | :--- |",
            ]
        )
        for ballot in quorum_result.ballots_by_round[-1]:
            v_icon = {
                "APPROVE": "✅ APPROVE",
                "REQUEST_CHANGES": "🟡 REQUEST_CHANGES",
                "REJECT": "🔴 REJECT",
            }.get(ballot.verdict, ballot.verdict)
            summary = ballot.summary.replace("|", "\\|").replace("\n", " ")[:140]
            lines.append(
                f"| `{ballot.member_id}` | {v_icon} | {len(ballot.blocking_issues)} | {summary} |"
            )
        lines.append("")

        blocking = [
            (b.member_id, i)
            for b in quorum_result.ballots_by_round[-1]
            for i in b.blocking_issues
            if i.is_blocking()
        ]
        if blocking:
            lines.append("#### Blocking Findings")
            lines.append("")
            for member_id, issue in blocking[:12]:
                lines.append(
                    f"- **`[{issue.severity.upper()}]`** `{issue.location}` *(via `{member_id}`)* — {issue.rationale}"
                )
            lines.append("")

    return "\n".join(lines).strip() + "\n"


def _embed_screenshots(root: Path, verification: "VerificationRun | None") -> list[tuple[str, str]]:
    if not verification:
        return []
    embedded: list[tuple[str, str]] = []
    seen: set[str] = set()
    for layer in verification.layers:
        for rel_or_abs in layer.artifact_paths:
            p = Path(rel_or_abs)
            if not p.is_absolute():
                p = root / p
            if not p.exists() or not p.is_file() or p.suffix.lower() not in _IMAGE_EXTS:
                continue
            key = str(p.resolve())
            if key in seen or len(embedded) >= 6:
                continue
            seen.add(key)
            raw = p.read_bytes()
            if len(raw) > 5 * 1024 * 1024:
                continue
            mime = "image/png" if p.suffix.lower() == ".png" else "image/jpeg"
            b64 = base64.b64encode(raw).decode("ascii")
            embedded.append((p.name, f"data:{mime};base64,{b64}"))
    return embedded


def render_html_report(
    root: Path,
    *,
    verification: "VerificationRun | None" = None,
    quorum_result: "QuorumRunResult | None" = None,
) -> str:
    """Render a self-contained dark-mode HTML Quality Report for browser demos & CI artifacts."""
    verdict = "UNKNOWN"
    project = root.name
    profile_id = "sg/app-verification"
    level = "none"
    if verification and verification.record:
        verdict = str(
            (verification.record.get("decision") or {}).get("verdict") or "unknown"
        ).upper()
        from superqode.gauge.levels import highest_level

        level = highest_level(verification.record) or "none"
        project = str((verification.record.get("subject") or {}).get("agent") or project)
        profile_id = str((verification.record.get("profile") or {}).get("id") or profile_id)
    elif quorum_result and quorum_result.decision:
        verdict = quorum_result.decision.verdict.upper()

    verdict_color = {
        "SHIP": "#22c55e",
        "APPROVE": "#22c55e",
        "HOLD": "#f59e0b",
        "REJECT": "#ef4444",
    }.get(verdict, "#94a3b8")

    gates_html = ""
    if verification and verification.layers:
        rows = []
        for layer in verification.layers:
            pill_cls = "pass" if layer.passed else "fail"
            pill_txt = "PASS" if layer.passed else "FAIL"
            rows.append(
                f"<tr><td><code>{html.escape(layer.measure_id)}</code></td>"
                f"<td><span class='pill {pill_cls}'>{pill_txt}</span></td>"
                f"<td>{html.escape(layer.summary)}</td></tr>"
            )
        gates_html = (
            "<section class='card'><h2>Deterministic SuperGauge Gates</h2>"
            "<table><thead><tr><th>Measure</th><th>Gate</th><th>Result</th></tr></thead>"
            f"<tbody>{''.join(rows)}</tbody></table></section>"
        )

    quorum_html = ""
    if quorum_result and quorum_result.ballots_by_round:
        cards = []
        for ballot in quorum_result.ballots_by_round[-1]:
            v_cls = (
                "pass"
                if ballot.verdict == "APPROVE"
                else ("fail" if ballot.verdict == "REJECT" else "warn")
            )
            issues_li = "".join(
                f"<li><span class='sev {html.escape(i.severity)}'>{html.escape(i.severity.upper())}</span> "
                f"<code>{html.escape(i.location)}</code> — {html.escape(i.rationale)}</li>"
                for i in ballot.blocking_issues
            )
            issues_block = (
                f"<ul class='issues'>{issues_li}</ul>"
                if issues_li
                else "<p class='muted'>No blocking issues reported.</p>"
            )
            cards.append(
                "<div class='ballot'>"
                f"<div class='ballot-head'><strong>{html.escape(ballot.member_id)}</strong>"
                f"<span class='pill {v_cls}'>{html.escape(ballot.verdict)}</span></div>"
                f"<p class='summary'>{html.escape(ballot.summary)}</p>"
                f"{issues_block}</div>"
            )
        dec_reason = html.escape(quorum_result.decision.reason) if quorum_result.decision else ""
        quorum_html = (
            "<section class='card'><h2>Cross-Model Quorum Ballots <span class='tag'>Advisory</span></h2>"
            f"<p class='muted'>{dec_reason}</p>"
            f"<div class='grid'>{''.join(cards)}</div></section>"
        )

    screenshots = _embed_screenshots(root, verification)
    proof_html = ""
    if screenshots:
        imgs = "".join(
            f"<figure><img src='{uri}' alt='{html.escape(name)}'/><figcaption>{html.escape(name)}</figcaption></figure>"
            for name, uri in screenshots
        )
        proof_html = f"<section class='card'><h2>Visual Proof Artifacts</h2><div class='gallery'>{imgs}</div></section>"

    run_meta = f"Run <code>{html.escape(quorum_result.run_id)}</code> · " if quorum_result else ""
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>SuperGauge Quality Report — {html.escape(project)}</title>
<style>
  :root {{ --bg:#0b0f17; --card:#121826; --border:#1f2937; --text:#e5e7eb; --muted:#9ca3af; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; font-family:-apple-system,BlinkMacSystemFont,'Inter',sans-serif; background:var(--bg); color:var(--text); padding:32px; line-height:1.5; }}
  .wrap {{ max-width:1080px; margin:0 auto; }}
  header {{ display:flex; justify-content:space-between; align-items:center; gap:16px; border-bottom:1px solid var(--border); padding-bottom:20px; margin-bottom:24px; flex-wrap:wrap; }}
  h1 {{ margin:0; font-size:24px; letter-spacing:-0.02em; }}
  h2 {{ margin:0 0 14px; font-size:16px; display:flex; align-items:center; gap:8px; }}
  .meta {{ color:var(--muted); font-size:13px; margin-top:4px; }}
  .verdict {{ font-size:18px; font-weight:700; padding:10px 18px; border-radius:10px; border:1px solid {verdict_color}; color:{verdict_color}; background:rgba(255,255,255,0.03); }}
  .card {{ background:var(--card); border:1px solid var(--border); border-radius:14px; padding:20px; margin-bottom:20px; }}
  table {{ width:100%; border-collapse:collapse; font-size:14px; }}
  th, td {{ text-align:left; padding:10px 12px; border-bottom:1px solid var(--border); vertical-align:top; }}
  th {{ color:var(--muted); font-weight:600; font-size:12px; text-transform:uppercase; letter-spacing:0.05em; }}
  code {{ background:#1e293b; padding:2px 6px; border-radius:5px; font-size:12px; color:#93c5fd; }}
  .pill {{ display:inline-block; padding:3px 9px; border-radius:999px; font-size:11px; font-weight:700; }}
  .pill.pass {{ background:rgba(34,197,94,0.15); color:#4ade80; }}
  .pill.warn {{ background:rgba(245,158,11,0.15); color:#fbbf24; }}
  .pill.fail {{ background:rgba(239,68,68,0.15); color:#f87171; }}
  .tag {{ font-size:11px; color:var(--muted); border:1px solid var(--border); padding:2px 8px; border-radius:999px; font-weight:500; }}
  .grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(300px,1fr)); gap:14px; margin-top:12px; }}
  .ballot {{ background:#0f1522; border:1px solid var(--border); border-radius:10px; padding:14px; }}
  .ballot-head {{ display:flex; justify-content:space-between; align-items:center; margin-bottom:8px; }}
  .summary {{ font-size:13px; margin:0 0 10px; color:#d1d5db; }}
  .issues {{ margin:0; padding-left:16px; font-size:12px; color:#d1d5db; }}
  .issues li {{ margin-bottom:6px; }}
  .sev {{ font-weight:700; font-size:10px; padding:1px 5px; border-radius:4px; margin-right:4px; }}
  .sev.critical, .sev.high {{ background:rgba(239,68,68,0.2); color:#fca5a5; }}
  .sev.medium, .sev.low {{ background:rgba(245,158,11,0.2); color:#fde68a; }}
  .muted {{ color:var(--muted); font-size:13px; margin:0; }}
  .gallery {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(260px,1fr)); gap:14px; }}
  figure {{ margin:0; background:#0f1522; border:1px solid var(--border); border-radius:10px; overflow:hidden; }}
  figure img {{ width:100%; display:block; }}
  figcaption {{ padding:8px 10px; font-size:12px; color:var(--muted); }}
</style>
</head>
<body>
<div class="wrap">
  <header>
    <div>
      <h1>SuperGauge Quality Report — {html.escape(project)}</h1>
      <div class="meta">{run_meta}Profile <code>{html.escape(profile_id)}</code> · Conformance <code>{html.escape(level)}</code> · Zero-Mock Verification Loop</div>
    </div>
    <div class="verdict">{html.escape(verdict)}</div>
  </header>
  {gates_html}
  {quorum_html}
  {proof_html}
</div>
</body>
</html>
"""


def write_visual_reports(
    root: Path,
    out_dir: Path,
    *,
    verification: "VerificationRun | None" = None,
    quorum_result: "QuorumRunResult | None" = None,
) -> tuple[Path, Path]:
    """Write `report.html` and `pr-summary.md` into `out_dir`."""
    out_dir.mkdir(parents=True, exist_ok=True)
    html_path = out_dir / "report.html"
    md_path = out_dir / "pr-summary.md"
    html_path.write_text(
        render_html_report(root, verification=verification, quorum_result=quorum_result),
        encoding="utf-8",
    )
    md_path.write_text(
        render_pr_markdown(verification=verification, quorum_result=quorum_result),
        encoding="utf-8",
    )
    return html_path, md_path


def render_rich_summary(
    *,
    verification: "VerificationRun | None" = None,
    quorum_result: "QuorumRunResult | None" = None,
    html_path: Path | None = None,
    md_path: Path | None = None,
) -> None:
    """Print a styled Rich terminal scorecard for live demos and CLI runs."""
    from rich.console import Console
    from rich.panel import Panel
    from rich.table import Table

    console = Console()

    if quorum_result and quorum_result.ballots_by_round:
        q_table = Table(
            title=f"Cross-Model Quorum Ballots ({quorum_result.run_id})",
            show_header=True,
            header_style="bold cyan",
        )
        q_table.add_column("Member", style="bold")
        q_table.add_column("Verdict", justify="center")
        q_table.add_column("Issues", justify="right")
        q_table.add_column("Summary")

        for b in quorum_result.ballots_by_round[-1]:
            style = {"APPROVE": "green", "REQUEST_CHANGES": "yellow", "REJECT": "bold red"}.get(
                b.verdict, "white"
            )
            q_table.add_row(
                b.member_id,
                f"[{style}]{b.verdict}[/{style}]",
                str(len(b.blocking_issues)),
                b.summary[:100],
            )
        console.print(q_table)

        blocking = [
            (b.member_id, i)
            for b in quorum_result.ballots_by_round[-1]
            for i in b.blocking_issues
            if i.is_blocking()
        ]
        if blocking:
            lines = [
                f"[bold red][{i.severity.upper()}][/bold red] [cyan]{i.location}[/cyan] ({m}): {i.rationale}"
                for m, i in blocking[:8]
            ]
            console.print(Panel("\n".join(lines), title="Blocking Findings", border_style="red"))

    if verification and verification.layers:
        g_table = Table(
            title="SuperGauge Deterministic Verification Gates (sg/app-verification)",
            show_header=True,
            header_style="bold magenta",
        )
        g_table.add_column("Measure", style="cyan")
        g_table.add_column("Gate", justify="center")
        g_table.add_column("Detail")
        for layer in verification.layers:
            badge = "[bold green]PASS[/bold green]" if layer.passed else "[bold red]FAIL[/bold red]"
            g_table.add_row(layer.measure_id, badge, layer.summary)
        console.print(g_table)

    verdict = "UNKNOWN"
    if verification and verification.record:
        verdict = str(
            (verification.record.get("decision") or {}).get("verdict") or "unknown"
        ).upper()
    elif quorum_result and quorum_result.decision:
        verdict = quorum_result.decision.verdict.upper()

    v_style = {"SHIP": "green", "APPROVE": "green", "HOLD": "yellow", "REJECT": "red"}.get(
        verdict, "white"
    )
    meta_lines = [f"[bold {v_style}]SuperGauge Verdict: {verdict}[/bold {v_style}]"]
    if verification and verification.record_path:
        meta_lines.append(f"Agent Quality Record: [cyan]{verification.record_path}[/cyan]")
    if html_path:
        meta_lines.append(f"Visual HTML Report:   [cyan]{html_path}[/cyan]")
    if md_path:
        meta_lines.append(f"GitHub PR Summary:    [cyan]{md_path}[/cyan]")
    console.print(Panel("\n".join(meta_lines), border_style=v_style))
