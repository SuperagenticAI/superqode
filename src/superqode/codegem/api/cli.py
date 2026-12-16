"""CodeGem's managed shell helper. No installation until an API task is requested."""

from __future__ import annotations

import json
from pathlib import Path
import sys

from .config import context, set_enabled, save_settings
from .runner import API, GROUPS


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    try:
        ctx = context()
        cwd = Path(ctx.get("cwd") or Path.cwd()).resolve()
        api = API(
            cwd,
            overrides=ctx.get("config"),
            session=ctx.get("session_id") or "manual",
            run_id=ctx.get("run_id"),
        )
        if args[:2] == ["help", "schema"]:
            result = api.write_reference("schema", args[2] if len(args) > 2 else "")
        elif args[:2] == ["help", "usage"]:
            result = api.write_reference("usage", "")
        elif not args or args[0] in {"--help", "help"}:
            result = dict(
                commands=list(GROUPS),
                management=[
                    "doctor",
                    "doctor --online",
                    "settings on|off [--project]",
                    "jobs list|status|collect|cancel ID",
                    "help schema COMMAND",
                    "help usage",
                ],
                usage=(
                    "Use task names and flags from gemini-api. Output is always managed JSON. "
                    "Use --dry-run to preview. An AI Studio API key is required. "
                    "help schema and help usage write discovery files and return a path."
                ),
            )
            if len(args) > 1:
                from .config import read_json, user_root

                binary = read_json(user_root() / "current.json").get("binary")
                if args[1:] == ["skill"] and binary:
                    skill = Path(binary).parent / "skills/gemini-api-cli/SKILL.md"
                    result["help"] = (
                        skill.read_text()[:32000] if skill.is_file() else "No released skill cached"
                    )
                elif binary:
                    from .runner import run_process

                    code, out, err = run_process(binary, [*args[1:], "--help"], cwd, 10)
                    result["help"] = out[:16000] if not code else err[:2000]
        elif args[0] == "doctor":
            if args[1:] == ["--online"]:
                result = api.live_check()
            elif not args[1:]:
                result = api.doctor()
            else:
                raise ValueError("Use doctor or doctor --online")
        elif args[0] == "settings":
            scope = "project" if "--project" in args else "user"
            if len(args) > 2 and args[1] == "capabilities":
                save_settings(cwd, {"capabilities": args[2].split(",")}, scope=scope)
            elif len(args) > 1 and args[1] in {"on", "off"}:
                set_enabled(cwd, args[1] == "on", scope=scope)
            else:
                raise ValueError(
                    "Use settings on|off or settings capabilities create,understand,files,research[,admin] [--project]"
                )
            result = api.doctor()
        elif args[0] == "jobs":
            if args[1:] == ["list"]:
                result = dict(jobs=api.store.list())
            elif len(args) == 3:
                result = api.job(args[1], args[2])
            else:
                raise ValueError("Use jobs list|status|collect|cancel ID")
        else:
            result = api.submit(args)
        print(json.dumps(result, ensure_ascii=False))
        if isinstance(result, dict) and result.get("status") in {"failed", "unknown"}:
            return (result.get("error") or {}).get("code", 1)
        return 0
    except (Exception, KeyboardInterrupt) as exc:
        print(
            json.dumps(
                dict(
                    schema_version=1,
                    status="error",
                    error=dict(type=type(exc).__name__, message=str(exc)[:2000]),
                )
            )
        )
        return 2 if isinstance(exc, ValueError) else 1


if __name__ == "__main__":
    raise SystemExit(main())
