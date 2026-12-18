# 夜瞳 NightLens · 项目展示与结果

本文件夹归档产品的真实运行截图、全链路说明、亮点与数据结果。

- **主文档**：[夜瞳NightLens_项目展示与结果.docx](夜瞳NightLens_项目展示与结果.docx)（10 张截图走查、全链路、亮点、数据与结果、未验证项、复现命令）
- **配套文档**：[../夜瞳NightLens_项目介绍.docx](../夜瞳NightLens_项目介绍.docx)（系统详细介绍）与 [../images/](../images/)（架构图、Agent 边界图）

## 截图（screenshots/）

全部为本机启动 `python -m nightlens.api` 后用无头 Chrome 截取，未修图、未改数。批次为仓库自带演示批次 `demo-night-10`，复核写入的是 state 副本。

| 文件 | 页面 | 看什么 |
|---|---|---|
| `01-任务列表.png` | `/` | 批次列表、状态、版本、四级计数 |
| `02-批次简报.png` | `/batch/demo-night-10` | 计数卡、超预算提示、复核队列（R2 理由、超预算徽标）、输入异常、导出（全页长图） |
| `03-告警详情.png` | `/alarm/AL-cam_demo03-12` | 等级 / 排名 / 理由、来源与融合派生、VLM 状态、追问入口、VI/IR 证据图、复核表单（全页长图） |
| `04-研判Agent追问.png` | 同页追问后 | 降级徽标「已降级为固定问答」、确定性回答、refs（R2 + 两条证据） |
| `05-复核回写.png` | `/alarm/AL-cam_demo02-1` 提交后 | 「已提交：报告版本 v2，最新等级 高」、R4 + R6 升一级、复核历史 |
| `06-复核记录.png` | `/batch/demo-night-10/reviews` | 复核流水：结论、备注、复核人、时间、所属版本 |
| `07-批次简报-v2.png` | `/batch/demo-night-10` | v1/v2 版本切换、计数 42/27/18、队列 42、推迟 45 |
| `08-手机端告警详情.png` | 390px 视口 | 单列布局、44px 触控、证据图上下堆叠、复核表单（完整长图） |
| `09-手机端批次简报.png` | 390px 视口 | 手机端计数卡与队列表格（完整长图） |
| `10-质量门禁终端.png` | 终端 | `bash scripts/check.sh` 全量输出：388 单测 / 20 前端 / ruff / mypy / 密钥 / 需求 / 离线融合 / 模型加载 |

## 数字口径

| 口径 | 来源 | 关键数字 |
|---|---|---|
| 真实公开数据 LLVIP 10 组夜间 | `PROGRESS.md` 第 3 节 | 50 候选（单源 41 / 双源 9）；高 6 / 中 25 / 待确认 19；队列 20、推迟 30；证据 59；双源 IoU 0.7114 / 0.8028 / 0.9065；`llvip_190302` 配准异常封顶 3 条 |
| 演示批次 demo-night-10 | 本次截图 | v1：41/28/18/0，队列 41，推迟 46 → 复核一条「中」后 v2：42/27/18/0，队列 42，推迟 45 |
| 质量门禁 | 本机 `bash scripts/check.sh` | pytest 388 passed；web 20 passed；ruff / mypy 0 问题；secrets 56 files 0 problems；requirements 16 ids 0 problems；model-load sha256:2012ccfe1005e9a4 |

## 重新生成

```bash
python3 scripts/make_showcase_doc.py   # 需要系统 python3 的 python-docx 与 Pillow
```

截图原件只读取、不改写；文档中的手机端长图与超高截图按页面高度自动缩放，手机端只取顶部节选，完整长图见 `screenshots/`。
