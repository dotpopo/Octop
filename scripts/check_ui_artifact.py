"""Prove the built dashboard actually contains the change you just made.

A build can exit 0 while the served entry still points at an older chunk, which
happens when a previous build left two `index.*.js` files behind. Testing the UI
then measures old code. Run this after `make build-frontend` and before
screenshots.

    python scripts/check_ui_artifact.py --marker rosterBar
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUILT = ROOT / "src/octop/dashboard"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--marker", required=True, help="string that proves your change shipped")
    args = ap.parse_args()

    index = BUILT / "index.html"
    if not index.exists():
        print(f"check-ui-artifact: {index} missing; run make build-frontend")
        return 1

    html = index.read_text(encoding="utf-8")
    entries = re.findall(r'assets/(index\.[A-Za-z0-9_-]+\.js)', html)
    if not entries:
        print("check-ui-artifact: no entry script in index.html")
        return 1

    for entry in entries:
        asset = BUILT / "assets" / entry
        if not asset.exists():
            print(f"check-ui-artifact: {entry} referenced but not on disk")
            return 1
        body = asset.read_text(encoding="utf-8", errors="ignore")
        if args.marker in body:
            print(f"check-ui-artifact: ok, {entry} contains {args.marker!r}")
            return 0

    # The marker may live in a lazily imported chunk, which the entry only
    # references by name. Check reachability instead of assuming one file.
    referenced = "\n".join(
        (BUILT / "assets" / name).read_text(encoding="utf-8", errors="ignore")
        for name in entries
    )
    # Locale bundles and lazy chunks do not follow the index.* name pattern.
    for chunk in sorted((BUILT / "assets").glob("*.js")):
        if args.marker not in chunk.read_text(encoding="utf-8", errors="ignore"):
            continue
        if chunk.name in referenced or chunk.name in html:
            print(f"check-ui-artifact: ok, {chunk.name} contains {args.marker!r}")
            return 0

    others = sorted(p.name for p in (BUILT / "assets").glob("*.js"))
    print(
        f"check-ui-artifact: {args.marker!r} missing from {', '.join(entries)} "
        f"and their chunks; entry looks stale (bundles on disk: {', '.join(others)})"
    )
    return 1


if __name__ == "__main__":
    sys.exit(main())
