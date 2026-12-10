# 循环游标

> 只有编码 agent 写这个文件。每轮结束更新；任何新会话的第一件事是读它。
> 读法：`当前任务` → 做完 → 更新 `已完成` 与 `下一个` → 立刻开始下一轮。

## 当前

| 字段 | 值 |
|---|---|
| 当前切片 | 008-follow-up-qa（实现与自动化通过；10 条真实抽样待数据） |
| 下一个 | 演示机：10 条真实告警追问抽样（008 第 4 节）→ #33 手机实测 → #35 框位现场看 |
| 状态 | 不需要外部条件的代码/文档任务已清空；#34 预算明示、#37 TarDAL device、NL-16 实现完成 |
| 阻塞 | #33 缺演示机 + 手机；#35 截图未拉取，演示机现场看；NL-16 抽样缺 `llvip10` 数据；**G1 参赛资格仍无书面答复（最高风险）**；G3 附件一未拿到 |

## 交接须知（给下一个 agent）

1. **先读**：`PROMPT.md` → 本文件 → `specs/DECISIONS.md` → 当前切片规格。不要凭 `doc/` 下的旧方案动手，那些是历史材料。
2. **唯一事实源**：功能 ID 在 `需求文档.md`，流程在 `夜瞳NightLens_Workflow_v2.md`，技术决策在 `specs/DECISIONS.md`。三者与代码冲突时，先改文档再改代码。
3. **不要做的事**：不要把「估算值/随机数」写进材料（D-003）；不要让 `derived` 参与定级（D-006）；不要让 `high` 依赖 VLM（D-018）；不要在运行时下载权重（D-002）。
4. **「完成」的定义**：第 7 节有真实命令与输出。没有证据不写完成，写「进行中」。
5. **当前最重要的不是代码**：G1 参赛资格没书面答复，一切归零。这条只有人能推。

## 队列

| # | 切片 | 任务 | 前置 |
|---|---|---|---|
| 1 | 001 | 扫描与配对 + 原因码 + 单测 | 无 |
| 2 | 001 | 质检四函数 + 合成图单测 | 1 |
| 3 | 001 | `fuse()`：默认 classical Laplacian；TarDAL-DT 正式后端 | 完成（Mac CPU 已接，D-017；性能仍待 S-001） |
| 4 | 001 | CLI + `pairs.jsonl` + 断点续跑 | 2、3 |
| 5 | 001 | LLVIP 10 组跑通 + 第一份 manifest | 完成（2026-12-07，classical + night 档） |
| 6 | 002 | `detect()` 封装 + 一致性单测 | 完成（协议/读图/校验 + 真实 YOLOX-S 离线推理，D-015） |
| 7 | 002 | 红外预处理固定 + 断言 | 6 |
| 8 | 002 | `associate()` + 三个合成用例 | 6 |
| 9 | 002 | 接 001 产物，出 `candidates.jsonl` | 完成（真实 YOLOX 10 组 → 50 候选；D-015） |
| 10 | 003 | `grade()` + 断言 + 8 条规则单测 | 9 |
| 11 | 003 | `rank()` + 预算与超预算提示 | 10 |
| 12 | 003 | 模板简报 + 渲染失败降级 | 11 |
| 13 | 003 | 复核回写 + 版本号 | 12 |
| 14 | 003 | 端到端 10 组 + 人工复核一遍 | 13（自动部分完成：真实 10 组出简报；人工复核阻塞） |
| 15 | 004 | 裁剪 + `evidence_id` + 缓存键 | 无（裁剪不依赖 VLM 判别力） |
| 16 | 004 | `verify()` + 问句常量 + 解析兜底 | 15 |
| 17 | 004 | 两条加载路径 + 接入 `grade()` | 16 |
| 18 | 004 | `--no-vlm` 回归 + 30 条抽样核对 | 17 |
| 19 | 005 | `CandidateRecord.evidence_meta` + `GET /batches` / `/alarms/{id}` / `/alarms/{id}/reviews` + 用例 | 无 |
| 20 | 005 | 静态壳 + History 路由 + 空态/错误条 + `/api/v1` 与 StaticFiles 共存用例 | 无 |
| 21 | 005 | 任务列表页 + 简报页 + 超预算标记 + 导出链接 | 19、20 |
| 22 | 005 | 详情页：三图 + canvas 框 + 理由表 + VLM 三态文案 | 21 |
| 23 | 005 | 复核提交 + 版本号局部刷新 + 复核记录页 | 22 |
| 24 | 005 | `logic.js` 纯函数 + `node --test` + `check.sh` 的 web 步骤 + 人工清单 | 23（自动部分完成；真实批次已入 SQLite，人工清单待签） |
| 25 | 006 | `JobStore`：建表 + create/get/list/claim/finish/finalize/recover + 单测 | 无 |
| 26 | 006 | worker 循环 + 工具注册表 + `ToolResult` + `check_pair` + 重试/部分失败 | 25 |
| 27 | 006 | 任务 API（创建/列表/详情/条目/run）+ 用例 | 26 |
| 28 | 006 | 崩溃恢复 / 空目录 / 未注册工具 / 全失败端到端 | 27 |
| 29 | 006 | 任务 API 接前端轮询（可选，UI 依赖） | 27 |
| 30 | 007 | `validate_host` 放宽：`0.0.0.0` 必须伴 `--token`，否则退出 2；补 3 条启动用例 | 完成（`tests/test_api.py` 33 passed；CLI 拒绝无 token 启动） |
| 31 | 007 | Bearer 中间件 + 401/403 用例（`POST /grade` 对 token 客户端 403） | 完成（token 保护 `/api/v1/*`；`POST /grade` 403；curl 0.0.0.0 实测 401/401/200/403） |
| 32 | 007 | 手机视口 CSS 断点 + 44px 触控 + 提交失败态与重试 | 完成（720px 单列、表格内滚动、44px；token 入口；web 14 passed） |
| 33 | 007 | 热点下手机实测一次「打开 → 看三图 → 确认 → 演示机见 v2」 | 32（待演示机 + 手机，**不可在 Mac 上替代**） |
| 34 | 003 | 复核预算实测：真实 6 高/25 中/19 待确认下，队列 20 条的「推迟 30 条」是否被简报正确表达 | 完成（`report.json` 新增 `deferred_count=30`，`report.md` 与简报页均明示；pipeline 真实形状用例 + web 15 passed，门禁 340） |
| 35 | 005 | 人工肉眼复核详情页框位置（7.4 第 5 项）：用 `WINDOWS_REPORT.md` 9.3 节已留截图，逐条对框 ±2px | 截图未随 git 拉取；2026-12-09 决定跳过，演示机现场看 |
| 36 | 004 | NL-16 追问模板：三类固定问题 + 证据不足拒答 + 10 条抽样口径 | 完成（`specs/008-follow-up-qa.md`：定级依据 / 证据位置 / 处置优先级；三类拒答；10 条抽样口径） |
| 37 | 001 | TarDAL 加 `device` 参数走 CUDA（当前 19.5 s 纯 CPU），须先量 CPU 基线已记录 | 进行中（`--device cpu/cuda` 已接；无 CUDA 显式退出 3、CPU 不回归已验证；CUDA 实机待演示机 S-001） |
| 38 | 008 | NL-16 实现：`followup.py` + `POST /ask` + 详情页三按钮 + 10 条真实抽样 | 进行中（代码/单测/API/UI 完成：followup 10 + api 36 + web 18，门禁 356；真实 10 条待 `llvip10`） |

## 并行可做的 spike（不占功能队列）

- S-001：演示机跑融合，出耗时/显存/一致性表；
- S-002：50 个夜间裁剪，出未知率与确认精度；
- S-003：许可证与数据集核实。**已核实（2026-12-06）**：LLVIP 非商业需引用；M3FD 无明确许可，仅本地实验；Qwen2.5-VL-3B 为 Qwen Research License（非商业），7B 为 Apache-2.0；见 D-010。

结论写回对应 spike 文件的第 4/5 节，并同步 `REQUIREMENTS.md`。

## 已完成

- 001 / 任务 1：扫描与配对 + 原因码 + 单测（10 passed，见 001 规格 7.4）。
- 001 / 任务 1 边界：单文件 16 MB 上限 + `file_too_large`（13 passed，见 001 规格 7.4）。
- 001 / 任务 3/5（纯本地部分）：manifest 权重 sha256/alpha/缺失状态（7 passed，见 001 规格 7.4）。
- 001 / 任务 2：质检四函数 + 合成图单测（8 passed，见 001 规格 7.4）。
- 002 / 任务 7：IR 预处理固定 + 断言（7 passed，见 002 规格 7.4）。
- 002 / 任务 8：`associate()` + 合成用例（9 passed，见 002 规格 7.4）。
- 003 / 任务 10：`grade()` + 断言 + R0–R7 单测（14 passed，见 003 规格 7.4）。
- 003 / 任务 11：`rank()` + 预算与超预算提示（10 passed，见 003 规格 7.4）。
- 003 / 任务 12：模板简报 + 渲染失败降级（8 passed，见 003 规格 7.4）。
- 003 / 任务 13：`reviews` 回写 + 重算 + 版本号（9 passed，见 003 规格 7.4）。
- 004 / 任务 15：裁剪 + `evidence_id` + 缓存键（9 passed，见 004 规格 7.4）。
- 004 / 任务 16：`verify()` + 问句常量 + 解析兜底 + 预算（11 passed，见 004 规格 7.4）。
- 004 / 任务 17：后端选择 + Ollama 路径 + `grade()` 接入（14 passed；transformers 路径待 S-001）。
- 004 / 任务 18：`--no-vlm` 回归（6 passed；30 条抽样待 S-002）。
- 001 / 任务 4：CLI + `pairs.jsonl` + 续跑（9 passed；scan-only 降级、退出码 2/3/1、manifest 追加，见 001 规格 7.4）。
- NL-12：证据寻址 + 白名单 + 路径穿越防护（13 passed，见 003 规格 7.4）。
- NL-12：证据 HTTP 路由（FastAPI，6 passed，见 003 规格 7.4）。
- NL-13：三种降级演示（关 VLM / 关融合 / 截断尾行续跑，4 passed，见 003 规格 7.4）。
- 003 接口层：SQLite 批次状态 + 定级/报告/复核路由 + loopback 入口（store 8 + API 15 passed，见 003 规格 7.4）。
- NL-13：断点续跑 + 原子 manifest（11 passed，见 001 规格 7.4）。
- 切片间胶水 + 合成端到端（7 passed，见 003 规格 7.4）。
- 005 / 任务 19：`evidence_meta` / `support_meta` + 批次、告警、复核查询接口（`tests/test_store.py`、`tests/test_api.py`，见 005 规格 7.2）。
- 005 / 任务 20：静态壳 + History 路由 + 错误条 + StaticFiles 与 `/api/v1` 共存用例（见 005 规格 7.2）。
- 005 / 任务 21：任务列表页 + 简报页 + 超预算标记 + JSON/Markdown 导出链接（见 005 规格 7.2）。
- 005 / 任务 22：详情页三图 + canvas 框 + 理由表 + VLM 状态文案（见 005 规格 7.2）。
- 005 / 任务 23：复核提交 + 版本号局部刷新 + 复核记录页（见 005 规格 7.2）。
- 005 / 任务 24：`logic.js` 纯函数 + `node --test` + `check.sh` web 步骤（10 passed，门禁 242 passed；人工清单未签）。
- 006 / 任务 25：`JobStore`：建表 + create/get/list/claim/finish/finalize/recover + 单测（`tests/test_jobs.py` 10 passed，见 006 规格 7.2）。
- 006 / 任务 26：worker 循环 + 工具注册表 + `ToolResult` + `check_pair` + 重试/部分失败（`tests/test_worker.py` 12 passed，见 006 规格 7.2）。
- 006 / 任务 27：任务 API（创建/列表/详情/条目/run）+ 用例（`tests/test_jobs_api.py` 8 passed，见 006 规格 7.2）。
- 006 / 任务 28：崩溃恢复 / 空目录 / 未注册工具 / 全失败端到端（合入上述 30 条用例；恢复后只重跑 pending）。
- 006 / 任务 29：任务 API 接前端 2 s 轮询（`web/app.js`，页面隐藏暂停；node 10 passed）。
- 006 收尾：API 入口创建 `JobStore` 并 `Worker.start()`，生产服务崩溃遗留 running job 先回 queued；门禁 242 passed。
- 005 补充：`/job/{id}` 任务详情页，展示逐条 item 状态/尝试/证据/错误，运行中 2 s 轮询、终态停止（node 11 passed，门禁 242 passed）。
- 001 / 任务 3（经典部分）：`FusionBackend` + `classical-laplacian` 默认后端，无权重/GPU/网络；TarDAL 入口 `available=False`，`--backend tardal` 显式退出 3；`fusion` 写逐组与 manifest（fuse 7 + batch 12 + manifest 8 passed，门禁 253 + `fusion-offline`；合成 10 组 full 模式 `done`，10/10 fused）。
- 001 / 任务 3（TarDAL-DT）：`TardalGenerator` vendored（GPL-3.0，`vendor/tardal`），本地权重 sha256 `887b12bd…`，`TarDALFusion` 在 Mac CPU 推理；真实 LLVIP 10 组 10/10 fused、两次 evidence 逐字节一致，`model-load` 8 ms；缺 torch/权重/坏权重退出 3（D-017；门禁 320 + `model-load`）。
- 001 / 任务 2–5（夜间档与真实数据）：`--qc-profile night` + `QcThresholds.night`，manifest 记 `qc_profile`（D-013；qc 11 + batch 13 + manifest 8 passed，门禁 257）；真实 LLVIP 10 组 default 10/10 degraded、night `ok=9/degraded=1`，10/10 fused，四次运行证据哈希一致（见 001 规格 7.2/7.4）。
- 002 / 任务 6：`Detector` 协议 + `detect()` 源/阈值校验 + YOLOX 显式不可用入口 + IR 固定读图（`tests/test_detect.py` 13 passed；红：`ModuleNotFoundError: nightlens.detect`；门禁 270 passed）。真实推理仍待 YOLOX 权重。
- 002 / 任务 6 校准：`load_calibration()` 缺文件回退默认且 `calibrated=False`，只认显式 `true`；未知键/非数值/NaN/越界/非对象 JSON 报错（`tests/test_calibration.py` 17 passed；门禁 287 passed）。
- 002 / 任务 9：`build_candidates()`/`run_candidates()` 接 001 `pairs.jsonl`、三路检测、校准与单路降级；默认 YOLOX 不可用退出 3、不落产物（`tests/test_candidates.py` 11 passed；门禁 298 passed；D-014）。
- 002 / 任务 6+9（真实 YOLOX）：官方 Apache-2.0 实现 vendored（commit `6ddff48`）+ 离线权重（sha256 `f55ded71…`），本地 letterbox/后处理/COCO 映射，缺运行时或权重仍显式退出 3；`tests/test_detect.py` 16 passed，真实 10 组 → 50 候选（单源 41 / 双源 9），三次运行 hash 一致；门禁 302 passed；D-015。Mac CPU 仅跑通，不出性能结论。
- 003 / 任务 14（自动部分）：`python -m nightlens.pipeline` 候选表 → 裁剪证据 → 定级排序 → 双文件简报；`tests/test_pipeline_report.py` 8 passed；真实 LLVIP 10 组（无 VLM）mid 31 / pending 19、队列 20、anomaly `llvip_190302: misaligned`、evidence 59，两次 hash 一致；门禁 310 passed。人工复核与 VLM 仍阻塞。
- 005 真实批次：`python -m nightlens.import_batch` 把候选/证据登记进 SQLite（重复批次不覆盖、证据缺失不建半批）；真实 10 组 50 候选入库，API 列表/简报/告警详情/证据 200/复核 v2 均验证；`tests/test_import_batch.py` 7 passed；门禁 317 passed。浏览器人工视觉与签字仍阻塞。
- 007 / 任务 30：`validate_host()` 支持 `0.0.0.0 + --token`，无 token 退出 2；回环默认不变；CLI 新增 `--token`/`--allow-lan` 并打印 token；`tests/test_api.py` 33 passed。
- 007 / 任务 31：Bearer 中间件保护 `/api/v1/*`，缺失/错误 → 401，`POST /grade` → 403；证据路由仍走白名单；静态壳公开；真实 `0.0.0.0:8877` curl 冒烟 401/401/200/403。
- 007 / 任务 32：手机 720px 断点（计数两列、证据/表单单列、表格内横向滚动）、按钮/输入 44px；`sessionStorage` 访问码入口与「未提交，请重试」；`node --test` 14 passed。
- 003 / 任务 34：简报明示复核预算推迟数：`ReportData.deferred_count` → `report.json` / `report.md` / 简报页；pipeline 真实形状用例（高 6 / 中 25 / 待确认 19，预算 20 → 队列 20、推迟 30）与 store 版本化报告同步；门禁 340 passed，web 15 passed。
- 001 / 任务 37：TarDAL `device` 参数（`--device cpu|cuda`，默认 cpu）；CUDA 不可用时构造即报 `FusionUnavailable`、batch 退出 3；CPU 路径无回归（fuse 11 + batch 15 passed）。CUDA 实机未验证。
- 004 / 任务 36：NL-16 模板定稿，新增 `specs/008-follow-up-qa.md`：Q1 定级依据 / Q2 证据位置 / Q3 处置优先级；拒答三类（未知告警、证据缺失、报告字段不足）；10 条抽样口径。实现见 #38。
- 008 / 任务 38：`nightlens/followup.py`（三类固定问题、模板回答、`refs` 出处、确定性与五类拒答）+ `POST /api/v1/batches/{id}/alarms/{id}/ask`（404/422/200，token 中间件覆盖）+ 详情页三个追问按钮与失败文案；followup 10 passed、api 36 passed、web 18 passed，门禁 356。真实 10 条抽样待数据。
- 005 复核表单可用性：判定下拉改中文「确认 / 驳回 / 仅备注」，首项「请选择判定」且未选时禁用提交；复核历史同步中文。web 18 passed。

## 上次更新

2026-12-07：002 可离线部分收尾（入口/IR 读图/校准/候选装配，D-014），门禁 298 passed。同时补齐 003 的 7.1/7.2 实跑证据（合成 2+1 组：high×2、入队 2、report counts 与 anomalies 正确；review 9 passed），更新 004/005 门禁快照与 004 的 CLI 说明。功能队列中不依赖 S-001/S-002/演示机的项已清空；下一步需外部条件或人工签字。

2026-12-07（续）：接入真实 YOLOX-S（vendored Apache-2.0 + 离线权重，D-015），本地预处理/后处理/COCO 映射；LLVIP night 10 组产出 50 候选（单源 41 / 双源 9），三次 hash 一致，50 候选经 003 胶水得 mid 31 / pending 19。门禁 302 passed。下一步：003 任务 14 自动化部分（真实候选 → 裁剪/定级/排序/简报），人工复核仍阻塞。

2026-12-07（再续）：003 任务 14 自动部分完成。新增 `python -m nightlens.pipeline`：候选表 → 独立源裁剪（内容寻址）→ 定级/排序 → `report.json` + `report.md`；真实 10 组（无 VLM）mid 31 / pending 19、队列 20、anomaly `llvip_190302: misaligned`、evidence 59，两次运行双文件与证据逐字节一致。门禁 310 passed。剩余全部依赖 S-001/S-002/演示机或人工复核。

2026-12-07（收尾）：解除 005 的「真实批次」阻塞。新增 `python -m nightlens.import_batch`，把 003 的候选/证据登记进 SQLite（含 support_meta/evidence_meta，重复批次不覆盖，证据缺失不建半批）；真实 10 组 50 候选入库后，API 列表/简报/告警详情/VI+IR 证据 200/复核生成 v2 全部通过。`tests/test_import_batch.py` 7 passed，门禁 317 passed。剩余只有演示机人工视觉、S-001/S-002 实验与签字。


2026-12-07（TarDAL 接入）：确认 TarDAL-Poss 的生成器可 CPU 推理，新增 `nightlens/tardal_net.py` + `TarDALFusion`，本地权重 `weights/v1/tardal-dt.pth`（sha256 `887b12bd…`）；真实 LLVIP 10 组 `--backend tardal --qc-profile night` 10/10 fused、两次 evidence 一致，Mac CPU 28.46 s / 12.0 s（不作性能结论）。`check.sh` 的 `model-load` 改为真实加载，门禁 320 passed + model-load。D-017 记录 Mac 功能验证与演示机性能的边界。

2026-12-08：快进合并 origin/main 5 个提交（Windows 原生接入验证：319 passed 1 skipped、check.ps1、S-001 CPU/CUDA 数据、跨机哈希不一致归因）。本地门禁 319 passed（沙箱内 bind 用例 1 例误报）。新发现三项待决：CUDA torch 未进 uv.lock、VLM 单条耗时仍无数据、check.sh 与 check.ps1 双门禁存在漂移风险。

2026-12-08（D-018 定级解耦）：`grade()` 改为只用检测证据定级——双源 IoU≥0.5 → 高，VLM/人工只在基础等级上加减一档，单源封顶「中」，缺框按未对齐处理。`CandidateRecord` 与 `pipeline` 透传 `support_meta.box`。`tests/test_grade.py` 重写为 22 条；全仓 328 passed、ruff/mypy 0、web 12 passed、`model-load` ok。同步改 `003` 规格 3.1/4/5 节、`Workflow v2` 5.3 规则表与 8.2 判据、`web/logic.js` 理由文案。**未验证**：真实 LLVIP 9 条双源候选的 IoU 分布，故「真实批次出几条高」尚无数字。

2026-12-08（交付分工）：新增 `WINDOWS_TASK_2026-12-08.md`（真实批次新规则复查 + IoU 分布 + 四页人工走查，明确禁止调阈值），新增只读统计 `nightlens/analysis.py` + `scripts/iou_report.py`（5 passed）。

2026-12-08（007 自动化）：#30–#32 完成。`validate_host` 允许 `0.0.0.0` + token、无 token 退出 2；Bearer 中间件保护 `/api/v1/*`，`POST /grade` 对 token 客户端 403；手机 720px 单列布局、44px 触控、访问码入口与提交失败重试。`tests/test_api.py` 33 passed、web 14 passed、全量门禁 338 passed + model-load。剩余 #33 真实手机热点实测，缺演示机与手机。

2026-12-09（D-018 真实数据验证）：Windows 复查结果 `high 6 / mid 25 / pending 19`，双源 9 条全部 IoU ≥ 0.5（min 0.7114 / median 0.8028 / max 0.9065）；3 条 `llvip_190302` 因 `degraded` 封顶 pending。**0.5 阈值不需调整**。四页走查程序化 9/10，第 5 项待肉眼。门禁 337 passed（沙箱内）/338（外），ruff/mypy 0，web 14。

2026-12-09（#34 预算明示）：`ReportData.deferred_count` 写入 `report.json`，`report.md` 增加「复核队列 / 推迟」两行，简报页显示「另有 N 条因复核预算推迟（预算 M 条）」。pipeline 真实形状用例：高 6 / 中 25 / 待确认 19，预算 20 → 队列 20、推迟 30；store 版本化报告同步。门禁 340 passed，ruff/mypy 0，web 15 passed，model-load ok。下一步仍为 #35（缺 Windows 截图，本地阻塞）→ #36。

2026-12-09（#37 TarDAL device）：`TarDALFusion(device="cpu"|"cuda")` + `make_backend(device=)` + batch `--device`；`torch.load(map_location=device)`、模型与张量 `.to(device)`。无 CUDA 机器请求 cuda 显式 `FusionUnavailable`，batch 退出 3；CPU 默认路径不回归。fuse 11 / batch 15 passed；门禁 343 passed，web 15。CUDA 实机推理、显存与一致性仍未验证，归 S-001。

2026-12-09（#36 NL-16 模板）：按用户选择定稿三类问题「定级依据 / 证据位置 / 处置优先级」，新增 `specs/008-follow-up-qa.md`（含三类拒答与 10 条抽样口径），README/REQUIREMENTS 同步；`NL-16` 仍为未做，下一步按 008 第 6 节实现（P1）。#35 截图未拉取，已决定跳过、演示机现场看。

2026-12-09（#38 NL-16 实现）：新增 `nightlens/followup.py`（三类固定问题、模板回答、`refs` 出处清单、同一输入同答案；拒答：空/未知 reason_code、无 evidence_id、证据文件缺失、derived 冒充独立证据、缺预算字段）与 `POST /api/v1/batches/{id}/alarms/{id}/ask`（404/422/200，token 中间件覆盖），详情页加三个追问按钮和「未获取到回答，请重试」。followup 10 passed、api 36 passed、web 16 passed，门禁 356 passed，ruff/mypy 0，model-load ok。10 条真实告警抽样待演示机与 `llvip10` 数据，`NL-16` 标进行中。

2026-12-09（复核表单可用性）：详情页判定下拉从内部值 `confirm/reject/note` 改为「确认 / 驳回 / 仅备注」，首项「请选择判定」且未选时提交按钮禁用，避免默认「确认」被误提交；复核历史同步中文；新增 web 用例锁住显式选择。web 18 passed，门禁 356 passed。
