# 004 VLM 框内复核

- 状态：**进行中**（NL-06 完成；NL-07 **已退出定级关键路径**——D-018 后 VLM 只做 R6/R7 一档加减，S-002 不再是 P0 阻塞）
- 需求映射：`NL-06` / `NL-07`（裁剪 + 一票结论）
- 依赖：002（候选）、S-002（夜间判别力）
- 本切片不引入的新对象：无

## 1. 问题、目标、范围

**问题**：检测器只能说「这里有个框」，说不出「框里是不是人」。夜间最常见的情况恰恰是「红外有热源、可见光全黑」，没有第二意见时会大量误报。

**目标**：对指定候选裁剪、放大、送 VLM，拿回「人 / 车 / 动物或热源 / 看不清」一票，写进候选的 `vlm` 字段。

**范围内**

- 裁剪：1.5 倍边距，VI 与 IR 各一张，放大到模型输入尺寸
- 只处理：置信度处于中间区间的候选 + 全部单源候选；每批上限 30
- 固定问句，四选一，必须含「看不清」
- 输出 `label` / `confidence` / `desc` / `evidence_id`

**非目标**

| 不做 | 原因与去向 |
|---|---|
| 让 VLM 输出坐标、分数、等级 | 边界，`Workflow 5.5` 第 2 条 |
| 整图推理 | 成本高且不准，只给裁剪图 |
| 高置信度目标也复核 | 省算力；高置信度本来就不进复核队列 |
| 用 VLM 结论替代人工复核 | 它是一票，不是决定 |

## 2. 用户场景与行为

### 2.1 权限

同 002：本机、无账号。VLM 服务只监听 `127.0.0.1`。

### 2.2 状态

- **空**：没有需要复核的候选 → 跳过，不启动模型。
- **加载**：首次调用前加载模型，超过 60 s 报 `vlm_load_timeout`。
- **失败**：单条超时 10 s → 该候选 `vlm=unknown`，继续下一条；全挂 → 全部 `unknown`，等级封顶「待确认」。
- **降级**：`--no-vlm` 开关，候选 `vlm=not_run`，链路不中断。

### 2.3 边界

- 每批上限 30 条，超出部分标 `vlm=skipped_budget`；
- 裁剪框越界时贴边截取，不补黑边；
- 单张图重复调用走缓存（按 `crop_sha256`），同一批次不重复推理；
- 模型版本与量化方式写进 `evidence.tool_ver`。

## 3. 数据与接口

### 3.1 契约

```json
{
  "tool": "verify",
  "in": {
    "crop": "data/runs/.../crops/C07-1_ir.png",
    "q": "这张夜间图像里是什么？从 人 / 车 / 动物或热源 / 看不清 中选一个，不确定就选看不清。"
  },
  "out": {
    "label": "person",
    "confidence": "medium",
    "desc": "站立人形，位于围栏边",
    "evidence_id": "E07-3"
  }
}
```

约束：`label` 只能是四个枚举值之一，解析失败一律归 `unclear`，不抛异常。

### 3.2 外部服务

| 服务 | 版本 | 调用方式 |
|---|---|---|
| Qwen2.5-VL-3B-Instruct | 固定 commit + 权重 sha256 | 显存 ≥ 12 GB：进程内 bf16；8 GB：Ollama q4 HTTP |
| 备用 | 云端 API | 仅开发期调试，演示路径禁用（断网要求） |

## 4. 验收标准

- Given 一个中间区间候选，When 复核，Then 返回四选一结果并写入 `vlm`，`evidence_id` 可点回裁剪图。
- Given 问句被改成诱导式（「是否为行人？」），When 跑测试，Then 断言失败（问句常量不在允许集合）。
- Given 模型返回非枚举文本，When 解析，Then 归 `unclear`，日志记原文。
- Given 30 条候选、上限 30，When 超过上限，Then 第 31 条起 `skipped_budget`。
- Given `--no-vlm`，When 跑全流程，Then 全部 `not_run`，定级走 R3/R6，不报错。
- 权限/安全：VLM 服务不对外监听，请求体不含原图之外的元数据。
- 性能：单条 ≤ 2 s（**未验证**，以 S-002 实测为准）。

## 5. 技术决策与风险

- 决策：S-002 不通过则本切片降级为「只输出描述」，`vlm` 恒为 `unknown`，不参与 R2/R4。
- 风险：模型对夜间小图系统性偏「确认」，会放大误报。缓解：只当一票 + 上限 30 + 手工抽样 30 条核对。
- 风险：显存与融合争抢，表现为随机 OOM。按 8 GB / 12 GB 两套加载方式分支，不在 8 GB 上硬跑 bf16。
- 未验证假设：四选一在红外裁剪图上可用；由 S-002 关闭。

## 6. 实施计划

1. 裁剪 + `evidence_id` + 缓存键。
2. `verify()` 封装 + 问句常量 + 解析兜底。
3. 两条加载路径（transformers / Ollama），按显存选择。
4. 接入 003 的 `grade()`，跑通 R2–R7。
5. `--no-vlm` 回归。

**完成定义**：S-002 通过；第 4 节全部通过；至少 30 条抽样核对结果写进第 7 节。

## 7. 验收证据

### 7.1 命令

```
（待填）
```

### 7.2 结果

```
（待填：未知率、确认精度、单条耗时、抽样 30 条的对错分布）
```

### 7.3 未完成与已知限制

- S-002 未跑；裁剪、`evidence_id`、缓存键、`verify()` 封装、Ollama 路径已完成。
- **D-018 之后本切片的定位变了**：VLM 不参与决定「高」，只做 R6/R7 一档加减。因此 S-002 不通过也不会让高危队列为空，只会让理由少一句描述。不要再把 VLM 接回 R2–R5。
- transformers 进程内路径未接（需 S-001 演示机与本地权重），真实模型调用与 10 s 超时均未验证。
- `--no-vlm` 已在函数层回归；001 `batch` 与 002 `candidates` CLI 已可用，但 004 尚无独立 CLI，端到端编排未定；30 条人工抽样未做（S-002）。

### 7.4 分任务证据

| 任务 | 命令 | 结果 |
|---|---|---|
| 15 裁剪 + `evidence_id` + 缓存键 | `.venv/bin/pytest -q tests/test_crop.py` | 9 passed；红：`ModuleNotFoundError: No module named 'nightlens.crop'` |
| 15 全量门禁 | `bash scripts/check.sh` | tests 84 passed，ruff 0，mypy 0；`model-load` 因 S-001 未跑跳过 |
| 16 `verify()` + 问句 + 解析兜底 | `.venv/bin/pytest -q tests/test_verify.py` | 11 passed；红：`ModuleNotFoundError: No module named 'nightlens.verify'` |
| 16 全量门禁 | `bash scripts/check.sh` | tests 95 passed，ruff 0，mypy 0；`model-load` 因 S-001 未跑跳过 |
| 17 后端选择 + Ollama + 定级接入 | `.venv/bin/pytest -q tests/test_vlm.py` | 14 passed；红：`ModuleNotFoundError: No module named 'nightlens.vlm'` |
| 17 全量门禁 | `bash scripts/check.sh` | tests 109 passed，ruff 0，mypy 0；`model-load` 因 S-001 未跑跳过 |
| 18 `--no-vlm` 回归 | `.venv/bin/pytest -q tests/test_vlm_stage.py` | 6 passed；红：`ImportError: cannot import name 'run_vlm_stage'` |
| 18 全量门禁 | `bash scripts/check.sh` | tests 115 passed，ruff 0，mypy 0；`model-load` 因 S-001 未跑跳过 |

