#!/usr/bin/env python3
"""两道结构性检查：

1. 仓库里不得出现密钥/令牌字样；
2. 代码里不得再出现那个被删掉的「检测提升」指标（D-003：它是梯度估算 + 随机数兜底）。

只扫描受版本控制的源码目录，跳过 .ref/（上游参考克隆）与 node_modules。
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCAN_DIRS = ["backend", "nightlens", "api", "worker", "tools", "scripts", "specs"]
SKIP_PARTS = {".ref", "node_modules", ".git", "__pycache__", "dist"}
SUFFIXES = {".py", ".js", ".ts", ".vue", ".sh", ".yaml", ".yml", ".json", ".md"}

SECRET_PATTERNS = [
    (re.compile(r"AKIA[0-9A-Z]{16}"), "AWS access key id"),
    (re.compile(r"sk-[A-Za-z0-9]{20,}"), "openai-style key"),
    (re.compile(r"ghp_[A-Za-z0-9]{36}"), "github token"),
    (re.compile(r"-----BEGIN (RSA|OPENSSH|EC) PRIVATE KEY-----"), "private key"),
    (re.compile(r"(?i)(password|passwd|secret|token)\s*[:=]\s*['\"][^'\"]{8,}['\"]"), "hardcoded credential"),
]

FORBIDDEN_CODE = [
    # 拼接构造，避免扫描器把自己的模式串当作命中。
    (re.compile("detection_" + "improvement"), "D-003: fabricated metric must not come back"),
]


def iter_files():
    for name in SCAN_DIRS:
        base = ROOT / name
        if not base.exists():
            continue
        for path in base.rglob("*"):
            if not path.is_file() or path.suffix not in SUFFIXES:
                continue
            if SKIP_PARTS & set(path.parts):
                continue
            yield path


def main() -> int:
    problems = []
    scanned = 0
    for path in iter_files():
        scanned += 1
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError as exc:
            problems.append(f"{path}: unreadable ({exc})")
            continue
        for lineno, line in enumerate(text.splitlines(), 1):
            for pattern, label in SECRET_PATTERNS:
                if pattern.search(line):
                    problems.append(f"{path}:{lineno}: {label}")
            if path.suffix == ".py":
                for pattern, label in FORBIDDEN_CODE:
                    if pattern.search(line):
                        problems.append(f"{path}:{lineno}: {label}")

    for problem in problems:
        print(problem, file=sys.stderr)
    print(f"secrets: {scanned} files scanned, {len(problems)} problems")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())

