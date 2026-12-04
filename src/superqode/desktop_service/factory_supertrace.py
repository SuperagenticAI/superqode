"""Project-scoped SuperTrace methods for Factory Studio."""

from superqode.factory import supertrace, supertrace_export, supertrace_import, supertrace_learning


def handle_trace_case(root, action, params, *, source, outcome):
    reference = params["run"]
    if action == "case.list":
        return supertrace_learning.trace_cases(root, reference, source)
    if action == "case.draft":
        return supertrace_learning.draft_trace(
            root,
            reference,
            source_kind=source,
            outcome=outcome,
            expected=params.get("expected"),
            category=params.get("category", ""),
            confirmed=params.get("confirmed"),
        )
    if action == "case.withdraw":
        case = supertrace_learning.load(root, params["id"], params["digest"])
        if case["source"]["run"] != reference or case["source"].get("kind") != source:
            raise ValueError("Choose a case from the selected trace")
        return supertrace_learning.withdraw(
            root,
            params["id"],
            expected_digest=params["digest"],
            reason=params.get("reason"),
            confirmed=params.get("confirmed"),
        )
    raise ValueError("Unknown trace case action")


def _imports(root, action, params):
    if action == "preview":
        return supertrace_import.preview(root, params.get("file"))
    if action == "save":
        return supertrace_import.save(
            root,
            params.get("file"),
            expected=params.get("digest"),
            confirmed=params.get("confirmed"),
        )
    if action == "list":
        return supertrace_import.list_traces(root, params.get("offset", 0))
    if action == "remove":
        return supertrace_import.remove(root, params.get("run"), confirmed=params.get("confirmed"))
    if action == "inspect":
        return supertrace_import.inspect(root, params.get("run"))
    if action.startswith("case."):
        run = supertrace_import.inspect(root, params.get("run"))["run"]
        return handle_trace_case(
            root, action, params, source="imported_trace", outcome=run["status"]
        )
    raise ValueError("Unknown SuperTrace import action")


def handle(root, method, params, *, session_access=None):
    action = method.removeprefix("factory.supertrace.")
    if action.startswith("lessons."):
        from superqode.factory import lessons

        if action == "lessons.list":
            return lessons.list_lessons(root)
        if action == "lessons.approve":
            return lessons.approve(
                root,
                finding_id=params["finding"],
                evidence=params["evidence"],
                text=params["text"],
                confirmed=params.get("confirmed"),
            )
        if action == "lessons.withdraw":
            return lessons.withdraw(
                root, params["id"], expected=params["digest"], confirmed=params.get("confirmed")
            )
    if action.startswith("imports."):
        return _imports(root, action.removeprefix("imports."), params)
    if action == "presets":
        return supertrace_export.presets()
    if action == "runs":
        return supertrace.runs(
            root,
            limit=params.get("limit", 40),
            offset=params.get("offset", 0),
            status=params.get("status"),
            search=params.get("search", ""),
            revision=params.get("revision", ""),
            hours=params.get("hours", 0),
        )
    if action == "inspect":
        return supertrace.inspect(
            root, params["run"], after=params.get("after", 0), limit=params.get("limit", 250)
        )
    if action == "stage":
        return supertrace.stage_activity(root, params["run"], params["task"])
    if action == "download":
        return supertrace_export.download(root, params["run"])
    if action == "receipt":
        return supertrace.receipt(root, params["run"], params["receipt"])
    if action == "queue":
        return supertrace_export.queue(root)
    if action == "discard":
        return supertrace_export.discard(root, params["delivery"])
    if action == "send":
        return supertrace_export.send(
            root,
            params["delivery"],
            credential=params.get("credential", ""),
            public_key=params.get("public_key", ""),
            session_access=session_access,
        )
    if action in {"preview", "enqueue"}:
        kwargs = {
            "destination": params["destination"],
            "endpoint": params.get("endpoint", ""),
            "routing": params.get("routing", ""),
        }
        if action == "preview":
            return supertrace_export.preview(root, params["run"], **kwargs)
        return supertrace_export.enqueue(
            root, params["run"], **kwargs, approved_digest=params["digest"]
        )
    if action.startswith("rollout."):
        from superqode.factory import supertrace_rollout

        if action == "rollout.list":
            return supertrace_rollout.list_rollouts(root, params["plan"])
        if action == "rollout.inspect":
            return supertrace_rollout.inspect(root, params["rollout"])
        if action == "rollout.admit":
            return supertrace_rollout.admit(
                root,
                params["rollout"],
                goal=params["goal"],
                request_id=params["request_id"],
                cohort=params["cohort"],
                confirmed=params.get("confirmed"),
            )
        if action == "rollout.rollback":
            return supertrace_rollout.rollback(
                root,
                params["rollout"],
                reason=params["reason"],
                confirmed=params.get("confirmed"),
            )
    if action == "case.draft":
        return supertrace_learning.draft(
            root,
            params["run"],
            task_id=params["task"],
            kind=params["kind"],
            expected=params["expected"],
            category=params.get("category", ""),
            event_id=params.get("event", ""),
        )
    if action == "case.withdraw":
        case = supertrace_learning.load(root, params["id"], params["digest"])
        if case["source"]["run"] != params["run"]:
            raise ValueError("Choose a case from the selected WorkOrder")
        return supertrace_learning.withdraw(
            root,
            params["id"],
            expected_digest=params["digest"],
            reason=params["reason"],
            confirmed=params.get("confirmed"),
        )
    if action == "case.list":
        return supertrace_learning.list_cases(root, params["run"])
    if action == "case.open":
        return supertrace_learning.load(root, params["id"])
    raise ValueError("Unknown SuperTrace action")
