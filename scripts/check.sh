#!/usr/bin/env bash
# 一键门禁：跑完全部步骤再汇总失败，不用 set -e。
set -uo pipefail

cd "$(dirname "$0")/.." || exit 1

# 优先使用项目 venv，保证本机与 CI 跑的是同一套依赖。
if [ -x .venv/bin/python ]; then
  PYTHON=.venv/bin/python
  PYTEST=.venv/bin/pytest
  RUFF=.venv/bin/ruff
  MYPY=.venv/bin/mypy
else
  PYTHON=python3
  PYTEST=pytest
  RUFF=ruff
  MYPY=mypy
fi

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

step "secrets"      "$PYTHON" scripts/check_secrets.py
step "requirements" "$PYTHON" scripts/check_requirements.py
step "fusion-offline" "$PYTHON" scripts/check_fusion_offline.py

if [ -d tests ]; then
  if [ -x "$PYTEST" ] || command -v "$PYTEST" >/dev/null 2>&1; then
    step "tests" "$PYTEST" -q
  else
    skip "tests" "pytest 未安装"
  fi
else
  skip "tests" "tests/ 尚未建立，切片 001 完成前必须补上"
fi

if [ -x "$RUFF" ] || command -v "$RUFF" >/dev/null 2>&1; then
  step "lint" "$RUFF" check .
else
  skip "lint" "ruff 未安装"
fi

if [ -x "$MYPY" ] || command -v "$MYPY" >/dev/null 2>&1; then
  step "typecheck" "$MYPY" --ignore-missing-imports nightlens
else
  skip "typecheck" "mypy 未安装"
fi

# 静态工作台零构建；node 只用来跑纯函数测试与语法检查。
if command -v node >/dev/null 2>&1; then
  step "web" bash -c 'node --check web/logic.js && node --check web/app.js && node --test tests/web/logic.test.js'
else
  skip "web" "node 未安装"
fi

# 阶段 0 要求「断网下能加载一次融合模型」。classical 后端由 fusion-offline
# 覆盖；TarDAL 权重在 weights/v1/ 时再跑真实加载，缺失则显式跳过（D-002）。
if [ -f weights/v1/tardal-dt.pth ]; then
  step "model-load" "$PYTHON" scripts/check_tardal_offline.py
else
  skip "model-load" "weights/v1/tardal-dt.pth 未就位（D-002 禁止运行时下载）"
fi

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

