# 006 任务队列、worker 与工具契约

- 状态：完成
- 需求映射：`NL-13`（续跑）、`NL-14`（工作台依赖的任务状态）
- 依赖：D-005（单进程 worker + 线程池 + SQLite）、D-009（uv）
- 本切片不引入的新对象：无（`job` / `job_item` 在此新建）

## 1. 问题、目标、范围

**问题**：现在 `nightlens.batch` 是同步阻塞的一次性脚本。中途 kill 只能靠 `pairs.jsonl` 半行恢复，无法知道「这批跑到哪个节点、哪几条失败、还要多久」；前端也没有任务可列。

**目标**：把批次执行变成可查询、可续跑、可重试的任务：一个 job 有状态和进度，每个 `(clip, node)` 是独立 `job_item`；worker 崩溃重启后从 pending/可重试项继续。

**范围内**

- `jobs` / `job_items` SQLite 状态表（WAL，单 worker 写）
- 任务状态机与进度聚合
- worker 循环：claim → 执行工具 → 记录结果 → finalize
- 失败重试（默认 2 次）与「单条失败不拖垮整批」
- 工具注册表与统一 `ToolResult` 契约；先接 `check_pair`
- 任务 API：创建、列表、详情、条目、触发执行

**非目标**

| 不做 | 原因与去向 |
|---|---|
| Celery / Redis / 多进程 | D-005，单卡串行 |
| 真实融合/检测工具 | 依赖 S-001，工具缺位时明确 `tool_unavailable`，不假装成功 |
| SSE / WebSocket | P0 用轮询；SSE 留到 UI 需要时 |
| 上传接口 | 现有 `/api/upload` 迁移在 NL-14 后 |
| 任务取消/优先级 | P1 |

## 2. 用户场景与行为

### 2.1 权限

| 操作 | 只读 | 复核人 | 维护者 |
|---|---|---|---|
| 看任务/进度 | 允许 | 允许 | 允许 |
| 建任务、触发执行 | 拒绝 | 允许 | 允许 |
| 改重试上限 | 拒绝 | 拒绝 | 允许 |

### 2.2 状态

**job**：`queued → running → done | partial | failed`

- `done`：所有 item 为 `ok/degraded/skipped`；
- `partial`：至少一条 `failed`，且至少一条非 `failed`；
- `failed`：全部 item `failed`，或 job 没有任何 item；
- 进程崩溃时停留在 `running` 的 job，worker 启动先改回 `queued`。

**job_item**：`pending → ok | degraded | skipped | failed`

- `pending`：尚未执行；
- `ok`：工具成功；
- `degraded`：工具成功但有质量/降级原因；
- `skipped`：业务上主动跳过（如质检 `reject`）；
- `failed`：工具异常或显式失败，`error` 必填。

### 2.3 边界

- 单 job 建议 30–60 个片段；不做无限扩展；
- 同一 item 最多执行 `max_attempts` 次（默认 2），之后保持 `failed`；
- worker 崩溃可能造成「已执行未记录」→ item 仍是 `pending`，下次重跑；工具必须幂等；
- 空目录或没有可用配对 → 建任务失败，返回 `no_pairs`，不生成空 job；
- 工具缺失不静默：item 记 `failed` + `tool_unavailable`，job 可继续跑其他项。

## 3. 数据与接口

### 3.1 实体

| 对象 | 字段 |
|---|---|
| `job` | `job_id`、`batch_id`、`input_dir`、`config`、`status`、`created_at`、`started_at`、`finished_at` |
| `job_item` | `item_id`、`job_id`、`clip_id`、`node`、`payload`、`status`、`attempt`、`error`、`evidence_ids[]` |

`config` 持久化 `max_attempts`；`POST /run` 从 job 配置读取重试上限。

### 3.2 接口

```
POST /api/v1/jobs                -> {job_id, status, items}
GET  /api/v1/jobs                -> [job + progress]
GET  /api/v1/jobs/{id}           -> job + counts + progress
GET  /api/v1/jobs/{id}/items     -> [job_item]
POST /api/v1/jobs/{id}/run       -> 同步跑一轮（演示/测试用）
```

创建体：

```jsonc
{"batch_id": "B1", "input_dir": "/data/night", "nodes": ["check_pair"],
 "max_attempts": 2, "config": {}}
```

`items` 由 `scan_pairs(input_dir)` 派生：每个配对 × 每个节点一条；payload 存相对文件名 `{"vi": "...", "ir": "..."}`。同一请求内重复节点去重，顺序稳定。

错误码：`batch_not_found` 404、`job_not_found` 404、`no_pairs` 422、`invalid_node` 422、`job_busy` 409。

### 3.3 工具契约

```python
@dataclass(frozen=True)
class ToolResult:
    status: Literal["ok", "degraded", "skipped", "failed"]
    evidence_ids: tuple[str, ...] = ()
    error: str | None = None

Tool = Callable[[ItemContext], ToolResult]
```

- 工具接收 `ItemContext(job, item, config)`，只读；
- 抛异常由 worker 转成 `failed` + `"{ExcType}: {msg}"`，不中断整批；
- `evidence_ids` 只记录已内容寻址的证据；
- 默认注册表先提供 `check_pair`；其他节点缺失时明确报错。

## 4. 验收标准

- Given 3 条 item、工具全部成功，When 跑 job，Then `done`，每条 `attempt=1`，progress=100%。
- Given 1 条工具抛异常、其余成功，When 跑 job，Then 该条重试到上限后 `failed`，其余 `ok`，job `partial`。
- Given 所有 item 失败，When 跑 job，Then job `failed`。
- Given 工具返回 `skipped/degraded`，When 跑 job，Then job 仍为 `done`，计数正确。
- Given job 停留在 `running` 且有 pending item，When worker 重启，Then 先回 `queued` 并只重跑 pending。
- Given 某节点未注册，When 跑 job，Then item `failed`、`error` 含 `tool_unavailable`，不静默成功。
- Given 空目录，When 建 job，Then 422 `no_pairs`，不落库。
- 一致性：同一 job 的 item 顺序稳定；重复查询不改变状态。

## 5. 技术决策与风险

- 决策：沿用 D-005；SQLite 开 WAL，只有 worker 写。
- 决策：item 不设 `running` 状态；claim 时递增 `attempt`，执行完再落结果。崩溃后重跑，要求工具幂等。
- 风险：真实工具耗时长时，轮询看到的是「pending 但 attempt 已加」，需要 UI 文案说明「执行中/可能已执行」。
- 未验证假设：默认重试 2 次是否合适；等真实模型超时数据后再调。

## 6. 实施计划

1. `JobStore`：建表、创建/查询、claim/finish、finalize、恢复。
2. `worker`：注册表、执行循环、异常与重试、进度。
3. `check_pair` 工具接入。
4. 任务 API + 测试。
5. 崩溃重启与部分失败端到端。

**完成定义**：第 4 节全部通过，`check.sh` 退出 0。

## 7. 验收证据

### 7.1 命令

```bash
.venv/bin/pytest -q tests/test_jobs.py tests/test_worker.py tests/test_jobs_api.py
bash scripts/check.sh
```

### 7.2 结果

- `tests/test_jobs.py`：10 passed。覆盖建表/读取/列表、空任务拒绝、claim 即 `attempt+1`、失败重试到上限、`done/partial/failed` 聚合、`skipped/degraded` 计数、进度 50%/100%、证据 id 往返、`recover()` 只重置 running。
- `tests/test_worker.py`：12 passed。覆盖全成功 `done`、flaky 第二次成功、异常条目部分失败、全失败、未注册节点 `tool_unavailable`、异常转 `"{ExcType}: {msg}"`、`job_busy`、崩溃恢复只重跑 pending、`check_pair` 相对路径与缺文件。
- `tests/test_jobs_api.py`：8 passed。覆盖建任务、列表/详情/条目、`batch_not_found`、空目录 `no_pairs` 不落库、`invalid_node`、同步跑 `done/progress=100`、缺文件 `failed`、`job_busy` 409、未知 job 404、条目顺序稳定。
- 红：实现前 `ModuleNotFoundError: No module named 'nightlens.jobs'`；API 用例红在 job 路由 404。
- 全量门禁：`bash scripts/check.sh` → `242 passed`，ruff 0，mypy 0，web 10 passed，`model-load` 跳过，退出 0。
- API 入口：`nightlens.api.main` 启动时创建 `JobStore` 并调用 `Worker.start()`，崩溃遗留的 running job 先回 queued；工作台任务列表每 2 s 轮询 jobs。

### 7.3 未完成与已知限制

- 默认注册表只有 `check_pair`；融合/检测节点未注册时按契约落 `tool_unavailable`，等 S-001 工具接入。
- 工作台已提供 `/job/{id}` 逐条 item 视图（状态/尝试/错误）；真实工具耗时下的「pending 且 attempt 已加」文案仍未在页面突出，接口已返回 attempt。
- 并发只按单 worker 设计；`job_busy` 只挡住顺序重入，不做跨进程锁。
- 真实工具耗时下的「pending 且 attempt 已加」文案尚未在页面突出；接口已返回 attempt。
