# 001 批次接入、质检与融合

- 状态：进行中（classical 与 TarDAL 两条融合路径均已在 Mac CPU 跑通真实 LLVIP 10 组；演示机性能待 S-001）
- 需求映射：`NL-01` / `NL-02` / `NL-03`（覆盖到「一批图 → 质检结论 + 融合图 + 证据落盘」，不含检测）
- 依赖：S-001（演示机性能）、D-002（权重离线）、D-007（演示机）、D-008（输入为配对图）、D-012（经典融合默认、TarDAL 入口）、D-013（夜间质检档位）、D-017（TarDAL Mac CPU 接入）
- 本切片不引入的新对象：`candidate`、`alarm`、`level`

## 1. 问题、目标、范围

**问题**：现在只有单对的 `/api/upload` + `/api/process`，处理一批 32 组图要人点 32 次；出错时只知道「这张失败了」，不知道哪一组、为什么；融合结果不留版本和证据，事后无法复现。

**目标**：一条命令吃一个目录，输出可用配对清单、每对的质检结论、融合图、`run_manifest`；缺一路、尺寸不符、重复帧全部有记录，不中断整批。

**范围内**

- 目录扫描 + 按文件名规则配对（`<camera>_<timestamp>_ir.*` / `_vi.*`）
- 质检四项：尺寸一致、亮度均值、Laplacian 方差、相位相关配准峰值
- 融合：默认经典 Laplacian 金字塔（`--backend classical`），TarDAL-DT 为正式后端（`--backend tardal`，需本地权重与 torch）；记录实际方法与 `alpha`
- 证据：融合图、质检 JSON、manifest 按内容哈希落盘
- CLI：`python -m nightlens.batch --input <dir> --out <dir>`

**非目标**

| 不做 | 原因与去向 |
|---|---|
| 目标检测、定级、排序 | NL-04 起，切片 002 |
| 视频抽帧 | D-008，P0 直接吃配对图 |
| 前端改动 | 本切片只出文件，接口在 003 接 |
| 把 PSNR/SSIM 当验收指标 | 只记录不判定；产品价值不靠它，见 D-003 |
| 图像增强、超分、去噪 | 不在产品范围 |

## 2. 用户场景与行为

### 2.1 权限

P0 只在演示机本机运行，没有账号体系。HTTP 服务（003 起）必须绑 `127.0.0.1`。

| 操作 | 本机 CLI | 本机 HTTP | 局域网 | 公网 |
|---|---|---|---|---|
| 建批次、跑融合 | 允许 | 允许 | 拒绝 | 拒绝 |
| 读证据文件 | 允许 | 允许（仅白名单目录） | 拒绝 | 拒绝 |
| 改配置、换权重 | 允许 | 拒绝 | 拒绝 | 拒绝 |

### 2.2 状态

- **空**：目录下没有任何配对 → 退出码 2，输出「未找到可配对文件」，不生成 manifest。
- **加载**：`model_loading → ready`，CLI 每 10 组打一行进度。
- **失败**：`--backend tardal` 缺 torch、缺权重或权重损坏 → 退出码 3，错误码 `model_unavailable`，不逐组重试；classical 后端不需要权重。
- **部分成功**：有用例失败 → 退出码 1，`partial` 状态，manifest 里逐组写明原因。
- **成功**：退出码 0，manifest 里 `status=done`。

### 2.3 边界

- 文件名大小写、扩展名 `png/jpg/jpeg/bmp` 之外一律拒绝；
- 单文件上限沿用现有 16 MB，超限报 `file_too_large` 而不是 500；
- 同一目录重复运行：产物路径按内容哈希去重，manifest 追加 `run_id`，不覆盖旧 run；
- 两路尺寸不一致：`q_pair=reject`，不自动缩放（现有 `app.py` 会自动 resize，这会掩盖配准错误，本切片改为拒绝）；
- 夜间场景：显式 `--qc-profile night`，VI 亮度下限 1、VI/IR 清晰度下限 5、跨模态相位峰不作否决、位移粗检 64 px；默认档位不变，manifest 记录所用档位（D-013）；
- 时区、时间戳解析：只用于排序，不参与判定。

## 3. 数据与接口

### 3.1 实体

| 对象 | 字段 |
|---|---|
| `batch` | `id`、`name`、`area`、`config`（RunConfig 快照）、`created_at` |
| `clip` | `id`、`camera_id`、`ts`、`ir_path`、`vi_path` |
| `pair` | `clip_id`、`q_pair`（ok/degraded/reject）、`metrics{size,brightness,sharpness,phase_peak}`、`reasons[]` |
| `evidence` | `id`（sha256）、`kind`、`path`、`tool_ver`、`created_at` |

### 3.2 接口

P0 只有 CLI，无 HTTP：

```
python -m nightlens.batch --input data/samples/B --out data/runs/2026-11-21-B
# 默认 --backend classical，不需要权重，断网可跑
# 正式算法后端：--backend tardal --weights weights/v1（需本地权重 + torch；
# 缺失时退出 3，不下载、不回退）
# 夜间真实数据：--qc-profile night（默认 default，不自动切换，见 D-013）
# 默认不发起任何网络请求；TarDAL 权重必须本地预置（D-002）
```

输出：

```
<out>/manifest.json      # run 历史：runs[]（fusion、qc_profile、版本、权重哈希、alpha、耗时、状态）
<out>/pairs.jsonl        # 逐组：q_pair、metrics、reasons、fusion、evidence_id
<out>/evidence/<sha>.png # 融合图
```

### 3.3 外部服务

| 服务 | 版本 | 配置 |
|---|---|---|
| Classical fuse（默认） | OpenCV Laplacian 金字塔，最多 4 层 | 无权重、无网络；顶层 `alpha=0.8` |
| TarDAL fuse（正式后端） | TarDAL-DT 生成器，权重 `tardal-dt.pth` 1,202,363 B，sha256 `887b12bd…` | 本地路径，禁止运行时下载；有 torch + 权重时 `available=True`，CPU 推理 |
| Saliency | `mask-u2.pth` 4,819,397 B，sha256 `efb2c61c…` | 仅用于 manifest 权重审计，融合推理不加载 |
| 二次混合 | `alpha=0.8`（经典融合顶层权重） | 写入 manifest，改值必须改决策记录 |

## 4. 验收标准

- Given 10 组合法配对图，When 跑一次 CLI，Then 生成 10 张融合图 + `pairs.jsonl` 10 行 + `manifest.json`，退出码 0。
- Given 没有权重目录、未加 `--backend`，When 跑完整模式，Then 使用 `classical-laplacian` 融合，`fusion` 字段写入逐组记录与 manifest，退出码 0。
- Given `--backend tardal` 且 torch/权重缺失或权重损坏，When 跑批，Then 退出码 3、`model_unavailable`，不生成半批产物，不静默回退经典。
- Given `--backend tardal --weights weights/v1` 且权重就位，When 跑批，Then 逐组 `fusion=tardal`，融合图与 manifest 权重 sha256 落盘，两次运行 evidence 一致。
- Given 夜间配对（VI 亮度约 5、IR 正常），When 用 `--qc-profile night`，Then 不再因 VI 暗或跨模态相位峰低而 `degraded`；默认档位仍会标 `too_dark_vi`。
- Given 位移 100 px 的配对，When 用 night 档，Then 仍标 `misaligned`。
- Given 某一组缺 `_vi`，When 跑批，Then 该组进 `rejected[reason=missing_vi]`，其余组正常完成，退出码 1、状态 `partial`。
- Given 两路尺寸不一致，When 质检，Then `q_pair=reject`，不进入融合，理由写进 `pairs.jsonl`。
- Given 非图片文件改名成 `.png`，When 质检，Then 报 `decode_failed`，不抛 500。
- Given 同一目录连跑两次，When 比对，Then 融合图 sha256 一致；若不一致，manifest 标 `nondeterministic` 并作为已知限制上报，不许静默放过。
- 性能：单对耗时 ≤ 2 s（**未验证**，以 S-001 实测为准，测量机器写入 manifest）。
- 一致性：中途 kill 后重跑，已完成组不重算，未完成组重跑（靠 `pairs.jsonl` 已有行判断）。

## 5. 技术决策与风险

- 决策：D-001（GPL）、D-002（权重离线）、D-007（演示机）、D-008（配对图入口）、D-012（经典融合默认、TarDAL 入口）、D-013（夜间质检档位）、D-017（TarDAL Mac CPU 接入）。
- 风险：**GPL-3.0** 只作用于 TarDAL 路径（`vendor/tardal/` 与 `nightlens/tardal_net.py`）；classical 路径无 GPL 依赖。材料引用融合结果时必须写明实际后端，不能把 classical 结果说成 TarDAL。
- 风险：night 档位只由 10 组 LLVIP 校准，64 px 与 1.0/5.0 可能仍误判；扩大样本前不再放宽，manifest 保留 `qc_profile` 供追溯。
- 风险：`alpha=0.8` 在经典融合里是顶层可见光权重，没有消融，材料里不能当创新点讲。
- 风险：现有 `app.py` 在尺寸不一致时静默 resize，会掩盖错位。本切片改为拒绝——这会改变现有前端行为，需在 003 说明。
- 未验证假设：演示机单对耗时、显存峰值、5 次运行的一致性；均由 S-001 关闭。

## 6. 实施计划

1. 目录扫描 + 配对 + 原因码（含单测：缺一路、重名、大小写扩展名）。
2. 质检四函数 + 单测（用合成图构造过暗、模糊、错位各一例）。
3. `fuse()` 封装：`FusionBackend` 协议 + 经典 Laplacian 默认；TarDAL-DT 正式后端；`fusion`/`alpha` 写 manifest。
4. CLI + `pairs.jsonl` + 断点续跑。
5. LLVIP 10 组跑通，产出第一份 manifest。

**完成定义**：第 4 节全部验收通过，`scripts/check.sh` 退出 0，第 7 节填入真实命令与数字。

## 7. 验收证据

> 只写实际跑过的命令与结果，含失败、跳过、未复验项。

### 7.1 命令

```
# 10 组真实 LLVIP 配对图，classical 融合，Mac 本机（无 GPU）
.venv/bin/python -m nightlens.batch --input /tmp/nightlens-llvip10/in \
  --out /tmp/nightlens-llvip10/out-final-default
.venv/bin/python -m nightlens.batch --input /tmp/nightlens-llvip10/in \
  --out /tmp/nightlens-llvip10/out-final-night --qc-profile night
# TarDAL-DT 正式后端（本地权重；CPU 推理，不出性能结论）
.venv/bin/python -m nightlens.batch --input /tmp/nightlens-llvip10/in \
  --out /tmp/nightlens-llvip10/out-tardal --weights weights/v1 \
  --backend tardal --qc-profile night
```

### 7.2 结果

```
default: status=done  counts ok=0  degraded=10 reject=0  fused=10 evidence=10  0.5525 s
night:   status=done  counts ok=9  degraded=1  reject=0  fused=10 evidence=10  0.5354 s
night 唯一 degraded：llvip_190302 reasons=["misaligned"]（位移粗检）
四次运行（default/night × 2）evidence 哈希集合一致：fc4ec6333f2adb90

TarDAL-DT（Mac CPU，max_side=1024）：
status=done  counts ok=9  degraded=1  reject=0  fused=10  evidence=10
fusion=tardal  weights=[(tardal-dt.pth, present, 1202363), (mask-u2.pth, present, 4819397)]
两次运行 evidence 哈希逐张一致（10/10），run duration_s 28.4598 / 约 12.0（第二次热缓存）
```

### 7.3 未完成与已知限制

- 演示机未定，S-001 未跑 → TarDAL 的耗时、显存与跨机器一致性仍未验证；7.2 的 TarDAL 耗时是 Mac CPU 数字，不能当演示机性能。
- TarDAL-DT 已在 Mac CPU 接入并跑通真实 LLVIP 10 组：10/10 fused、`fusion=tardal`、两次 evidence 逐字节一致；模型加载由 `scripts/check_tardal_offline.py` 覆盖。但权重与生成器是 GPL-3.0，分发时须带 `vendor/tardal/LICENSE`。
- TarDAL 推理输入最长边限制 1024（`TARDAL_MAX_SIDE`）以控制 CPU 内存与耗时；输出按原尺寸回放。该限制会影响极细纹理，演示机若要全分辨率需单独评估。
- 经典 Laplacian 仍是默认后端：零 torch/权重依赖，断网最稳；TarDAL 需显式 `--backend tardal --weights weights/v1`。
- `--device {cpu,cuda}` 已接到 TarDAL（默认 `cpu`）；CUDA 显存/耗时/输出一致性只能在演示机验证，Mac 只验证了「无 CUDA 时显式退出 3」与 CPU 路径不回归。
- 10 组真实 LLVIP 已在 Mac 上跑通（classical、`--qc-profile night`）：9 `ok` + 1 `degraded`（190302 位移粗检保留），10/10 融合与证据落盘；默认档位 10/10 `degraded`，原因是夜间低照度与异源相位峰，见 D-013。
- night 档位的 64 px 与 1.0/5.0 仅由这 10 组校准，样本扩大前不再放宽；默认档位不做自动切换。
- 扫描已覆盖单文件 16 MB 上限、配对原因码、断点续跑与原子 manifest。
- 经典融合确定性由 `tests/test_fuse.py`、本次四次真实跑批的哈希一致性与 `scripts/check_fusion_offline.py` 覆盖；跨机器一致性仍未验证。

### 7.4 分任务证据

| 任务 | 命令 | 结果 |
|---|---|---|
| 1 扫描与配对 | `.venv/bin/pytest -q tests/test_ingest.py` | 10 passed；红：`ModuleNotFoundError: No module named 'nightlens.ingest'` |
| 1 全量门禁 | `bash scripts/check.sh` | tests 10 passed，ruff 0，mypy 0；`model-load` 因 S-001 未跑跳过 |
| 2 质检四函数 | `.venv/bin/pytest -q tests/test_qc.py` | 8 passed；红：`ModuleNotFoundError: No module named 'nightlens.qc'` |
| 2 全量门禁 | `bash scripts/check.sh` | tests 18 passed，ruff 0，mypy 0 |
| 2.3 单文件 16 MB 上限 | `.venv/bin/pytest -q tests/test_ingest.py` | 13 passed；红：`ImportError: cannot import name 'MAX_FILE_BYTES'`；边界含等号，超限整组报 `file_too_large` 且不阻塞其他配对 |
| 2.3 全量门禁 | `bash scripts/check.sh` | tests 149 passed，ruff 0，mypy 0；`model-load` 因 S-001 未跑跳过 |
| 4 断点续跑 / 原子 manifest | `.venv/bin/pytest -q tests/test_checkpoint.py` | 11 passed；截断尾行可恢复，中间坏行报错，`os.replace` 原子落盘 |
| 4 全量门禁 | `bash scripts/check.sh` | 见最近一次门禁：tests 149 passed，ruff 0，mypy 0 |
| 3/5 manifest 构建（纯本地部分） | `.venv/bin/pytest -q tests/test_manifest.py` | 7 passed；红：`ModuleNotFoundError: No module named 'nightlens.manifest'`；权重 sha256/大小/缺失状态、`alpha=0.8`、缺权重自动降为 `partial`、原子写入 |
| 3/5 全量门禁 | `bash scripts/check.sh` | tests 156 passed，ruff 0，mypy 0；`model-load` 因 S-001 未跑跳过 |
| 4 CLI + `pairs.jsonl` + 续跑 | `.venv/bin/pytest -q tests/test_batch.py` | 9 passed；红：`ModuleNotFoundError: No module named 'nightlens.batch'`；空目录退出 2、缺权重退出 3、部分成功退出 1、续跑不重复、manifest 追加不覆盖 |
| 4 全量门禁 | `bash scripts/check.sh` | tests 165 passed，ruff 0，mypy 0；`model-load` 因 S-001 未跑跳过 |
| 3 经典融合后端 | `.venv/bin/pytest -q tests/test_fuse.py` | 7 passed；红：`ModuleNotFoundError: No module named 'nightlens.fuse'`；确定性、shape/dtype、IR 热区保留、尺寸缩放、坏图、alpha 校验、TarDAL 入口显式不可用 |
| 3 batch/manifest 接入 | `.venv/bin/pytest -q tests/test_batch.py tests/test_manifest.py` | 12 + 8 passed；默认 classical 无需权重、`fusion` 写逐组与 manifest、`--backend tardal` 退出 3 |
| 3 全量门禁 | `bash scripts/check.sh` | tests 253 passed + `fusion-offline` 输出 `sha256:8460635bbdd41cfe`，ruff 0，mypy 0 |
| 3/4 合成 10 组 full 模式 | `python -m nightlens.batch --input <tmp>/in --out <tmp>/out` | `done`；10/10 fused，10 张 evidence，逐组与 manifest 的 `fusion=classical-laplacian`，`weights=[]`；质检 `ok=1/degraded=9`（随机图），LLVIP 真实 10 组仍待 S-001 |
| 2/3 夜间质检档位 | `.venv/bin/pytest -q tests/test_qc.py tests/test_batch.py tests/test_manifest.py` | 32 passed；红：`QcThresholds.night` 与 `--qc-profile` 不存在；night 容忍暗 VI、低跨模态峰，仍拒暗 IR 与 100 px 位移；manifest 记 `qc_profile` |
| 5 真实 LLVIP 10 组（default） | `.venv/bin/python -m nightlens.batch --input /tmp/nightlens-llvip10/in --out .../out-final-default` | `done`；`ok=0/degraded=10`，10/10 fused，10 evidence，0.5525 s；四类原因全部命中（夜图正常特征，见 D-013） |
| 5 真实 LLVIP 10 组（night） | `.venv/bin/python -m nightlens.batch --input /tmp/nightlens-llvip10/in --out .../out-final-night --qc-profile night` | `done`；`ok=9/degraded=1`（llvip_190302 `misaligned`），10/10 fused，10 evidence，0.5354 s；`fusion=classical-laplacian`、`qc_profile=night` |
| 5 真实跑批确定性 | 对比 default/night 各跑两次的 evidence sha256 集合 | 四次一致：`fc4ec6333f2adb90` |
| 3 TarDAL 后端（单元） | `.venv/bin/pytest -q tests/test_fuse.py tests/test_batch.py` | 23 passed；红：`ModuleNotFoundError: nightlens.tardal_net` / `FusionUnavailable`；本地 checkpoint 可加载、64×64 输出确定性、缺权重退出 3、batch 记录 `fusion=tardal` |
| 3/5 TarDAL 真实 10 组 | `.venv/bin/python -m nightlens.batch --input /tmp/nightlens-llvip10/in --out .../out-tardal --weights weights/v1 --backend tardal --qc-profile night` | `done`；10/10 fused，`fusion=tardal`，权重 sha256 落盘；两次运行 evidence 逐张一致；Mac CPU 28.46 s / 12.0 s，**不作性能结论** |
| 3 TarDAL 模型加载门禁 | `bash scripts/check.sh` | `model-load` 不再跳过：64×64 CPU 8 ms，sha256 `2012ccfe1005e9a4`，两次一致 |
| 3b TarDAL `--device`（#37） | `.venv/bin/pytest -q tests/test_fuse.py tests/test_batch.py` | fuse 11 passed / batch 15 passed；`device` 只接受 `cpu`/`cuda`；CPU 默认路径不变；无 CUDA 机器请求 `cuda` 抛 `FusionUnavailable` 且 batch 退出 3（消息含 cuda）；**CUDA 实机推理未验证**，待演示机 S-001 |
| 3b 全量门禁 | `bash scripts/check.sh` | tests 343 passed，ruff 0，mypy 0，web 15 passed，`model-load` ok |

