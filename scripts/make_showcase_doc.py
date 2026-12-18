"""生成 doc/项目展示/夜瞳NightLens_项目展示与结果.docx（需要系统 python3 的 python-docx + Pillow）。

用法：python3 scripts/make_showcase_doc.py
截图原件在 doc/项目展示/screenshots/，脚本只读取，不改写。
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_intro_doc as base
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Inches, Pt

ROOT = Path(__file__).resolve().parents[1]
SHOTS = ROOT / "doc" / "项目展示" / "screenshots"
IMG1 = ROOT / "doc" / "images" / "图1_系统架构与主链路.png"
IMG2 = ROOT / "doc" / "images" / "图2_有边界研判Agent.png"
OUT = ROOT / "doc" / "项目展示" / "夜瞳NightLens_项目展示与结果.docx"

NAVY, BLUE, MUTED = base.NAVY, base.BLUE, base.MUTED
FONT = base.FONT
TMP = Path(tempfile.mkdtemp(prefix="nl-showcase-"))


def shot(doc, name: str, caption: str, max_w: float = 6.4, max_h: float = 8.2,
         crop_h: int | None = None) -> None:
    """按原始比例把截图放进文档：不拉伸，超高图按页高收缩；crop_h 只取顶部节选。"""
    src = SHOTS / name
    with Image.open(src) as im:
        w, h = im.size
        if crop_h is not None and crop_h < h:
            im = im.crop((0, 0, w, crop_h))
            h = crop_h
            tmp = TMP / f"crop-{name}"
            im.save(tmp, optimize=True)
            src = tmp
    width = min(max_w, max_h * w / h)
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(6)
    p.paragraph_format.space_after = Pt(2)
    p.paragraph_format.keep_with_next = True
    p.add_run().add_picture(str(src), width=Inches(width))
    c = doc.add_paragraph()
    c.alignment = WD_ALIGN_PARAGRAPH.CENTER
    c.paragraph_format.space_after = Pt(10)
    base.set_font(c.add_run(caption), 9, False, MUTED)


def build() -> Path:
    doc = Document()
    sec = doc.sections[0]
    sec.page_width = Inches(8.27)
    sec.page_height = Inches(11.69)
    sec.left_margin = Inches(0.9)
    sec.right_margin = Inches(0.9)
    sec.top_margin = Inches(0.85)
    sec.bottom_margin = Inches(0.8)
    base.add_page_number_footer(sec)

    normal = doc.styles["Normal"]
    normal.font.name = FONT
    normal.font.size = Pt(10.5)
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), FONT)

    # ---------------- 封面 ----------------
    base.para(doc, "", space_after=54)
    base.para(doc, "夜瞳 NightLens", 30, True, NAVY, WD_ALIGN_PARAGRAPH.CENTER, space_after=8)
    base.para(doc, "项目展示与结果 · 截图走查 · 全链路 · 亮点 · 数据", 15, False, BLUE, WD_ALIGN_PARAGRAPH.CENTER, space_after=20)
    base.para(
        doc,
        "10 张真实运行截图，覆盖「任务列表 → 批次简报 → 告警详情 → Agent 追问 → 复核回写 → "
        "复核记录 → 新版本简报 → 手机端 → 质量门禁」完整闭环；并给出全链路说明、核心亮点与真实数据结果。",
        11.5,
        False,
        MUTED,
        WD_ALIGN_PARAGRAPH.CENTER,
        space_after=26,
    )
    base.figure(doc, IMG1, "图 1  系统架构与确定性主链路（同《项目介绍》）", width=6.2)
    base.para(doc, "文档版本：2026-12-18（分支 main，含 spec 009 有边界研判 Agent）", 9.5, False, MUTED, WD_ALIGN_PARAGRAPH.CENTER)
    base.para(doc, "配套文件夹：doc/项目展示/（screenshots/ 为截图原件）", 9.5, False, MUTED, WD_ALIGN_PARAGRAPH.CENTER)
    doc.add_page_break()

    # ---------------- 1 展示说明 ----------------
    base.heading(doc, "1  展示说明：截图从哪里来，数字怎么读", 1)
    base.para(
        doc,
        "所有截图都是本机真实启动服务后用无头 Chrome 访问页面截取的，没有修图，也没有手填数字。"
        "界面截图使用仓库自带的演示批次 demo-night-10；公开真实数据的数字来自 LLVIP 10 组夜间批次，"
        "两者口径分开列在第 5 章，不混用。",
    )
    base.table(
        doc,
        ["口径", "来源", "用途"],
        [
            ["界面截图（第 3 章）", "本地 `python -m nightlens.api`，批次 demo-night-10（10 对演示配对图，融合 classical-laplacian，8 正常 / 2 配准异常），state.db 用副本", "展示界面与交互闭环"],
            ["演示批次数字（5.2 节）", "demo-night-10 报告 v1，以及截图 05 在副本上提交一次「确认」后的 v2", "展示复核前后变化"],
            ["真实数据结果（5.1 节）", "PROGRESS.md 记录的 LLVIP 10 组夜间真实配对图运行结果", "真实数据口径"],
            ["Agent 截图（04）", "本机未启动 Ollama，真实走的是降级路径：页面上明确显示「已降级为固定问答」", "展示可降级行为"],
            ["质量门禁（10）", "本机 `bash scripts/check.sh` 实际输出（388 单测 / 20 前端测试 / ruff / mypy / 密钥扫描 / 需求核对 / 离线融合 / 模型加载）", "展示可复现门禁"],
        ],
        widths=[1.35, 3.6, 1.55],
        size=8.5,
    )
    base.heading(doc, "1.1  截图清单", 2)
    base.table(
        doc,
        ["文件", "页面", "看什么"],
        [
            ["01-任务列表.png", "/", "批次列表、状态、版本、四级计数"],
            ["02-批次简报.png", "/batch/demo-night-10", "计数卡、超预算提示、复核队列（R2 理由、超预算徽标）、输入异常、导出入口"],
            ["03-告警详情.png", "/alarm/AL-cam_demo03-12", "等级/排名/理由、来源与融合派生标记、VLM 状态、追问入口、VI/IR 证据图、复核表单"],
            ["04-研判Agent追问.png", "同页追问后", "降级徽标、回答正文、refs（R2 + 两条证据）"],
            ["05-复核回写.png", "/alarm/AL-cam_demo02-1 提交后", "「已提交：报告版本 v2」、R4+R6 升一级、复核历史"],
            ["06-复核记录.png", "/batch/demo-night-10/reviews", "复核流水：结论、备注、复核人、时间、所属版本"],
            ["07-批次简报-v2.png", "/batch/demo-night-10", "v1/v2 版本切换、计数变化 42/27/18、队列 42、推迟 45"],
            ["08-手机端告警详情.png", "390px 视口", "单列布局、44px 触控、证据图上下堆叠、复核表单"],
            ["09-手机端批次简报.png", "390px 视口", "手机端简报与队列表格（可横向滚动）"],
            ["10-质量门禁终端.png", "终端", "check.sh 全量输出与「all checks passed」"],
        ],
        widths=[1.6, 1.75, 3.15],
        size=8.5,
    )

    # ---------------- 2 全链路 ----------------
    base.heading(doc, "2  全链路：一批夜间配对图是怎么变成简报的", 1)
    base.para(
        doc,
        "主链路是确定性的，没有大模型参与定级。每个环节只做一件事，产物落盘，可单测、可重放。"
        "下表按执行顺序列出 11 个环节，以及对应的代码模块与需求编号（NL-01 ~ NL-16）。",
    )
    base.table(
        doc,
        ["#", "环节", "做什么", "输入 → 输出", "模块", "需求"],
        [
            ["1", "接入", "扫描目录、VI/IR 配对、缺路跳过、16 MB 上限、断点续跑", "图像目录 → manifest", "ingest / manifest", "NL-01"],
            ["2", "质检 QC", "尺寸、亮度、清晰度、配准四类异常，夜间档阈值", "图像对 → 每对 QC 结论", "qc / preprocess", "NL-02"],
            ["3", "融合", "默认经典 Laplacian；可选 TarDAL-DT（Mac CPU 已验证）", "VI+IR → 融合图", "fuse", "NL-03"],
            ["4", "双源检测", "YOLOX-S 离线权重，分别在 VI / IR / 融合图出框", "图像 → 候选框", "detect / candidates", "NL-04"],
            ["5", "跨源关联", "IoU ≥ 0.5 判双源；融合框标记为「融合派生」，不冒充独立源", "候选框 → 单源 / 双源候选", "associate", "NL-05"],
            ["6", "规则定级", "R0–R7：R1 质量封顶、R2 双源重合高、R3 双源错位中、R4 单源融合中、R5 单源未融合待确认、R6/R7 VLM ±1 档、R0 驳回；D-018 后只看检测证据", "候选 → 等级 + 理由", "grade", "NL-08"],
            ["7", "排序与预算", "高风险优先；复核预算默认 20 条，高风险可超预算；写明推迟条数", "定级结果 → 队列 + deferred_count", "rank", "NL-09"],
            ["8", "证据裁剪", "按框贴边裁剪 VI/IR，内容寻址得到 evidence_id，白名单防穿越", "候选 → 证据图 + evidence_id", "crop / evidence", "NL-06 / NL-12"],
            ["9", "简报", "模板渲染 JSON + Markdown；渲染失败只出 JSON", "全部结果 → report.json / report.md", "report", "NL-10"],
            ["10", "落库与复核", "SQLite 存储；确认 / 驳回 / 仅备注追加记录并生成新版本，旧版本不改写", "报告 + 复核 → v1、v2 …", "store / review", "NL-11 / NL-13"],
            ["11", "展示与追问", "Web 四页 + 手机端；三类固定追问 + 有边界 Agent（只读、留痕、可降级）", "报告 → 工作台 / 手机端", "api / web / followup / agent", "NL-14 / NL-15 / NL-16"],
        ],
        widths=[0.22, 0.72, 2.35, 1.35, 1.05, 0.81],
        size=8,
    )

    base.heading(doc, "2.1  三条贯穿全链路的线", 2)
    base.bullet(doc, "每条告警都能点回证据图（evidence_id → HTTP 证据接口，200/404 有真实用例），每条复核都带复核人、时间与所属报告版本。", "证据线：")
    base.bullet(doc, "定级只由规则与检测证据决定；VLM 只做 R6/R7 的一档加减（D-018），不运行 VLM 时链路照常产出（截图 03 中「VLM 未运行」）。", "定级线：")
    base.bullet(doc, "复核不改旧报告：v1 原样保留，新增 v2，界面可切换版本查看（截图 07）。", "版本线：")

    base.heading(doc, "2.2  有边界研判 Agent（spec 009）", 2)
    base.figure(doc, IMG2, "图 2  有边界研判 Agent 的边界与降级路径", width=6.0)
    base.table(
        doc,
        ["约束", "实现"],
        [
            ["只读", "6 个只读工具：get_alarm / get_evidence / get_report_summary / list_queue / find_similar / list_reviews"],
            ["有步数上限", "最多 4 次工具调用；最后强制一次 force_answer；单步 5 s、总 10 s"],
            ["事实不由模型编", "模型只选工具与模板（A1–A5），回答正文与 refs 由工具结果确定性渲染并校验"],
            ["可降级", "无模型 / 超时 / 校验失败 → 降级为固定问答或拒答（agent_unavailable），页面明示「已降级」"],
            ["留痕", "每次调用写入 agent_traces；GET /api/v1/batches/{batch_id}/alarms/{alarm_id}/agent/traces 可查"],
        ],
        widths=[1.1, 5.4],
        size=8.5,
    )

    # ---------------- 3 截图走查 ----------------
    doc.add_page_break()
    base.heading(doc, "3  界面截图走查", 1)
    base.para(doc, "按值班员的真实操作顺序排列：先看任务，再看简报，点开告警，追问，复核，看记录，切版本，最后是手机端与门禁。")

    base.heading(doc, "3.1  任务列表（/）", 2)
    base.para(doc, "批次 demo-night-10 已定级，当前最新版本 v1，四级计数高 41 / 中 28 / 待确认 18 / 正常 0。")
    shot(doc, "01-任务列表.png", "截图 01  任务列表：批次、时间、状态、版本与四级计数")

    base.heading(doc, "3.2  批次简报（/batch/demo-night-10）", 2)
    base.para(
        doc,
        "顶部是四级计数与超预算提示（「今晚超预算，建议优先 cam_demo03-12 / cam_demo07-12 / cam_demo08-12」）；"
        "复核队列按排名列出，每条带规则理由与证据数，第 21 名起标注「超预算」；"
        "另有 46 条因复核预算推迟（预算 20 条）；底部是输入异常（cam_demo01、cam_demo09 配准异常）与报告导出。",
    )
    shot(doc, "02-批次简报.png", "截图 02  批次简报 v1（全页长图）：计数、超预算、复核队列、输入异常、导出")

    base.heading(doc, "3.3  告警详情（/alarm/AL-cam_demo03-12）", 2)
    base.para(
        doc,
        "排名 #1，等级高，理由 R2（双源命中且位置重合）。来源区写明独立源 2（vi / ir）、融合派生「是」，"
        "VLM 状态「未运行」；下方是 VI/IR 两张带框证据图、复核表单与复核历史。",
    )
    shot(doc, "03-告警详情.png", "截图 03  告警详情：等级、理由、来源、VLM 状态、追问入口、证据图与复核表单")

    base.heading(doc, "3.4  研判 Agent 追问", 2)
    base.para(
        doc,
        "在详情页输入「这条为什么是高？」。本机没有 Ollama，Agent 如实降级为固定问答，页面给出降级徽标；"
        "回答正文由工具结果确定性渲染：高，按 R2（双源命中且位置重合），双源框 IoU 0.70，并给出两条证据编号；"
        "refs 列出 R2 与两条证据。",
    )
    shot(doc, "04-研判Agent追问.png", "截图 04  研判 Agent 追问：降级徽标、确定性回答、refs 引用", max_h=7.4)

    base.heading(doc, "3.5  人工复核回写（/alarm/AL-cam_demo02-1）", 2)
    base.para(
        doc,
        "对一条「中」级告警提交「确认」（复核人：值班员 张，备注：夜间画面中车辆特征清晰，确认告警）。"
        "页面提示「已提交：报告版本 v2，最新等级 高」；理由变为 R4 single_source_fused + R6 vlm_confirmed 已确认，等级升一级；"
        "复核历史追加一行并标注所属版本 v2。注意该条是单源告警，证据区只有一张 VI 图。",
    )
    shot(doc, "05-复核回写.png", "截图 05  复核回写：提交确认后生成 v2，该条按 R6 升为高，复核历史落一行", max_h=7.6)

    base.heading(doc, "3.6  复核记录（/batch/demo-night-10/reviews）", 2)
    shot(doc, "06-复核记录.png", "截图 06  复核记录：结论、备注、复核人、时间、所属版本")

    base.heading(doc, "3.7  批次简报 v2 与版本切换", 2)
    base.para(
        doc,
        "v2 的计数变为高 42 / 中 27 / 待确认 18 / 正常 0，队列 42 条，推迟 45 条；顶部 v1 / v2 可切换，v1 内容保持原样。",
    )
    shot(doc, "07-批次简报-v2.png", "截图 07  批次简报 v2：版本切换（v2 选中），计数 42/27/18，推迟 45 条")

    base.heading(doc, "3.8  手机端（390px 视口）", 2)
    base.para(
        doc,
        "720px 断点以下切为单列，按钮高度 44px，证据图上下堆叠；手机端走局域网 + token 访问（D-016）。"
        "文档中展示顶部节选，完整长图见 screenshots/。",
    )
    shot(doc, "08-手机端告警详情.png", "截图 08  手机端告警详情（顶部节选）：单列布局、堆叠按钮与证据图、复核表单",
         max_w=2.6, max_h=7.2, crop_h=3900)
    shot(doc, "09-手机端批次简报.png", "截图 09  手机端批次简报（顶部节选）：计数卡与可横向滚动的队列表格",
         max_w=2.6, max_h=7.2, crop_h=3300)

    base.heading(doc, "3.9  质量门禁", 2)
    base.para(doc, "bash scripts/check.sh 在本机的实际输出，退出码 0。")
    shot(doc, "10-质量门禁终端.png", "截图 10  质量门禁：388 单测、20 前端测试、ruff、mypy、密钥、需求、离线融合、模型加载", max_w=6.0)

    # ---------------- 4 亮点 ----------------
    doc.add_page_break()
    base.heading(doc, "4  亮点", 1)
    base.table(
        doc,
        ["亮点", "具体做法", "证据"],
        [
            ["规则优先，大模型不掌权", "定级只由检测证据与 R0–R7 决定（D-018）；VLM 只做一档加减，关闭后链路照常出结果", "grade.py 22 条单测；截图 03「VLM 未运行」；LLVIP 高 6 / 中 25 / 待确认 19"],
            ["双源关联不注水", "融合框标为「融合派生」，不算独立源；双源需 IoU ≥ 0.5 才按 R2 判高", "LLVIP 9 条双源 IoU 最小 0.7114、中位 0.8028、最大 0.9065；截图 03 来源区"],
            ["证据可追溯", "证据按内容寻址（evidence_id），白名单 + 防路径穿越；报告里的编号可点回原图", "NL-06 / NL-12 用例；截图 03、04 refs"],
            ["复核不改历史", "复核追加记录并生成新版本报告，旧版本只读可切换", "截图 05 / 06 / 07；真实 LLVIP 复核 v1→v2 同样成立"],
            ["预算透明", "默认 20 条复核预算，高风险可超预算；简报直接写「推迟多少条」，队列标「超预算」", "截图 02：推迟 46 条；LLVIP：队列 20、推迟 30"],
            ["有边界的 Agent", "只读 6 工具、≤4 次调用、模板白名单、refs 校验、可降级、留痕", "spec 009；截图 04 降级徽标与确定性回答；agent_traces"],
            ["离线单机", "运行时不下载任何东西（D-002）；单进程 worker + SQLite（D-005）；模型加载哈希固定", "check.sh 的 fusion-offline 与 model-load（sha256:2012ccfe1005e9a4）"],
            ["手机端可复核", "局域网 + token 鉴权（D-016），720px 单列、44px 触控", "真实 curl：无 token 401、错 token 401、正确 token 200、POST /grade 403；截图 08 / 09"],
            ["门禁可复现", "一条 check.sh 跑完密钥、需求、离线融合、单测、lint、类型、前端、模型加载", "截图 10：388 passed / 20 passed / all checks passed"],
            ["边界诚实", "做与不做写进文档；未验证项单独列清单，不用「预计」充数", "第 5.4 节；决策记录 D-001 ~ D-019"],
        ],
        widths=[1.15, 3.05, 2.3],
        size=8,
    )

    # ---------------- 5 数据与结果 ----------------
    base.heading(doc, "5  数据与结果", 1)
    base.heading(doc, "5.1  真实公开数据：LLVIP 10 组夜间配对图", 2)
    base.para(doc, "数据来自公开数据集 LLVIP，不是合成数据。以下数字取自 PROGRESS.md 第 3 节。")
    base.table(
        doc,
        ["指标", "结果"],
        [
            ["配对并完成融合", "10 / 10"],
            ["候选总数", "50（单源 41，双源 9）"],
            ["定级结果", "高 6 / 中 25 / 待确认 19"],
            ["复核队列", "20 条（高风险超出预算）"],
            ["预算外推迟", "30 条"],
            ["证据图", "59 个"],
            ["质检异常", "llvip_190302 配准异常，3 条因质量降级封顶「待确认」"],
            ["双源 IoU（9 条）", "最小 0.7114 / 中位数 0.8028 / 最大 0.9065，全部高于 0.5 阈值"],
            ["复核链路", "确认一条「中」后报告 v1 → v2，该条按 R6 升为「高」，v1 保持原样"],
            ["手机端 token 冒烟", "无 token 401、错 token 401、正确 token 200、POST /grade 403"],
        ],
        widths=[1.4, 5.1],
        size=8.5,
    )

    base.heading(doc, "5.2  演示批次 demo-night-10：截图前后的变化", 2)
    base.para(
        doc,
        "演示批次共 10 对配对图，manifest 为 input-20261210T100312159930Z，融合后端 classical-laplacian，"
        "8 对正常、2 对配准异常（cam_demo01、cam_demo09）。在状态副本上提交一条「确认」后：",
    )
    base.table(
        doc,
        ["指标", "v1（复核前）", "v2（复核后）", "变化原因"],
        [
            ["高 / 中 / 待确认 / 正常", "41 / 28 / 18 / 0", "42 / 27 / 18 / 0", "AL-cam_demo02-1 由「中」按 R6 升为「高」"],
            ["复核队列", "41 条", "42 条", "该条 R4 单源融合 + R6 确认，排入队列（排名 #42）"],
            ["预算外推迟", "46 条", "45 条", "推迟条数随队列变化"],
            ["复核预算", "20 条（高风险可超出）", "20 条", "预算不变"],
            ["复核记录", "0 条", "1 条", "结论「确认」，复核人「值班员 张」，所属版本 v2"],
        ],
        widths=[1.45, 1.4, 1.4, 2.25],
        size=8.5,
    )

    base.heading(doc, "5.3  需求与门禁状态", 2)
    base.table(
        doc,
        ["项", "结果"],
        [
            ["需求追踪（NL-01 ~ NL-16）", "完成 10 项 / 进行中 6 项 / 未做 0 项；scripts/check_requirements.py：16 ids, 16 rows, 0 problems"],
            ["后端测试", "pytest 388 passed"],
            ["前端测试", "node --test 20 passed / 0 fail"],
            ["静态检查", "ruff All checks passed；mypy Success: no issues found in 31 source files"],
            ["安全与离线", "secrets：56 files scanned, 0 problems；fusion-offline ok；tardal model-load ok（sha256:2012ccfe1005e9a4）"],
            ["总门禁", "bash scripts/check.sh 退出码 0，all checks passed"],
        ],
        widths=[1.5, 5.0],
        size=8.5,
    )
    base.para(
        doc,
        "进行中的 6 项均已有实现与用例，缺的是演示机上的现场验证：NL-03/04（演示机 CUDA 性能与显存、检测耗时与召回）、"
        "NL-07（真实 VLM 抽样）、NL-14（真人视觉清单签字）、NL-15（真实手机热点走查）、NL-16（10 条真实告警抽样）。",
    )

    base.heading(doc, "5.4  尚未验证与已知风险（如实列出）", 2)
    base.table(
        doc,
        ["项", "现状", "影响"],
        [
            ["真实手机热点走查", "已做 390px 视口模拟与 token curl；未用真机连热点逐项走查", "NL-15 保持「进行中」"],
            ["演示机 CUDA 性能/显存", "Mac CPU 真实推理 10/10 通过；未在演示机测时延与显存", "NL-03 / NL-04 保持「进行中」"],
            ["真实 VLM 抽样", "接口与降级路径已完成，截图 04 即为无模型时的降级；未跑真实模型抽样", "NL-07 保持「进行中」"],
            ["框位 ±2px 肉眼核对", "证据图带框可看；逐条像素级核对未做", "不影响定级，属展示精度"],
            ["NL-16 10 条抽样", "三类追问单测与页面按钮已完成；10 条真实告警抽样待演示机 llvip10 批次", "NL-16 保持「进行中」"],
            ["跨机器证据哈希", "CPU / OpenCV 浮点与 SIMD 差异会导致证据哈希不同；模型加载哈希一致", "属预期行为，不用于跨机比对"],
            ["许可证", "TarDAL GPL-3.0；LLVIP 非商业研究许可需引用；Qwen2.5-VL-3B 非商业；M3FD 无明确许可仅本地实验", "对外分发前需逐项确认"],
            ["参赛资格（G1）", "属外部确认事项，代码层面无法消除", "最高风险项，需尽早确认"],
        ],
        widths=[1.25, 3.25, 2.0],
        size=8,
    )

    # ---------------- 6 复现 ----------------
    base.heading(doc, "6  复现命令", 1)
    base.table(
        doc,
        ["目的", "命令"],
        [
            ["全量门禁", "bash scripts/check.sh"],
            ["需求追踪", ".venv/bin/python scripts/check_requirements.py"],
            ["启动工作台（演示批次）", "python -m nightlens.api --state <state.db> --batch-root demo-night-10=<证据目录> --host 127.0.0.1 --port 8000"],
            ["局域网 + token（手机端）", "同上，加 --allow-lan --token <口令>"],
            ["重跑本展示文档", "python3 scripts/make_showcase_doc.py"],
        ],
        widths=[1.5, 5.0],
        size=8.5,
    )
    base.para(
        doc,
        "说明：截图使用 data/demo-night-10 的状态副本，复核操作只写入副本，不改动仓库里的演示数据。",
        9,
        False,
        MUTED,
    )

    # ---------------- 7 附件 ----------------
    base.heading(doc, "7  附件清单（doc/项目展示/）", 1)
    base.table(
        doc,
        ["文件", "内容"],
        [
            ["夜瞳NightLens_项目展示与结果.docx", "本文档"],
            ["README.md", "文件夹说明与截图索引"],
            ["screenshots/01-任务列表.png ~ 10-质量门禁终端.png", "10 张截图原件（未裁剪、未压缩；02/03/04/05/08/09 为全页长图）"],
        ],
        widths=[2.4, 4.1],
        size=8.5,
    )

    OUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(OUT)
    return OUT


if __name__ == "__main__":
    print(build())
