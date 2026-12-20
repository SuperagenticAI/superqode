"""Check the bundled copy against the standalone SpecMem Core checkout."""

import argparse
from pathlib import Path


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--specmem", type=Path, default=root.parent / "specmem")
    parser.add_argument("--update", action="store_true", help="Replace the bundled copy")
    args = parser.parse_args()
    source = args.specmem / "specmem/core.py"
    bundled = root / "src/superqode/memory/specmem_core.py"
    if not source.is_file():
        parser.error(f"Missing standalone core at {source}")
    content = source.read_bytes()
    if args.update:
        bundled.write_bytes(content)
    if bundled.read_bytes() != content:
        parser.error("Bundled copy differs. Review changes before using --update.")
    print("Bundled SpecMem Core matches the standalone package.")


if __name__ == "__main__":
    main()
