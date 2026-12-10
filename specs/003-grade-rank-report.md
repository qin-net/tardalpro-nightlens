# 003 定级、排序、简报与复核回写

- 状态：进行中（无 VLM 的真实 10 组自动链路已跑通；人工复核、VLM 与阈值校准待 S-002/S-001）
- 需求映射：`NL-08` / `NL-09` / `NL-10` / `NL-11` / `NL-13`（P0 收口切片）
- 依赖：002（候选表）、D-006（`derived` 不进定级）、D-003（删除假指标）
- 本切片不引入的新对象：无（`alarm` 在此新建）

## 1. 问题、目标、范围

**问题**：候选表本身不可读。值班员要的不是 41 个框，是「前 8 条先看哪条、凭什么」；而且驳回以后没有地方记账，第二天没人知道这条被谁判过。

**目标**：候选表进，分级告警 + 排序队列 + 一页简报出；复核后重算并生成新版简报，旧版可查。

**范围内**

- 规则定级 R0–R7，输出 `level` + `reasons[]`（每条带 `evidence_id`）
- 排序与复核预算（默认 20 条，高风险可超）
- 模板简报：批次概览、分级计数、告警卡、输入异常
- 复核回写：追加 `reviews`，重算该条，生成 `report_version`
- 降级：无 VLM / 无融合 两种模式下规则自动跳过对应分支

**非目标**

| 不做 | 原因与去向 |
|---|---|
| 0–1 风险分 | 无法被反驳的数字就是不可信，见 5 节 |
| 大模型写简报 | P1 才润色，P0 纯模板 |
| PDF/Word 导出 | NL-14 之后 |
| 追问 | NL-16 |
| 自动报警、推送 | 产品边界，`需求文档.md` 第 3 节 |

## 2. 用户场景与行为

### 2.1 权限

本切片首次出现「人」的操作，但仍无账号体系，用复核人名称字符串记录。

| 操作 | 只读（默认） | 复核人 | 维护者 |
|---|---|---|---|
| 查看简报/告警 | 允许 | 允许 | 允许 |
| 确认/驳回/备注 | 拒绝 | 允许 | 允许 |
| 改规则表、改预算 | 拒绝 | 拒绝 | 允许 |
| 删除批次 | 拒绝 | 拒绝 | 允许 |

### 2.2 状态

- **空**：候选为空 → 简报显示「本批无可疑目标」，附阴性证据条数。
- **加载**：`grading → ranking → rendering`，前端显示阶段名，不显示百分比。
- **失败**：模板渲染失败 → 降级只出 `report.json`，状态 `degraded`，仍算交付。
- **成功**：`report.json` + `report.md` 同时存在。
- **复核后**：生成 `report_v2.json`，`v1` 保留，简报页可切换。

### 2.3 边界

- 预算 20 是默认值，来自 `RunConfig.review_budget`；
- 高风险必须全进队，超预算时输出「今晚超预算，建议优先 7/18/25」；
- 等级相同按「单源红外 > 双源 > 框面积 > 时间」排序；
- `q_pair=degraded` 的候选一律封顶「待确认」，不允许出现「高」；
- 同一告警被复核两次，以最后一次为准，历史两条都留。

## 3. 数据与接口

### 3.1 规则表（实现即契约）

| # | 条件 | 等级 |
|---|---|---|
| R0 | `q_pair=reject` | 不生成告警 |
| R1 | `q_pair=degraded` | 结果上限 = 待确认 |
| R2 | `vi ∧ ir ∧ IoU(box_vi, box_ir) ≥ 0.5` | 高 |
| R3 | `vi ∧ ir ∧ (IoU < 0.5 ∨ 缺框)` | 中 |
| R4 | 单源 ∧ `derived.fused` | 中 |
| R5 | 单源 ∧ `¬derived.fused` | 待确认 |
| R6 | `vlm=confirm` 或人工复核 `confirm` | 在 R2–R5 结果上升一档，最高「高」，受 R1 约束 |
| R7 | `vlm=deny` | 在 R2–R5 结果上降一档，最低「正常」 |

**求值顺序（实现契约）**

1. R0 先过门：`q_pair=reject` 直接不生成告警。
2. R2–R5 从上往下取第一条命中，得到基础等级（`derived` 只影响 R4/R5）。
3. R6/R7 在基础等级上加减一档；`confirm` 与 `deny` 互斥，中性状态（`not_run`/`unknown`/`unclear`/`skipped_budget`）不改等级。
4. R1 最后应用：`q_pair=degraded` 时最终等级最高「待确认」；与 R6 加成冲突时取更低者。
5. 缺框按 R3 处理——**不允许假设对齐**。没有坐标就没有证据，宁可判中危。
6. `rule` 字段记录最终生效的规则；`reason_codes` 保留全部命中的中间码。

### 3.2 实体

| 对象 | 字段 |
|---|---|
| `alarm` | `id`、`level`(high/mid/pending/normal)、`candidate_ids[]`、`evidence_ids[]`、`reason_codes[]`、`rank` |
| `review` | `id`、`alarm_id`、`verdict`(confirm/reject/note)、`note`、`reviewer`、`created_at` |
| `report` | `version`、`batch_id`、`counts{}`、`queue[]`、`anomalies[]`、`manifest_ref` |

### 3.3 接口

```
POST /api/v1/batches/{id}/grade      -> {counts, queue}
GET  /api/v1/batches/{id}/report     -> report.json
POST /api/v1/alarms/{id}/review      -> {report_version, level_after}
GET  /api/v1/batches/{id}/evidence/{evidence_id}  -> 图片（白名单目录内）
```

错误码：`candidate_not_found` 404、`invalid_verdict` 422、`report_render_failed` 500（同时返回 JSON 降级体）。

离线批处理入口（无 VLM 模式，供真实批次与复算）：

```
python -m nightlens.pipeline --pairs pairs.jsonl --candidates candidates.jsonl \
  --out <dir> [--batch-id ID] [--budget 20]
```

读候选 → 按独立源裁剪并落 `evidence/`（内容寻址）→ `grade()` → `rank()` →
`report.json` + `report.md`；退出码 0/1/2（成功/输入非法/缺文件）。不读网络、不调 VLM。

### 3.4 外部服务

无。纯本地计算与模板渲染。`derived` 断言在 `grade()` 入口执行：传入 `derived.fused=true` 且 `n_independent=0` 的候选直接抛 `DerivedCandidateError`。

## 4. 验收标准

- Given 一个双源候选且两框 IoU ≥ 0.5，When 定级（VLM 未运行），Then `high`（R2），**不依赖大模型**。
- Given 一个双源候选但两框 IoU = 0.25，When 定级，Then `mid`（R3）。
- Given 一个双源候选但缺框坐标，When 定级，Then `mid`（R3），且不得假设对齐。
- Given 一个单源（仅红外）候选 + VLM 确认，When 定级，Then `mid`（R5 + R6），**单源不得越级到「高」**。
- Given 一个单源候选 + 派生命中 + 未复核，When 定级，Then `mid`（R4）。
- Given 一个单源候选 + 无派生命中 + 未复核，When 定级，Then `pending`（R5）。
- Given `q_pair=degraded` 且双源命中 + 确认，When 定级，Then 结果被压到 `pending`，理由含 `quality_degraded`。
- Given VLM 明确否认，When 定级，Then 在原等级上降一级，且 `reasons` 保留否认证据。
- Given 25 条高风险、预算 20，When 排序，Then 全部 25 条入队，并输出超预算提示与优先建议。
- Given 一条 `pending` 被驳回，When 回写，Then 生成 `report_v2`，`v1` 仍可读，原结论字段不被覆盖。
- 异常：`verdict` 不在枚举内 → 422 `invalid_verdict`，不写库。
- 一致性：同一候选表跑两次定级，`level` 与 `rank` 完全一致（规则无随机性）。

## 5. 技术决策与风险

- 决策：D-006（`derived` 不参与定级，R4 是唯一例外且只升到「中」）。
- 决策：**D-018**——定级只用检测证据，VLM 只做一档加减。理由与后果见 `DECISIONS.md`。
- 决策：双源「重合」用 IoU ≥ 0.5，不用分数比。理由：VI 与 IR 的置信度分布不同（002 已论证不可比），比分数是拍脑袋；框重合是几何事实，可直接解释。
- 决策：不给 0–1 风险分。理由：分数无法被反驳，值班员只能说「我不信」；等级 + 理由才能被逐条质疑。
- 风险：规则表是经验值，没有数据支撑。P0 先用，W4 校准后用混淆矩阵复核，改表必须同步改本文档。
- 风险：`reasons[]` 的措辞质量直接决定简报可读性；P0 用固定句式，不做自由生成。
- 未验证假设：20 条预算是否合适；由 5 人试用测「完成复核耗时」关闭。

## 6. 实施计划

1. `grade()` + 断言 + 8 条规则单测（每条一个构造用例）。
2. `rank()` + 预算与超预算提示。
3. 模板 `report.md` / `report.json` + 渲染失败降级。
4. `reviews` 追加写 + 重算 + 版本号。
5. 端到端：10 组图 → 简报，人工走一遍复核。

**完成定义**：第 4 节全部通过；用 10 组真实样本产出一份简报，`check.sh` 退出 0。

## 7. 验收证据

### 7.1 命令

```
.venv/bin/pytest -q tests/test_pipeline.py tests/test_store.py tests/test_api.py
.venv/bin/pytest -q tests/test_pipeline_report.py tests/test_review.py
.venv/bin/python -m nightlens.pipeline \
  --pairs /tmp/nightlens-llvip10/out-final-night/pairs.jsonl \
  --candidates /tmp/nightlens-llvip10/candidates-yolox/candidates.jsonl \
  --out /tmp/nightlens-llvip10/report-yolox --budget 20
bash scripts/check.sh
```

### 7.2 结果

```
pipeline/store/api: 49 passed（合成 2 组配对 + 1 组缺路）
  VLM confirm → 两候选均为 high，rank 入队 2 条
  report counts.high=2，anomalies=[missing_vi]
pipeline_report: 8 passed（真实候选契约、拒绝对不出告警、缺候选/坏 JSON、
  缺配对 anomaly、预算下 counts 不丢、CLI、确定性）
review: 9 passed；复核生成 report_v2，v1 保留
check.sh: tests 310 passed，ruff 0，mypy 0，web 11；model-load 因 S-001 跳过
真实 10 组（night 档 + 真实 YOLOX 候选，无 VLM）— **旧规则 R2/R4（2026-12-07）**:
  exit=0，counts high=0 / mid=31 / pending=19 / normal=0，队列 20（budget=20）
  anomalies=[llvip_190302: misaligned]，negative_evidence=0，manifest_ref=in-20261207T035130572206Z
  ↑ 这份数字证明旧规则下「关掉 VLM 就没有高危」，是 D-018 的事实依据

真实 10 组（同一批候选，无 VLM）— **D-018 新规则（2026-12-08，Windows 演示机）**:
  counts {"high": 6, "mid": 25, "pending": 19, "normal": 0}
  双源 9 条 IoU: min 0.7114 / p25 0.7805 / median 0.8028 / p75 0.8528 / max 0.9065
    9/9 ≥ 0.5 阈值 → R2 命中；其中 3 条在 llvip_190302（q_pair=degraded）被 R1 封顶 pending
  6 条 high 来自 5 个 clip：190001×2 / 190152 / 190202 / 190252 / 190452
  预算 20 → 队列 = 6 高 + 14 中，另有 11 中 + 19 待确认被推迟
  简报明示：report.json `deferred_count=30`；report.md「复核队列：20 条（预算 20）」「推迟：30 条」
  负向验证：阈值 0.5 未调整；若当时把 0.5 当拍脑袋改掉，就会得到错误的结论
  evidence/ 59 张（41 单源 + 9 双源 × 2），report.json/report.md 双文件
  连跑两次 report.json sha256 均为 37f7ce0d…，report.md 均为 333215b4…，证据目录逐字节一致
```

Mac CPU 只做跑通；等级分布是未校准阈值的实验输出，不作为效果结论。

### 7.3 未完成与已知限制

- 校准未做，等级分布不能作为效果结论。
- 真实 10 组自动链路已跑通（无 VLM）；人工复核与 VLM 复核未做，等 S-002 与演示机。
- 证据寻址（白名单目录 + 路径穿越防护）已实现；`GET /api/v1/batches/{id}/evidence/{evidence_id}` 已接 FastAPI 并有 200/404/穿越用例。
- `POST /grade`、`GET /report`、`POST /review` 已接 FastAPI，批次状态用 SQLite（D-005）；重复 `grade` 确定性一致，复核按最后一次结论重算并保留旧版本。服务入口强制 loopback（`127.0.0.1`/`::1`/`localhost`），前端页面未接真实批次。
- 离线批处理入口尚无 HTTP 侧版本；真实批次通过 `python -m nightlens.pipeline` 生成，未写入 SQLite。

### 7.4 分任务证据

| 任务 | 命令 | 结果 |
|---|---|---|
| 10 `grade()` + 断言（D-018） | `.venv/bin/pytest -q tests/test_grade.py` | **22 passed**；覆盖 IoU=0.5 边界、缺框不假设对齐、单源不得越级、无 VLM 必出高危、`degraded` 封顶优先于确认加成；红：`ImportError: cannot import name 'iou'` |
| 10 全量门禁 | `bash scripts/check.sh` | tests 48 passed，ruff 0，mypy 0；`model-load` 因 S-001 未跑跳过 |
| 11 `rank()` + 预算 | `.venv/bin/pytest -q tests/test_rank.py` | 10 passed；红：`ModuleNotFoundError: No module named 'nightlens.rank'` |
| 11 全量门禁 | `bash scripts/check.sh` | tests 58 passed，ruff 0，mypy 0 |
| 12 模板简报 + 降级 | `.venv/bin/pytest -q tests/test_report.py` | 10 passed；红：`ModuleNotFoundError: No module named 'nightlens.report'` |
| 12 全量门禁 | `bash scripts/check.sh` | tests 66 passed，ruff 0，mypy 0；`model-load` 因 S-001 未跑跳过 |
| 13 `reviews` 回写 + 版本号 | `.venv/bin/pytest -q tests/test_review.py` | 9 passed；红：`ModuleNotFoundError: No module named 'nightlens.review'` |
| 13 全量门禁 | `bash scripts/check.sh` | tests 75 passed，ruff 0，mypy 0；`model-load` 因 S-001 未跑跳过 |
| NL-12 证据寻址 + 白名单 | `.venv/bin/pytest -q tests/test_evidence.py` | 13 passed；红：`ImportError: cannot import name 'save_crop'` |
| NL-12 证据 HTTP 路由 | `.venv/bin/pytest -q tests/test_api.py` | 6 passed；红：`ModuleNotFoundError: No module named 'nightlens.api'`；200 PNG、未知批次/id 404、`..%2F` 不泄露 |
| NL-13 三种降级演示 | `.venv/bin/pytest -q tests/test_degradation.py` | 4 passed；关 VLM、关融合、截断尾行续跑各一条，合成数据 |
| NL-13 全量门禁 | `bash scripts/check.sh` | tests 175 passed，ruff 0，mypy 0；`model-load` 因 S-001 未跑跳过 |
| 接口层 定级/报告/复核 | `.venv/bin/pytest -q tests/test_store.py tests/test_api.py` | store 8 passed + API 12 passed；红：`ModuleNotFoundError: No module named 'nightlens.store'`，脏候选路由红为 `DerivedCandidateError`；新增 422 `invalid_candidate` |
| 接口层 全量门禁 | `bash scripts/check.sh` | tests 190 passed，ruff 0，mypy 0；`model-load` 因 S-001 未跑跳过 |
| 接口层 loopback 入口 | `.venv/bin/pytest -q tests/test_api.py` | 15 passed；红：`NameError: validate_host`；非回环地址在启动前返回 2，不建 state.db |
| 接口层 全量门禁 | `bash scripts/check.sh` | tests 193 passed，ruff 0，mypy 0；`model-load` 因 S-001 未跑跳过 |
| NL-12 全量门禁 | `bash scripts/check.sh` | tests 128 passed，ruff 0，mypy 0；`model-load` 因 S-001 未跑跳过 |
| 切片间胶水 + 合成端到端 | `.venv/bin/pytest -q tests/test_pipeline.py` | 7 passed；红：`ModuleNotFoundError: No module named 'nightlens.pipeline'` |
| 胶水全量门禁 | `bash scripts/check.sh` | tests 146 passed，ruff 0，mypy 0；`model-load` 因 S-001 未跑跳过 |
| 14 批处理入口（无 VLM） | `.venv/bin/pytest -q tests/test_pipeline_report.py` | 9 passed；红：`ImportError: cannot import name 'run_report'`；候选契约/拒绝对/缺配对/坏 JSON/预算 counts/确定性/CLI/真实形状 deferred=30 |
| 14 真实 10 组简报 | `.venv/bin/python -m nightlens.pipeline --pairs .../out-final-night/pairs.jsonl --candidates .../candidates-yolox/candidates.jsonl --out .../report-yolox --budget 20` | exit 0；mid 31 / pending 19，队列 20，anomaly `llvip_190302: misaligned`，evidence 59，report 双文件；两次 hash 一致 |
| 14 全量门禁 | `bash scripts/check.sh` | tests 310 passed，ruff 0，mypy 0，web 11；`model-load` 因 S-001 跳过 |

| 14b 复核预算简报明示（#34） | `.venv/bin/pytest -q tests/test_report.py tests/test_pipeline_report.py tests/test_store.py`<br>`node --test tests/web/logic.test.js` | report 10 passed / pipeline_report 9 passed / store 14 passed / web 15 passed；真实形状（高 6 / 中 25 / 待确认 19，预算 20）→ 队列 20、`deferred_count=30`、report.md「推迟：30 条」、简报页「另有 30 条因复核预算推迟（预算 20 条）」 |
| 14b 全量门禁 | `bash scripts/check.sh` | tests 340 passed，ruff 0，mypy 0，web 15 passed，`model-load` ok（`sha256:2012ccfe1005e9a4`） |

| 10b 双源 IoU 只读统计 | `.venv/bin/pytest -q tests/test_analysis.py` | 5 passed；`nightlens/analysis.py` + `scripts/iou_report.py`；只统计双源，单源与派生不参与，缺框报 `TypeError`/`ValueError` 且带 candidate_id |