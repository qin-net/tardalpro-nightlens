# 需求映射表

> 由 `scripts/check_requirements.py` 自动校验：`需求文档.md` 里的每个 ID 必须在这里有一行；状态必须在五个词内；标「完成」必须有证据。

| 功能ID | 归属切片 | 状态 | 证据 |
|---|---|---|---|
| NL-01 | 001-ingest-qc-fuse | 完成 | 扫描/配对/16 MB 上限 13 passed（`tests/test_ingest.py`）；manifest 8 passed；CLI/续跑/退出码 13 passed（`tests/test_batch.py`）；真实 LLVIP 10 组按文件名配对并跑完 |
| NL-02 | 001-ingest-qc-fuse | 完成 | 质检四函数单测 11 passed（`tests/test_qc.py`）；过暗/模糊/错位/尺寸不符各有合成用例；`--qc-profile night` 容忍暗 VI 与低跨模态峰，仍拒暗 IR 与 100 px 位移 |
| NL-03 | 001-ingest-qc-fuse | 进行中 | 经典 Laplacian 后端 11 passed（`tests/test_fuse.py`，含 `--device` 校验）；batch/manifest 接入 23 passed；TarDAL-DT 正式后端已接 Mac CPU（`tardal_net.py` + 本地权重，10 组真实 LLVIP 10/10 fused、两次 evidence 一致，D-017）；`fusion` 字段落盘、缺 torch/权重/坏权重显式退出 3；CUDA 实机与演示机性能待 S-001 |
| NL-04 | 002-detect-associate | 进行中 | IR 预处理固定 + 单测 7 passed（`tests/test_preprocess.py`）；`detect()`/真实 YOLOX 16 passed（`tests/test_detect.py`），官方 Apache-2.0 实现 vendored、权重离线、缺权重显式不可用；校准配置读取与回退 17 passed（`tests/test_calibration.py`）；候选装配 11 passed（`tests/test_candidates.py`）；真实 LLVIP 10 组出 50 候选（单源 41 / 双源 9），三次 hash 一致；性能/召回待 S-001/B1 |
| NL-05 | 002-detect-associate | 完成 | `associate()` 单测 9 passed（`tests/test_associate.py`）；单源保留、派生不投票 |
| NL-06 | 004-vlm-verify | 完成 | 裁剪 + `evidence_id` + 缓存键单测 9 passed（`tests/test_crop.py`）；贴边截取、内容寻址、`save_crop` 落盘 |
| NL-07 | 004-vlm-verify | 进行中 | `verify()` 11 passed；后端/Ollama 14 passed；`--no-vlm` 回归 6 passed；**D-018 后 VLM 不再决定等级**，只做 R6/R7 一档加减；transformers 路径与 S-002 抽样仍未做，但不阻塞任何 P0 项 |
| NL-08 | 003-grade-rank-report | 完成 | D-018 规则表：`grade()` R0–R7 单测 **22 passed**（`tests/test_grade.py`），含 IoU 0.5 边界、缺框不假设对齐、单源不得越级、无 VLM 必出高危；SQLite 定级/候选计数 14 passed（`tests/test_store.py`）；`derived` 断言与 `degraded` 封顶生效 |
| NL-09 | 003-grade-rank-report | 完成 | `rank()` 排序/预算单测 10 passed（`tests/test_rank.py`）；超预算提示与延迟项计数已接 store |
| NL-10 | 003-grade-rank-report | 完成 | 简报单测 10 passed（`tests/test_report.py`）；渲染失败降级仅 JSON，合成批次端到端已出双文件；真实 LLVIP 10 组（无 VLM）出 mid 31 / pending 19 + 双文件，两次 hash 一致；`GET /report` + 版本查询已接；`deferred_count` 已进 JSON/Markdown/简报页 |
| NL-11 | 003-grade-rank-report | 完成 | 复核回写/版本化单测 9 passed（`tests/test_review.py`）；`report_v2` 不覆盖 `v1`；API 复核 12 passed，非法 verdict 422 不写库 |
| NL-12 | 横切（001–004） | 完成 | `EvidenceStore` 寻址/穿越/符号链接防护 13 passed（`tests/test_evidence.py`）；证据 HTTP 200/404/穿越 6 passed（`tests/test_api.py`） |
| NL-13 | 003-grade-rank-report | 完成 | 断点续跑 11 passed（`tests/test_checkpoint.py`）；三种降级演示 4 passed（`tests/test_degradation.py`）：关 VLM→`not_run` 规则仍定级、关融合→无 derived 仍出简报、截断尾行续跑；`--no-vlm` 回归 6 passed；任务队列/worker 30 passed（`tests/test_jobs.py`、`tests/test_worker.py`、`tests/test_jobs_api.py`），崩溃恢复只重跑 pending |
| NL-14 | 005-web-workbench | 进行中 | 三个查询接口 + evidence/support 分组 + 四页静态壳 + 复核提交 + jobs 轮询与 `/job/{id}` 逐条详情；`tests/test_api.py` 36 passed、`tests/test_store.py` 14 passed、`node --test tests/web/logic.test.js` 18 passed；门禁 356 passed；真实 10 组批次已入 SQLite 并经 API 完成列表/简报/详情/证据/复核；人工视觉清单待签字（见 005 规格 7.4） |
| NL-15 | 007-mobile-client | 进行中 | 局域网入口 `validate_host(0.0.0.0, token)` + Bearer 中间件（`/api/v1/*` 401、`POST /grade` 403）+ 手机 720px 单列/44px/访问码入口；`tests/test_api.py` 36 passed、web 18 passed、门禁 356 passed；真实 0.0.0.0 curl 冒烟 401/401/200/403；真实手机热点「打开 → 看三图 → 确认 → v2」待演示机（见 007 规格 7.3） |
| NL-16 | 008-follow-up-qa | 进行中 | 三类固定问题 + 三类拒答 + 纯函数 `nightlens/followup.py` + `POST /ask` + 详情页三按钮；`tests/test_followup.py` 10 passed、`tests/test_api.py` 36 passed、web 18 passed、门禁 356 passed；10 条真实告警抽样待 `llvip10` 数据 |

