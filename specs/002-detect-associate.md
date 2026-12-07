# 002 双源检测与跨源关联

- 状态：进行中（YOLOX 真实推理已接入；70 张 LLVIP 测试子集已用 COCO 标注做 IoU 0.5 复算，候选 P 0.911 / R 0.694，非官方 benchmark；演示机性能与阈值校准待 S-001/B1）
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

`detector` 仅用于测试或显式注入后端；默认 `make_detector("yolox")` 使用
`weights/v1/yolox_s.pth`（离线），缺失运行时或权重时 `available=False`，
`detect()` 抛 `DetectorUnavailable`，不回退到其他模型。IR 读图统一走 `load_for_detection()`。
`load_calibration()` 缺失文件返回默认值且 `calibrated=False`；未知键、非数值、越界值报 `ValueError`。

产物：`<out>/candidates.jsonl`，一行一个候选。

装配入口：

```python
build_candidates(pairs_path: Path, *, detector: Detector,
                 config: AssociateConfig | None = None) -> CandidateBuild
run_candidates(pairs_path: Path, out_dir: Path, *,
               detector: Detector | None = None,
               calibration_path: Path | None = None,
               weights_path: Path | None = None,
               device: str | None = None) -> CandidateOutcome
```

`run_candidates` 默认 `make_detector("yolox")`；不可用时退出 3、不写 `candidates.jsonl`。
`detector` 注入只用于测试或显式换后端；CLI 不提供「假检测」开关。
CLI 额外接受 `--weights` 与 `--device {cpu,cuda}`，默认权重相对仓库路径，全程不下载。

### 3.3 外部服务

| 服务 | 版本 | 备注 |
|---|---|---|
| YOLOX-S（vendored） | commit `6ddff48`，COCO 80 类 | Apache-2.0；`vendor/yolox/` 原样保留，见 D-015 |
| `yolox_s.pth` | 72,089,125 字节，sha256 `f55ded7181e1b0c13285c56e7790b8f0e8f8db590fe4edb37f0b7f345c913a30` | 离线放 `weights/v1/`，gitignore；缺失时显式不可用 |
| `calibration.json` | 001 产出 | 缺失时 `calibrated=false` |

## 4. 验收标准

- Given 一对图，When 跑三路检测，Then 每路返回结构化框，IR 的预处理与配置一致（单测断言通道数）。
- Given VI 有框、IR 同位置有框、类别一致，When 关联，Then 合成一个候选，`n_independent=2`。
- Given 只有 IR 有框，When 关联，Then 候选保留，`n_independent=1`，**不得丢弃**。
- Given 只有融合图有框，When 关联，Then 不生成候选，只在日志里记 `derived_only`（这是派生视图，不能独立成候选）。
- Given 三路都有框，When 关联，Then `n_independent` 仍为 2，`derived.fused=true`。
- Given `calibration.json` 缺失，When 跑，Then 产物标 `calibrated=false`，不报错、不阻断。
- 一致性：同一输入连跑两次，候选数与框坐标一致（检测为 eval 模式，无随机性）。
- 性能：单对三路 ≤ 600 ms（**未验证**；Mac CPU 只做跑通，不作为演示机结论）。

## 5. 技术决策与风险

- 决策：D-006（双源独立）、D-007（只信演示机数字）、D-014（检测后端可插拔）、D-015（YOLOX vendored/离线/仅跑通）。
- 风险：**两路分数不可比**。VI 与 IR 的置信度分布不同，`thr` 不能共用；校准未做之前，任何「一致性」结论都只能算实验。
- 风险：YOLOX 在 LLVIP 红外图上的召回已做 B1 初步复算（70 张，候选 R 0.694），但样本只是镜像里可得的 70 张测试图，不是官方全量协议；远小目标仍漏检。当前 IR 输入为单通道复制三通道，未针对红外微调。
- 风险：依赖 vendored 代码与权重 hash；升级版本时必须同步 `SOURCE_COMMIT`、权重 sha256 和 COCO 类别顺序。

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
  --out /tmp/nightlens-llvip10/candidates-yolox --weights weights/v1/yolox_s.pth --device cpu \
  --calibration /tmp/nightlens-llvip10/out-final-night/calibration.json
bash scripts/check.sh
```

### 7.2 结果

```
test_detect: 16 passed（含真实权重空图确定性用例）
test_calibration: 17 passed
test_candidates: 11 passed
check.sh: tests 302 passed, ruff 0, mypy 0, web 11, model-load skipped (S-001)
真实 pairs.jsonl（night 档 10 组）: exit=0，done: 50 candidate(s) from 10 pair(s)
候选分布: n_independent=1 ×41 / =2 ×9；support ir ×23、vi ×18、vi+ir ×9
derived.fused: true ×36 / false ×14；calibrated=false（未校准）
类别: person 33、car 8、motorcycle 8、bicycle 7、suitcase 2、truck 1
确定性: 同输入三次运行 candidates.jsonl sha256 均为
  ab6958a92f7d546d5e28eeda3b960afd0cca3e6f8b2e0b9f02ef02af08ac9e60
003 胶水 smoke: 50 候选 → to_grade_candidate()/grade()（无 VLM）= mid 31 / pending 19
```

Mac CPU 只验证真实闭环；耗时/显存不作演示机结论（D-007）。检测精度与机器无关，B1 首次复算如下（**不是官方 benchmark**）：

```
数据：Hugging Face 镜像 jhakrraman/LLVIP 的 70 张 test 图；标注用 jsonhash/LLVIP 的
      coco_annotations.7z（第三方转换件）；只评 person，greedy 1:1 match，IoU 0.5。
GT person 框：147
单路：vi   TP 47 / FP 1  / FN 100 → P 0.979 / R 0.320
      ir   TP 97 / FP 8  / FN  50 → P 0.924 / R 0.660
      fused TP 85 / FP 3 / FN  62 → P 0.966 / R 0.578（classical 融合）
      任一路命中：108/147 = 0.735
候选（VI+IR 关联后）：112 个人候选，TP 102 / FP 10 / FN 45 → P 0.911 / R 0.694
TarDAL 融合图：TP 55 / FP 5 / FN 92 → P 0.917 / R 0.374；候选集合不变
阈值扫描（IR 0.30 → 0.20）：P 0.911→0.874，R 0.694→0.707；继续降阈值不再明显提升
```

结论：当前召回主要来自 IR 单路；降低阈值换不到多少召回，漏检集中在远小/遮挡目标。融合路目前只回填 `derived`，不参与候选生成，因此 classical/TarDAL 融合质量都不会改变候选召回。

### 7.3 未完成与已知限制

- 校准未做，阈值是默认值 → 所有等级结论在此阶段只能算实验；`load_calibration()` 已能读文件并只在显式 `"calibrated": true` 时标记已校准。
- YOLOX 已真实接入：vendored 官方实现 + 离线权重，缺失运行时/权重时仍显式 `DetectorUnavailable`，不回退其他模型（D-015）。
- IR 单路候选占 23/50，双源仅 9/50；这是未校准阈值与 COCO 模型在红外图上的表现。70 张子集复算显示 VI 召回 0.320、IR 0.660，候选层 0.694，说明当前价值主要在 IR 单路。
- B1 的 70 张图不是随机样本，而是第三方镜像里可下载的 70 张 test 图；标注也是第三方 COCO 转换件。可以用来说明趋势和量级，不能写成官方测试集指标；正式材料若要引用，需换官方全量标注重跑一次。
- 性能、显存与演示机一致性仍待 S-001；性能项仍未验证。
- 真实 003 端到端目前只做了库级胶水 smoke，未跑 VLM、未做人工复核。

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
| 6 真实 YOLOX 推理 | `.venv/bin/pytest -q tests/test_detect.py` | 16 passed；红：`ImportError: DEFAULT_YOLOX_WEIGHTS`；letterbox 114/比例、COCO 顺序、缺权重显式不可用、真实权重空图两次均为 `[]` |
| B1 检测精度复算 | `.venv/bin/python -m nightlens.candidates` + `score.py`（70 张、COCO 标注） | 候选 P 0.911 / R 0.694（147 GT，IoU 0.5）；单路 VI R 0.320、IR R 0.660、classical fused R 0.578；任一路命中 0.735；TarDAL fused R 0.374；阈值扫描不解决远小目标漏检 |
| 6 全量门禁 | `bash scripts/check.sh` | tests 302 passed，ruff 0，mypy 0，web 11；`model-load` 因 S-001 跳过 |
| 9 真实 10 组候选 | `.venv/bin/python -m nightlens.candidates --pairs .../out-final-night/pairs.jsonl --out .../candidates-yolox --weights weights/v1/yolox_s.pth --device cpu --calibration .../calibration.json` | exit 0，10 组 → 50 候选（单源 41 / 双源 9），未校准；Mac CPU 仅跑通 |
| 9 确定性 | 同命令连跑 3 次 + `shasum -a 256` | 三次 `candidates.jsonl` hash 一致（`ab6958a9…`） |
| 9→003 胶水 | 50 候选经 `to_grade_candidate()`/`grade()`（无 VLM） | mid 31 / pending 19；未做 VLM 与人工复核 |

