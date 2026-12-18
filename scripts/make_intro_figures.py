"""生成项目介绍配图：系统架构与主链路、有边界研判 Agent。

只依赖 Pillow，输出到 doc/images/。重新生成：.venv/bin/python scripts/make_intro_figures.py
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "doc" / "images"
S = 2  # 2x 超采样后缩放，边缘更平滑

FONT_BOLD = "/System/Library/Fonts/Hiragino Sans GB.ttc"
FONT_REG = "/System/Library/Fonts/Hiragino Sans GB.ttc"

BG = "#F4F7FB"
INK = "#14213D"
MUTED = "#5B6B82"
LINE = "#CBD5E1"
WHITE = "#FFFFFF"
BLUE = "#2563EB"
BLUE_BG = "#EAF2FF"
TEAL = "#0F766E"
TEAL_BG = "#E6F6F3"
PURPLE = "#6D28D9"
PURPLE_BG = "#F1EBFF"
AMBER = "#B45309"
AMBER_BG = "#FFF4E5"
GREEN = "#15803D"
GREEN_BG = "#E9F7EE"
RED = "#B91C1C"
RED_BG = "#FDECEC"
NAVY_BG = "#14213D"


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(FONT_BOLD if bold else FONT_REG, int(size * S))


def rrect(
    draw: ImageDraw.ImageDraw,
    box: tuple[float, float, float, float],
    radius: float,
    fill: str,
    outline: str | None = None,
    width: int = 2,
    shadow: bool = False,
) -> None:
    x1, y1, x2, y2 = (v * S for v in box)
    if shadow:
        off = 4 * S
        draw.rounded_rectangle(
            (x1, y1 + off, x2, y2 + off),
            radius=radius * S,
            fill="#DDE5F0",
        )
    draw.rounded_rectangle(
        (x1, y1, x2, y2),
        radius=radius * S,
        fill=fill,
        outline=outline,
        width=width * S if outline else 0,
    )


def text_width(draw: ImageDraw.ImageDraw, text: str, fnt: ImageFont.FreeTypeFont) -> float:
    return draw.textlength(text, font=fnt) / S


def draw_text(
    draw: ImageDraw.ImageDraw,
    xy: tuple[float, float],
    text: str,
    size: int,
    fill: str = INK,
    bold: bool = False,
    anchor: str = "la",
) -> None:
    draw.text(
        (xy[0] * S, xy[1] * S),
        text,
        font=font(size, bold),
        fill=fill,
        anchor=anchor,
    )


def center_block(
    draw: ImageDraw.ImageDraw,
    box: tuple[float, float, float, float],
    lines: list[tuple[str, int, str, bool]],
    gap: float = 8,
) -> None:
    """在 box 内垂直居中绘制多行；每行 (文字, 字号, 颜色, 是否加粗)。"""
    x1, y1, x2, y2 = box
    heights = [size * 1.28 for _, size, _, _ in lines]
    total = sum(heights) + gap * (len(lines) - 1)
    y = (y1 + y2) / 2 - total / 2
    for (text, size, color, bold), h in zip(lines, heights):
        draw_text(
            draw,
            ((x1 + x2) / 2, y + h / 2),
            text,
            size,
            color,
            bold,
            anchor="mm",
        )
        y += h + gap


def arrow(
    draw: ImageDraw.ImageDraw,
    start: tuple[float, float],
    end: tuple[float, float],
    color: str = MUTED,
    width: int = 3,
    dashed: bool = False,
    head: int = 12,
) -> None:
    sx, sy = start[0] * S, start[1] * S
    ex, ey = end[0] * S, end[1] * S
    import math

    dx, dy = ex - sx, ey - sy
    length = math.hypot(dx, dy) or 1
    ux, uy = dx / length, dy / length
    stop_x, stop_y = ex - ux * head * S * 0.8, ey - uy * head * S * 0.8
    if dashed:
        dash = 12 * S
        pos = 0.0
        while pos < length:
            nxt = min(pos + dash, length - head * S * 0.8)
            draw.line(
                (sx + ux * pos, sy + uy * pos, sx + ux * nxt, sy + uy * nxt),
                fill=color,
                width=width * S,
            )
            pos += dash * 1.7
    else:
        draw.line((sx, sy, stop_x, stop_y), fill=color, width=width * S)
    px, py = -uy, ux
    hx, hy = ex, ey
    bx, by = hx - ux * head * S, hy - uy * head * S
    half = head * S * 0.55
    draw.polygon(
        [
            (hx, hy),
            (bx + px * half, by + py * half),
            (bx - px * half, by - py * half),
        ],
        fill=color,
    )


def section_label(draw: ImageDraw.ImageDraw, x: float, y: float, text: str, color: str) -> None:
    draw_text(draw, (x, y), text, 19, color, bold=True)


def title_block(draw: ImageDraw.ImageDraw, title: str, subtitle: str, width: int) -> None:
    draw.rectangle((0, 0, width * S, 8 * S), fill=BLUE)
    draw_text(draw, (64, 46), title, 40, INK, bold=True)
    draw_text(draw, (66, 108), subtitle, 20, MUTED)


def make_architecture() -> Path:
    W, H = 1800, 1120
    img = Image.new("RGB", (W * S, H * S), BG)
    d = ImageDraw.Draw(img)
    title_block(
        d,
        "夜瞳 NightLens · 系统架构与确定性主链路",
        "夜间可见光 + 红外配对图 → 分级告警 · 证据卡 · 简报 · 人工复核｜单机、断网可运行",
        W,
    )

    # 输入层
    rrect(d, (60, 165, 1740, 300), 18, WHITE, LINE, shadow=True)
    section_label(d, 86, 180, "输入层", BLUE)
    boxes = [
        ((250, 212, 520, 284), "可见光 VI 帧", "夜间低照度图像", BLUE_BG, BLUE),
        ((560, 212, 830, 284), "红外 IR 帧", "热辐射配对图", TEAL_BG, TEAL),
        ((980, 212, 1420, 284), "批次 batch（clip / pair）", "按摄像头 + 时间配对 · 缺路跳过不中断", BLUE_BG, BLUE),
    ]
    for box, t1, t2, bgc, edge in boxes:
        rrect(d, box, 12, bgc, edge, width=1)
        center_block(
            d,
            box,
            [(t1, 21, INK, True), (t2, 15, MUTED, False)],
            gap=5,
        )
    arrow(d, (830, 248), (980, 248), BLUE)
    draw_text(d, (905, 218), "配对", 15, BLUE, anchor="mm")
    draw_text(d, (540, 248), "+", 30, MUTED, bold=True, anchor="mm")

    # 主链路
    rrect(d, (60, 330, 1740, 570), 18, WHITE, LINE, shadow=True)
    section_label(d, 86, 345, "确定性主链路", INK)
    draw_text(
        d,
        (262, 348),
        "规则与证据驱动，不依赖大模型；关掉 VLM 仍能产出高危与简报",
        17,
        MUTED,
    )
    stages = [
        ("批次接入", "NL-01", BLUE_BG, BLUE),
        ("图像对质检", "NL-02", BLUE_BG, BLUE),
        ("图像融合", "NL-03", TEAL_BG, TEAL),
        ("双源检测", "NL-04", PURPLE_BG, PURPLE),
        ("跨源关联", "NL-05", PURPLE_BG, PURPLE),
        ("规则定级", "NL-08", AMBER_BG, AMBER),
        ("排序预算", "NL-09", AMBER_BG, AMBER),
        ("证据裁剪", "NL-06", TEAL_BG, TEAL),
        ("模板简报", "NL-10", GREEN_BG, GREEN),
    ]
    box_w, gap_x = 160, 20
    start_x = 90
    y1, y2 = 405, 520
    for i, (name, nl, bgc, edge) in enumerate(stages):
        x1 = start_x + i * (box_w + gap_x)
        box = (x1, y1, x1 + box_w, y2)
        rrect(d, box, 12, bgc, edge, width=1)
        center_block(d, box, [(name, 20, INK, True), (nl, 15, edge, True)], gap=5)
        if i < len(stages) - 1:
            ax = x1 + box_w
            arrow(d, (ax + 2, (y1 + y2) / 2), (ax + gap_x - 2, (y1 + y2) / 2), MUTED, width=2, head=8)
    draw_text(
        d,
        (80, 535),
        "R0–R7 规则：双源 IoU ≥ 0.5 → 高；双源不对齐 → 中；单源 + 融合派生 → 中；单源无派生 → 待确认；质量降级封顶",
        15,
        MUTED,
    )

    # 数据与状态层
    rrect(d, (60, 600, 1740, 785), 18, WHITE, LINE, shadow=True)
    section_label(d, 86, 615, "数据与状态层", TEAL)
    data_boxes = [
        ((90, 655, 480, 760), "SQLite 状态库", "batches · candidates · alarms\nreports · reviews · agent_traces", TEAL_BG, TEAL),
        ((520, 655, 910, 760), "证据图库（内容寻址）", "VI / IR / 裁剪证据图\nevidence_id 可点回原图与框", TEAL_BG, TEAL),
        ((950, 655, 1340, 760), "简报产物（版本只追加）", "report.json · report.md\n旧版本可打开，原结论不被改写", GREEN_BG, GREEN),
        ((1380, 655, 1710, 760), "可选 VLM 复核", "Qwen2.5-VL-3B · 本机 Ollama\nD-018：不决定等级，仅加减一档", PURPLE_BG, PURPLE),
    ]
    for box, t1, t2, bgc, edge in data_boxes:
        rrect(d, box, 12, bgc, edge, width=1)
        center_block(d, box, [(t1, 19, INK, True), (t2, 14, MUTED, False)], gap=4)
    arrow(d, (900, 572), (900, 598), MUTED, width=2, head=9)

    # 应用与交互层
    rrect(d, (60, 815, 1740, 1005), 18, NAVY_BG)
    section_label(d, 86, 830, "应用与交互层", "#93C5FD")
    app_boxes = [
        ((90, 870, 480, 980), "Web 工作台（4 页）", "任务列表 · 批次简报\n告警详情 · 复核记录", WHITE, INK),
        ((520, 870, 910, 980), "人工复核回写", "确认 / 驳回 / 仅备注\n追加记录 → 报告版本 +1", "#FFF4E5", INK),
        ((950, 870, 1340, 980), "有边界研判 Agent", "6 个只读工具 · A1–A5 模板\n留痕 · 降级到 008 固定问答", "#E6F6F3", INK),
        ((1380, 870, 1710, 980), "手机复核端", "局域网 + 一次性 token\n响应式单列 · 44px 触控", "#F1EBFF", INK),
    ]
    for box, t1, t2, bgc, _ in app_boxes:
        rrect(d, box, 12, bgc)
        center_block(d, box, [(t1, 19, INK, True), (t2, 14, MUTED, False)], gap=4)
    arrow(d, (900, 787), (900, 813), MUTED, width=2, head=9)

    draw_text(
        d,
        (64, 1040),
        "硬约束：全部模型本地加载、运行时禁止下载（D-002）｜不做自动报警、人脸/车牌识别、实时视频流｜主链路零改动，agent 只读",
        16,
        MUTED,
    )
    draw_text(d, (64, 1068), "夜瞳 NightLens · 项目介绍配图 1", 14, "#94A3B8")

    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / "图1_系统架构与主链路.png"
    img.resize((W, H), Image.LANCZOS).save(path, optimize=True)
    return path


def make_agent() -> Path:
    W, H = 1800, 1080
    img = Image.new("RGB", (W * S, H * S), BG)
    d = ImageDraw.Draw(img)
    title_block(
        d,
        "有边界研判 Agent · 只读工具、确定性渲染、可降级",
        "spec 009 / D-019：模型只选工具和模板 + 引用哪些 id；事实句由确定性渲染器生成",
        W,
    )

    # 用户问题
    rrect(d, (64, 190, 360, 340), 16, BLUE_BG, BLUE, shadow=True)
    center_block(
        d,
        (64, 190, 360, 340),
        [
            ("用户自由提问", 22, BLUE, True),
            ("详情页输入框 · 1–200 字", 15, MUTED, False),
            ("「这条为什么是高？」", 17, INK, False),
            ("「和同批相似的比呢？」", 17, INK, False),
        ],
        gap=7,
    )
    arrow(d, (360, 265), (440, 265), BLUE)

    # Planner
    rrect(d, (440, 175, 900, 355), 16, WHITE, INK, width=2, shadow=True)
    center_block(
        d,
        (440, 175, 900, 355),
        [
            ("Planner · 本机 Ollama 文本模型", 22, INK, True),
            ("默认 qwen2.5:3b（NIGHTLENS_AGENT_MODEL）", 16, MUTED, False),
            ("每步只输出一个严格 JSON 决策", 16, MUTED, False),
            ("单步超时 5 s · 总预算 10 s", 16, RED, True),
        ],
        gap=8,
    )

    # 三个 action 分支
    col_y1 = 160
    cols = [
        (960, 1230, "① action = tool", "只读工具（最多 4 次）", BLUE, BLUE_BG),
        (1260, 1530, "② action = answer", "选模板 + refs", TEAL, TEAL_BG),
        (1560, 1740, "③ action = refuse", "拒答", AMBER, AMBER_BG),
    ]
    # 三个 action 分支：从 Planner 顶部总线分别落入三列
    bus_y = 138
    d.line((670 * S, 175 * S, 670 * S, bus_y * S), fill=MUTED, width=2 * S)
    for x1, x2, head, sub, edge, bgc in cols:
        cx = (x1 + x2) / 2
        d.line((670 * S, bus_y * S, cx * S, bus_y * S), fill=MUTED, width=2 * S)
        arrow(d, (cx, bus_y), (cx, col_y1 - 2), MUTED, width=2, head=8)
        rrect(d, (x1, col_y1, x2, col_y1 + 86), 14, bgc, edge, width=2)
        center_block(d, (x1, col_y1, x2, col_y1 + 86), [(head, 18, edge, True), (sub, 14, MUTED, False)], gap=3)

    # 边界说明卡（填充左下）
    rrect(d, (64, 380, 400, 700), 16, WHITE, LINE, shadow=True)
    draw_text(d, (88, 398), "边界设计（D-019）", 19, INK, bold=True)
    notes = [
        ("工具白名单", "仅 6 个只读查询，无写接口"),
        ("次数与时间", "≤4 次工具 · 5 s/步 · 10 s 总预算"),
        ("事实来源", "事实句由渲染器用工具数据生成"),
        ("引用校验", "refs 必须来自本次工具结果"),
        ("失败可退", "任何异常回退 008 固定问答"),
    ]
    ny = 442
    for k, v in notes:
        draw_text(d, (88, ny), k, 16, BLUE, bold=True)
        draw_text(d, (88, ny + 24), v, 14, MUTED)
        ny += 50

    # 工具列
    rrect(d, (960, 268, 1230, 600), 14, WHITE, BLUE, width=1)
    center_block(
        d,
        (960, 268, 1230, 318),
        [("固定 6 个只读工具", 17, BLUE, True)],
    )
    tools = [
        ("get_alarm", "等级 / 规则码 / 框"),
        ("get_evidence", "类型 / 存在 / URL"),
        ("get_report_summary", "计数 / 预算 / 推迟"),
        ("list_queue", "队列前 N 条"),
        ("find_similar", "同批相似告警"),
        ("list_reviews", "复核历史"),
    ]
    ty = 330
    for name, desc in tools:
        draw_text(d, (978, ty), name, 15, INK, bold=True)
        draw_text(d, (978, ty + 20), desc, 13, MUTED)
        ty += 40
    arrow(d, (1095, 600), (1095, 643), BLUE, dashed=True, width=2, head=8)
    rrect(d, (960, 645, 1230, 710), 12, BLUE_BG, BLUE, width=1)
    center_block(
        d,
        (960, 645, 1230, 710),
        [("结果追加进上下文", 15, BLUE, True), ("回到 Planner 继续决策", 14, MUTED, False)],
        gap=2,
    )
    # 回环箭头：沿左侧回到 Planner 下方
    d.line(
        ((960 - 2) * S, 678 * S, 930 * S, 678 * S),
        fill=BLUE,
        width=2 * S,
    )
    d.line((930 * S, 678 * S, 930 * S, 390 * S), fill=BLUE, width=2 * S)
    arrow(d, (930, 390), (905, 352), BLUE, width=2, head=8)
    draw_text(d, (920, 630), "循环", 13, BLUE, anchor="rm")

    # 回答列
    ans_steps = [
        ((1260, 268, 1530, 360), "A1–A5 模板", "定级依据 · 证据位置 · 优先级\n相似对比 · 复核历史", WHITE, TEAL),
        ((1260, 390, 1530, 470), "refs 校验", "每个 id 必须出现在本次工具结果", WHITE, TEAL),
        ((1260, 500, 1530, 590), "确定性渲染器", "用工具数据生成事实句\n不由模型写事实", WHITE, TEAL),
        ((1260, 620, 1530, 690), "回答 + 出处 refs", "可复算、可追溯", TEAL_BG, TEAL),
    ]
    for i, (box, t1, t2, bgc, edge) in enumerate(ans_steps):
        rrect(d, box, 12, bgc, edge, width=1)
        center_block(d, box, [(t1, 16, INK, True), (t2, 13, MUTED, False)], gap=3)
        if i < len(ans_steps) - 1:
            arrow(d, (1395, box[3] + 1), (1395, ans_steps[i + 1][0][1] - 1), TEAL, width=2, head=7)
    # 伪造 ref 校验失败 → 降级
    arrow(d, (1530, 430), (1560, 430), RED, dashed=True, width=2, head=7)
    draw_text(d, (1545, 410), "非法", 13, RED, anchor="mb")

    # 拒答列
    rrect(d, (1560, 268, 1740, 370), 12, WHITE, AMBER, width=1)
    center_block(
        d,
        (1560, 268, 1740, 370),
        [("超范围 / 证据不足", 15, INK, True), ("missing 写明缺什么", 13, MUTED, False)],
        gap=4,
    )
    arrow(d, (1650, 371), (1650, 410), AMBER, width=2, head=7)
    rrect(d, (1560, 412, 1740, 492), 12, AMBER_BG, AMBER, width=1)
    center_block(
        d,
        (1560, 412, 1740, 492),
        [("明确拒答", 16, AMBER, True), ("不编造答案", 13, MUTED, False)],
        gap=3,
    )

    # 降级与审计
    rrect(d, (64, 740, 1740, 900), 16, WHITE, LINE, shadow=True)
    section_label(d, 90, 756, "降级路径与审计留痕", RED)
    rrect(d, (90, 792, 900, 878), 12, RED_BG, RED, width=1)
    center_block(
        d,
        (90, 792, 900, 878),
        [
            ("模型不可用 / 非 JSON / 非法模板 / 伪造 ref / 超步数或超时", 15, INK, True),
            ("→ 回退 008 三类固定问答，或拒答「当前无法使用研判助手」", 14, MUTED, False),
        ],
        gap=4,
    )
    rrect(d, (930, 792, 1714, 878), 12, BLUE_BG, BLUE, width=1)
    center_block(
        d,
        (930, 792, 1714, 878),
        [
            ("agent_traces（SQLite，追加写）", 15, INK, True),
            ("每次调用一条：问题 · 工具序列 · refs · 是否降级/拒答 · 时间；不记录模型原文", 14, MUTED, False),
        ],
        gap=4,
    )
    arrow(d, (1395, 691), (1395, 738), MUTED, width=2, head=8)
    arrow(d, (1650, 493), (1650, 738), MUTED, width=2, head=8)

    rrect(d, (64, 930, 1740, 1000), 14, NAVY_BG)
    center_block(
        d,
        (64, 930, 1740, 1000),
        [
            (
                "只读边界：不改等级 · 不写复核 · 不改变报告版本｜等级只由检测证据决定（D-018）",
                18,
                WHITE,
                True,
            )
        ],
    )
    draw_text(d, (64, 1024), "夜瞳 NightLens · 项目介绍配图 2（实际响应含 trace_id，tools/steps 可在详情页折叠查看）", 14, MUTED)

    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / "图2_有边界研判Agent.png"
    img.resize((W, H), Image.LANCZOS).save(path, optimize=True)
    return path


if __name__ == "__main__":
    print(make_architecture())
    print(make_agent())
