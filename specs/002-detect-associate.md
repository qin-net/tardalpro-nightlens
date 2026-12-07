# 002 双源检测与跨源关联

- 状态：进行中（检测后端协议与不可用入口已定；YOLOX 权重/推理待 S-001）
- 需求映射：`NL-04` / `NL-05`（覆盖到「候选表」，不含复核、定级）
- 依赖：001（融合图与 `pairs.jsonl`）、D-006（双源独立性）、D-014（检测后端可插拔）
- 本切片不引入的新对象：`alarm`、`level`

## 1. 问题、目标、范围

**问题**：单张图能检测，但「两个传感器的框是不是同一个目标」这件事没人做；不做关联，后面所有「一致性」都是空话。现有 `pipeline/detect.py` 是 YOLOv5 训练/评估用的封装，没有面向推理的批处理入口。

**目标**：对每对图跑三次检测（VI / IR / 融合），输出结构化框，再把 VI 与 IR 关联成候选，融合框只做命中回填。

**范围内**

- `detect(image, source, thr)`：单图推理，返回 `[{box, cls, score, source}]`
- 红外预处理固定：单通道复制为三通道，不做伪彩
- VI ↔ IR 框关联：IoU + 类别一致 + 中心距，贪心匹配
- 融合框回填：候选框范围内有融合检出则 `derived.fused=true`
- 阈值从 `calibration.json` 读取，缺文件时用默认值并标 `uncalibrated`

**非目标**

| 不做 | 原因与去向 |
|---|---|
| 裁剪、VLM 复核 | 004 |
| 定级与排序 | 003 |
| 模型微调 | 训练不在 P0；若 LLVIP 微调，作为实验分支单独记 |
| 追踪、跨帧关联 | 输入是静态配对图，无帧序列 |
| 用融合路投票 | D-006：它是派生视图 |

## 2. 用户场景与行为

### 2.1 权限

同 001：仅本机，无账号。候选表只写本地文件。

### 2.2 状态

- **空**：没有任何检测框 → 正常结束，候选为空，不是错误。
- **单路失败**：VI 模型挂 → 用 IR 单源继续，候选标 `n_independent=1`，manifest 记 `source_down=vi`。
- **全部失败**：退出码 3，错误码 `detector_unavailable`。
- **部分成功**：某组推理超时 → 该组 `skipped[reason=timeout]`，其余继续。

### 2.3 边界

- 框坐标统一为原图像素坐标，浮点保留一位小数；
- 小框（边长 < 8 px）不进入候选，避免噪声放大；
- 关联阈值不可硬编码，必须读配置；
- 同一候选最多保留 2 个独立源，不出现 `n_independent=3`（出现即为 bug）。

## 3. 数据与接口

### 3.1 候选结构

```json
{
  "id": "C07-1",
  "clip_id": "clip07",
  "support": { "vi": {"box":[312,208,356,301], "score":0.71, "cls":"person"},
               "ir": {"box":[310,206,358,303], "score":0.66, "cls":"person"} },
  "derived": { "fused": true },
  "n_independent": 2,
  "thr_used": { "vi": 0.35, "ir": 0.30 },
  "calibrated": false
}
```

### 3.2 接口

```python
detect(image_path: Path, source: Literal["vi","ir","fused"], thr: float,
       *, detector: Detector | None = None) -> list[Box]
associate(vi_boxes: list[Box], ir_boxes: list[Box], fused_boxes: list[Box]) -> list[Candidate]
load_calibration(path: Path | None) -> AssociateConfig
```

`detector` 仅用于测试或显式注入后端；默认 `make_detector("yolox")` 当前 `available=False`，
`detect()` 抛 `DetectorUnavailable`，不回退到其他模型。IR 读图统一走 `load_for_detection()`。
`load_calibration()` 缺失文件返回默认值且 `calibrated=False`；未知键、非数值、越界值报 `ValueError`。

产物：`<out>/candidates.jsonl`，一行一个候选。

装配入口：

```python
build_candidates(pairs_path: Path, *, detector: Detector,
                 config: AssociateConfig | None = None) -> CandidateBuild
run_candidates(pairs_path: Path, out_dir: Path, *,
               detector: Detector | None = None,
               calibration_path: Path | None = None) -> CandidateOutcome
```

`run_candidates` 默认 `make_detector("yolox")`；不可用时退出 3、不写 `candidates.jsonl`。
`detector` 注入只用于测试或显式换后端；CLI 不提供「假检测」开关。

### 3.3 外部服务

| 服务 | 版本 | 备注 |
|---|---|---|
| YOLOX-S 或 `module/detect` 的 yolov5s | 权重 sha256 待填 | Apache-2.0（YOLOX）；若沿用仓库内的 yolov5 实现需核对许可 |
| `calibration.json` | 001 产出 | 缺失时 `calibrated=false` |

## 4. 验收标准

- Given 一对图，When 跑三路检测，Then 每路返回结构化框，IR 的预处理与配置一致（单测断言通道数）。
- Given VI 有框、IR 同位置有框、类别一致，When 关联，Then 合成一个候选，`n_independent=2`。
- Given 只有 IR 有框，When 关联，Then 候选保留，`n_independent=1`，**不得丢弃**。
- Given 只有融合图有框，When 关联，Then 不生成候选，只在日志里记 `derived_only`（这是派生视图，不能独立成候选）。
- Given 三路都有框，When 关联，Then `n_independent` 仍为 2，`derived.fused=true`。
- Given `calibration.json` 缺失，When 跑，Then 产物标 `calibrated=false`，不报错、不阻断。
- 一致性：同一输入连跑两次，候选数与框坐标一致（检测为 eval 模式，无随机性）。
- 性能：单对三路 ≤ 600 ms（**未验证**）。

## 5. 技术决策与风险

- 决策：D-006（双源独立）、D-007（只信演示机数字）、D-014（检测后端可插拔，YOLOX 显式不可用）。
- 风险：**两路分数不可比**。VI 与 IR 的置信度分布不同，`thr` 不能共用；校准未做之前，任何「一致性」结论都只能算实验。
- 风险：仓库内的 `pipeline/detect.py` 面向训练/评估，输入是融合图 + 标签，直接拿来推理要改读图接口；改不动就换 YOLOX 官方实现，工时约 1 天。
- 未验证假设：YOLOX 在 LLVIP 红外图上的召回；由 B1 对照实验关闭。

## 6. 实施计划

1. `detect()` 封装 + 单测（同一张图跑两次结果一致）。
2. 红外预处理固定并写进配置，加断言。
3. `associate()` 贪心匹配 + 三个合成用例（双源 / 单源 / 派生only）。
4. 接 001 的 `pairs.jsonl`，跑 10 组出 `candidates.jsonl`。
5. 统计候选数、单源占比，作为 003 的输入。

**完成定义**：第 4 节全部通过，`check.sh` 退出 0，`candidates.jsonl` 在 10 组上有可复算结果。

## 7. 验收证据

### 7.1 命令

```
.venv/bin/pytest -q tests/test_detect.py tests/test_calibration.py tests/test_candidates.py
.venv/bin/python -m nightlens.candidates --pairs /tmp/nightlens-llvip10/out-final-night/pairs.jsonl \
  --out /tmp/nightlens-llvip10/cand-out
bash scripts/check.sh
```

### 7.2 结果

```
test_detect: 13 passed
test_calibration: 17 passed
test_candidates: 11 passed
check.sh: tests 298 passed, ruff 0, mypy 0, web 11, model-load skipped (S-001)
真实 pairs.jsonl: exit=3，detector_unavailable: YOLOX ... not wired；未创建输出目录
candidates.jsonl: 未产出（YOLOX 权重/推理未接入）
```

### 7.3 未完成与已知限制

- 校准未做，阈值是默认值 → 所有等级结论在此阶段只能算实验；`load_calibration()` 已能读文件并只在显式 `"calibrated": true` 时标记已校准。
- `detect()` 的封装、源路由、阈值校验与 IR 读图已实现并覆盖单测；YOLOX 权重/推理仍未接入（S-001），默认入口显式 `DetectorUnavailable`，未用其他模型冒充。
- `build_candidates()`/`run_candidates()` 已接入 001 的 `pairs.jsonl`、校准配置与三路检测（单路失败降级）；但默认 YOLOX 不可用，真实 `candidates.jsonl` 尚未产出。
- 真实 LLVIP 10 组上跑 `python -m nightlens.candidates` 退出 3、不落半批产物（见 7.2）。

### 7.4 分任务证据

| 任务 | 命令 | 结果 |
|---|---|---|
| 7 IR 预处理固定 | `.venv/bin/pytest -q tests/test_preprocess.py` | 7 passed；红：`ModuleNotFoundError: No module named 'nightlens.preprocess'` |
| 7 全量门禁 | `bash scripts/check.sh` | tests 25 passed，ruff 0，mypy 0；`model-load` 因 S-001 未跑跳过 |
| 8 `associate()` | `.venv/bin/pytest -q tests/test_associate.py` | 9 passed；红：`ModuleNotFoundError: No module named 'nightlens.associate'` |
| 8 全量门禁 | `bash scripts/check.sh` | tests 34 passed，ruff 0，mypy 0 |
| 6 `detect()` 封装与不可用入口 | `.venv/bin/pytest -q tests/test_detect.py` | 13 passed；红：`ModuleNotFoundError: No module named 'nightlens.detect'`；源/阈值校验、确定性注入、YOLOX 显式不可用、IR 复制预处理与伪彩拒绝、坏文件报错 |
| 6 全量门禁 | `bash scripts/check.sh` | tests 270 passed，ruff 0，mypy 0，web 11；`model-load` 因 S-001 跳过 |
| 6 校准配置读取 | `.venv/bin/pytest -q tests/test_calibration.py` | 17 passed；红：`ModuleNotFoundError: No module named 'nightlens.calibration'`；缺文件回退、显式 `calibrated`、未知键/非数值/NaN/越界/非对象 JSON 均报错 |
| 6 全量门禁 | `bash scripts/check.sh` | tests 287 passed，ruff 0，mypy 0，web 11；`model-load` 因 S-001 跳过 |
| 9 候选装配 | `.venv/bin/pytest -q tests/test_candidates.py` | 11 passed；红：`ModuleNotFoundError: No module named 'nightlens.candidates'`；双源/单源/派生 only/拒绝对/缺融合证据/单路失败降级/校准阈值/契约 JSONL |
| 9 真实 pairs 不可用路径 | `.venv/bin/python -m nightlens.candidates --pairs .../out-final-night/pairs.jsonl --out .../cand-out` | exit 3、`detector_unavailable`、未创建输出目录；不拿测试替身冒充生产候选 |
| 9 全量门禁 | `bash scripts/check.sh` | tests 298 passed，ruff 0，mypy 0，web 11；`model-load` 因 S-001 跳过 |

