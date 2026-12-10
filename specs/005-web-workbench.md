# 005 Web 工作台

- 状态：**进行中**（自动化验收通过；真实 10 组批次已入 SQLite 并经 API 复核；人工视觉清单待签字）
- 需求映射：`NL-14`（四页闭环）；引用 `NL-10`、`NL-11`、`NL-12` 的产物
- 依赖：003（实体与已定型接口）、D-004、D-007、D-011
- 本切片新增对象：`evidence.kind` 分组（仅响应字段，不改表）

## 1. 问题、目标、范围

**问题**：现在整条链路只有命令行。复核员拿到 `report.json` 只能看等级和理由，看不到框、看不到图，`20 条复核预算` 这件事在界面上不存在。评委也无法验证「每条告警可点回原图和框」——这是作品的验收条款，不是加分项。

**目标**：四页工作台，从批次列表走到复核记录，一次完整复核不需要碰命令行；页面与接口同源，零构建步骤。

**范围内**

- 四个页面：任务列表、批次简报、告警详情、复核记录；任务列表可下钻到任务详情页（逐条 item）
- 三个补口接口（见 3.3），以及候选证据按 `vi / ir / crop` 分组
- 空态、加载态、失败态、三种降级态（关融合、关 VLM、超预算）
- 前端展示逻辑做成纯函数，用 `node --test` 覆盖

**非目标**

| 不做 | 原因与去向 |
|---|---|
| 登录、多用户、角色权限 | P0 是单机单操作员；`NL-15` 若要求手机端再谈鉴权 |
| 前端直接读 SQLite 或文件系统 | 会绕过 `NL-12` 白名单与穿越防护；只允许走 HTTP |
| 实时推送（SSE / WebSocket） | 单批次 3 分钟内跑完，手动刷新足够；免得引入连接状态机 |
| 移动端自适应布局 | `NL-15` 走 Android，Web 只保证 1280 宽以上可用 |
| 上传页与进度条 | 批次由 CLI 产出，接口契约里没有上传；`D-008` |
| VLM 追问对话框 | `NL-16`，P1，且依赖证据包结构稳定 |
| 图表、趋势、地图 | 没有时间序列数据，画出来就是装饰 |

## 2. 用户场景与行为

### 2.1 权限

与 003 一致：只监听 `127.0.0.1` / `localhost`，无账号。前端不做权限判断，越权一律由后端 404 兜住（不泄露批次是否存在）。

### 2.2 四页与流程

```
/                         任务列表：批次、时间、各级数量、最新报告版本
  ├→ /job/{job_id}        任务详情：状态、进度、逐条 item 的状态/尝试/错误
  └→ /batch/{batch_id}     简报：五级计数、按 rank 的队列、超预算提示、导出
       └→ /alarm/{alarm_id}  详情：VI / IR / 裁剪三图 + 框 + 理由 + VLM 一票 + 确认/驳回
            └→ /batch/{id}/reviews  复核记录：时间线 + 报告版本变化
```

- 页面切换用 History API，刷新后直达同一页（不依赖前端内存状态）。
- 任务列表页每 2 s 轮询 `GET /api/v1/jobs` 更新进度；`document.hidden` 时暂停，失败保留上次表格并显示错误条。
- 每条理由必须显示规则编号（`R1`…`R7`）与原始字段名，禁止只写「综合判断」。
- 框用 `<canvas>` 叠加在图上，坐标取自接口返回的 `support.vi.box` / `support.ir.box`，**前端不做任何换算**（原图即坐标系）。

### 2.3 状态

| 状态 | 表现 |
|---|---|
| 空（无批次） | 列表页显示「还没有批次」+ 一条可复制的 CLI 命令，不白屏 |
| 空（批次未定级） | 简报页显示「未定级」+ 触发 `POST /grade` 的按钮 |
| 加载 | 列表与简报用骨架屏；详情页图片用 `loading` 占位，不阻塞理由渲染 |
| 失败 | 接口 4xx/5xx → 页面顶部一条可关闭的错误条，保留已有内容；禁止 `alert()` |
| 超预算 | 队列照常全量显示，第 `budget+1` 条起加「超预算」标记，顶部显示 `suggestion` |
| 关融合 | 详情页只显示 VI / IR 两图，不留第三格 |
| 关 VLM | `vlm=not_run` 显示「未运行」，`unknown` 显示「看不清」，`skipped_budget` 显示「超出复核预算」——三者不得混用同一文案 |
| 证据缺失 | 图片 404 → 占位块 + 「证据缺失（id 已记录）」，不阻塞复核 |

### 2.4 边界

- 复核提交后不整页刷新：局部更新按钮态 + 顶栏 `report_version` 从 N 变 N+1。
- 连续点击确认/驳回只允许一次在途请求，按钮置灰。
- 同一告警可重复复核，历史全部保留（003 已实现），页面按时间倒序。
- 图片只走 `/api/v1/batches/{id}/evidence/{evidence_id}`，`src` 里不得拼路径。

## 3. 数据与接口

### 3.1 前端可用的全部接口（白名单）

| 方法 | 路径 | 现有 |
|---|---|---|
| GET | `/api/v1/batches` | **本切片新增** |
| GET | `/api/v1/batches/{id}/alarms/{alarm_id}` | **本切片新增** |
| GET | `/api/v1/alarms/{alarm_id}` | **本切片新增**（详情页无批次上下文时用） |
| GET | `/api/v1/alarms/{alarm_id}/reviews` | **本切片新增** |
| GET | `/api/v1/batches/{id}/reviews` | **本切片新增**（复核记录页） |
| POST | `/api/v1/batches/{id}/grade?budget=20` | 已有 |
| GET | `/api/v1/batches/{id}/report?version=` | 已有；响应补 `versions` / 预算字段 |
| GET | `/api/v1/batches/{id}/report.md?version=` | **本切片新增**（导出链接） |
| POST | `/api/v1/alarms/{id}/review` | 已有 |
| GET | `/api/v1/batches/{id}/evidence/{evidence_id}` | 已有 |
| GET | `/api/v1/jobs` | 已有（006） |
| GET | `/api/v1/jobs/{job_id}` | 已有（006） |
| GET | `/api/v1/jobs/{job_id}/items` | 已有（006） |

### 3.2 契约

```jsonc
// GET /api/v1/batches
{"batches": [
  {"batch_id": "b-001", "created_at": "2026-12-07T10:00:00+08:00",
   "counts": {"high": 3, "mid": 5, "pending": 9, "normal": 8},
   "latest_version": 2, "graded": true}
]}

// GET /api/v1/batches/{id}/alarms/{alarm_id}
{"alarm": {"id": "AL-c07", "batch_id": "b-001", "level": "high", "rank": 1,
           "reason_codes": ["single_source_confirmed"], "candidate_ids": ["C07-1"]},
 "candidates": [
   {"candidate_id": "C07-1", "n_independent": 1, "derived": {"fused": false},
    "vlm": {"status": "not_run"},
    "support": {"vi": {"box": [312,208,356,301], "score": 0.71, "cls": "person"},
                "ir": null},
    "evidence": {"vi": "ev-8f21", "ir": null, "crop": "ev-1a9d"}}
 ]}

// GET /api/v1/alarms/{alarm_id}  -> 同一响应体（batch_id 由 alarm 给出）

// GET /api/v1/alarms/{alarm_id}/reviews
{"reviews": [{"id": "1", "alarm_id": "AL-c07", "verdict": "confirm",
              "note": "确认为人", "reviewer": "local",
              "created_at": "…", "report_version": 2}]}

// GET /api/v1/batches/{id}/report  -> 原 report.json，另加：
{"versions": [1, 2], "review_budget": 20,
 "over_budget": false, "suggestion": null}

// GET /api/v1/jobs/{job_id}
{"job_id": "J-1", "batch_id": "b-001", "input_dir": "/data/night",
 "status": "partial", "config": {"max_attempts": 2},
 "created_at": "…", "started_at": "…", "finished_at": "…",
 "progress": {"total": 4, "pending": 0, "ok": 3, "degraded": 0,
              "skipped": 0, "failed": 1, "completed": 4, "percent": 100},
 "counts": {"pending": 0, "ok": 3, "degraded": 0, "skipped": 0, "failed": 1}}

// GET /api/v1/jobs/{job_id}/items -> 条目顺序稳定
[{"item_id": "…", "job_id": "J-1", "clip_id": "c01", "node": "check_pair",
  "payload": {"vi": "c01_vi.png", "ir": "c01_ir.png"},
  "status": "failed", "attempt": 2, "error": "ValueError: …",
  "evidence_ids": []}]
```

约束：

- `support.vi|ir` 缺失时为 `null`，不是 `{}`；`evidence` 三个键固定存在，缺图时为 `null`。
- `evidence` 只放 id，URL 由前端拼 `batch_id + id`，前端不得持有路径。
- `counts` 的键与 003 一致；`level` 枚举与 `grade()` 一致（`high/mid/pending/normal`）。
- 排序稳定性：`batches` 按 `created_at` 倒序，同秒按 `batch_id` 倒序。
- 未定级批次：`graded=false`、`latest_version=null`、`counts` 全 0。
- `reason_codes` 是规则代码（如 `single_source_confirmed`），`R2–R7` 编号由前端映射；不在响应里重复存规则号。
- `vlm` 当前只返回 `{"status": ...}`；`label/confidence/desc/tool_ver` 等字段等 004 的 VLM 元数据进库后再补，页面不得伪造。

### 3.3 为什么必须先加这三个接口

- 没有 `GET /batches`，列表页只能扫目录或读 SQLite —— 两条都绕过契约。
- 没有候选详情，前端只能解析 `report.queue[].reason_codes` 反推框，必然猜错。
- 现有 `evidence_ids` 是扁平 `tuple`，前端无法知道哪个 id 是 VI、哪个是裁剪 —— 这是必须改的字段，改法只加字段不改表：`CandidateRecord` 增加 `evidence_meta: dict[str, str]`。
- 详情页要画框，还需要每个独立源的框坐标，因此同一张表再增加 `support_meta: dict[str, {box, score, cls}]`；缺省为 `{}`，旧库用 `ALTER TABLE ADD COLUMN` 迁移。
- 复核记录页需要按批次列出全部复核，因此额外提供 `GET /api/v1/batches/{id}/reviews`；详情页刷新无批次上下文，因此额外提供 `GET /api/v1/alarms/{alarm_id}`。

**明确拒绝**：给 evidence 路由加 `?kind=` 参数。id 是内容寻址的，加参数等于让前端猜语义；语义应由候选详情给出。

### 3.3.1 批次导入（CLI，不走上传接口）

003 的离线产物通过独立命令登记进 SQLite，不新增 HTTP 上传接口（D-008）：

```
python -m nightlens.import_batch \
  --pairs /tmp/nightlens-llvip10/out-final-night/pairs.jsonl \
  --candidates /tmp/nightlens-llvip10/candidates-yolox/candidates.jsonl \
  --evidence-dir /tmp/nightlens-llvip10/report-yolox/evidence \
  --state /tmp/nightlens-llvip10/state.db \
  --batch-id llvip-night-10 --budget 20
```

- 只登记已有候选与证据；证据文件缺失、图片缺失、候选 JSON 非法时退出 1，且不建半批；
- 批次已存在时退出 1（`batch_exists`），不覆盖既有复核；
- 写入 `CandidateRecord` 的 `support_meta`（框/分数/类别）与 `evidence_meta`（vi/ir），
  再调 `BatchStore.grade()` 生成 `v1` 简报；
- 服务启动时用同一批次号挂证据目录：
  `python -m nightlens.api --state ... --batch-root llvip-night-10=.../report-yolox/evidence`。

### 3.4 前端技术栈

静态文件放 `web/`，由 FastAPI 同源挂载（`/static`）与 SPA 壳（其余非 API 路径）：

```
web/index.html      # 四页共用一个壳，按 pathname 切视图
web/app.js          # 路由、fetch、渲染；只用 textContent，禁止 innerHTML
web/logic.js        # 纯函数：路由解析、级别文案/颜色、超预算判断、证据 URL、vlm 状态文案
web/style.css
tests/web/logic.test.js   # node --test
```

路由顺序：API 路由 → `/static` 挂载 → SPA 兜底。兜底对 `api/`、`static/` 前缀返回 JSON 404，确保静态壳不吞接口。

不引 npm、不引框架、不引构建。理由见 D-011。

## 4. 验收标准

- Given 库里没有任何批次，When 打开 `/`，Then 页面出现「还没有批次」与 CLI 示例，且控制台无报错。
- Given 一个 25 条高风险的批次、预算 20，When 打开简报页，Then 队列显示 25 行，第 21–25 行带「超预算」，顶部出现 `suggestion`。
- Given 一个告警，When 打开详情页，Then VI 与 IR 两张图都返回 200，canvas 上框的像素坐标与 `support.*.box` 数值逐一相等。
- Given 融合关闭（`derived.fused=false` 且无 fused 证据），When 打开详情页，Then 只有两格图，DOM 中不存在第三个 `<img>`。
- Given `vlm=not_run` / `unknown` / `skipped_budget` 三种候选，When 打开详情页，Then 三种文案互不相同，且不含「看不清」以外的猜测性描述。
- Given 点击「确认」，When 请求成功，Then 顶栏 `report_version` 由 N 变为 N+1，页面不刷新，复核记录页新增一条。
- Given 在途点击第二次「确认」，Then 第二次请求不发出（按钮 `disabled`）。
- Given 用 curl 直接发非法 `verdict`，Then 422 `invalid_verdict`，页面提示错误且不改变版本号。
- Given 证据 id 不存在，Then 图片位置显示「证据缺失」占位，理由与复核按钮仍可用。
- 一致性：同一批次连开两次，队列顺序完全一致（不依赖前端排序）。
- Given 一个 `partial` 任务含失败 item，When 打开 `/job/{id}`，Then 每条 item 显示状态、尝试次数与错误原文，失败项无需再查 API。
- Given 任务处于 `running`，When 停留在详情页，Then 每 2 s 更新进度与条目，`document.hidden` 时暂停；终态后停止轮询。
- Given 不存在的 `job_id`，Then 页面显示「任务不存在或任务队列未启用」，保留返回列表入口，不白屏。

页面级验收另附人工清单（第 7.4 节），由 D 同学在演示机上按顺序点一遍并签名。

## 5. 技术决策与风险

- **决策 D-011**：静态页面 + 原生 JS，无构建链，`node --test` 只测纯函数。拒绝 React/Vite——团队没有前端构建经验，demo 现场不需要热更新，多一条 `npm install` 就多一个断网失败点。
- **决策**：前端只认 3.2 的 7 个接口，任何新需求先改本文件。
- **风险**：`counts` 目前是 4 类而等级有 4 个；若 P1 增加「已确认」分类，需同步改 003 与本文件。
- **风险**：`StaticFiles` 挂载在 `/` 会与 `/api/v1` 抢占路由。顺序必须先注册 API 再挂静态，且 `check.sh` 要有一条「`/api/v1/...` 不被静态吞掉」的用例。
- **未验证假设**：「四页够用」。由 D 同学按 20 条真实队列走一遍计时关闭；若单条复核超过 40 秒，缺的是键盘快捷键，不是页面。
- **未验证假设**：1280×800 演示机分辨率下三图并排不挤；实测后再定是并排还是「VI/IR 切换」。默认并排。

## 6. 实施计划

1. `CandidateRecord.evidence_meta` + 证据分组；三条新接口 + 用例（含 404 / 空列表 / 排序稳定）。
2. 静态壳 + History 路由 + 空态/错误条；`/api/v1` 与静态路由共存用例。
3. 任务列表页 + 简报页（计数、队列、超预算、导出 MD/JSON 链接）。
4. 详情页（三图 + canvas 框 + 理由表 + VLM 文案三态）。
5. 复核提交 + 版本号局部刷新 + 复核记录页。
6. `logic.js` 纯函数 + `node --test`；`check.sh` 增加 `web` 步骤（无 node 时 skip 并打印原因）。

**完成定义**：第 4 节全部通过；`bash scripts/check.sh` 退出 0；人工清单 10 项全勾；演示机上用真实批次走通一次「打开 → 看简报 → 点开告警 → 确认 → 记录」。

## 7. 验收证据

### 7.1 命令

```bash
bash scripts/check.sh
node --test tests/web/logic.test.js
.venv/bin/pytest -q tests/test_import_batch.py
```

### 7.2 结果

- `bash scripts/check.sh`：`317 passed`，ruff 0，mypy 0，`web` 11 passed，`model-load` 因 S-001 跳过，退出 0。
- `tests/test_import_batch.py`：7 passed；红：`ModuleNotFoundError: No module named 'nightlens.import_batch'`。覆盖真实产物登记、API 读取、证据缺失不建半批、重复批次不覆盖、拒绝对不入库、缺文件退出 2、CLI。
- 真实 10 组导入：50 候选写入 SQLite（`llvip-night-10`），批次列表计数 mid 31 / pending 19，`versions=[1]`。
- 真实 API：简报队列 20 条；告警详情含 VI/IR 框与类别；VI 证据 76,552 B、IR 证据 112,415 B 均 200 `image/png`；确认一条后 `report_version=2`、该条 `mid → high`、计数 high 1 / mid 30。
- `tests/test_store.py`：批次列表/告警详情/复核历史用例通过；红：`AttributeError: 'BatchStore' object has no attribute 'list_batches'`。
- `tests/test_api.py`：`/batches`、`/batches/{id}/alarms/{id}`、`/alarms/{id}`、`/alarms/{id}/reviews`、`/batches/{id}/reviews`、`report.md` 通过；红：新路由 404 `Not Found`。
- 静态壳用例：`/`、`/batch/B1`、`/batch/B1/reviews`、`/alarm/AL-c1` 均 200 HTML；`/static/app.js` 200；`/api/v1/batches/B1/report` 仍返回 JSON 404；红：`web/ 静态壳必须存在`。
- 合成端到端：建批次 → 定级 → 证据图 200 → 四页 200 → 驳回返回 `v2/pending` → 记录页含该条；含恶意备注 `<img src=x onerror=…>` 按原文往返，不执行。
- `node --test tests/web/logic.test.js`：10 passed（路由解析、级别/理由/VLM/任务状态文案、预算边界、证据 URL 编码、时间格式）。
- 任务列表接 `GET /api/v1/jobs`：2 s 轮询、页面隐藏暂停；未配置 job store 时明确显示「任务队列未启用」，不伪造进度。
- 任务详情 `/job/{id}`：状态、进度、逐条 item 的片段/节点/尝试/证据/错误；运行中 2 s 轮询、终态停止；404 显示「任务不存在或任务队列未启用」。
- `node --test tests/web/logic.test.js`：11 passed（新增 `/job/:id` 路由与 item 状态文案）。
- 浏览器无头验证（Chrome `--headless=new`，1440×1200，真实 10 组 SQLite）：`/`、`/batch/llvip10`、`/alarm/AL-llvip_190001-1` 均渲染成功，计数/队列/证据图/复核表单可见；复核提交后页面显示 `v2`、high 1 / mid 30，`v1` 仍为 high 0 / mid 31。
- 无头验证发现并修复两个显示缺陷：`.error-bar` 的 `display:flex` 覆盖了 `[hidden]`，导致空错误条常驻；R2/R4/R7 文案把人工复核写成「VLM 确认/否认」，与「VLM 未运行」矛盾，改为中性的「已确认 / 尚未确认 / 已否认」。新增 `node --test` 用例锁住 `[hidden]` 规则与 R7 文案。
- `node --test tests/web/logic.test.js`：18 passed（含隐藏错误条 CSS 回归；复核判定中文标签、必须显式选择）。
- 复核表单可用性修正（2026-12-09）：判定下拉不再默认「确认」，首项为「请选择判定」且未选时提交按钮禁用；判定与历史记录显示「确认 / 驳回 / 仅备注」，不再暴露 `confirm/reject/note` 内部值。
- 离线与 XSS 门禁：`web/` 无外部 URL；`app.js`/`logic.js` 无 `innerHTML`/`document.write`/`eval(`。

### 7.3 未完成与已知限制

- **待核对**：`WINDOWS_REPORT.md` 第 9 节的简报计数是 `high 6 / mid 25 / pending 19`（v1），走查第 2 项记录的是 `high1/mid30/pending19`（复核一条后的 v2）。两处口径不同但未注明版本；下一个执行者需确认截图对应 v1 还是 v2，否则材料里两张图会对不上。

- 人工清单（7.4）仍未签字；无头浏览器只验证了结构、渲染与提交后的版本变化，不能替代演示机上的人工视觉、触控与布局确认。
- 真实 10 组批次已通过 `python -m nightlens.import_batch` 入 SQLite，并由 TestClient 与无头 Chrome 验证列表/简报/详情/证据/复核；人工点击与视觉核对仍待演示机。
- 任务详情页已展示逐条 item 的状态/尝试/错误；真实工具耗时下的「执行中/可能已执行」文案仍待实测。
- 门禁快照：`320 passed`、web `12 passed`、`model-load` 通过。
- `vlm` 响应只有 `status`；分类/置信度/描述等字段待 004 元数据进库，页面不猜测。
- 复核成功后重新拉取详情局部重绘，不做整页刷新；版本号与历史由服务端返回。

### 7.4 人工清单（D 同学签字）

第 2/3/7/8 项的接口级证据已由真实 10 组批次覆盖（见 7.2），仍需在浏览器/演示机上人工勾选；视觉与布局项必须以肉眼为准。

| # | 步骤 | 通过 |
|---|---|---|
| 1 | 空库打开 `/` 出现空态与命令 | ☐ |
| 2 | 导入批次后列表出现该批次与各级计数 | ☐ |
| 3 | 简报页队列顺序与 `report.json` 的 `queue` 一致 | ☐ |
| 4 | 25 条 / 预算 20 时出现超预算标记与建议 | ☐ |
| 5 | 详情页框与原图目标重合（肉眼 ±2px） | ☐ |
| 6 | 三种 VLM 状态文案可区分 | ☐ |
| 7 | 确认后版本号 +1 且不刷新页面 | ☐ |
| 8 | 复核记录页出现该条并含时间与判定 | ☐ |
| 9 | 关融合、关 VLM 两种模式下页面不报错 | ☐ |
| 10 | 断网状态下整页可用（无 CDN 资源） | ☐ |
