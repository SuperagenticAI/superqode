"""Print a live SuperQode inspection for a terminal demo. No sample results."""

import argparse
import json
import subprocess
import sys
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("app", type=Path, nargs="?", default=Path("/Applications/SuperQode.app"))
    parser.add_argument(
        "--cancel",
        action="store_true",
        help="Cancel on the first task update and verify clean shutdown",
    )
    args = parser.parse_args()
    helper = args.app / "Contents/MacOS/SuperQodeMCP"
    if not helper.is_file():
        parser.error("Choose a packaged SuperQode.app with Swift MCP support")
    print("SuperQode   /   Public MCP inspection", flush=True)
    finished = False
    task = None
    with subprocess.Popen(
        [str(helper), "--audit"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, text=True
    ) as job:
        try:
            for line in job.stdout:
                update = json.loads(line)
                if task is None:
                    task = update["taskID"]
                    print(f"Local task  {task}\n", flush=True)
                if task != update["taskID"] or finished:
                    raise ValueError("Unexpected task stream")
                finished = update["state"] == "completed"
                print(("\n" if finished else "  ·  ") + update["message"], flush=True)
                if args.cancel and not finished:
                    job.terminate()
                    rest, _ = job.communicate(timeout=5)
                    if job.returncode != 130 or any(
                        json.loads(row)["state"] == "completed" for row in rest.splitlines()
                    ):
                        sys.exit(f"Unexpected cancellation result (exit {job.returncode})")
                    print("Cancelled cleanly. No completed report.")
                    return
        finally:
            if not finished and job.poll() is None:
                job.terminate()
            try:
                job.wait(timeout=3)
            except subprocess.TimeoutExpired:
                job.kill()
    if job.returncode or not finished:
        sys.exit("Inspection did not complete.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit("Inspection cancelled.")
