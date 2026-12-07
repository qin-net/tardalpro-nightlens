# 循环游标

> 只有编码 agent 写这个文件。每轮结束更新；任何新会话的第一件事是读它。
> 读法：`当前任务` → 做完 → 更新 `已完成` 与 `下一个` → 立刻开始下一轮。

## 当前

| 字段 | 值 |
|---|---|
| 当前切片 | 002-detect-associate（检测入口、IR 读图、校准配置、候选装配已通；真实 YOLOX 与 10 组候选待 S-001） |
| 下一个 | 合成端到端演练：002 候选（注入后端）→ 003 定级/简报，只验证契约，不产生产指标 |
| 状态 | 001 已收尾；002 可离线部分完成；外部实验阻塞 |
| 阻塞 | 001 TarDAL/演示机性能、002 真实检测与 10 组候选、003 任务 14、004 任务 17 依赖 S-001；004 任务 18 依赖 S-002；005 人工清单需演示机 |

## 队列

| # | 切片 | 任务 | 前置 |
|---|---|---|---|
| 1 | 001 | 扫描与配对 + 原因码 + 单测 | 无 |
| 2 | 001 | 质检四函数 + 合成图单测 | 1 |
| 3 | 001 | `fuse()`：默认 classical Laplacian；TarDAL 正式入口（部分完成） | 无（TarDAL 需 S-001） |
| 4 | 001 | CLI + `pairs.jsonl` + 断点续跑 | 2、3 |
| 5 | 001 | LLVIP 10 组跑通 + 第一份 manifest | 完成（2026-12-07，classical + night 档） |
| 6 | 002 | `detect()` 封装 + 一致性单测 | 完成（入口/读图/校验；YOLOX 权重待 S-001） |
| 7 | 002 | 红外预处理固定 + 断言 | 6 |
| 8 | 002 | `associate()` + 三个合成用例 | 6 |
| 9 | 002 | 接 001 产物，出 `candidates.jsonl` | 完成（装配/降级/校准接入；真实检测待 S-001） |
| 10 | 003 | `grade()` + 断言 + 8 条规则单测 | 9 |
| 11 | 003 | `rank()` + 预算与超预算提示 | 10 |
| 12 | 003 | 模板简报 + 渲染失败降级 | 11 |
| 13 | 003 | 复核回写 + 版本号 | 12 |
| 14 | 003 | 端到端 10 组 + 人工复核一遍 | 13 |
| 15 | 004 | 裁剪 + `evidence_id` + 缓存键 | 无（裁剪不依赖 VLM 判别力） |
| 16 | 004 | `verify()` + 问句常量 + 解析兜底 | 15 |
| 17 | 004 | 两条加载路径 + 接入 `grade()` | 16 |
| 18 | 004 | `--no-vlm` 回归 + 30 条抽样核对 | 17 |
| 19 | 005 | `CandidateRecord.evidence_meta` + `GET /batches` / `/alarms/{id}` / `/alarms/{id}/reviews` + 用例 | 无 |
| 20 | 005 | 静态壳 + History 路由 + 空态/错误条 + `/api/v1` 与 StaticFiles 共存用例 | 无 |
| 21 | 005 | 任务列表页 + 简报页 + 超预算标记 + 导出链接 | 19、20 |
| 22 | 005 | 详情页：三图 + canvas 框 + 理由表 + VLM 三态文案 | 21 |
| 23 | 005 | 复核提交 + 版本号局部刷新 + 复核记录页 | 22 |
| 24 | 005 | `logic.js` 纯函数 + `node --test` + `check.sh` 的 web 步骤 + 人工清单 | 23 |
| 25 | 006 | `JobStore`：建表 + create/get/list/claim/finish/finalize/recover + 单测 | 无 |
| 26 | 006 | worker 循环 + 工具注册表 + `ToolResult` + `check_pair` + 重试/部分失败 | 25 |
| 27 | 006 | 任务 API（创建/列表/详情/条目/run）+ 用例 | 26 |
| 28 | 006 | 崩溃恢复 / 空目录 / 未注册工具 / 全失败端到端 | 27 |
| 29 | 006 | 任务 API 接前端轮询（可选，UI 依赖） | 27 |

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
- 001 / 任务 2–5（夜间档与真实数据）：`--qc-profile night` + `QcThresholds.night`，manifest 记 `qc_profile`（D-013；qc 11 + batch 13 + manifest 8 passed，门禁 257）；真实 LLVIP 10 组 default 10/10 degraded、night `ok=9/degraded=1`，10/10 fused，四次运行证据哈希一致（见 001 规格 7.2/7.4）。
- 002 / 任务 6：`Detector` 协议 + `detect()` 源/阈值校验 + YOLOX 显式不可用入口 + IR 固定读图（`tests/test_detect.py` 13 passed；红：`ModuleNotFoundError: nightlens.detect`；门禁 270 passed）。真实推理仍待 YOLOX 权重。
- 002 / 任务 6 校准：`load_calibration()` 缺文件回退默认且 `calibrated=False`，只认显式 `true`；未知键/非数值/NaN/越界/非对象 JSON 报错（`tests/test_calibration.py` 17 passed；门禁 287 passed）。
- 002 / 任务 9：`build_candidates()`/`run_candidates()` 接 001 `pairs.jsonl`、三路检测、校准与单路降级；默认 YOLOX 不可用退出 3、不落产物（`tests/test_candidates.py` 11 passed；门禁 298 passed；D-014）。

## 上次更新

2026-12-07：完成 002 候选装配。新增 `nightlens/candidates.py`，接 `pairs.jsonl`、校准配置与三路检测，单路失败降级；默认 YOLOX 显式 `detector_unavailable` 退出 3、不落半批产物（D-014）。`tests/test_candidates.py` 11 passed，门禁 298 passed、ruff/mypy 0、web 11。下一步做 001→002→003 合成端到端演练（注入检测后端，只验契约），真实 10 组仍待 S-001。

