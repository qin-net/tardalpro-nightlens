#!/usr/bin/env python3
"""双源框重合度报告：一条命令带回 Windows 演示机的数据。

用法：
  python scripts/iou_report.py --pairs <pairs.jsonl> --candidates <candidates.jsonl> \
      --csv <out/iou.csv>
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from nightlens.analysis import dual_source_iou, summarize, write_csv


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pairs", type=Path, required=True)
    parser.add_argument("--candidates", type=Path, required=True)
    parser.add_argument("--csv", type=Path, default=None)
    parser.add_argument("--json", action="store_true", help="只输出汇总 JSON")
    args = parser.parse_args(argv)

    try:
        rows = dual_source_iou(args.pairs, args.candidates)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"iou_report: {exc}", file=sys.stderr)
        return 2

    summary = summarize(rows)
    print(json.dumps(summary, ensure_ascii=False))

    if args.csv and not args.json:
        target = write_csv(rows, args.csv)
        print(f"csv: {target}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
