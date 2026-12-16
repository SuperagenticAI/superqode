"""Opt-in standalone entry point; no registration in the existing CLI."""

import argparse
import json

from .inspection import inspect
from .validation import validate


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Opt-in OFS validation, planning and isolated execution"
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    for command in ("validate", "inspect"):
        child = subparsers.add_parser(command)
        child.add_argument(
            "root", nargs="?", default=".", help="Directory containing the OFS factory.yaml"
        )
        child.add_argument(
            "--json", action="store_true", help="Emit a structured report without source values"
        )
    for name in ("plan", "start", "dispatch", "tick"):
        child = subparsers.add_parser(name)
        child.add_argument("root")
        child.add_argument("--model", help="Explicit provider/model override, pinned into the plan")
        child.add_argument("--judge-model", help="Explicit scorer provider/model override")
        child.add_argument(
            "--allow-write",
            action="store_true",
            help="Allow file edits only in a private candidate clone",
        )
        child.add_argument("--max-effects", type=int, default=100)
        child.add_argument("--timeout", type=int, default=120)
        child.add_argument("--automation", required=name in {"dispatch", "tick"})
        if name in {"start", "dispatch", "tick"}:
            child.add_argument("--state", required=True)
            child.add_argument("--digest", required=True)
            if name == "start":
                child.add_argument("--task", required=True)
            child.add_argument("--repository")
        if name == "dispatch":
            child.add_argument("--provider", required=True)
            child.add_argument("--event", required=True)
            child.add_argument("--event-file", required=True)
            child.add_argument("--delivery")
            child.add_argument("--headers-file")
            child.add_argument("--webhook")
            child.add_argument("--url")
    for name in ("advance", "show", "answer", "retry", "cancel"):
        child = subparsers.add_parser(name)
        child.add_argument("run")
        child.add_argument("--state", required=True)
        if name == "advance":
            child.add_argument(
                "--live",
                action="store_true",
                required=True,
                help="Authorize bounded harness calls in isolated OFS worker processes",
            )
        if name == "show":
            child.add_argument("--outputs", action="store_true")
        if name == "answer":
            child.add_argument("--token", required=True)
            child.add_argument("--response", required=True)
            child.add_argument("--actor", required=True)
        if name == "retry":
            child.add_argument("--effect", required=True)
            child.add_argument("--reason", required=True)
    for name in ("bench-plan", "bench-start"):
        child = subparsers.add_parser(name)
        child.add_argument("root")
        child.add_argument("--suite", required=True)
        child.add_argument("--judge-model", required=True)
        child.add_argument("--model")
        child.add_argument("--allow-write", action="store_true")
        child.add_argument("--max-effects", type=int, default=100)
        child.add_argument("--timeout", type=int, default=120)
        if name == "bench-start":
            child.add_argument("--state", required=True)
            child.add_argument("--digest", required=True)
            child.add_argument("--repository", required=True)
    for name in ("bench-show", "bench-advance"):
        child = subparsers.add_parser(name)
        child.add_argument("benchmark")
        child.add_argument("--state", required=True)
        if name == "bench-advance":
            child.add_argument("--live", action="store_true", required=True)
    args = parser.parse_args(argv)
    if args.command not in {"validate", "inspect"}:
        try:
            result = runtime_command(args)
        except (ValueError, OSError) as exc:
            parser.exit(1, "OFS operation failed: " + str(exc) + "\n")
        print(json.dumps(result, indent=2, ensure_ascii=True))
        return 1 if result.get("status") in {"blocked", "uncertain"} else 0
    result = validate(args.root).to_dict() if args.command == "validate" else inspect(args.root)
    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=True))
    else:
        version = result.get("declared_schema_version") or result["schema_version"]
        print(f"OFS v{version} document validation: " + ("valid" if result["valid"] else "invalid"))
        for issue in result["diagnostics"]:
            print(f"{issue['path']}{issue['pointer']}: [{issue['code']}] {issue['message']}")
        if result["valid"]:
            print(
                "Resources: "
                + ", ".join(f"{kind}={count}" for kind, count in result["resources"].items())
            )
        for warning in result.get("warnings", []):
            print(
                f"{warning['path']}{warning['pointer']}: warning [{warning['code']}] "
                + warning["message"]
            )
        if args.command == "inspect" and result["valid"]:
            print("Foreman: " + result["foreman"])
            print("Stages: " + str(len(result["stages"])))
        print("Runtime support: not assessed; use plan. Execution started: no.")
    return 0 if result["valid"] else 1


def runtime_command(args):
    # Runtime modules and native engines are absent from validation/import paths.
    from .planning import prepare, summary

    if args.command.startswith("bench-"):
        return benchmark_command(args)
    _state_location(args)

    if args.command in {"plan", "start", "dispatch", "tick"}:
        plan = prepare(
            args.root,
            model=args.model,
            judge_model=args.judge_model,
            allow_write=args.allow_write,
            max_effects=args.max_effects,
            timeout=args.timeout,
            automation=args.automation,
        )
        if args.command == "plan":
            return summary(plan)
    from .state import Store
    from .controller import Controller

    store = Store(args.state)
    try:
        controller = Controller(store)
        if args.command == "tick":
            from .intake import tick

            return tick(
                args.root,
                store,
                plan,
                expected=args.digest,
                automation=args.automation,
                repository=args.repository,
            )
        if args.command == "dispatch":
            from pathlib import Path
            from .intake import dispatch

            with Path(args.event_file).open("rb") as incoming:
                raw = incoming.read(64_001)
            headers = {}
            if args.headers_file:
                with Path(args.headers_file).open("rb") as incoming:
                    header_data = incoming.read(16_001)
                if len(header_data) > 16_000:
                    raise ValueError("Headers file exceeds 16 KB")
                headers = json.loads(header_data)
                if not isinstance(headers, dict):
                    raise ValueError("Headers must be a JSON object")
            return dispatch(
                args.root,
                store,
                plan,
                expected=args.digest,
                automation=args.automation,
                provider=args.provider,
                event=args.event,
                raw=raw,
                delivery=args.delivery,
                headers=headers,
                webhook=args.webhook,
                url=args.url,
                repository=args.repository,
            )
        if args.command == "start":
            return controller.create(
                plan, args.task, expected=args.digest, repository=args.repository
            )
        if args.command == "advance":
            return controller.advance(args.run)
        if args.command == "answer":
            return controller.answer(
                args.run, token=args.token, response=args.response, actor=args.actor
            )
        if args.command == "cancel":
            return controller.cancel(args.run)
        if args.command == "retry":
            with store.lock():
                store.retry(args.run, args.effect, args.reason)
            return controller.status(args.run)
        return controller.status(args.run, include_outputs=args.outputs)
    finally:
        store.close()


def benchmark_command(args):
    from .benchmarks import Benchmarks, prepare_suite

    if args.command in {"bench-plan", "bench-start"}:
        plan = prepare_suite(
            args.root,
            args.suite,
            judge_model=args.judge_model,
            model=args.model,
            allow_write=args.allow_write,
            max_effects=args.max_effects,
            timeout=args.timeout,
        )
        if args.command == "bench-plan":
            return {
                "digest": plan["digest"],
                "runs": [
                    {
                        "task": entry["task"],
                        "configuration": entry["configuration"],
                        "revision": entry["revision"],
                        "blockers": entry["plan"]["blockers"],
                    }
                    for entry in plan["entries"]
                ],
                "execution_started": False,
            }
    from .state import Store

    _state_location(args)

    store = Store(args.state)
    try:
        benchmarks = Benchmarks(store)
        if args.command == "bench-start":
            return benchmarks.create(plan, expected=args.digest, repository=args.repository)
        if args.command == "bench-advance":
            return benchmarks.advance(args.benchmark)
        return benchmarks.inspect(args.benchmark)
    finally:
        store.close()


def _state_location(args):
    from pathlib import Path

    if getattr(args, "repository", None) and getattr(args, "state", None):
        source = Path(args.repository).resolve()
        state = Path(args.state).resolve()
        if state.is_relative_to(source) or source.is_relative_to(state):
            raise ValueError("OFS state must be outside the source repository")


if __name__ == "__main__":
    raise SystemExit(main())
