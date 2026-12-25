"""Commit-pinned local tasks, evidence, comparison and scheduled rechecks."""

import re
import time

from superqode.desktop_service.ownership import Lease
from superqode.quorum import workflow as wf
from superqode.quorum.formation import TEMPLATES, members
from superqode.quorum.privacy import public_summary

from .store import digest, directory, git, ident, read, save, token


def state(root, run):
    item = wf.load_workflow_run(root, run)
    if not item:
        raise ValueError("Choose a run from this checkout.")
    return item


def pending_files(root):
    # Project-local check configuration is pinned separately in the preview.
    return bool(
        git(
            root,
            "status",
            "--porcelain",
            "--untracked-files=all",
            "--",
            ".",
            ":(exclude).superqode/verify.yaml",
            ":(exclude).superqode/test-seal.json",
        )
    ) or bool(
        git(
            root,
            "diff",
            "--name-only",
            "HEAD",
            "--",
            ".superqode/verify.yaml",
            ".superqode/test-seal.json",
        )
    )


def prepare(root, p):
    people = members(p.get("team", ""))
    name = p.get("template", "standard")
    if name not in TEMPLATES or len(people) < 2:
        raise ValueError("Choose a builder, a reviewer and a supported template.")
    goal = p.get("goal", "").strip()
    if not goal or len(goal) > 16000:
        raise ValueError("Enter a goal of up to 16,000 characters.")
    cfg = wf.default_workflow_config(
        builder=people[0],
        reviewers=people[1:],
        phases=TEMPLATES[name],
        checks_only=name.endswith("-test"),
        challenge="plan" in TEMPLATES[name],
        max_rounds=int(p.get("rounds", 3)),
        max_provider_calls=int(p.get("cap", 24)),
    )
    info = wf.workflow_preflight(root, cfg)
    if not info["budget_sufficient"]:
        info["blockers"].append("Allow enough calls for every step.")
    if not info["base_commit"]:
        info["blockers"].append("Commit a base revision first.")
    info["blockers"].extend(r["reason"] for r in info["routes"] if not r["available"])
    if name.endswith("-test") or p.get("strict"):
        from superqode.gauge.runners import verify_test_seal

        seal = verify_test_seal(root)
        if not info["checks_configured"] or not seal.passed or not seal.checked_count:
            info["blockers"].append("A valid, nonempty protected test seal is required.")
    info["fingerprint"] = digest(
        [goal, cfg.to_dict(), info["base_commit"], wf._verification_inputs(root, cfg.verify_config)]
    )
    if p.get("strict") and pending_files(root):
        info["blockers"].append("Commit or move pending files before starting protected work.")
    return cfg, info


def run(root, p, **adapters):
    cfg, info = prepare(root, p)
    key = ident(p["key"])
    rid = token(root, key)
    if wf.load_workflow_run(root, rid):
        old = state(root, rid)
        if old.get("team", {}).get("fingerprint") != info["fingerprint"]:
            raise ValueError("Request key already used with different inputs.")
        return old
    if info["blockers"]:
        raise ValueError(" ".join(info["blockers"]))
    if p.get("fingerprint") != info["fingerprint"]:
        raise ValueError("Review the current goal, team, commit and checks before starting.")
    if p.get("strict") and pending_files(root):
        raise ValueError("Commit pending edits before running a protected task.")
    team = dict(fingerprint=info["fingerprint"], selection="manual")
    if p.get("pr_head"):
        team["pr_head"] = p["pr_head"]
    return wf.run_workflow(root, cfg, p["goal"], run_id=rid, team=team, **adapters)


def events(root, p):
    d = state(root, p["run"])
    cursor = int(p.get("cursor", 0))
    rows = d.get("events", [])
    if cursor < 0 or cursor > len(rows):
        raise ValueError("Cursor expired. Request the snapshot from cursor zero.")
    return dict(
        run=d["locator"],
        status=d["status"],
        revision=d.get("revision"),
        usage=d["usage"],
        cursor=len(rows),
        events=[dict(row, seq=i + 1) for i, row in enumerate(rows) if i >= cursor],
        summary=public_summary(d),
    )


def proof(root, p):
    d = state(root, p["run"])
    stages = d.get("stages", [])
    summary = public_summary(d)
    summary.update(
        schema="superqode.proof/1",
        review="agreed" if d.get("reviewed") else "pending",
        execution="verified" if d.get("verified") else "unverified",
        delivery="applied" if d.get("applied") else "unapplied",
        revision=d.get("revision", 0),
    )
    if p.get("public"):
        return summary
    build = next((s for s in stages if s["kind"] == "build"), {})
    qa = next((s.get("verification", {}) for s in stages if s["phase"] == "qa"), {}) or {}
    changes = []
    patch = build.get("artifact", "")
    filename = ""
    for line in patch.splitlines():
        if line.startswith("+++ b/"):
            filename = line[6:]
        if line.startswith("@@ "):
            m = re.search(r"\+(\d+)(?:,(\d+))?", line)
            if not m:
                continue
            start = int(m[1])
            links = []
            for item in d.get("finding_ledger", []):
                loc = item.get("location", "").rsplit(":", 1)
                if (
                    len(loc) == 2
                    and loc[0] == filename
                    and loc[1].isdigit()
                    and start <= int(loc[1]) < start + int(m[2] or 1)
                ):
                    links.append(item)
            active = not d.get("evidence_stale") and not d.get("applied") and d.get("can_apply")
            changes.append(
                dict(
                    file=filename,
                    hunk=line,
                    writer=build.get("rounds", [{}])[-1].get("writer", "unknown")
                    if active and build.get("rounds")
                    else "unknown",
                    findings=links,
                    reviewers=[
                        b.get("member_id")
                        for b in (build.get("rounds") or [{}])[-1].get("ballots", [])
                    ],
                    suite_passed=d.get("verified", False),
                )
            )
    return dict(
        summary=summary,
        run=d["locator"],
        base=d.get("base_commit"),
        candidate=d.get("candidate_digest"),
        record=qa.get("record_path"),
        layers=qa.get("layers", []),
        changes=changes,
        patch=patch,
        inspect=f"sq quorum trace {d['locator']}",
        recheck=f"sq desk proof {d['locator']} --json" if qa else None,
        verify_command="sq verify" if qa else None,
        check_digest=qa.get("proof_digest"),
    )


def compare(root, p, **adapters):
    people = members(p["team"])
    if len(people) != 3:
        raise ValueError("Choose two different builders and one independent reviewer.")
    if int(p.get("cap", 4)) < 4:
        raise ValueError("Reserve two builds and two reviews.")
    pairs = [
        dict(
            goal=p["goal"],
            team=[name, people[2]],
            template="build-test",
            strict=True,
            cap=2,
            rounds=1,
            key=ident(p["key"]) + "-" + str(i),
        )
        for i, name in enumerate(people[:2])
    ]
    infos = [prepare(root, x)[1] for x in pairs]
    blocks = [s for i in infos for s in i["blockers"]]
    if blocks:
        raise ValueError(" ".join(blocks))
    if infos[0]["base_commit"] != infos[1]["base_commit"]:
        raise ValueError("Base changed during preview.")
    pin = digest([i["fingerprint"] for i in infos])
    if not p.get("confirm"):
        return dict(base=infos[0]["base_commit"], fingerprint=pin, calls=4)
    if pin != p.get("fingerprint"):
        raise ValueError("Comparison changed. Preview again.")
    results = []
    for pair, info in zip(pairs, infos):
        data = run(root, dict(pair, fingerprint=info["fingerprint"]), **adapters)
        results.append(data["run_id"])
    rows = []
    for rid in results:
        data = state(root, rid)
        verified = bool(data.get("verified") and data.get("can_apply") and data.get("reviewed"))
        # No author names, vendor text, or presentation order enter the score.
        rows.append(
            dict(
                pass_gate=verified,
                score=int(verified),
                candidate=data.get("candidate_digest") or "",
                run=rid,
            )
        )
    winners = [i for i, x in enumerate(rows) if x["pass_gate"]]
    winner = results[winners[0]] if len(winners) == 1 else None
    return dict(
        candidates=sorted(rows, key=lambda x: x["candidate"]),
        winner=winner,
        reason="One verified candidate." if winner else "No unique verified winner.",
        applied=False,
    )


def recovered(root, d):
    from superqode.desktop_service.ownership import project_lease_path

    pending = bool(d.get("writer_pending") or d.get("apply_pending"))
    if not pending and d.get("status") != "running":
        return d.get("status")
    from superqode.quorum.engine import default_quorum_state_root

    try:
        lease = Lease(project_lease_path(default_quorum_state_root().parent, root))
    except ValueError:
        return "running"
    lease.close()
    return "reconcile" if pending else "interrupted"


def schedule(root, p):
    folder = directory(root) / "schedules"
    op = p.get("op", "list")
    if op == "list":
        return dict(items=[read(f) for f in folder.glob("*.json")])
    if op == "poll":
        # Only schedules explicitly enabled from this Mac may wake with the app.
        for row in schedule(root, {})["items"]:
            if row.get("on_mac") and row["enabled"] and row["next"] <= time.time():
                return schedule(root, dict(id=row["id"], op="tick"))
        return dict(due=False)
    id = ident(p["id"])
    path = folder / (id + ".json")
    lease = Lease(path.with_suffix(".lock"))
    try:
        if op == "save":
            if path.exists():
                raise ValueError("Choose a new schedule name.")
            d = state(root, p["run"])
            if not d.get("reviewed") or not d.get("verified") or d.get("evidence_stale"):
                raise ValueError("Choose a verified, reviewed task.")
            period = int(p.get("minutes", 1440)) * 60
            if period < 900:
                raise ValueError("Choose at least 15 minutes.")
            build = next((s for s in d["stages"] if s["kind"] == "build"), None)
            if not build:
                raise ValueError("Choose a task with a verified build.")
            team = [build["producers"][0], *build["reviewers"]]
            spec = dict(
                goal=d["task"],
                team=team,
                cap=int(p.get("cap", 4)),
                template="build-test",
                strict=True,
            )
            _, info = prepare(root, spec)
            if info["blockers"]:
                raise ValueError(" ".join(info["blockers"]))
            spec["fingerprint"] = info["fingerprint"]
            return save(
                path,
                dict(
                    id=id,
                    enabled=False,
                    phone=p.get("phone") is True,
                    period=period,
                    next=int(time.time()) + period,
                    spec=spec,
                    base=info["base_commit"],
                    used=[],
                ),
            )
        item = read(path)
        if op in ("enable", "disable"):
            item["enabled"] = op == "enable"
            item["on_mac"] = item["enabled"] and p.get("on_mac") is True
            if item["enabled"] and item["next"] <= time.time():
                item["next"] = int(time.time()) + item["period"]
            return save(path, item)
        if op not in ("tick", "trigger"):
            raise ValueError("Unsupported schedule action.")
        if not item["enabled"]:
            raise ValueError("Schedule is disabled.")
        if op == "tick" and time.time() < item["next"]:
            return item
        key = ident(p["key"]) if op == "trigger" else str(item["next"])
        request = digest([id, key])
        if request in item["used"]:
            return dict(duplicate=True, run=token(root, request))
        spec = item["spec"]
        _, info = prepare(root, spec)
        if info["fingerprint"] != spec["fingerprint"] or info["blockers"] or pending_files(root):
            raise ValueError("Schedule precheck failed. No agent calls made.")
        item["used"].append(request)
        if op == "tick":
            item["next"] = int(time.time()) + item["period"]
        save(path, item)
        if op == "tick":
            from .runner import start

            return start(root, dict(spec, key=request))
        return public_summary(run(root, dict(spec, key=request)))
    finally:
        lease.close()
