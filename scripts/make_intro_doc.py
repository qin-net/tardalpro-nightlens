"""生成 doc/夜瞳NightLens_项目介绍.docx（需要系统 python3 的 python-docx）。

用法：python3 scripts/make_intro_doc.py
"""

from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

ROOT = Path(__file__).resolve().parents[1]
IMG1 = ROOT / "doc" / "images" / "图1_系统架构与主链路.png"
IMG2 = ROOT / "doc" / "images" / "图2_有边界研判Agent.png"
OUT = ROOT / "doc" / "夜瞳NightLens_项目介绍.docx"

FONT = "Noto Sans SC"
NAVY = RGBColor(0x14, 0x21, 0x3D)
BLUE = RGBColor(0x25, 0x63, 0xEB)
MUTED = RGBColor(0x5B, 0x6B, 0x82)


def set_font(run, size: float = 10.5, bold: bool = False, color: RGBColor | None = None) -> None:
    run.font.name = FONT
    run.font.size = Pt(size)
    run.bold = bold
    if color is not None:
        run.font.color.rgb = color
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    rfonts.set(qn("w:eastAsia"), FONT)
    rfonts.set(qn("w:ascii"), FONT)
    rfonts.set(qn("w:hAnsi"), FONT)


def shade(cell, hex_fill: str) -> None:
    tc_pr = cell._element.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_fill)
    tc_pr.append(shd)


def para(doc, text: str = "", size: float = 10.5, bold: bool = False, color: RGBColor | None = None,
         align=None, space_after: float = 4, space_before: float = 0) -> object:
    p = doc.add_paragraph()
    if align is not None:
        p.alignment = align
    pf = p.paragraph_format
    pf.space_after = Pt(space_after)
    pf.space_before = Pt(space_before)
    pf.line_spacing = 1.35
    if text:
        set_font(p.add_run(text), size, bold, color)
    return p


def rich(doc, parts: list[tuple[str, bool]], size: float = 10.5, color: RGBColor | None = None) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.line_spacing = 1.35
    for text, bold in parts:
        set_font(p.add_run(text), size, bold, color)


def bullet(doc, text: str, bold_prefix: str | None = None) -> None:
    p = doc.add_paragraph(style="List Bullet")
    p.paragraph_format.space_after = Pt(3)
    p.paragraph_format.line_spacing = 1.35
    if bold_prefix:
        set_font(p.add_run(bold_prefix), 10.5, True, NAVY)
    set_font(p.add_run(text), 10.5)


def heading(doc, text: str, level: int) -> None:
    p = doc.add_heading(level=level)
    p.paragraph_format.space_before = Pt(14 if level == 1 else 10)
    p.paragraph_format.space_after = Pt(6)
    run = p.add_run(text)
    size = {0: 26, 1: 17, 2: 13, 3: 11.5}.get(level, 11.5)
    set_font(run, size, True, NAVY if level <= 2 else BLUE)


def table(doc, headers: list[str], rows: list[list[str]], widths: list[float] | None = None,
          size: float = 9, header_fill: str = "14213D") -> None:
    t = doc.add_table(rows=1, cols=len(headers))
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    hdr = t.rows[0].cells
    for i, h in enumerate(headers):
        hdr[i].text = ""
        p = hdr[i].paragraphs[0]
        p.paragraph_format.space_after = Pt(0)
        set_font(p.add_run(h), size, True, RGBColor(0xFF, 0xFF, 0xFF))
        shade(hdr[i], header_fill)
    for r_idx, row in enumerate(rows):
        cells = t.add_row().cells
        for i, val in enumerate(row):
            cells[i].text = ""
            p = cells[i].paragraphs[0]
            p.paragraph_format.space_after = Pt(0)
            p.paragraph_format.line_spacing = 1.2
            set_font(p.add_run(val), size, False, None)
            if r_idx % 2 == 1:
                shade(cells[i], "F1F5FA")
    if widths:
        for row in t.rows:
            for i, w in enumerate(widths):
                row.cells[i].width = Inches(w)
    para(doc, "", space_after=2)


def figure(doc, path: Path, caption: str, width: float = 6.5) -> None:
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(6)
    p.paragraph_format.space_after = Pt(2)
    p.add_run().add_picture(str(path), width=Inches(width))
    c = doc.add_paragraph()
    c.alignment = WD_ALIGN_PARAGRAPH.CENTER
    c.paragraph_format.space_after = Pt(10)
    set_font(c.add_run(caption), 9, False, MUTED)


def add_page_number_footer(section) -> None:
    footer = section.footer
    p = footer.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    set_font(p.add_run("夜瞳 NightLens · 项目介绍    —  "), 8.5, False, MUTED)
    run = p.add_run()
    for tag, text in (("begin", None), (None, "PAGE"), ("end", None)):
        if tag:
            fld = OxmlElement("w:fldChar")
            fld.set(qn("w:fldCharType"), tag)
            run._r.append(fld)
        else:
            instr = OxmlElement("w:instrText")
            instr.set(qn("xml:space"), "preserve")
            instr.text = text
            run._r.append(instr)
    set_font(run, 8.5, False, MUTED)
    set_font(p.add_run("  —"), 8.5, False, MUTED)


def build() -> Path:
    doc = Document()

    sec = doc.sections[0]
    sec.page_width = Inches(8.27)
    sec.page_height = Inches(11.69)
    sec.left_margin = Inches(0.9)
    sec.right_margin = Inches(0.9)
    sec.top_margin = Inches(0.85)
    sec.bottom_margin = Inches(0.8)
    add_page_number_footer(sec)

    normal = doc.styles["Normal"]
    normal.font.name = FONT
    normal.font.size = Pt(10.5)
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), FONT)

    # ---------------- 封面 ----------------
    para(doc, "", space_after=60)
    para(doc, "夜瞳 NightLens", 30, True, NAVY, WD_ALIGN_PARAGRAPH.CENTER, space_after=8)
    para(doc, "夜间双源图像告警研判工作台 · 项目介绍", 16, False, BLUE, WD_ALIGN_PARAGRAPH.CENTER, space_after=22)
    para(
        doc,
        "把一批夜间可见光 + 红外配对图，变成分级告警、证据卡、可追溯简报和人工复核记录；"
        "再用一个有边界的研判 Agent，把「为什么这么判」讲清楚。",
        11.5,
        False,
        MUTED,
        WD_ALIGN_PARAGRAPH.CENTER,
        space_after=30,
    )
    figure(doc, IMG1, "图 1  系统架构与确定性主链路", width=6.4)
    para(doc, "文档版本：2026-12-18（对应分支 main，含 spec 009 有边界研判 Agent）", 9.5, False, MUTED, WD_ALIGN_PARAGRAPH.CENTER)
    para(doc, "单机运行 · 断网可演示 · 规则与证据驱动 · 人机各司其职", 9.5, False, MUTED, WD_ALIGN_PARAGRAPH.CENTER)
    doc.add_page_break()

    # ---------------- 1 项目概述 ----------------
    heading(doc, "1  项目概述", 1)
    heading(doc, "1.1  一句话定位", 2)
    para(
        doc,
        "夜瞳 NightLens 面向夜间安防/值守场景：输入一个批次（batch）的夜间可见光（VI）与红外（IR）配对图像，"
        "输出按风险排序的分级告警队列、每条告警的证据图和可追溯的规则理由，以及一份批次简报；"
        "值班员在 Web 工作台或手机端完成人工复核，复核结果追加写回并生成新版本报告。"
        "在此之上提供一个有边界的研判 Agent，用自由提问的方式解释定级依据、证据位置、处置优先级、相似对比与复核历史。",
    )
    para(
        doc,
        "产品的核心承诺是：在一个班的复核预算（默认 20 条）之内，把最该看的排到前面，把不该看的挡在外面，"
        "并让每一条结论事后都能追溯到证据和复核人。",
        10.5,
        True,
        NAVY,
    )

    heading(doc, "1.2  要解决的三个问题", 2)
    bullet(doc, "夜间监控产生大量疑似目标，值班员时间有限，无法逐条查看；需要先看最该看的。", "告警疲劳：")
    bullet(doc, "单张图、单个模型给出的「有人/有车」缺少依据，说不清为什么判为高风险，也无法核对。", "判断没有依据：")
    bullet(doc, "交接班时只能凭记忆描述「昨晚看了哪几条、结论是什么」，难以复核与审计。", "记录靠记忆：")

    heading(doc, "1.3  产品边界：做什么，不做什么", 2)
    table(
        doc,
        ["类别", "内容"],
        [
            ["做", "批量（非实时）夜间配对图处理；双源检测与跨源关联；规则定级与排序预算；证据裁剪与追溯；模板简报；人工复核与版本化；Web 工作台与手机复核端；有边界研判 Agent（只读、留痕、可降级）"],
            ["不做", "实时视频流处理；自动报警或联动；人脸/车牌等身份识别；端侧推理；公网部署；伪造指标"],
            ["硬约束", "所有模型本地加载，运行时禁止下载（D-002）；单机单进程 worker + SQLite（D-005）；只用 LLVIP 公开数据，M3FD 仅本地实验（D-010）"],
        ],
        widths=[0.9, 5.6],
    )

    heading(doc, "1.4  关键数字", 2)
    table(
        doc,
        ["维度", "数值"],
        [
            ["需求条目", "NL-01 ～ NL-16 共 16 条：完成 10 项，进行中 6 项，未做 0 项"],
            ["真实数据（LLVIP 10 组夜间）", "50 个候选（单源 41 / 双源 9）；定级 高 6 / 中 25 / 待确认 19；队列 20 条，推迟 30 条；证据图 59 张"],
            ["双源关联质量", "9 条双源候选 IoU 最小 0.7114、中位数 0.8028、最大 0.9065（阈值 0.5）"],
            ["自动化测试", "pytest 388 通过；ruff 0 问题；mypy 0 问题；前端 node 测试 20 通过"],
            ["研判 Agent", "6 个只读工具、5 个回答模板（A1–A5）、最多 4 次工具调用、单步 5 秒 / 总预算 10 秒"],
        ],
        widths=[1.5, 5.0],
    )

    # ---------------- 2 场景与工作流 ----------------
    heading(doc, "2  使用场景与工作流", 1)
    heading(doc, "2.1  目标用户与使用节奏", 2)
    para(
        doc,
        "典型用户是园区、厂区夜班值班员。使用节奏不是盯屏实时告警，而是「事后批量复核」："
        "每 2 小时或交班前处理一个批次，交付物是一份夜间巡查情况记录（简报 + 复核记录）。",
    )
    heading(doc, "2.2  一次典型使用流程", 2)
    steps = [
        ("1. 跑批次", "一条命令处理一个批次目录：扫描配对 → 质检 → 融合 → 双源检测 → 关联 → 定级 → 排序预算 → 裁剪证据 → 生成简报。"),
        ("2. 看简报", "打开 Web 工作台「批次简报」页：看各级计数、按等级排序的队列、超预算提示与推迟条数。"),
        ("3. 点告警", "进入「告警详情」页：可见光 / 红外 / 裁剪三张图，检测框画在原图坐标上；下方列出规则码、理由、证据。"),
        ("4. 追问（可选）", "用固定追问按钮或自由输入框向研判 Agent 提问，例如「这条为什么是高？」「和同批相似的比呢？」。"),
        ("5. 人工复核", "选择「确认 / 驳回 / 仅备注」并填写备注，提交后生成新的报告版本（vN → vN+1），旧版本保持原样可打开。"),
        ("6. 手机复核（可选）", "同一局域网内用手机打开页面，输入一次性访问码后，可查看告警三图并提交复核。"),
    ]
    for title, body in steps:
        bullet(doc, body, title + "：")

    heading(doc, "2.3  角色与权限", 2)
    bullet(doc, "默认本机访问无需 token；开启局域网访问（D-016）后，/api/v1/* 需要 Bearer token，否则 401。")
    bullet(doc, "手机端只允许只读查询与提交复核；POST /grade 在带 token 的局域网模式下返回 403，防止误触发重算。")
    bullet(doc, "复核记录匿名化：只记录复核人填写的显示名，不做账号体系，不识别真实身份。")

    # ---------------- 3 系统总览 ----------------
    heading(doc, "3  系统总览", 1)
    heading(doc, "3.1  分层架构", 2)
    para(
        doc,
        "系统分为四层：输入层接收 VI/IR 配对图并组成批次；确定性主链路完成从质检到简报的九步处理；"
        "数据与状态层由 SQLite 状态库、内容寻址的证据图库、版本化简报产物和可选的 VLM 复核组成；"
        "应用与交互层包括 Web 工作台、人工复核回写、有边界研判 Agent 与手机复核端。",
    )
    bullet(doc, "批次接入、图像对质检、图像融合、双源检测、跨源关联、规则定级、排序预算、证据裁剪、模板简报。", "主链路九步：")
    bullet(doc, "全部由确定性代码与本地模型完成，不依赖云端大模型；关掉 VLM 仍能产出高危告警与简报。", "确定性：")
    bullet(doc, "主链路产出的每个候选都带 evidence_id 与规则码，报告、复核、Agent 回答都引用这些 id。", "证据驱动：")

    heading(doc, "3.2  主链路九步", 2)
    table(
        doc,
        ["步骤", "需求", "做什么", "产出"],
        [
            ["批次接入", "NL-01", "扫描目录、按摄像头 + 时间配对 VI/IR；缺路跳过不中断；重复/格式错误进 rejected[]", "batch / pair 清单"],
            ["图像对质检", "NL-02", "尺寸、亮度、清晰度、配准粗检；夜间低照度单独一档，不当缺陷", "ok / degraded / reject + 原因码"],
            ["图像融合", "NL-03", "默认经典 Laplacian 融合；可选 TarDAL-DT（本地权重，离线）", "融合图、耗时、版本"],
            ["双源检测", "NL-04", "YOLOX-S 分别跑 VI、IR，融合图补召回", "三路结构化检测框"],
            ["跨源关联", "NL-05", "VI↔IR 框按 IoU 关联成候选；融合框只回填为派生命中，不投票", "候选 candidate（含 derived）"],
            ["规则定级", "NL-08", "按 R0–R7 规则定级，只用检测证据；质量降级封顶", "高 / 中 / 待确认 + 规则码"],
            ["排序预算", "NL-09", "按等级与规则排序，前 20 条入复核队列；高风险可超预算并提示", "queue、deferred_count"],
            ["证据裁剪", "NL-06", "按框留边距裁剪，内容寻址生成 evidence_id，可点回原图坐标", "证据图 + evidence_id"],
            ["模板简报", "NL-10", "渲染批次概览、分级计数、证据卡、输入异常；失败时仍输出 JSON", "report.json / report.md"],
        ],
        widths=[0.85, 0.5, 3.55, 1.6],
        size=8.5,
    )

    heading(doc, "3.3  数据对象", 2)
    table(
        doc,
        ["对象", "含义", "关键字段"],
        [
            ["batch（批次）", "一次处理任务的全部输入与结果", "batch_id、状态、报告版本"],
            ["clip / pair", "按摄像头与时间组织的片段 / 配对图", "VI 路径、IR 路径、质检状态"],
            ["candidate（候选）", "跨源关联后得到的目标候选", "support、n_independent、derived_fused、evidence_ids"],
            ["alarm（告警）", "候选定级后的对外条目", "id（AL-<候选>）、level、rank、rule、reason_codes"],
            ["evidence（证据）", "内容寻址的裁剪图或原图", "evidence_id、kind、URL"],
            ["report（简报）", "版本化报告", "version、queue、review_budget、deferred_count"],
            ["review（复核）", "人工复核追加记录", "alarm_id、verdict、note、reviewer、report_version"],
            ["agent_trace", "研判 Agent 调用留痕", "trace_id、question、steps、refs、refused、degraded、fallback"],
        ],
        widths=[1.3, 2.5, 2.7],
        size=8.5,
    )

    # ---------------- 4 关键机制 ----------------
    heading(doc, "4  关键机制详解", 1)

    heading(doc, "4.1  质检与质量降级", 2)
    para(
        doc,
        "每个图像对会被判为 ok、degraded 或 reject。夜间低照度单独归入夜间档，不当作缺陷（D-013）。"
        "reject 不生成告警；degraded 的候选最终等级封顶为「待确认」（R1），并在理由中写明 quality_degraded。"
        "真实 LLVIP 10 组中，llvip_190302 配准异常，3 条候选因质量降级被封顶为待确认。",
    )

    heading(doc, "4.2  图像融合（可插拔）", 2)
    bullet(doc, "默认使用经典 Laplacian 融合，不依赖 GPU，保证断网和 CPU 环境也能完整跑通。")
    bullet(doc, "可选 TarDAL-DT 融合：官方实现以 vendored 方式保留（GPL-3.0，D-001），权重离线放置，已在 Mac CPU 上真实推理 10/10；演示机 CUDA 性能仍待实测（D-017）。")
    bullet(doc, "融合图仅作为派生视图：它产生的检测框标记 derived，不参与 VI↔IR 一致性计算（D-006）。")

    heading(doc, "4.3  双源检测与跨源关联", 2)
    bullet(doc, "同一检测器（YOLOX-S）分别跑 VI、IR 两路，融合图补召回；检测后端可插拔，未接入时显式失败（D-014、D-015）。")
    bullet(doc, "VI 与 IR 的框按 IoU 关联成候选；双源命中且 IoU ≥ 0.5 视为同一目标；单源候选保留，不会被丢弃。")
    bullet(doc, "融合框只作为派生命中（derived）回填，绝不单独构成「双源一致」的证据。")

    heading(doc, "4.4  规则定级 R0–R7", 2)
    table(
        doc,
        ["规则", "条件", "结果", "理由码"],
        [
            ["R2", "双源候选且 IoU ≥ 0.5", "高", "double_source_matched"],
            ["R3", "双源候选但未对齐", "中", "double_source_misaligned"],
            ["R4", "单源候选且有融合派生命中", "中", "single_source_fused"],
            ["R5", "单源候选且无融合派生", "待确认", "single_source_unfused"],
            ["R6", "VLM 复核确认，等级升一档（仅 R6/R7 可调）", "升一档", "vlm_confirmed"],
            ["R7", "VLM 复核否认，等级降一档", "降一档", "vlm_denied"],
            ["R1", "图像对质检为 degraded，最终封顶", "待确认（封顶）", "quality_degraded"],
            ["R0", "质检 reject 或无候选", "不生成告警", "—"],
        ],
        widths=[0.55, 3.1, 1.35, 1.5],
        size=8.5,
    )
    para(
        doc,
        "D-018 明确：定级只用检测证据，VLM 不决定等级，只在 R6/R7 上做一档加减。"
        "这样即使 VLM 不可用，高危告警仍能稳定产出。",
    )

    heading(doc, "4.5  排序与复核预算", 2)
    para(
        doc,
        "告警按等级与规则排序，前 20 条进入复核队列（review_budget）。高风险告警可以超出预算进入队列，"
        "简报中会明确写出推迟条数（deferred_count）与优先建议。超预算只是提示，不是硬拦截，由人决定先看哪条。",
    )

    heading(doc, "4.6  证据链", 2)
    bullet(doc, "每条结论绑定 evidence_id；裁剪图留边距、贴边安全截取，内容寻址生成 ID。")
    bullet(doc, "证据可通过 HTTP 接口按 ID 取回；对路径穿越与符号链接逃逸有白名单防护（NL-12）。")
    bullet(doc, "告警详情页把框画在原图坐标上，可核对裁剪图与原始检测位置；追问回答中的 refs 也必须引用真实的证据/规则/队列/复核 ID。")

    heading(doc, "4.7  模板简报与版本化", 2)
    bullet(doc, "输出 report.json 与 report.md；渲染失败时降级为仅输出 JSON，仍算交付。")
    bullet(doc, "人工复核是追加写：每次提交新增一条 review，并重算生成新版本报告；旧版本文件保留可打开，原结论不被改写。")
    bullet(doc, "同一台机器重复运行同一批次产物一致；不同机器因 CPU/OpenCV 浮点差异，证据图哈希可能不同（模型加载哈希跨机一致）。")

    heading(doc, "4.8  VLM 复核（可选）", 2)
    para(
        doc,
        "VLM 使用本机 Ollama 上的 Qwen2.5-VL-3B（非商业研究许可），对框内目标给出「人 / 车 / 动物或热源 / 看不清」等复核意见，"
        "只作用于 R6/R7 的一档加减；可用 --no-vlm 关闭，不影响主链路产出。",
    )

    # ---------------- 5 Agent ----------------
    heading(doc, "5  有边界研判 Agent（spec 009 / D-019）", 1)
    para(
        doc,
        "为了让「追问」从三类固定问题扩展到自由提问，同时不破坏系统「可追溯、可降级」的底线，"
        "项目采用「有边界 Agent」而不是全自由 Agent：本地文本模型只负责选择工具和回答模板、决定引用哪些 ID；"
        "所有事实句由确定性渲染器用工具返回的数据生成。",
    )
    figure(doc, IMG2, "图 2  有边界研判 Agent：只读工具、确定性渲染、可降级", width=6.4)

    heading(doc, "5.1  为什么这样设计", 2)
    bullet(doc, "模型不接触写接口，只调用固定白名单的 6 个只读工具，不能改等级、写复核或改变报告版本。")
    bullet(doc, "模型输出严格 JSON 决策（tool / answer / refuse），任何非法输出、超时、超步数或伪造引用都会触发降级。")
    bullet(doc, "降级目标是已有的 008 三类固定问答；没有对应映射时明确拒答「当前无法使用研判助手」，绝不编造。")
    bullet(doc, "每次调用追加一条 agent_traces 记录，便于复盘与验收。")

    heading(doc, "5.2  六个只读工具", 2)
    table(
        doc,
        ["工具", "作用", "关键返回"],
        [
            ["get_alarm", "读取指定告警", "id、level、rank、reason_codes、evidence_ids、support 框、derived、evidence_kinds"],
            ["get_evidence", "检查证据是否存在", "evidence_id、kind、exists、url"],
            ["get_report_summary", "批次简报摘要", "各级计数、review_budget、deferred_count、over_budget、suggestion、queue_length"],
            ["list_queue", "查看队列前 N 条", "limit 默认 5、范围 1–20（越界返回 invalid_limit）；items 含 id、level、rank、reason_codes"],
            ["find_similar", "找同批相似告警", "limit 默认 3、范围 1–3；优先同 reason_code，其次同 level；排除自身；含 matched_on、shared_codes"],
            ["list_reviews", "查看复核历史", "按时间倒序：verdict、note、reviewer、created_at、report_version"],
        ],
        widths=[1.2, 1.25, 4.05],
        size=8.5,
    )

    heading(doc, "5.3  决策循环与预算", 2)
    bullet(doc, "Planner 默认使用本机 Ollama 文本模型 qwen2.5:3b（环境变量 NIGHTLENS_AGENT_MODEL 可覆盖），temperature=0，输出 JSON。")
    bullet(doc, "每一步只允许一个决策：action = tool（调用工具）、answer（选模板 + refs）或 refuse（拒答）。")
    bullet(doc, "最多 4 次工具调用（MAX_STEPS）；用尽后上下文会附带 force_answer 标记，要求模型直接给出回答模板或拒答；若仍请求工具则降级。")
    bullet(doc, "单步超时 5 秒，总预算 10 秒；超出预算直接降级，不再调用模型。")

    heading(doc, "5.4  回答模板 A1–A5", 2)
    table(
        doc,
        ["模板", "回答的问题", "说明"],
        [
            ["A1", "这条为什么是这个等级？", "复用 008 定级依据回答：等级、规则码、双源 IoU 等"],
            ["A2", "证据在哪？", "复用 008 证据位置回答：证据 ID、URL、检测框坐标"],
            ["A3", "今晚先看哪几条？", "复用 008 优先级回答：复核预算、队列、推迟条数"],
            ["A4", "和同批相似的比呢？", "新增：调用 find_similar 对比同批相似告警（共享理由码 / 等级），不包含自身"],
            ["A5", "之前谁复核过？", "新增：调用 list_reviews 列复核历史；无记录时明确回答「没有复核记录。」"],
        ],
        widths=[0.6, 2.0, 3.9],
        size=8.5,
    )

    heading(doc, "5.5  refs 校验与确定性渲染", 2)
    bullet(doc, "回答中的每个引用（rule / evidence / queue / review）必须来自本次工具调用结果或固定规则码表；出现伪造 ID 即降级，且伪造 ID 不会出现在回答中。")
    bullet(doc, "渲染器只用工具返回的数据拼装事实句；模型只决定「用哪个模板、引用哪些 ID」，不自由生成事实。")
    bullet(doc, "相同输入 + 相同工具结果，渲染输出完全一致（可复算、可测试）。")

    heading(doc, "5.6  拒答、降级与审计", 2)
    table(
        doc,
        ["触发条件", "系统行为"],
        [
            ["问题超出支持范围（out_of_scope）", "refused=true，回答固定范围说明，missing=[\"supported_questions\"]"],
            ["证据不足（insufficient_evidence）", "refused=true，missing=[\"insufficient_evidence\"]，不猜测"],
            ["模型不可用 / 非 JSON / 非法模板 / 伪造 ref / 未知工具 / 超步数 / 超时", "degraded=true：回退 008 固定问答（fallback=\"fixed\"）；无对应固定问题时拒答（missing=[\"agent_unavailable\"]）"],
            ["空问题、超 200 字", "HTTP 422 校验错误"],
            ["批次 / 告警不存在", "HTTP 404（batch_not_found / alarm_not_found）"],
            ["每次调用", "追加 agent_traces：trace_id、question（截断至 200 字）、steps、refs、refused、degraded、fallback、created_at"],
        ],
        widths=[2.6, 3.9],
        size=8.5,
    )
    para(
        doc,
        "接口：POST /api/v1/batches/{batch_id}/alarms/{alarm_id}/agent（body: {\"question\": 1–200 字}），"
        "返回 {answer, refs, refused, missing, degraded, fallback, steps, trace_id}；"
        "GET .../agent/traces?limit=20（1–100）返回历史留痕。Web 详情页提供输入框与「工具调用（N）」折叠区。",
        9.5,
        False,
        MUTED,
    )

    # ---------------- 6 客户端与服务端 ----------------
    heading(doc, "6  客户端与服务端", 1)
    heading(doc, "6.1  Web 工作台（四页）", 2)
    bullet(doc, "任务列表：批次、时间、各级数量、最新报告版本。", "任务列表：")
    bullet(doc, "计数、按等级排序的队列、超预算与推迟提示、JSON / Markdown 导出。", "批次简报：")
    bullet(doc, "可见光 / 红外 / 裁剪三张图，框画在原图坐标上，理由码、固定追问按钮、自由提问输入框、复核表单。", "告警详情：")
    bullet(doc, "按时间倒序展示判定、备注、复核人、对应报告版本。", "复核记录：")
    para(doc, "前端为静态页 + 原生 JS，无构建链、无外部 CDN、无 innerHTML / eval（D-011）。", 9.5, False, MUTED)

    heading(doc, "6.2  手机复核端", 2)
    bullet(doc, "复用同一套页面，响应式单列布局（720px 断点），触控按钮高度 44px。")
    bullet(doc, "局域网 + 一次性访问码（token）鉴权（D-016）；无 token 或错误 token 返回 401，提交失败明确提示「未提交，请重试」。")
    bullet(doc, "原图仅在演示机与团队手机之间的局域网/热点内传输，不上传公网。")

    heading(doc, "6.3  API 一览（主要接口）", 2)
    table(
        doc,
        ["方法与路径", "作用"],
        [
            ["GET  /api/v1/batches", "批次列表"],
            ["POST /api/v1/batches/{batch_id}/grade", "触发重算（局域网 token 模式下 403）"],
            ["GET  /api/v1/batches/{batch_id}/report", "最新报告 JSON"],
            ["GET  /api/v1/batches/{batch_id}/report.md", "最新报告 Markdown"],
            ["GET  /api/v1/batches/{batch_id}/alarms/{alarm_id}", "告警详情（含三图与理由）"],
            ["GET  /api/v1/batches/{batch_id}/evidence/{evidence_id}", "证据图（内容寻址）"],
            ["POST /api/v1/batches/{batch_id}/alarms/{alarm_id}/ask", "008 固定追问（三类）"],
            ["POST /api/v1/batches/{batch_id}/alarms/{alarm_id}/agent", "009 研判 Agent 自由提问"],
            ["GET  /api/v1/batches/{batch_id}/alarms/{alarm_id}/agent/traces", "Agent 调用留痕"],
            ["GET  /api/v1/batches/{batch_id}/reviews", "批次复核记录"],
            ["POST /api/v1/alarms/{alarm_id}/review", "提交复核（确认 / 驳回 / 仅备注）"],
            ["POST /api/v1/jobs · GET /api/v1/jobs/{job_id}", "任务队列与进度（单进程 worker）"],
        ],
        widths=[3.9, 2.6],
        size=8.5,
    )

    heading(doc, "6.4  安全与隐私", 2)
    bullet(doc, "所有模型、数据、证据均在本机；运行时禁止下载权重（D-002）。")
    bullet(doc, "不做人脸、车牌等身份识别；复核人仅显示手填名称。")
    bullet(doc, "前端无外部资源引用，无 innerHTML / document.write / eval。")
    bullet(doc, "证据读取有白名单与路径穿越、符号链接逃逸防护。")

    # ---------------- 7 技术架构 ----------------
    heading(doc, "7  技术架构与选型", 1)
    heading(doc, "7.1  技术栈", 2)
    table(
        doc,
        ["层次", "选型", "说明"],
        [
            ["后端", "Python 3.10+、FastAPI、uvicorn", "REST API；Pydantic 校验"],
            ["任务与存储", "单进程 worker + 线程池 + SQLite（WAL）", "不引入 Celery / Redis（D-005）；本地文件保存证据与报告"],
            ["视觉模型", "PyTorch、TarDAL（融合，GPL-3.0）、YOLOX-S/M（检测）、OpenCV、NumPy、Pillow", "权重离线放置（D-002、D-015）"],
            ["VLM", "Qwen2.5-VL-3B（本机 Ollama）", "仅复核加减一档（D-018），可关闭"],
            ["文本模型（Agent）", "qwen2.5:3b（本机 Ollama，可配置）", "只输出 JSON 决策，不写事实（D-019）"],
            ["前端", "静态 HTML/CSS/原生 JS", "无构建链（D-011）；node --test 测纯函数"],
            ["手机端", "响应式 Web + 局域网 token", "不要求安装 App（D-016）"],
            ["测试与门禁", "pytest、ruff、mypy、node --test、scripts/check.sh", "一条命令跑全部门禁"],
        ],
        widths=[1.2, 2.5, 2.8],
        size=8.5,
    )

    heading(doc, "7.2  代码结构", 2)
    table(
        doc,
        ["路径", "职责"],
        [
            ["nightlens/", "后端包：ingest、qc、fuse、detect、associate、grade、rank、crop、report、review、verify、vlm、followup、agent、agent_tools、api、store、worker、jobs、pipeline 等"],
            ["web/", "静态前端：app.js（页面渲染）、logic.js（纯函数，可单测）、style.css"],
            ["tests/", "pytest 测试与 tests/web/logic.test.js 前端单测"],
            ["specs/", "规格切片 001–009、DECISIONS.md、REQUIREMENTS.md"],
            ["scripts/", "门禁脚本 check.sh / check.ps1、离线检查、需求映射检查、配图脚本"],
            ["doc/", "项目介绍文档与配图（本文件）"],
        ],
        widths=[1.4, 5.1],
        size=8.5,
    )

    heading(doc, "7.3  关键决策摘要（D-001 ～ D-019）", 2)
    table(
        doc,
        ["编号", "决策", "要点"],
        [
            ["D-001", "保留 GPL-3.0 的 TarDAL，不重写融合", "许可单独说明"],
            ["D-002", "权重离线化，禁止运行时下载", "断网可演示"],
            ["D-005", "单进程 worker + 线程池 + SQLite", "不引 Celery / Redis"],
            ["D-006", "一致性只在 VI 与 IR 间计算，融合图为派生视图", "derived 不投票"],
            ["D-007", "演示机需 NVIDIA；Mac 只做前端与接口联调", "Mac 耗时不可写进材料"],
            ["D-010", "数据只用 LLVIP；Qwen2.5-VL-3B 按非商业研究许可", "M3FD 仅本地实验"],
            ["D-011", "前端静态页 + 原生 JS", "无构建链、无 CDN"],
            ["D-016", "手机端局域网 + 一次性 token", "不做公网部署"],
            ["D-017", "TarDAL-DT 在 Mac CPU 接入，默认仍 classical", "演示机 CUDA 待测"],
            ["D-018", "定级只用检测证据，VLM 只做一档加减", "VLM 不在关键路径"],
            ["D-019", "研判 Agent 只读、只选工具和模板，事实由渲染器生成", "留痕 + 降级"],
        ],
        widths=[0.6, 3.2, 2.7],
        size=8.5,
    )

    # ---------------- 8 验证 ----------------
    heading(doc, "8  验证与结果", 1)
    heading(doc, "8.1  真实数据结果（LLVIP 10 组夜间）", 2)
    table(
        doc,
        ["指标", "数值"],
        [
            ["配对并完成融合", "10 / 10"],
            ["候选总数", "50（单源 41 / 双源 9）"],
            ["定级结果", "高 6 / 中 25 / 待确认 19"],
            ["复核队列 / 推迟", "20 条 / 30 条"],
            ["证据图", "59 个"],
            ["双源 IoU", "最小 0.7114 / 中位数 0.8028 / 最大 0.9065（阈值 0.5 无需调整）"],
            ["异常", "llvip_190302 配准异常，3 条因质量降级封顶「待确认」"],
            ["复核链路", "确认一条「中」后报告 v1 → v2，该条按 R6 升为「高」，v1 保持原样"],
        ],
        widths=[1.8, 4.7],
        size=8.5,
    )

    heading(doc, "8.2  质量门禁", 2)
    para(doc, "最近一次完整门禁（含 spec 009 新增测试）：", 10.5)
    for line in [
        "bash scripts/check.sh",
        "  pytest: 388 passed（原有 356 条断言不变，新增 32 条 Agent 相关测试）",
        "  ruff:   0",
        "  mypy:   0（31 个文件）",
        "  web:    20 passed（node --test）",
        "  model-load: ok",
        "  exit:   0",
        ".venv/bin/python scripts/check_requirements.py",
        "  requirements: 16 ids, 16 rows, 0 problems",
    ]:
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(0)
        p.paragraph_format.line_spacing = 1.15
        p.paragraph_format.left_indent = Inches(0.2)
        set_font(p.add_run(line), 9, False, NAVY)
    para(doc, "", space_after=4)

    heading(doc, "8.3  测试覆盖重点", 2)
    bullet(doc, "规则定级 R0–R7 共 22 条单测；降级、排序预算、简报版本、复核回写均有自动化用例。")
    bullet(doc, "证据路径穿越与符号链接逃逸被拒；证据 HTTP 200/404 有真实用例。")
    bullet(doc, "Agent：工具白名单只读、参数越界、缺失资源、伪造 ref、非法模板、未知工具、超步数强制收尾、超时、Prompt 注入无法改写报告/复核、渲染确定性、trace 追加与截断。")
    bullet(doc, "鉴权：无 token 401、错 token 401、正确 token 200、局域网模式 POST /grade 403。")

    # ---------------- 9 状态 ----------------
    heading(doc, "9  当前状态与后续计划", 1)
    heading(doc, "9.1  需求完成情况", 2)
    para(doc, "统计口径：完成 = 有自动化证据，且不依赖演示机、外部数据或人工签字。")
    table(
        doc,
        ["功能", "内容", "状态"],
        [
            ["NL-01 批次接入", "扫描、配对、缺路跳过、断点续跑", "完成"],
            ["NL-02 图像对质检", "四类异常各有用例；夜间档固定", "完成"],
            ["NL-03 图像融合", "经典后端完成；TarDAL-DT Mac CPU 10/10；演示机 CUDA 性能未测", "进行中"],
            ["NL-04 双源检测", "YOLOX-S 离线接入；真实 10 组出 50 候选；耗时召回待演示机", "进行中"],
            ["NL-05 跨源关联", "单源保留、融合派生不投票、9 条双源全部关联", "完成"],
            ["NL-06 候选裁剪", "贴边截取、内容寻址、可点回原图坐标", "完成"],
            ["NL-07 VLM 复核", "接口与降级完成；不决定等级；真实模型抽样未做", "进行中"],
            ["NL-08 规则定级", "D-018 后仅检测证据定级；R0–R7 用例齐全", "完成"],
            ["NL-09 排序预算", "排序、预算、超预算提示、推迟条数已落盘", "完成"],
            ["NL-10 模板简报", "JSON + Markdown；失败只出 JSON；两次运行一致", "完成"],
            ["NL-11 复核回写", "确认 / 驳回 / 仅备注；追加并出新版本", "完成"],
            ["NL-12 证据链", "白名单、路径防护、HTTP 200/404 用例", "完成"],
            ["NL-13 降级续跑", "关融合 / 关 VLM / 截断尾行续跑各演示一次", "完成"],
            ["NL-14 Web 四页", "四页、复核、版本刷新、轮询、追问入口可用；人工视觉清单未签字", "进行中"],
            ["NL-15 手机复核端", "局域网 token、401/403、单列、44px 触控完成；真实手机走查未做", "进行中"],
            ["NL-16 追问 / 研判 Agent", "008 固定问答 + 009 有边界 Agent 代码与单测完成；真实模型 10 条抽样待演示机", "进行中"],
        ],
        widths=[1.4, 4.1, 0.7],
        size=8,
    )
    para(doc, "汇总：完成 10 项，进行中 6 项，未做 0 项。", 10.5, True, NAVY)

    heading(doc, "9.2  尚未闭环的验收项", 2)
    bullet(doc, "演示机 + NVIDIA 显卡：融合 / 检测耗时、显存、CUDA 一致性（S-001）。", "性能实测：")
    bullet(doc, "真实手机连热点完成「打开 → 看三图 → 确认 → 演示机见 v2」。", "手机走查：")
    bullet(doc, "演示机上的真实 VLM 抽样；NL-16 / Agent 的 10 条真实告警抽样（A1–A5 ×2 + 3 条拒答/注入探针）。", "真实模型抽样：")
    bullet(doc, "详情页框位置肉眼 ±2px 核对；005 规格人工视觉清单签字。", "人工核对：")
    bullet(doc, "Windows 机器重跑 scripts/check.ps1。", "跨平台门禁：")

    heading(doc, "9.3  风险与注意事项", 2)
    bullet(doc, "TarDAL 为 GPL-3.0；LLVIP 为非商业研究许可；Qwen2.5-VL-3B 为非商业许可（7B 才是 Apache-2.0）；M3FD 无明确许可仅本地实验。", "许可：")
    bullet(doc, "不同机器证据图哈希可能不同（CPU/OpenCV 浮点差异），同机重复运行一致；模型加载哈希跨机一致。", "跨机差异：")
    bullet(doc, "复核没有撤销：判错只能再提交一次新结论，历史全部保留。", "复核不可撤销：")
    bullet(doc, "超预算是提示，不是硬拦截，由人决定先看哪条。", "超预算：")
    bullet(doc, "VLM 与研判 Agent 都不在定级关键路径上；不要把 VLM 说成定级依据。", "模型边界：")

    # ---------------- 10 附录 ----------------
    heading(doc, "10  附录：术语与文件索引", 1)
    table(
        doc,
        ["术语", "解释"],
        [
            ["VI / IR", "可见光 / 红外图像"],
            ["pair / batch", "配对图 / 一次处理的批次"],
            ["IoU", "两个检测框的交并比，用于判断 VI 与 IR 是否指向同一目标"],
            ["derived", "由融合图检测框派生出的命中，不参与一致性计算"],
            ["evidence_id", "内容寻址的证据标识"],
            ["review_budget", "一个班次的复核预算，默认 20 条"],
            ["deferred_count", "超出预算被推迟的告警条数"],
            ["agent_trace", "研判 Agent 每次调用的留痕记录"],
        ],
        widths=[1.3, 5.2],
        size=8.5,
    )
    table(
        doc,
        ["文件", "说明"],
        [
            ["需求文档.md", "功能 ID（NL-01 ～ NL-16）唯一来源"],
            ["夜瞳NightLens_业务场景与Workflow.md", "业务与流程的唯一事实源"],
            ["specs/DECISIONS.md", "技术决策 D-001 ～ D-019"],
            ["specs/001–009", "各切片规格、验收标准与证据"],
            ["PROGRESS.md", "项目进度、真实数据结果与风险"],
            ["doc/images/图1_系统架构与主链路.png", "本文图 1"],
            ["doc/images/图2_有边界研判Agent.png", "本文图 2"],
            ["scripts/make_intro_figures.py", "两张配图的生成脚本"],
            ["scripts/make_intro_doc.py", "本文档的生成脚本"],
        ],
        widths=[2.6, 3.9],
        size=8.5,
    )

    doc.save(OUT)
    return OUT


if __name__ == "__main__":
    print(build())
