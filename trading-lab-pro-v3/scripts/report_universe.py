#!/usr/bin/env python3
"""In snapshot Universe (JSON) — CLI debug."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

root = Path(__file__).resolve().parent.parent
if str(root) not in sys.path:
    sys.path.insert(0, str(root))


def main() -> None:
    p = argparse.ArgumentParser(description="Report universe_snapshot.json")
    p.add_argument("--refresh", action="store_true", help="Gọi refresh_universe_if_enabled() trước khi in")
    p.add_argument("--compact", action="store_true", help="Một dòng JSON")
    args = p.parse_args()
    if args.refresh:
        from core.universe.service import refresh_universe_if_enabled

        refresh_universe_if_enabled()
    from core.universe.service import read_universe_snapshot

    snap = read_universe_snapshot()
    if not snap:
        print("{}", file=sys.stdout)
        return
    if args.compact:
        print(json.dumps(snap, ensure_ascii=False, separators=(",", ":")))
    else:
        print(json.dumps(snap, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
