#!/usr/bin/env python3
"""Copy trips and google-api into plugins/trips, the version for the Claude plugin directory.
Run after changing either. With --check: change nothing, exit 1 if the plugin is out of date."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins" / "trips"
# path in the plugin: path in this repository
FILES = {"LICENSE": "LICENSE", "PRIVACY.md": "trips/PRIVACY.md"}
FILES.update({f"skills/google-api/{n}": f"google-api/{n}" for n in ("README.md", "accounts.example.json", "gauth.py")})
FILES.update({f"skills/trips/{n}": f"trips/{n}" for n in (
    "SKILL.md", "PRIVACY.md", "config.example.json", "requirements.txt", "listener/Code.gs", "references/extract-schema.md",
    "references/help.md", "references/plan-schema.md", "scripts/page.html", "scripts/trips.py")})
LEFT_OUT = {"trips/README.md"}  # the plugin has its own


def main():
    check = "--check" in sys.argv[1:]
    known = set(FILES.values()) | LEFT_OUT
    extra = [str(p.relative_to(ROOT)) for p in (ROOT / "trips").rglob("*")
             if p.is_file() and "__pycache__" not in p.parts and p.name != ".DS_Store"
             and p.relative_to(ROOT).as_posix() not in known]
    if extra:
        sys.exit("Add to FILES or LEFT_OUT: " + ", ".join(extra))
    want = {PLUGIN / dst: (ROOT / src).read_bytes() for dst, src in FILES.items()}
    have = {p for p in (PLUGIN / "skills").rglob("*") if p.is_file() and "__pycache__" not in p.parts}
    stale = [p for p, data in want.items() if not p.exists() or p.read_bytes() != data]
    gone = sorted(have - set(want))
    for p in stale + gone:
        print(("out of date: " if check else "removed: " if p in gone else "updated: ") + str(p.relative_to(ROOT)))
    if check:
        sys.exit(1 if stale or gone else 0)
    for p in stale:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(want[p])
    for p in gone:
        p.unlink()


if __name__ == "__main__":
    main()
