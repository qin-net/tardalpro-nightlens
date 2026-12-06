#!/usr/bin/env python3
"""需求映射校验：需求文档里的每个功能 ID 必须在 specs/REQUIREMENTS.md 有行，
状态必须在允许集合内，标「完成」的必须有证据。

适配自 sdd-delivery-loop/scripts/check_requirements.py，前缀改为 NL。
"""

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

REQUIREMENT_DOC = ROOT / "需求文档.md"
MAPPING_TABLE = ROOT / "specs" / "REQUIREMENTS.md"

DEFAULT_PREFIXES = "NL"
STATUSES = {"未做", "进行中", "完成", "实验", "阻塞"}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--doc", type=Path, default=REQUIREMENT_DOC)
    parser.add_argument("--table", type=Path, default=MAPPING_TABLE)
    parser.add_argument("--prefixes", default=DEFAULT_PREFIXES)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if not args.doc.exists():
        print(f"missing requirement doc: {args.doc}", file=sys.stderr)
        return 1
    if not args.table.exists():
        print(f"missing mapping table: {args.table}", file=sys.stderr)
        return 1

    id_pattern = "(?:" + "|".join(p.strip() for p in args.prefixes.split(",")) + r")-\d+"
    doc = args.doc.read_text(encoding="utf-8")
    table = args.table.read_text(encoding="utf-8")

    wanted = set(re.findall(rf"^\| ({id_pattern}) \|", doc, re.MULTILINE))
    rows = re.findall(rf"^\| ({id_pattern}) \| .* \| ([^|]*?) \| ([^|]*?) \|$", table, re.MULTILINE)
    seen = {fid for fid, _, _ in rows}

    problems = [f"missing from mapping table: {fid}" for fid in sorted(wanted - seen)]
    problems += [f"orphan row (no such id in 需求文档): {fid}" for fid in sorted(seen - wanted)]

    for fid, status, note in rows:
        status = status.strip()
        if status not in STATUSES:
            problems.append(f"{fid}: unknown status {status!r}")
        if status == "完成" and note.strip() in {"", "—", "-"}:
            problems.append(f"{fid}: marked 完成 without evidence")

    for problem in problems:
        print(problem, file=sys.stderr)
    print(f"requirements: {len(wanted)} ids, {len(rows)} rows, {len(problems)} problems")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())

