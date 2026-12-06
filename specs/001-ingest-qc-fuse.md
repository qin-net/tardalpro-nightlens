# 001 批次接入、质检与融合

- 状态：进行中
- 需求映射：`NL-01` / `NL-02` / `NL-03`（覆盖到「一批图 → 质检结论 + 融合图 + 证据落盘」，不含检测）
- 依赖：S-001（运行时）、D-002（权重离线）、D-007（演示机）、D-008（输入为配对图）
- 本切片不引入的新对象：`candidate`、`alarm`、`level`

## 1. 问题、目标、范围

**问题**：现在只有单对的 `/api/upload` + `/api/process`，处理一批 32 组图要人点 32 次；出错时只知道「这张失败了」，不知道哪一组、为什么；融合结果不留版本和证据，事后无法复现。

**目标**：一条命令吃一个目录，输出可用配对清单、每对的质检结论、融合图、`run_manifest`；缺一路、尺寸不符、重复帧全部有记录，不中断整批。

**范围内**

- 目录扫描 + 按文件名规则配对（`<camera>_<timestamp>_ir.*` / `_vi.*`）
- 质检四项：尺寸一致、亮度均值、Laplacian 方差、相位相关配准峰值
- 融合：封装现成 `pipeline.fuse.Fuse` + 显著性二次混合，记录 `alpha` 与权重哈希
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
- **失败**：模型未加载 → 退出码 3，错误码 `model_unavailable`，不逐组重试。
- **部分成功**：有用例失败 → 退出码 1，`partial` 状态，manifest 里逐组写明原因。
- **成功**：退出码 0，manifest 里 `status=done`。

### 2.3 边界

- 文件名大小写、扩展名 `png/jpg/jpeg/bmp` 之外一律拒绝；
- 单文件上限沿用现有 16 MB，超限报 `file_too_large` 而不是 500；
- 同一目录重复运行：产物路径按内容哈希去重，manifest 追加 `run_id`，不覆盖旧 run；
- 两路尺寸不一致：`q_pair=reject`，不自动缩放（现有 `app.py` 会自动 resize，这会掩盖配准错误，本切片改为拒绝）；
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
python -m nightlens.batch --input data/samples/B --out data/runs/2026-11-21-B \
  --weights weights/v1
# 默认禁止下载；仅在显式加 --allow-download 时启用（D-002）
```

输出：

```
<out>/manifest.json      # run 历史：runs[]（版本、权重哈希、alpha、耗时、状态）
<out>/pairs.jsonl        # 逐组：q_pair、metrics、reasons、evidence_id
<out>/evidence/<sha>.png # 融合图
```

### 3.3 外部服务

| 服务 | 版本 | 配置 |
|---|---|---|
| TarDAL fuse | 权重 `tardal-dt.pth`，sha256 待 S-001 填 | 本地路径，禁止运行时下载 |
| Saliency | `mask-u2.pth` | 同上 |
| 二次混合 | `alpha=0.8`（现状硬编码） | 写入 manifest，改值必须改决策记录 |

## 4. 验收标准

- Given 10 组合法配对图，When 跑一次 CLI，Then 生成 10 张融合图 + `pairs.jsonl` 10 行 + `manifest.json`，退出码 0。
- Given 某一组缺 `_vi`，When 跑批，Then 该组进 `rejected[reason=missing_vi]`，其余组正常完成，退出码 1、状态 `partial`。
- Given 两路尺寸不一致，When 质检，Then `q_pair=reject`，不进入融合，理由写进 `pairs.jsonl`。
- Given 非图片文件改名成 `.png`，When 质检，Then 报 `decode_failed`，不抛 500。
- Given 同一目录连跑两次，When 比对，Then 融合图 sha256 一致；若不一致，manifest 标 `nondeterministic` 并作为已知限制上报，不许静默放过。
- 性能：单对耗时 ≤ 2 s（**未验证**，以 S-001 实测为准，测量机器写入 manifest）。
- 一致性：中途 kill 后重跑，已完成组不重算，未完成组重跑（靠 `pairs.jsonl` 已有行判断）。

## 5. 技术决策与风险

- 决策：D-001（GPL）、D-002（权重离线）、D-007（演示机）、D-008（配对图入口）。
- 风险：**GPL-3.0** 影响分发，材料必须写明；`alpha=0.8` 是经验值，没有消融，材料里不能当创新点讲。
- 风险：现有 `app.py` 在尺寸不一致时静默 resize，会掩盖错位。本切片改为拒绝——这会改变现有前端行为，需在 003 说明。
- 未验证假设：演示机单对耗时、显存峰值、5 次运行的一致性；均由 S-001 关闭。

## 6. 实施计划

1. 目录扫描 + 配对 + 原因码（含单测：缺一路、重名、大小写扩展名）。
2. 质检四函数 + 单测（用合成图构造过暗、模糊、错位各一例）。
3. `fuse()` 封装：本地权重、sha256 校验、`alpha` 与版本写 manifest。
4. CLI + `pairs.jsonl` + 断点续跑。
5. LLVIP 10 组跑通，产出第一份 manifest。

**完成定义**：第 4 节全部验收通过，`scripts/check.sh` 退出 0，第 7 节填入真实命令与数字。

## 7. 验收证据

> 只写实际跑过的命令与结果，含失败、跳过、未复验项。

### 7.1 命令

```
（待填）
```

### 7.2 结果

```
（待填：组数、耗时中位数、显存、sha256 是否一致）
```

### 7.3 未完成与已知限制

- 演示机未定，S-001 未跑 → 性能数字空缺。
- 融合、CLI、10 组跑批未开始，本切片不能标「完成」。
- 扫描已覆盖单文件 16 MB 上限、配对原因码、断点续跑与原子 manifest；融合相关仍待 S-001。
- CLI 已有 `--scan-only` 降级路径（扫描 + 质检 + `pairs.jsonl` + manifest），但真实融合入口与 10 组跑批仍待 S-001。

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

