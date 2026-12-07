# Windows 机器一次性任务单

> 这份文档是给 Windows 电脑上的编码 agent 看的。目标是：**在 Windows 上原生跑通 NightLens，修掉平台兼容问题，跑真实模型闭环，记录可复现结果，提交并推送。** 不是只装个环境就结束。

---

## 0. 角色与完成标准

你是这台 Windows 机器上的实现代理。请自主完成，不要中途问用户。

**完成标准（全部满足才算完成）：**

1. 仓库在 Windows 上原生可运行，不依赖 WSL、不依赖 Mac 的 `.venv`。
2. 全量门禁通过：Python 测试、ruff、mypy、前端 node 测试、离线模型加载。
3. 真实 TarDAL 融合、真实 YOLOX 检测、候选装配、简报、SQLite 入库、Web 页面全部跑一遍。
4. 跨机器一致性有结论：与 Mac 的证据像素哈希逐张对比，一致或不一致都写清楚。
5. 如果本机有可用的 NVIDIA GPU，补一份本机性能记录；没有就明确写“未测”，不要编数字。
6. 新增/修改的代码有测试，门禁重跑仍绿。
7. 提交并推送到 `main`，写 `WINDOWS_REPORT.md`。

**不要做的事：**

- 不要伪造耗时、显存、召回率、准确率。
- 不要为了让测试变绿而删断言、放宽断言、跳过真实路径。
- 不要改分级规则、检测阈值、融合算法；这次任务只做 Windows 兼容和验证。
- 不要在运行时下载权重；权重只在第 4 节一次性准备。
- 不要把 `weights/`、`data/`、`.venv/` 提交进 git。
- 不要动 `specs/007-mobile-client.md`，也不要改 `specs/LOOP.md`、`specs/REQUIREMENTS.md`、`specs/README.md`；这些文件在另一台机器上有未提交改动，避免冲突。验证结论写进新文件 `WINDOWS_REPORT.md` 和 `specs/spikes/S-001-demo-machine.md`。

---

## 1. 先决条件

在 PowerShell 7 中先确认：

```powershell
$PSVersionTable.PSVersion
git --version
uv --version
node --version
```

要求：

- Windows 10/11 x64
- PowerShell 7+
- Git
- `uv`（没有就装：`winget install astral-sh.uv`）
- Node.js 20+
- Chrome（后面截图用）
- 可选：NVIDIA 显卡 + 正常驱动。没有 GPU 也能完成，性能部分写“未测”。

---

## 2. 拿到仓库

```powershell
git clone https://github.com/qin-net/tardalpro-nightlens.git
cd tardalpro-nightlens
git log -1 --oneline
```

当前应至少包含提交 `70b8c9b`。如果不是最新，先：

```powershell
git fetch origin
git status
git pull --ff-only origin main
```

如果目录已经存在且有本地改动，先 `git stash` 并记录，不要直接覆盖。

---

## 3. 安装依赖

```powershell
uv python install 3.12
uv sync --group dev --group detect
```

确认关键依赖：

```powershell
uv run python -c "import sys, cv2, numpy, torch, torchvision; print(sys.version); print('cv2', cv2.__version__); print('torch', torch.__version__, 'cuda', torch.cuda.is_available())"
```

说明：

- `uv sync` 会在 `.venv\Scripts\python.exe` 创建 Windows 虚拟环境，不是 `.venv/bin/python`。
- 如果 PyPI 上的 torch 是 CPU 版而本机有 NVIDIA GPU，先继续用 CPU 完成全部功能验证；不要为了 CUDA 改 `pyproject.toml` 或锁文件。CUDA 版作为可选步骤在第 9 节处理。

---

## 4. 一次性准备离线权重

在仓库根目录执行：

```powershell
New-Item -ItemType Directory -Force weights\v1 | Out-Null

Invoke-WebRequest `
  -Uri "https://github.com/JinyuanLiu-CV/TarDAL/releases/download/v1.0.0/tardal-dt.pth" `
  -OutFile "weights\v1\tardal-dt.pth"

Invoke-WebRequest `
  -Uri "https://github.com/JinyuanLiu-CV/TarDAL/releases/download/v1.0.0/mask-u2.pth" `
  -OutFile "weights\v1\mask-u2.pth"

Invoke-WebRequest `
  -Uri "https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_s.pth" `
  -OutFile "weights\v1\yolox_s.pth"
```

校验大小和 SHA-256：

```powershell
Get-Item weights\v1\* | Select-Object Name, Length
Get-FileHash weights\v1\*.pth -Algorithm SHA256 | Select-Object Path, Hash
```

必须完全一致：

| 文件 | 字节数 | SHA-256 |
|---|---:|---|
| `tardal-dt.pth` | 1,202,363 | `887b12bd9928ee87c17cbc3cbaef5079778a678e437cba91d607b1fa66856834` |
| `mask-u2.pth` | 4,819,397 | `efb2c61c8498c8c9eae1f1bbfe1edff00e3255e2df1f45b78e298dd01dcf2bd6` |
| `yolox_s.pth` | 72,089,125 | `f55ded7181e1b0c13285c56e7790b8f0e8f8db590fe4edb37f0b7f345c913a30` |

任何一项不匹配：删掉重下；不要继续。

权重许可：

- TarDAL 权重与代码按 GPL-3.0，见 `vendor/tardal/LICENSE`。
- YOLOX 为 Apache-2.0，见 `vendor/yolox/LICENSE`。
- 权重只放本地，不入库、不随提交分发。

---

## 5. 准备 10 组真实 LLVIP 数据

这 10 组是固定样例，和 Mac 上的验证保持一致。许可证是**非商业研究用途，需引用 LLVIP 论文**；只放本地 `data/`，不要提交。

```powershell
$ids = @('190001','190051','190101','190152','190202','190252','190302','190352','190402','190452')
New-Item -ItemType Directory -Force data\llvip10\in | Out-Null

foreach ($id in $ids) {
  Invoke-WebRequest `
    -Uri "https://huggingface.co/datasets/jhakrraman/LLVIP/resolve/main/LLVIP/test/input/$id.jpg" `
    -OutFile "data\llvip10\in\llvip_${id}_vi.jpg"

  Invoke-WebRequest `
    -Uri "https://huggingface.co/datasets/jhakrraman/LLVIP/resolve/main/LLVIP/test/thermal/$id.jpg" `
    -OutFile "data\llvip10\in\llvip_${id}_ir.jpg"
}
```

检查：

```powershell
Get-ChildItem data\llvip10\in | Measure-Object
uv run python -c "import cv2; from pathlib import Path; [print(p.name, cv2.imread(str(p)).shape) for p in sorted(Path('data/llvip10/in').glob('*.jpg'))]"
```

应该正好 20 个文件，每张 `(1024, 1280, 3)`。

如果镜像下载失败，可以从 Mac 的 `/tmp/nightlens-llvip10/in` 整个复制过来，并在报告里写明来源与日期。

---

## 6. 跑门禁

Windows 上不要依赖 `scripts/check.sh`（它是 bash 且使用 `.venv/bin`）。逐条执行：

```powershell
uv run python scripts/check_secrets.py
uv run python scripts/check_requirements.py
uv run python scripts/check_fusion_offline.py
uv run pytest -q
uv run ruff check .
uv run mypy --ignore-missing-imports nightlens
node --check web/logic.js
node --check web/app.js
node --test tests/web/logic.test.js
uv run python scripts/check_tardal_offline.py
```

预期基线：

- `pytest`：**320 passed**（如果新增测试会更多）
- `ruff`：无输出、退出 0
- `mypy`：`Success: no issues found`
- `node --test`：**12 passed**
- `check_tardal_offline.py`：输出 64×64、CPU、两次结果一致；参考哈希 `2012ccfe1005e9a4`

### 6.1 已知的 Windows 兼容问题

**符号链接测试**：`tests/test_evidence.py` 里有一条用 `symlink_to()` 构造逃逸攻击的用例。Windows 普通用户没有创建符号链接权限时会抛 `OSError` / `WinError 1314`。

正确处理方式：

- 只在“创建符号链接失败”时 `pytest.skip(...)`，原因写清权限不足；
- 不要删除这条测试，不要改 `EvidenceStore.resolve()` 的 symlink 防护；
- 如果本机开启了开发者模式/管理员权限，这条测试应正常运行。

如果还有其他真实失败，按 TDD 修：先补失败用例，再最小改动，再重跑全门禁。把每个修复写进报告。

### 6.2 建议新增 `scripts/check.ps1`

为了让 Windows 以后也能一键门禁，新增 `scripts\check.ps1`，行为对齐 `scripts/check.sh`：

- 优先用 `.venv\Scripts\python.exe`；
- 依次跑 secrets、requirements、fusion-offline、pytest、ruff、mypy、web、model-load；
- 某一步失败时继续跑完并汇总，最后非 0 退出；
- 缺 node 或权重时明确 SKIP，不静默通过。

验收：

```powershell
powershell -ExecutionPolicy Bypass -File scripts\check.ps1
```

退出码 0。这个脚本要提交。

---

## 7. 功能闭环

### 7.1 融合

```powershell
uv run python -m nightlens.batch `
  --input data\llvip10\in `
  --out data\llvip10\out-classical `
  --qc-profile night

uv run python -m nightlens.batch `
  --input data\llvip10\in `
  --out data\llvip10\out-tardal `
  --weights weights\v1 `
  --backend tardal `
  --qc-profile night
```

预期：

- 两次都 `status=done`，10/10 fused，10 张 evidence。
- 质检 `ok=9 / degraded=1`，唯一 degraded 是 `llvip_190302`，原因 `misaligned`。
- TarDAL 的 `manifest.json` 里 `fusion=tardal`，两个权重 `status=present`。
- 不要用这里的耗时下性能结论，耗时单独记录在第 9 节。

### 7.2 检测与候选

```powershell
uv run python -m nightlens.candidates `
  --pairs data\llvip10\out-classical\pairs.jsonl `
  --out data\llvip10\cand `
  --device cpu
```

预期：

- `exit=0`，`50 candidate(s) from 10 pair(s)`。
- `candidates.jsonl` 的 SHA-256 参考值：
  `ab6958a92f7d546d5e28eeda3b960afd0cca3e6f8b2e0b9f02ef02af08ac9e60`
- 如果哈希不同但候选数、类别、框坐标一致，记录差异；不要直接判失败。CPU/指令集可能带来浮点末位差异。

### 7.3 简报与入库

```powershell
uv run python -m nightlens.pipeline `
  --pairs data\llvip10\out-classical\pairs.jsonl `
  --candidates data\llvip10\cand\candidates.jsonl `
  --out data\llvip10\run `
  --batch-id llvip10

uv run python -m nightlens.import_batch `
  --pairs data\llvip10\out-classical\pairs.jsonl `
  --candidates data\llvip10\cand\candidates.jsonl `
  --evidence-dir data\llvip10\run\evidence `
  --state data\llvip10\state.db `
  --batch-id llvip10
```

预期：

- 简报 `20 alarm(s), 1 anomaly(ies)`，计数 `mid=31 / pending=19`，队列 20 条。
- anomaly 为 `llvip_190302: misaligned`。
- 入库 `50 candidate(s)`。

### 7.4 Web 闭环

在一个单独的 PowerShell 窗口启动：

```powershell
uv run python -m nightlens.api `
  --state data\llvip10\state.db `
  --batch-root "llvip10=data\llvip10\run\evidence" `
  --port 8765
```

另一个窗口验证接口：

```powershell
Invoke-RestMethod http://127.0.0.1:8765/api/v1/batches
Invoke-RestMethod http://127.0.0.1:8765/api/v1/batches/llvip10/report
Invoke-WebRequest http://127.0.0.1:8765/ | Select-Object StatusCode
```

浏览器/无头截图（Chrome 路径按本机实际位置调整）：

```powershell
$chrome = "C:\Program Files\Google\Chrome\Application\chrome.exe"
& $chrome --headless=new --disable-gpu --hide-scrollbars `
  --window-size=1440,1200 --virtual-time-budget=5000 `
  --screenshot="data\llvip10\shot-list.png" "http://127.0.0.1:8765/"

& $chrome --headless=new --disable-gpu --hide-scrollbars `
  --window-size=1440,1200 --virtual-time-budget=5000 `
  --screenshot="data\llvip10\shot-batch.png" "http://127.0.0.1:8765/batch/llvip10"

& $chrome --headless=new --disable-gpu --hide-scrollbars `
  --window-size=1440,1200 --virtual-time-budget=5000 `
  --screenshot="data\llvip10\shot-alarm.png" "http://127.0.0.1:8765/alarm/AL-llvip_190001-1"
```

人工检查截图：

- 页面顶部不应出现空的红色错误条。
- 简报页应显示 `v1`、高 0 / 中 31 / 待确认 19 / 正常 0。
- 告警详情应显示 IR 证据图与黄色框；VLM 状态“未运行”；理由 R5 不应写成“VLM 确认”。

提交一条复核并验证版本：

```powershell
$body = @{ verdict = "confirm"; note = "Windows 验证"; reviewer = "windows-agent" } | ConvertTo-Json
Invoke-RestMethod -Method Post `
  -Uri "http://127.0.0.1:8765/api/v1/alarms/AL-llvip_190001-1/review" `
  -ContentType "application/json" -Body $body

Invoke-RestMethod "http://127.0.0.1:8765/api/v1/batches/llvip10/report" |
  ConvertTo-Json -Depth 4
Invoke-RestMethod "http://127.0.0.1:8765/api/v1/batches/llvip10/report?version=1" |
  ConvertTo-Json -Depth 4
```

预期：

- 提交后 `report_version=2`，该条 `high`。
- 最新报告：high 1 / mid 30 / pending 19。
- `version=1` 仍为 high 0 / mid 31。

完成后停止 API 进程。

---

## 8. 跨机器一致性

Mac 上 10 组证据图的**解码后像素哈希**如下（不是 PNG 文件哈希；按 `cv2.imdecode` 后的 `tobytes()` 计算）。Windows 上请用同样方式重算并逐张对比。

### classical（`--qc-profile night`）

```text
llvip_190001 92f6ce9c45aca3b60adc68742c89ca62a0f5207637dc03fb4073e8876c030a47
llvip_190051 847d8a0079a1fc275135d383292551db87101ab80818b35f190ba83b076f55ff
llvip_190101 a6e2b83d77ac5e8afee79f9ed9818ac4ac60660e433d29a6fab1695c313828a5
llvip_190152 705c9d849dab7ac905af610f43afd217a203d2a2f9f3cdac4a6763d8fbb31eed
llvip_190202 819ebec2bdba72858958686e8e5a3cdd8747ab224fb3a2a1c4d9a03400f5060f
llvip_190252 30586d22134d9cdc96b43cc282196699049debf7e62fb4eec09d64f15aecfa98
llvip_190302 0a880dc0584b42213e577483b2dd1db1eb75fa44a98e3f8de4fab0dcae9ed9a7
llvip_190352 ddda2fdf4dcd652d2ba085381a5583b1b2b2259ad45a8576cc3f3662d482e86a
llvip_190402 cdf37b4f83d91cdc116292432ad81b9b16afb4c7697ba28e9d5f5bec56ad05d9
llvip_190452 b31b5c972516a9c70bd74427bcde18cfa9b4127d6c3ecae826bc421971ea00ae
```

### TarDAL

```text
llvip_190001 577e01de8183d37a049643e799dfb1c72cf1d9358f23dda7baa9d4fe81881612
llvip_190051 457b7396e9d714f47f263fc8de1ae1e5ec627ff93990bece4cb079c270d05b63
llvip_190101 8d8d4d36d4dd49ce219fb22171e1c4a5712f67abbda638ca553e1e7bb0192955
llvip_190152 3c90e335bb33442f824a3ac824957ffa235b0f13e3907fc6cdeac24e26e1ca6b
llvip_190202 3d1c48d94e82b305100d2408a3e1cf3093917f1d2079cfb2037e87cd4644256b
llvip_190252 c24abfec13bf56abfa1e44ce4978dc749f6104f3ebdd8647a952d876f1319487
llvip_190302 114bf63fd2d7604ac476885337b30a5605d57180a19b9e88132e4b75d261d7b4
llvip_190352 e1cfcc8cfdd1358f3a297ca258c2c0ab8f2a24595abadb0733ed727a56cafa3e
llvip_190402 d46d4cc7da36d9f29a390aa6bb7c73c2bcca0b0ad8e6499be7a05c4cce130f0b
llvip_190452 5937551c45c1b3704ea49154a23ac19067856f37bb3945f58d98238e853a8c3a
```

建议写一个临时脚本（不要提交）读取 `pairs.jsonl` 的 `clip_id -> evidence_id`，解码 PNG，打印 `clip_id, sha256(pixels)`，然后和上表逐行对比。

判定：

- 10/10 一致：写“跨机器一致性通过”。
- 部分不一致：记录哪些组、最大像素差值、差异分布（全图/边缘）、OpenCV 版本。**不要**修改融合算法去迎合哈希。
- 形状不一致：这是真 bug，单独报。

---

## 9. 本机性能（可选，有 GPU 才做）

先记录机器信息：

```powershell
Get-CimInstance Win32_Processor | Select-Object Name, NumberOfCores, NumberOfLogicalProcessors
Get-CimInstance Win32_ComputerSystem | Select-Object TotalPhysicalMemory
nvidia-smi
uv run python -c "import torch; print(torch.__version__, torch.cuda.is_available(), torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'cpu')"
```

### 9.1 测什么

至少测：

1. classical 融合，10 组，3 次
2. TarDAL 融合，10 组，3 次（当前后端固定 CPU，不要为跑分临时改架构）
3. YOLOX 检测，10 组，3 次，`--device cpu`
4. 如果 CUDA 可用，再测 YOLOX 检测，10 组，3 次，`--device cuda`

用 `Measure-Command` 记录 wall time。取 3 次中位数，同时记录单次最大/最小。

有 NVIDIA GPU 时，可在批次运行时用下面的方式采样显存（另开窗口）：

```powershell
nvidia-smi --query-gpu=timestamp,memory.used,utilization.gpu `
  --format=csv,noheader,nounits -lms 200 |
  Tee-Object -FilePath data\llvip10\gpu-samples.csv
```

跑完后停止采样，取 `memory.used` 最大值。

### 9.2 写哪里

新建 `specs\spikes\S-001-demo-machine.md`，写：

- 机器型号、CPU、内存、GPU、驱动、CUDA、torch 版本
- 每组实验命令、次数、中位数、最小值、最大值、峰值显存
- 是否与 Mac 结果可比（明确写：机器不同，不能横比）
- 未测项与原因

不要改 `specs/LOOP.md` 或 `specs/REQUIREMENTS.md`。

### 9.3 CUDA 说明

- YOLOX 已支持 `--device cuda`。
- TarDAL 后端目前是 CPU 推理；如果 CUDA 可用但 TarDAL 仍走 CPU，这是已知限制，写进报告，不要临时改代码。
- 如果 `torch.cuda.is_available()` 为 False 但本机有 NVIDIA GPU，先不要折腾驱动/CUDA 一整天；记录版本与原因，CPU 结果仍然有效。

---

## 10. 交付物

### 10.1 `WINDOWS_REPORT.md`（仓库根目录）

必须包含：

1. Windows 版本、CPU、内存、GPU、Python、uv、torch、OpenCV、Node 版本
2. 仓库 commit（开始与结束）
3. 权重大小与 SHA-256 校验结果
4. 门禁逐项结果（通过/失败/跳过）
5. 融合、检测、简报、入库、Web 的实测输出（命令 + 关键数字）
6. 跨机器一致性逐张结果
7. 性能结果（有就写，没有写“未测”）
8. 所有代码改动清单与原因
9. 未完成项、阻塞项、已知限制
10. 是否推送成功、commit hash

### 10.2 提交

代码/脚本/测试/报告分开提交也可以，提交信息用中文，结尾加：

```text
Co-Authored-By: Claude Code <noreply@anthropic.com>
```

推送：

```powershell
git push origin main
```

如果推送失败（权限/网络），保留本地 commit，在报告里写清失败原因和 commit hash，不要伪造“已推送”。

---

## 11. 给 Windows agent 的 Prompt（复制这段）

```text
你是 Windows 电脑上的编码代理。请在当前机器上独立完成 NightLens 的 Windows 原生接入与验证，不要中途问我。

第一步：完整阅读仓库根目录的 WINDOWS_AGENT_TASK.md，严格按第 1–10 节执行。

关键要求：
- 用 PowerShell 7；不要依赖 WSL，也不要用 Mac 的 .venv。
- 先完成环境、离线权重、10 组 LLVIP 数据，再跑门禁。
- 跑真实 TarDAL 融合、真实 YOLOX 检测、候选、简报、SQLite 入库、Web 页面与复核提交；不要用假模型或测试替身冒充生产结果。
- 任何测试失败都按 TDD 修：先补失败用例，最小改动，再重跑全门禁。
- 已知 Windows 符号链接权限问题只允许 skip 该条测试，不能删除或放宽 symlink 防护。
- 新增 scripts\check.ps1，让 Windows 能一键跑完门禁。
- 与 Mac 的 10 组证据像素哈希逐张对比；不一致就如实记录，不要改算法迎合哈希。
- 有 NVIDIA GPU 就补 S-001 性能记录；没有就写“未测”，绝不编数字。
- 不修改 specs/LOOP.md、specs/REQUIREMENTS.md、specs/README.md、specs/007-mobile-client.md，避免与另一台机器冲突。
- 不提交 weights/、data/、.venv/。

完成后：
- 写 WINDOWS_REPORT.md（环境、命令、结果、跨机器一致性、性能、改动、阻塞）。
- 提交并推送到 origin/main；commit message 结尾加 Co-Authored-By: Claude Code <noreply@anthropic.com>。
- 最后用一段话汇报：门禁结果、真实闭环结果、跨机器是否一致、性能是否测了、commit hash、还有什么没做。

现在开始，不要只给计划。遇到阻塞先按文档的 fallback 处理；处理不了就记录并继续下一项，最后统一汇报。
```
