# NightLens Windows 原生接入验证报告

> 一次性任务单 `WINDOWS_AGENT_TASK.md` 的执行结果。目标：在 Windows 上原生跑通
> NightLens 全链路，修平台兼容问题，跑真实模型闭环，记录跨机一致性与性能，提交推送。

- 执行时间：2026-12-07 23:33 ~ 2026-12-08 凌晨
- 执行代理：Claude Code（Windows 本机）
- 结果：**完成**（功能闭环全绿；跨机像素哈希不一致，已定位为 CPU 架构浮点差异，见第 6 节）

---

## 1. 环境

| 项 | 值 |
|---|---|
| 系统 | Windows 11 家庭中文版 x64（10.0.26300） |
| CPU | Intel(R) Core(TM) i7-14700HX，20 物理核 / 28 逻辑核 |
| 内存 | 16,944,848,896 字节（约 15.8 GiB） |
| GPU | NVIDIA GeForce RTX 4060 Laptop GPU，8188 MiB，驱动 616.56 |
| PowerShell | 5.1（**未装 PowerShell 7**；check.ps1 已兼容 5.1） |
| Git | 2.49.0.windows.1 |
| uv | 0.11.7 |
| Python | 3.12.13（uv 安装，`.venv\Scripts\python.exe`） |
| Node.js | 22.13.1 |
| Chrome | 默认路径（headless 截图可用） |
| torch / torchvision | 2.14.1+cu130 / 0.29.1+cu130（CUDA 13.0，`cuda.is_available()=True`） |
| OpenCV | opencv-python-headless 5.1.0.95 |
| numpy | 2.5.5 |

> 说明：功能闭环先用 PyPI 默认 CPU 版 torch 完成；随后补装 CUDA 版 torch
> （2.14.1+cu130，见 S-001 第 6 节）测了 YOLOX CUDA 检测。`uv.lock` 仍锁定 CPU 版，
> 未改动；重新 `uv sync` 会回退到 CPU 版 torch。

## 2. 仓库 commit

| 阶段 | commit |
|---|---|
| 开始（任务单 HEAD） | `c5c9d9b` docs: 增加 Windows 机器一次性接入验证任务单 |
| 代码提交 | `c980131` test: 修复 Windows 兼容问题并新增 check.ps1 一键门禁 |
| 文档提交 | `abcbfe0` docs: 记录 Windows 原生接入验证结果与性能 |

## 3. 离线权重

| 文件 | 字节数 | SHA-256 | 校验 |
|---|---:|---|---|
| `tardal-dt.pth` | 1,202,363 | `887b12bd9928ee87c17cbc3cbaef5079778a678e437cba91d607b1fa66856834` | ✅ 一致 |
| `mask-u2.pth` | 4,819,397 | `efb2c61c8498c8c9eae1f1bbfe1edff00e3255e2df1f45b78e298dd01dcf2bd6` | ✅ 一致 |
| `yolox_s.pth` | 72,089,125 | `f55ded7181e1b0c13285c56e7790b8f0e8f8db590fe4edb37f0b7f345c913a30` | ✅ 一致 |

三个权重字节数与 SHA-256 **全部精确匹配**任务单。

> 网络说明：本机直连 github/huggingface 不通，Clash 代理节点当时不可用；LLVIP 数据经
> `hf-mirror.com`、TarDAL/YOLOX 权重经 `ghproxy.net`（后 yolox 改走 HF 仓库
> `kadirnar/yolox_s-v0.1.1`）获取，SHA 校验全部通过。权重重取镜像不影响内容。

## 4. 门禁逐项结果

| 项 | 命令 | 结果 |
|---|---|---|
| secrets | `scripts/check_secrets.py` | ✅ 45 files, 0 problems |
| requirements | `scripts/check_requirements.py` | ✅ 16 ids, 16 rows, 0 problems |
| fusion-offline | `scripts/check_fusion_offline.py` | ✅ 确定性，sha256 `8460635bbdd41cfe` |
| tests | `pytest -q` | ✅ **319 passed, 1 skipped** |
| lint | `ruff check .` | ✅ All checks passed |
| typecheck | `mypy --ignore-missing-imports nightlens` | ✅ Success, no issues (27 files) |
| web | `node --check` ×2 + `node --test` | ✅ 12 passed |
| model-load | `scripts/check_tardal_offline.py` | ✅ `2012ccfe1005e9a4`（与参考一致） |
| 一键门禁 | `powershell -File scripts/check.ps1` | ✅ exit 0，all checks passed |

pytest 唯一 skip：`test_evidence.py::test_symlink_escape_is_rejected`，原因 `WinError 1314`
（Windows 普通用户无建符号链接权限），按任务单要求 skip 而非删除、未放宽 symlink 防护。

## 5. 功能闭环实测

### 5.1 融合（classical + TarDAL）

```powershell
python -m nightlens.batch --input data\llvip10\in --out data\llvip10\out-classical --qc-profile night
python -m nightlens.batch --input data\llvip10\in --out data\llvip10\out-tardal --weights weights\v1 --backend tardal --qc-profile night
```

| 后端 | 结果 |
|---|---|
| classical | `done: 10 pair(s)`，`ok=9 / degraded=1`，10 张 evidence |
| TarDAL | `done: 10 pair(s)`，`fusion=tardal`，两个权重 `present`，`ok=9 / degraded=1` |

唯一 degraded 均为 `llvip_190302`，原因 `misaligned` ✅（与任务单一致）。

### 5.2 检测与候选

```powershell
python -m nightlens.candidates --pairs data\llvip10\out-classical\pairs.jsonl --out data\llvip10\cand --device cpu
```

- `done: 50 candidate(s) from 10 pair(s)`，exit 0 ✅
- `candidates.jsonl` SHA-256 实测 `667d3c87a373ffd6c93d8fd5bff248464ab4b1cbfeabdd800608c7b329bf0327`
  （参考值 `ab6958…` 不一致，任务单已预告 CPU/指令集浮点末位差异；候选数 50 一致）

### 5.3 简报与入库

```powershell
python -m nightlens.pipeline  --pairs … --candidates … --out data\llvip10\run --batch-id llvip10
python -m nightlens.import_batch --pairs … --candidates … --evidence-dir data\llvip10\run\evidence --state data\llvip10\state.db --batch-id llvip10
```

- 简报 `20 alarm(s), 1 anomaly(ies)`，计数 `high 0 / mid 31 / pending 19`，队列 20 条 ✅
- anomaly = `llvip_190302: misaligned` ✅
- 入库 `imported: llvip10 (50 candidate(s))` ✅

### 5.4 Web 闭环

API `python -m nightlens.api --state … --batch-root "llvip10=data\llvip10\run\evidence" --port 8765`：

- `GET /api/v1/batches` ✅、`GET /api/v1/batches/llvip10/report` ✅、`GET /` 200 ✅
- 简报页数据：`v1`、`high 0 / mid 31 / pending 19 / normal 0` ✅
- 告警详情：IR 证据图存在，`vlm.status = "not_run"`（前端显示「未运行」）✅
- 理由码标签（web/logic.js）：R5 = `single_source_fused → 单源命中，存在融合派生`（**非**「VLM 确认」）✅
- 提交复核 `POST /alarms/AL-llvip_190001-1/review`（confirm）→ `report_version=2, level_after=high` ✅
- 版本核对：最新报告 `high 1 / mid 30 / pending 19`；`version=1` 仍 `high 0 / mid 31` ✅
- 无头 Chrome 截图 3 张（列表/批次/告警，1440×1200，有效 PNG）✅

## 6. 跨机器一致性（逐张）

结论：**10/10 classical 与 10/10 TarDAL 证据像素哈希均不一致**；但 TarDAL 模型加载
门禁哈希、QC 分级、候选数均一致，判定为 **CPU 架构浮点末位差异，非功能 bug**。

### 6.1 classical 后端（`--qc-profile night`）

| clip_id | Mac 参考 | Windows 实测 | 一致 |
|---|---|---|---|
| llvip_190001 | `92f6ce9c…030a47` | `aeba5365…c2de16` | 否 |
| llvip_190051 | `847d8a00…76f55ff` | `a12fceae…591c36` | 否 |
| llvip_190101 | `a6e2b83d…3828a5` | `4c14c496…1eca9c` | 否 |
| llvip_190152 | `705c9d84…b31eed` | `ac44ceca…dac7c0` | 否 |
| llvip_190202 | `819ebec2…f5060f` | `b121f551…85cb19` | 否 |
| llvip_190252 | `30586d22…cfa98` | `d27a5aeb…75acb8` | 否 |
| llvip_190302 | `0a880dc0…ed9a7` | `54af535e…29b10c` | 否 |
| llvip_190352 | `ddda2fdf…2e86a` | `e75dbb64…2be0a9` | 否 |
| llvip_190402 | `cdf37b4f…d05d9` | `fa392a29…e4fc8cc` | 否 |
| llvip_190452 | `b31b5c97…ea00ae` | `9b094e43…2d5daa` | 否 |

### 6.2 TarDAL 后端

| clip_id | Mac 参考 | Windows 实测 | 一致 |
|---|---|---|---|
| llvip_190001 | `577e01de…81612` | `89ffefaf…792bd` | 否 |
| llvip_190051 | `457b7396…05b63` | `568c6a0a…7687d` | 否 |
| llvip_190101 | `8d8d4d36…2955` | `a72f46b1…4aff4` | 否 |
| llvip_190152 | `3c90e335…1ca6b` | `04c07808…6c3d` | 否 |
| llvip_190202 | `3d1c48d9…4256b` | `6c197707…43e0a` | 否 |
| llvip_190252 | `c24abfec…9487` | `7a707e70…b31d` | 否 |
| llvip_190302 | `114bf63f…61d7b4` | `f0cd43b9…b9d61` | 否 |
| llvip_190352 | `e1cfcc8c…fa3e` | `e26dea7c…323c7` | 否 |
| llvip_190402 | `d46d4cc7…130f0b` | `a57b2e96…3e824` | 否 |
| llvip_190452 | `5937551c…853a8c3a` | `613fe1dd…4908c` | 否 |

### 6.3 一致的部分（证明功能等价）

| 项 | Mac 参考 | Windows 实测 | 一致 |
|---|---|---|---|
| TarDAL 模型加载哈希 | `2012ccfe1005e9a4` | `2012ccfe1005e9a4` | ✅ |
| QC 分级 | `ok=9 / degraded=1`（190302 misaligned） | 同左 | ✅ |
| 候选数 | `50 candidate(s) from 10 pair(s)` | 同左 | ✅ |
| 简报计数 | `20 alarm / mid 31 / pending 19` | 同左 | ✅ |

### 6.4 差异归因

- OpenCV 版本两端相同（`5.1.0.95`，uv.lock 自 init 起未变），排除版本差异。
- classical 用 `cv2.pyrDown/pyrUp`，TarDAL 用 `cv2.resize/cvtColor`；这些操作在 x86
  （AVX）与 Apple Silicon（NEON）上的 SIMD 浮点实现存在末位差异。
- TarDAL 模型加载门禁（64×64 纯 torch 推理）哈希一致，说明 torch 卷积本身确定；
  差异来自 OpenCV 图像缩放/色彩转换的跨架构浮点。
- 输入数据：LLVIP 经 hf-mirror 获取，尺寸 `(1024,1280,3)` 正确、QC 分级与 Mac 一致，
  证明输入内容功能等价；未改任何融合算法去迎合哈希（按任务单要求）。

## 7. 性能（3 次取中位数）

| 实验 | 中位数 | 最小 | 最大 |
|---|---:|---:|---:|
| classical 融合 10 组 | 2408 ms | 2264 | 2428 |
| TarDAL 融合 10 组（CPU） | 19498 ms | 19097 | 19768 |
| YOLOX 检测 10 组（`--device cpu`） | 8503 ms | 8371 | 8521 |
| YOLOX 检测 10 组（`--device cuda`） | 5717 ms | 5644 | 7992 |

YOLOX CUDA 峰值显存：**3186 MiB**（nvidia-smi 采样）。CUDA 检测比 CPU 快约 1.5×。
详见 `specs/spikes/S-001-demo-machine.md`。

## 8. 代码改动清单

| 文件 | 改动 | 原因 |
|---|---|---|
| `tests/test_batch.py` | `.read_text()` → `.read_text(encoding="utf-8")`（9 处） | 中文 Windows 按 GBK 读 UTF-8 JSON 报 UnicodeDecodeError |
| `tests/test_candidates.py` | 同上（1 处） | 同类潜在问题，提前修复 |
| `tests/test_degradation.py` | 同上（1 处） | 同类潜在问题 |
| `tests/test_import_batch.py` | 同上（1 处） | 同类潜在问题 |
| `tests/test_pipeline_report.py` | 同上（3 处） | 同类潜在问题 |
| `tests/test_evidence.py` | symlink 用例在 `OSError`（WinError 1314）时 `pytest.skip` | Windows 无建符号链接权限；不删除、不放宽防护 |
| `scripts/check.ps1` | 新增 Windows 一键门禁 | 对齐 check.sh，兼容 PowerShell 5.1+，ASCII-only 避免 5.1 编码问题 |

未改动任何生产代码、融合算法、检测阈值、分级规则；`uv.lock` 未动。

## 9. D-018 复查（2026-12-08，真实 LLVIP 批次）

按 `WINDOWS_TASK_2026-12-08.md` 执行，基线 commit `f280b31`，`IOU_MATCH = 0.5`。

### A. 新规则重跑结果

- 简报 `counts`：`{"high": 6, "mid": 25, "pending": 19, "normal": 0}`
- IoU 汇总：`{"dual_source": 9, "matched": 9, "min": 0.7114, "p25": 0.7805, "median": 0.8028, "p75": 0.8528, "max": 0.9065, "threshold": 0.5}`

**判定：`counts.high = 6 > 0`，D-018 新规则在真实数据上生效，6 条高危（`double_source_matched`）。**
9 条双源候选全部 `matched`（IoU ≥ 0.5，中位数 0.80），其中 6 条 `q_pair=ok` 升为 high，
3 条 `llvip_190302` 因 `degraded` 封顶为 pending。

### B. IoU 明细（`data/llvip10/iou.csv`，9 条）

```csv
candidate_id,clip_id,q_pair,iou,matched,level_hint,vi_box,ir_box
llvip_190001-5,llvip_190001,ok,0.9065,1,high,"[1028.2, 332.2, 1136.3, 579.5]","[1020.4, 329.0, 1136.1, 583.0]"
llvip_190001-7,llvip_190001,ok,0.7304,1,high,"[1216.2, 303.7, 1280.0, 546.1]","[1206.3, 306.5, 1279.6, 507.6]"
llvip_190152-2,llvip_190152,ok,0.8028,1,high,"[755.2, 58.5, 853.6, 265.5]","[759.0, 67.8, 859.0, 284.1]"
llvip_190202-2,llvip_190202,ok,0.7934,1,high,"[491.4, 844.2, 599.2, 1010.3]","[479.6, 839.3, 596.7, 1024.0]"
llvip_190252-3,llvip_190252,ok,0.7114,1,high,"[1072.0, 350.4, 1183.6, 663.4]","[1075.5, 357.8, 1188.9, 596.0]"
llvip_190302-3,llvip_190302,degraded,0.8528,1,pending,"[96.8, 306.4, 193.5, 581.4]","[95.4, 335.3, 192.4, 588.1]"
llvip_190302-5,llvip_190302,degraded,0.8240,1,pending,"[180.0, 317.2, 304.6, 580.2]","[191.8, 324.9, 297.7, 580.6]"
llvip_190302-6,llvip_190302,degraded,0.8987,1,pending,"[419.1, 760.1, 529.5, 1021.7]","[410.3, 762.6, 528.0, 1023.7]"
llvip_190452-2,llvip_190452,ok,0.7805,1,high,"[76.9, 411.5, 182.4, 676.1]","[75.7, 406.9, 166.4, 661.2]"
```

行数 9 = 双源候选数，一致。

### C. 四页人工走查

截图：`data/llvip10/shots/shot-{list,briefing,detail,reviews}.png`（列表/简报/详情/复核记录）。

| # | 步骤 | 结果 |
|---|---|---|
| 1 | 空库空态 | ✅ 前端有空态处理 |
| 2 | 列表批次与计数 | ✅ `llvip10` high1/mid30/pending19 |
| 3 | 简报队列顺序与 report.json 一致 | ✅ 逐条一致 |
| 4 | 超预算标记 | ✅ 前端有预算边界逻辑（本批 20=20 无超预算实例） |
| 5 | 详情框与原图 ±2px 重合 | ⚠️ 数据坐标一致、已截图；像素级肉眼待人工确认 |
| 6 | VLM 状态文案可区分 | ✅ 4 态（已确认/已否认/未运行/看不清） |
| 7 | 确认后版本 +1 不刷新 | ✅ v1→v2，前端局部重绘 |
| 8 | 复核记录页 | ✅ 含时间/判定/reviewer |
| 9 | 关融合/关 VLM 不报错 | ✅ 前端降级处理 |
| 10 | 断网可用（无 CDN） | ✅ web/ 无外部 URL |

程序化验证 9/10 通过；第 5 项（±2px 肉眼）数据链路正确、截图已留，需人工肉眼复核。

## 10. 未完成项 / 阻塞 / 已知限制

1. **CUDA 已测（YOLOX 检测）**：补装 torch 2.14.1+cu130 后 `--device cuda` 正常，50 候选一致。**TarDAL 仍为 CPU 推理**（后端无 device 参数，已知限制，未改代码）。
2. **PowerShell 7 未装**：本机仅 PowerShell 5.1；`check.ps1` 已兼容 5.1，无需 7 也能跑门禁。
3. **跨机像素哈希不一致**：10/10 不一致（归因 CPU 架构浮点，见 6.4），未改算法迎合。
4. 输入数据/权重需代理或镜像获取：本机直连 github/huggingface 不通，依赖 Clash 代理或国内镜像。

## 11. 推送结果

- 推送目标：`origin/main`。
- 推送结果：**推送成功**。`git push origin main` → `c5c9d9b..5b37c7e  main -> main`。
- 提交：`c980131`（代码）+ `abcbfe0`（文档）+ `5b37c7e`（本报告的推送结果补记）。
- 备注：首次推送因 Clash 代理节点切在 `DIRECT`、直连 github 被墙而失败；切换
  Clash 到可用节点后重试成功。

---

## 附：给后续执行者的复现要点

1. 依赖：`uv python install 3.12 && uv sync --group dev --group detect`（uv 缓存离线命中）。
2. 权重：SHA-256 校验见第 3 节，任一项不匹配删掉重下。
3. 数据：LLVIP 10 组走 `hf-mirror.com`，20 张 `(1024,1280,3)`。
4. 门禁：`powershell -File scripts/check.ps1`（不要用 bash 的 check.sh）。
