#!/usr/bin/env bash
# 一键门禁：跑完全部步骤再汇总失败，不用 set -e。
set -uo pipefail

cd "$(dirname "$0")/.." || exit 1

failed=()
skipped=()

step() {
  local name="$1"; shift
  echo "==> $name"
  "$@" || failed+=("$name")
}

skip() {
  local name="$1" reason="$2"
  echo "==> $name (SKIP: $reason)"
  skipped+=("$name: $reason")
}

step "secrets"      python3 scripts/check_secrets.py
step "requirements" python3 scripts/check_requirements.py

if [ -d tests ]; then
  if command -v pytest >/dev/null 2>&1; then
    step "tests" pytest -q
  else
    skip "tests" "pytest 未安装"
  fi
else
  skip "tests" "tests/ 尚未建立，切片 001 完成前必须补上"
fi

if command -v ruff >/dev/null 2>&1; then
  step "lint" ruff check .
else
  skip "lint" "ruff 未安装"
fi

if command -v mypy >/dev/null 2>&1; then
  step "typecheck" mypy --ignore-missing-imports nightlens
else
  skip "typecheck" "mypy 未安装"
fi

# 阶段 0 要求「断网下能加载一次融合模型」。fuse() 与 weights/v1 在切片 001
# 第 3 步落地；在那之前把缺口显式列出，不让门禁看起来已覆盖它。
skip "model-load" "切片 001 第 3 步未完成：fuse() 与 weights/v1 未就位"

echo
if [ ${#skipped[@]} -gt 0 ]; then
  echo "SKIPPED:"
  printf '  - %s\n' "${skipped[@]}"
fi

if [ ${#failed[@]} -gt 0 ]; then
  echo "FAILED: ${failed[*]}" >&2
  exit 1
fi
if [ ${#skipped[@]} -gt 0 ]; then
  echo "checks passed (${#skipped[@]} skipped)"
else
  echo "all checks passed"
fi

