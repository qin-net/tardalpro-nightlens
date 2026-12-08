# 循环游标

> 只有编码 agent 写这个文件。每轮结束更新；任何新会话的第一件事是读它。
> 读法：`当前任务` → 做完 → 更新 `已完成` 与 `下一个` → 立刻开始下一轮。

## 当前

| 字段 | 值 |
|---|---|
| 当前切片 | 007-mobile-client（#30–#32 已完成；#33 待真实手机热点） |
| 下一个 | #33 手机热点实测；Windows 侧同时执行 `WINDOWS_TASK_2026-12-08.md` |
| 状态 | 进行中：局域网 token + Bearer 鉴权 + 手机布局自动化通过；门禁 338 + web 14 |
| 阻塞 | #33 缺演示机与手机；S-001 已部分解除（Windows RTX 4060 有 CPU/CUDA 检测数据）；VLM 已退出定级关键路径（D-018），S-002 不再是 P0 阻塞；仍缺真实 10 组双源 IoU 分布 → 决定真实批次出几条「高」 |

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
| 33 | 007 | 热点下手机实测一次「打开 → 看三图 → 确认 → 演示机见 v2」 | 32（待演示机 + 手机） |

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

## 上次更新

2026-12-07：002 可离线部分收尾（入口/IR 读图/校准/候选装配，D-014），门禁 298 passed。同时补齐 003 的 7.1/7.2 实跑证据（合成 2+1 组：high×2、入队 2、report counts 与 anomalies 正确；review 9 passed），更新 004/005 门禁快照与 004 的 CLI 说明。功能队列中不依赖 S-001/S-002/演示机的项已清空；下一步需外部条件或人工签字。

2026-12-07（续）：接入真实 YOLOX-S（vendored Apache-2.0 + 离线权重，D-015），本地预处理/后处理/COCO 映射；LLVIP night 10 组产出 50 候选（单源 41 / 双源 9），三次 hash 一致，50 候选经 003 胶水得 mid 31 / pending 19。门禁 302 passed。下一步：003 任务 14 自动化部分（真实候选 → 裁剪/定级/排序/简报），人工复核仍阻塞。

2026-12-07（再续）：003 任务 14 自动部分完成。新增 `python -m nightlens.pipeline`：候选表 → 独立源裁剪（内容寻址）→ 定级/排序 → `report.json` + `report.md`；真实 10 组（无 VLM）mid 31 / pending 19、队列 20、anomaly `llvip_190302: misaligned`、evidence 59，两次运行双文件与证据逐字节一致。门禁 310 passed。剩余全部依赖 S-001/S-002/演示机或人工复核。

2026-12-07（收尾）：解除 005 的「真实批次」阻塞。新增 `python -m nightlens.import_batch`，把 003 的候选/证据登记进 SQLite（含 support_meta/evidence_meta，重复批次不覆盖，证据缺失不建半批）；真实 10 组 50 候选入库后，API 列表/简报/告警详情/VI+IR 证据 200/复核生成 v2 全部通过。`tests/test_import_batch.py` 7 passed，门禁 317 passed。剩余只有演示机人工视觉、S-001/S-002 实验与签字。


2026-12-07（TarDAL 接入）：确认 TarDAL-Poss 的生成器可 CPU 推理，新增 `nightlens/tardal_net.py` + `TarDALFusion`，本地权重 `weights/v1/tardal-dt.pth`（sha256 `887b12bd…`）；真实 LLVIP 10 组 `--backend tardal --qc-profile night` 10/10 fused、两次 evidence 一致，Mac CPU 28.46 s / 12.0 s（不作性能结论）。`check.sh` 的 `model-load` 改为真实加载，门禁 320 passed + model-load。D-017 记录 Mac 功能验证与演示机性能的边界。

2026-12-08：快进合并 origin/main 5 个提交（Windows 原生接入验证：319 passed 1 skipped、check.ps1、S-001 CPU/CUDA 数据、跨机哈希不一致归因）。本地门禁 319 passed（沙箱内 bind 用例 1 例误报）。新发现三项待决：CUDA torch 未进 uv.lock、VLM 单条耗时仍无数据、check.sh 与 check.ps1 双门禁存在漂移风险。

2026-12-08（D-018 定级解耦）：`grade()` 改为只用检测证据定级——双源 IoU≥0.5 → 高，VLM/人工只在基础等级上加减一档，单源封顶「中」，缺框按未对齐处理。`CandidateRecord` 与 `pipeline` 透传 `support_meta.box`。`tests/test_grade.py` 重写为 22 条；全仓 328 passed、ruff/mypy 0、web 12 passed、`model-load` ok。同步改 `003` 规格 3.1/4/5 节、`Workflow v2` 5.3 规则表与 8.2 判据、`web/logic.js` 理由文案。**未验证**：真实 LLVIP 9 条双源候选的 IoU 分布，故「真实批次出几条高」尚无数字。

2026-12-08（交付分工）：新增 `WINDOWS_TASK_2026-12-08.md`（真实批次新规则复查 + IoU 分布 + 四页人工走查，明确禁止调阈值），新增只读统计 `nightlens/analysis.py` + `scripts/iou_report.py`（5 passed）。本地继续 #30–#33。

2026-12-08（007 自动化）：#30–#32 完成。`validate_host` 允许 `0.0.0.0` + token、无 token 退出 2；Bearer 中间件保护 `/api/v1/*`，`POST /grade` 对 token 客户端 403；手机 720px 单列布局、44px 触控、访问码入口与提交失败重试。`tests/test_api.py` 33 passed、web 14 passed、全量门禁 338 passed + model-load。剩余 #33 真实手机热点实测，缺演示机与手机。
