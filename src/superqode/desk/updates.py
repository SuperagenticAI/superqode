"""No update feed. Verify a user-selected signed local application and retain the current build."""

import plistlib
import re
import subprocess
from pathlib import Path

from superqode import __version__

from .store import digest


def versions():
    return dict(
        engine=__version__,
        mac="0.8.54",
        phone="0.2.6",
        schema="superqode.desk/1",
        run="sqrun-v1",
        updates="Manual local file",
        network=False,
    )


def signature(app):
    if app.suffix != ".app" or not app.is_dir() or app.resolve() != app:
        raise ValueError("Choose a local, signed SuperQode application.")
    subprocess.run(
        ["/usr/bin/codesign", "--verify", "--deep", "--strict", str(app)],
        check=True,
        capture_output=True,
    )
    detail = subprocess.check_output(
        ["/usr/bin/codesign", "-dv", "--verbose=4", str(app)], stderr=subprocess.STDOUT, text=True
    )
    fields = dict(line.split("=", 1) for line in detail.splitlines() if "=" in line)
    team = fields.get("TeamIdentifier", "")
    if (
        not re.fullmatch("[A-Z0-9]{10}", team)
        or "Authority=Developer ID Application:" not in detail
    ):
        raise ValueError("Developer ID signature required.")
    info = plistlib.loads((app / "Contents/Info.plist").read_bytes())
    return dict(
        team=team,
        bundle=fields["Identifier"],
        build=int(info["CFBundleVersion"]),
        version=info["CFBundleShortVersionString"],
        hash=fields["CDHash"],
    )


def stage(p):
    current = Path("/Applications/SuperQode.app")
    candidate = Path(p["file"]).absolute()
    before = signature(current)
    after = signature(candidate)
    if any(before[k] != after[k] for k in ("team", "bundle")) or after["build"] <= before["build"]:
        raise ValueError("Require a newer build from the same signed publisher.")
    plan = dict(
        current=before, proposed=after, rollback=str(current), fingerprint=digest([before, after])
    )
    if not p.get("confirm"):
        return plan
    if p.get("fingerprint") != plan["fingerprint"]:
        raise ValueError("Signature changed. Preview again.")
    dest = Path.home() / "Applications" / ("SuperQode-" + str(after["build"]) + ".app")
    dest.parent.mkdir(exist_ok=True)
    dest.mkdir(mode=0o700)
    subprocess.run(["/usr/bin/ditto", str(candidate), str(dest)], check=True)
    if signature(dest) != after or signature(current) != before:
        raise ValueError("Verification failed. Keep the original app.")
    return dict(plan, installed=str(dest))
