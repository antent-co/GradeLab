"""成绩报告单渲染（严格按 作业.html 的配色与版式）

配色（与 HTML 完全一致）：
  主色 #6366f1 / 浅主色 #e0e7ff / 背景 #f3f4f6 / 卡片 rgba(255,255,255,0.85)
  正文 #111827 / 次要 #6b7280 / 分隔 #f3f4f6
  分数色阶：<60 #ef4444、60-79 #f59e0b、80-89 #10b981、90-99 #059669、100 #eab308

金属光泽：分数与主色元素使用金属渐变，并在卡片上叠加斜向高光。
静态 PNG 按固定相位截取一帧（不做动画）。
"""
from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
)

W = 1240
CANVAS_W = W
MARGIN = 70
CARD_W = W - MARGIN * 2
CANVAS_H = 3000

PRIMARY = "#6366f1"
BG = "#f3f4f6"
CARD_BG = QColor(255, 255, 255, 216)
TEXT = "#111827"
SUB = "#6b7280"
MUTED = SUB
WHITE = "#ffffff"
SOFT = "#f9fafb"
LINE = "#eef0f4"
IMPROVE = "#f59e0b"
LEVEL_COLORS = {
    "A": "#10b981",
    "B": "#4176e6",
    "C": "#f59e0b",
    "D": "#ef4444",
}

FONT_FAMILY = "Microsoft YaHei UI"


# --------------------------------------------------------------------- utils
def safe_filename(name: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|\r\n]', "_", str(name)).strip()
    return cleaned or "未命名"


def _font(size: int, bold: bool = False, weight: int = 0) -> QFont:
    font = QFont(FONT_FAMILY)
    font.setPixelSize(size)
    if weight:
        try:
            font.setWeight(QFont.Weight(weight))
        except Exception:
            font.setBold(True)
    elif bold:
        font.setBold(True)
    return font


def _mix(base: str, target: str, ratio: float) -> QColor:
    a, b = QColor(base), QColor(target)
    return QColor(
        round(a.red() + (b.red() - a.red()) * ratio),
        round(a.green() + (b.green() - a.green()) * ratio),
        round(a.blue() + (b.blue() - a.blue()) * ratio),
    )


def metallic(rect: QRectF, base: str) -> QLinearGradient:
    """金属光泽渐变：亮边 → 高光 → 本体 → 暗边"""
    g = QLinearGradient(rect.topLeft(), rect.bottomRight())
    g.setColorAt(0.00, _mix(base, "#ffffff", 0.62))
    g.setColorAt(0.18, _mix(base, "#ffffff", 0.22))
    g.setColorAt(0.38, _mix(base, "#ffffff", 0.80))
    g.setColorAt(0.50, _mix(base, "#ffffff", 0.10))
    g.setColorAt(0.72, _mix(base, "#000000", 0.22))
    g.setColorAt(0.88, _mix(base, "#ffffff", 0.34))
    g.setColorAt(1.00, _mix(base, "#000000", 0.06))
    return g


def small_metallic(rect: QRectF, base: str) -> QLinearGradient:
    """小尺寸元素用的金属渐变（避免被高光洗白）"""
    g = QLinearGradient(rect.topLeft(), rect.bottomRight())
    g.setColorAt(0.00, _mix(base, "#ffffff", 0.38))
    g.setColorAt(0.42, _mix(base, "#ffffff", 0.04))
    g.setColorAt(0.72, _mix(base, "#000000", 0.14))
    g.setColorAt(1.00, _mix(base, "#ffffff", 0.22))
    return g


def score_color(score) -> str:
    if score is None:
        return SUB
    try:
        value = float(score)
    except (TypeError, ValueError):
        return SUB
    if value < 60:
        return "#ef4444"
    if value < 80:
        return "#f59e0b"
    if value < 90:
        return "#10b981"
    if value < 100:
        return "#059669"
    return "#eab308"


def _fmt_score(score) -> str:
    if score is None:
        return "—"
    try:
        value = float(score)
    except (TypeError, ValueError):
        return str(score)
    return str(int(value)) if abs(value - int(value)) < 1e-6 else f"{value:.1f}"


# ------------------------------------------------------------------ measuring
def _measure(p: QPainter, text: str, width: float, size: int, bold: bool = False, weight: int = 0) -> int:
    p.setFont(_font(size, bold, weight))
    fm = p.fontMetrics()
    rect = fm.boundingRect(
        QRect(0, 0, int(width), 10000),
        int(Qt.TextFlag.TextWordWrap) | int(Qt.AlignmentFlag.AlignLeft),
        text or " ",
    )
    return max(rect.height(), size + 6)


def _text(p: QPainter, rect, value, size, color=TEXT, bold=False, weight=0, align="left") -> None:
    p.setFont(_font(size, bold, weight))
    p.setPen(QColor(color))
    flags = int(Qt.AlignmentFlag.AlignTop) | int(Qt.TextFlag.TextWordWrap)
    if align == "center":
        flags = int(Qt.AlignmentFlag.AlignCenter)
    elif align == "right":
        flags |= int(Qt.AlignmentFlag.AlignRight)
    p.drawText(QRectF(*rect), flags, str(value))


# ------------------------------------------------------------------ painting
def _card(p: QPainter, rect: QRectF, radius: int = 24, fill=CARD_BG) -> QPainterPath:
    p.setPen(Qt.PenStyle.NoPen)
    for i in range(3):
        p.setBrush(QColor(17, 24, 39, 8))
        p.drawRoundedRect(rect.adjusted(-2 - i, 4 + i, 2 + i, 6 + i), radius, radius)

    path = QPainterPath()
    path.addRoundedRect(rect, radius, radius)
    p.setBrush(fill)
    p.setPen(QPen(QColor(255, 255, 255, 165), 1))
    p.drawPath(path)
    return path


def _sheen(p: QPainter, rect: QRectF, path: QPainterPath, strength: int = 110) -> None:
    """斜向金属高光（固定相位，相当于动画截取的一帧）"""
    p.save()
    p.setClipPath(path)
    band = QLinearGradient(rect.topLeft(), rect.bottomRight())
    band.setColorAt(0.26, QColor(255, 255, 255, 0))
    band.setColorAt(0.42, QColor(255, 255, 255, int(strength * 0.5)))
    band.setColorAt(0.50, QColor(255, 255, 255, strength))
    band.setColorAt(0.58, QColor(255, 255, 255, 0))
    p.fillRect(rect, band)
    p.restore()


def _dot_grid(p: QPainter, height: int) -> None:
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#e5e7eb"))
    step = 26
    for x in range(0, W, step):
        for y in range(0, height, step):
            p.drawEllipse(QPointF(x, y), 1.2, 1.2)


def _draw_header(p: QPainter, y: float, report: dict, student: dict) -> float:
    h = 320
    rect = QRectF(MARGIN, y, CARD_W, h)
    path = _card(p, rect)

    panel_w = 300
    panel = QRectF(rect.right() - panel_w, rect.top(), panel_w, rect.height())

    p.save()
    p.setClipPath(path)
    panel_grad = QLinearGradient(panel.topLeft(), panel.bottomRight())
    panel_grad.setColorAt(0.0, QColor("#ffffff"))
    panel_grad.setColorAt(1.0, QColor(SOFT))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(panel_grad)
    p.drawRect(panel)
    p.setPen(QPen(QColor("#e5e7eb"), 1, Qt.PenStyle.DashLine))
    p.drawLine(QPointF(panel.left(), panel.top() + 28), QPointF(panel.left(), panel.bottom() - 28))
    p.restore()

    _sheen(p, rect, path, 90)

    left_x = MARGIN + 40
    left_w = CARD_W - panel_w - 80
    title = report.get("software_name") or "软件开发报告"
    _text(p, (left_x, y + 38, left_w, 56), title, 38, TEXT, weight=800)

    subtitle = report.get("software_subtitle") or ""
    if subtitle:
        _text(p, (left_x, y + 102, left_w, 30), subtitle, 19, PRIMARY)

    info = [
        ("姓 名", student.get("name") or "—"),
        ("学 号", student.get("student_id") or "—"),
        ("班 级", student.get("student_class") or "—"),
        ("项目主题", (report.get("software_theme") or student.get("project_topic") or "—")),
    ]
    col_w = left_w / 2
    for idx, (label, value) in enumerate(info):
        col = idx % 2
        row = idx // 2
        cx = left_x + col * col_w
        cy = y + 160 + row * 62
        _text(p, (cx, cy, 80, 24), label + "：", 16, SUB)
        p.setFont(_font(17))
        fm = p.fontMetrics()
        shown = fm.elidedText(str(value), Qt.TextElideMode.ElideRight, int(col_w - 100))
        _text(p, (cx + 80, cy, col_w - 100, 24), shown, 17, TEXT)
        p.setPen(QPen(QColor(LINE), 1))
        p.drawLine(QPointF(cx, cy + 34), QPointF(cx + col_w - 30, cy + 34))

    total = report.get("score")
    color = score_color(total)
    cx = panel.center().x()
    _text(p, (panel.left(), y + 66, panel_w, 26), "总  分", 16, SUB, align="center")

    score_rect = QRectF(panel.left() + 20, y + 104, panel_w - 40, 150)
    base = QColor(color)
    text = _fmt_score(total)

    # 彩色投影（对应 CSS text-shadow 的柔和光晕）
    p.setFont(_font(100, weight=900))
    for dx, dy, alpha in ((0, 5, 50), (0, 10, 22)):
        p.setPen(QColor(base.red(), base.green(), base.blue(), alpha))
        p.drawText(score_rect.adjusted(dx, dy, dx, dy), int(Qt.AlignmentFlag.AlignCenter), text)

    pen = QPen()
    pen.setBrush(QBrush(metallic(score_rect, color)))
    pen.setWidth(1)
    p.setPen(pen)
    p.drawText(score_rect, int(Qt.AlignmentFlag.AlignCenter), text)

    return y + h


def _section_title(p: QPainter, y: float, title: str, score, max_score) -> float:
    bar = QRectF(MARGIN + 40, y + 8, 4, 18)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(small_metallic(bar, PRIMARY))
    p.drawRoundedRect(bar, 2, 2)

    _text(p, (MARGIN + 54, y, 600, 34), title, 24, TEXT, weight=700)

    value = _fmt_score(score) if score is not None else "—"
    p.setFont(_font(15, bold=True))
    fm = p.fontMetrics()
    tail_w = fm.horizontalAdvance(f" / {max_score}")
    p.setFont(_font(17, weight=700))
    num_w = p.fontMetrics().horizontalAdvance(value)
    badge_w = num_w + tail_w + 34
    badge = QRectF(MARGIN + CARD_W - 40 - badge_w, y + 2, badge_w, 34)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(BG))
    p.drawRoundedRect(badge, 8, 8)

    num_rect = QRectF(badge.left() + 14, badge.top(), num_w + 4, badge.height())
    p.setFont(_font(17, weight=700))
    pen = QPen()
    pen.setBrush(QBrush(small_metallic(num_rect, PRIMARY)))
    p.setPen(pen)
    p.drawText(num_rect, int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft), value)

    _text(
        p,
        (num_rect.right() + 2, badge.top(), tail_w + 20, badge.height()),
        f" / {max_score}",
        15,
        SUB,
        bold=True,
    )
    return y + 44


def _plain_title(p: QPainter, y: float, title: str) -> float:
    bar = QRectF(MARGIN + 40, y + 8, 4, 18)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(small_metallic(bar, PRIMARY))
    p.drawRoundedRect(bar, 2, 2)
    _text(p, (MARGIN + 54, y, 700, 34), title, 24, TEXT, weight=700)
    return y + 44


def _plain_section(p: QPainter, y: float, title: str, items: list[tuple[str, str]]) -> float:
    """无分值的报告区块：标题 + 若干「小标题 + 正文」。"""
    blocks = [_section_title_height()]
    for _, text in items:
        blocks.extend([_block_title_height(), _paragraph_height(p, text or "—")])
    height = _section_card_height(blocks)
    path = _card(p, QRectF(MARGIN, y, CARD_W, height), 20)
    _sheen(p, QRectF(MARGIN, y, CARD_W, height), path, 60)

    cy = _plain_title(p, y + 26, title)
    for label, text in items:
        cy = _block_title(p, cy, label)
        cy = _paragraph(p, cy, text or "—")
    return y + height + 16


def _info_grid(p: QPainter, y: float, items: list[tuple[str, str]]) -> float:
    x = MARGIN + 40
    w = CARD_W - 80
    rows = (len(items) + 1) // 2
    h = 20 + rows * 32
    rect = QRectF(x, y, w, h)
    p.setPen(QPen(QColor(LINE), 1))
    p.setBrush(QColor(SOFT))
    p.drawRoundedRect(rect, 12, 12)

    col_w = (w - 40) / 2
    for idx, (label, value) in enumerate(items):
        col = idx % 2
        row = idx // 2
        cx = x + 20 + col * col_w
        cy = y + 12 + row * 32
        p.setFont(_font(16))
        fm = p.fontMetrics()
        shown = fm.elidedText(str(value or "—"), Qt.TextElideMode.ElideRight, int(col_w - 100))
        _text(p, (cx, cy, 88, 22), label + "：", 16, SUB)
        _text(p, (cx + 88, cy, col_w - 100, 22), shown, 16, TEXT)
    return y + h


def _block_title(p: QPainter, y: float, title: str) -> float:
    _text(p, (MARGIN + 40, y, CARD_W - 80, 28), title, 18, TEXT, weight=700)
    return y + 30


def _paragraph(p: QPainter, y: float, text: str) -> float:
    width = CARD_W - 80
    height = _measure(p, text, width, 17)
    _text(p, (MARGIN + 40, y, width, height + 4), text, 17, "#4b5563")
    return y + height + 8


def _eval_item(p: QPainter, y: float, kind: str, label: str, text: str) -> float:
    x = MARGIN + 40
    width = CARD_W - 80
    inner_w = width - 64
    body = f"{label}：{text}"
    height = _measure(p, body, inner_w, 17) + 24

    rect = QRectF(x, y, width, height)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(SOFT))
    p.drawRoundedRect(rect, 10, 10)

    accent = PRIMARY if kind == "good" else IMPROVE
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(accent))
    p.drawRoundedRect(QRectF(x, y + 8, 3, height - 16), 1.5, 1.5)

    p.setFont(_font(17, bold=True))
    symbol = "✓" if kind == "good" else "↻"
    if not p.fontMetrics().inFont(symbol):
        symbol = "✓" if kind == "good" else "△"
    _text(p, (x + 16, y + 12, 22, 24), symbol, 17, accent, bold=True)
    _text(p, (x + 42, y + 12, inner_w, height - 24), body, 17, "#4b5563")
    return y + height + 8


def _section_card_height(blocks: list[float]) -> float:
    return 26 + sum(blocks) + 24


def _estimate_canvas_height(result: dict, report: dict) -> int:
    """按文本量估算画布高度，避免长评语被固定 3000px 裁掉。"""
    keys = (
        "software_name", "software_subtitle", "software_type", "tech_stack",
        "software_theme", "project_overview", "project_background",
        "main_features", "feature_modules", "feature_highlights",
        "feature_improvements", "tech_architecture", "core_implementation",
        "code_quality", "build_deploy", "testing_quality", "security_quality",
        "innovation", "target_scope", "target_audience",
        "utility_highlights", "utility_improvements", "ui_appearance",
        "ui_evaluation", "summary_outlook",
    )
    total = sum(len(str(report.get(key) or "")) for key in keys)
    total += len(str(result.get("comment") or ""))
    return min(16000, max(3600, 2600 + int(total * 1.8)))


def render_report(
    result: dict,
    out_path: str | Path,
    *,
    project_title: str = "",
    background: str = "",
) -> Path:
    report = dict(result.get("report") or {})
    report.setdefault("score", result.get("score"))
    report.setdefault("software_name", "")
    report.setdefault("software_subtitle", project_title)
    report.setdefault("software_theme", project_title)

    student = {
        "name": result.get("name") or result.get("key") or "",
        "student_id": result.get("student_id") or "",
        "student_class": result.get("student_class") or "",
        "project_topic": project_title,
    }

    canvas_h = _estimate_canvas_height(result, report)
    image = QImage(W, canvas_h, QImage.Format.Format_ARGB32)
    image.fill(QColor(BG))

    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
    _dot_grid(p, canvas_h)

    bg_image = QImage(background) if background else QImage()
    if not bg_image.isNull():
        p.drawImage(QRectF(0, 0, W, canvas_h), bg_image, QRectF(bg_image.rect()))

    y = float(MARGIN)
    y = _draw_header(p, y, report, student) + 26

    # 0. 项目概览
    y = _plain_section(
        p,
        y,
        "项目概览",
        [
            (
                "项目概述",
                report.get("project_overview")
                or report.get("main_features")
                or result.get("comment")
                or "—",
            ),
            ("背景与目标", report.get("project_background") or "—"),
        ],
    )

    # 1. 软件功能分析 40
    blocks = [
        _section_title_height(),
        _block_title_height(),
        _info_grid_height(3),
        _block_title_height(),
        _paragraph_height(p, report.get("main_features") or result.get("comment") or ""),
        _block_title_height(),
        _paragraph_height(p, report.get("feature_modules") or "—"),
        _block_title_height(),
        _eval_height(p, "亮点", report.get("feature_highlights") or "—"),
        _eval_height(p, "改进点", report.get("feature_improvements") or "—"),
    ]
    height = _section_card_height(blocks)
    path = _card(p, QRectF(MARGIN, y, CARD_W, height), 20)
    _sheen(p, QRectF(MARGIN, y, CARD_W, height), path, 60)

    cy = y + 26
    cy = _section_title(p, cy, "软件功能分析", report.get("feature_score"), 40)
    cy = _info_grid(
        p,
        cy,
        [
            ("软件类型", report.get("software_type") or "—"),
            ("技术栈", report.get("tech_stack") or "—"),
            ("软件主题", report.get("software_theme") or student["project_topic"] or "—"),
        ],
    )
    cy = _block_title(p, cy, "主要功能")
    cy = _paragraph(p, cy, report.get("main_features") or result.get("comment") or "—")
    cy = _block_title(p, cy, "功能模块")
    cy = _paragraph(p, cy, report.get("feature_modules") or "—")
    cy = _block_title(p, cy, "功能评价")
    cy = _eval_item(p, cy, "good", "亮点", report.get("feature_highlights") or "—")
    cy = _eval_item(p, cy, "improve", "改进点", report.get("feature_improvements") or "—")
    y += height + 16

    # 2. 技术实现
    y = _plain_section(
        p,
        y,
        "技术实现",
        [
            ("技术架构", report.get("tech_architecture") or "—"),
            ("关键实现", report.get("core_implementation") or "—"),
            ("代码质量", report.get("code_quality") or "—"),
        ],
    )

    # 3. 构建、测试与安全
    y = _plain_section(
        p,
        y,
        "构建、测试与安全",
        [
            ("构建与运行", report.get("build_deploy") or "—"),
            ("测试与稳定性", report.get("testing_quality") or "—"),
            ("安全与健壮性", report.get("security_quality") or "—"),
            ("难点与创新", report.get("innovation") or "—"),
        ],
    )

    # 4. 软件实用性 40
    blocks = [
        _section_title_height(),
        _block_title_height(),
        _info_grid_height(2),
        _block_title_height(),
        _eval_height(p, "亮点", report.get("utility_highlights") or "—"),
        _eval_height(p, "改进点", report.get("utility_improvements") or "—"),
    ]
    height = _section_card_height(blocks)
    path = _card(p, QRectF(MARGIN, y, CARD_W, height), 20)
    _sheen(p, QRectF(MARGIN, y, CARD_W, height), path, 60)

    cy = y + 26
    cy = _section_title(p, cy, "软件实用性", report.get("utility_score"), 40)
    cy = _info_grid(
        p,
        cy,
        [
            ("适用范围", report.get("target_scope") or "—"),
            ("预计人群", report.get("target_audience") or "—"),
        ],
    )
    cy = _block_title(p, cy, "实用性评价")
    cy = _eval_item(p, cy, "good", "亮点", report.get("utility_highlights") or "—")
    cy = _eval_item(p, cy, "improve", "改进点", report.get("utility_improvements") or "—")
    y += height + 16

    # 5. 软件UI设计 20
    blocks = [
        _section_title_height(),
        _block_title_height(),
        _paragraph_height(p, report.get("ui_appearance") or "—"),
        _block_title_height(),
        _paragraph_height(p, report.get("ui_evaluation") or "—"),
    ]
    height = _section_card_height(blocks)
    path = _card(p, QRectF(MARGIN, y, CARD_W, height), 20)
    _sheen(p, QRectF(MARGIN, y, CARD_W, height), path, 60)

    cy = y + 26
    cy = _section_title(p, cy, "软件UI设计", report.get("ui_score"), 20)
    cy = _block_title(p, cy, "软件外观描述")
    cy = _paragraph(p, cy, report.get("ui_appearance") or "—")
    cy = _block_title(p, cy, "UI设计评价")
    cy = _paragraph(p, cy, report.get("ui_evaluation") or "—")
    y += height + 16

    # 6. 总结与展望
    y = _plain_section(
        p,
        y,
        "总结与展望",
        [
            ("综合评语", result.get("comment") or "—"),
            ("总结与展望", report.get("summary_outlook") or "—"),
        ],
    )

    _text(
        p,
        (MARGIN, y, CARD_W, 30),
        f"智能批改 · 生成于 {datetime.now().strftime('%Y-%m-%d %H:%M')}",
        14,
        SUB,
        align="center",
    )
    y += 50

    p.end()

    final_height = min(int(y), canvas_h)
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    image.copy(0, 0, W, final_height).save(str(out_path), "PNG")
    return out_path


# ------------------------------------------------------- measurement helpers
def _section_title_height() -> float:
    return 44


def _block_title_height() -> float:
    return 30


def _info_grid_height(count: int) -> float:
    rows = (count + 1) // 2
    return 20 + rows * 32


def _paragraph_height(p: QPainter, text: str) -> float:
    return _measure(p, text or " ", CARD_W - 80, 17) + 8


def _eval_height(p: QPainter, label: str, text: str) -> float:
    return _measure(p, f"{label}：{text}", CARD_W - 80 - 64, 17) + 32


def render_teaching_report(
    result: dict,
    out_path: str | Path,
    *,
    project_title: str = "作业批改",
) -> Path:
    """教学批改模式的通用报告：得分 + 分项明细 + 评语。"""
    details = [d for d in (result.get("details") or []) if isinstance(d, dict)][:10]
    comment_text = str(result.get("comment") or "暂无评语")

    detail_top = 780
    detail_h = (96 + max(1, len(details)) * 54) if details else 0
    comment_top = detail_top + detail_h + 24
    comment_lines = max(2, (len(comment_text) + 39) // 40)
    comment_h = max(190, 96 + comment_lines * 38)
    canvas_h = comment_top + comment_h + 150

    image = QImage(CANVAS_W, canvas_h, QImage.Format.Format_ARGB32)
    image.fill(QColor(BG))

    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
    _dot_grid(painter, canvas_h)

    painter.fillRect(QRectF(0, 0, CANVAS_W, 260), PRIMARY)
    _text(painter, (80, 66, 760, 84), "作业批改报告", 56, QColor("#ffffff"), True)
    _text(painter, (84, 156, 900, 46), project_title, 24, QColor(255, 255, 255, 220))
    _text(
        painter,
        (CANVAS_W - 420, 84, 340, 40),
        datetime.now().strftime("%Y-%m-%d"),
        22,
        QColor(255, 255, 255, 200),
        align="right",
    )

    painter.setPen(QPen(QColor(LINE), 2))
    painter.setBrush(WHITE)
    painter.drawRoundedRect(QRectF(60, 320, CANVAS_W - 120, 420), 24, 24)

    _text(painter, (120, 360, 320, 32), "学生姓名", 22, MUTED)
    _text(painter, (120, 396, 480, 70), str(result.get("name") or "—"), 44, TEXT, True)
    _text(painter, (660, 360, 260, 32), "学号", 22, MUTED)
    _text(painter, (660, 396, 200, 50), str(result.get("student_id") or "—"), 30, TEXT)
    _text(painter, (880, 360, 240, 32), "班级", 22, MUTED)
    _text(painter, (880, 396, 240, 50), str(result.get("student_class") or "—"), 30, TEXT)

    painter.setPen(QPen(QColor(LINE), 2))
    painter.drawLine(120, 486, CANVAS_W - 120, 486)

    _text(painter, (120, 520, 200, 30), "总分", 22, MUTED)
    _text(painter, (108, 548, 420, 170), _fmt_score(result.get("score")), 120, PRIMARY, True)

    level = str(result.get("level") or "").strip()
    color = QColor(LEVEL_COLORS.get(level.upper()[:1], "#2f6bff"))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(color)
    painter.drawRoundedRect(QRectF(760, 556, 220, 84), 42, 42)
    _text(painter, (760, 556, 220, 84), level or "—", 40, WHITE, True, align="center")

    if details:
        painter.setPen(QPen(QColor(LINE), 2))
        painter.setBrush(WHITE)
        painter.drawRoundedRect(QRectF(60, detail_top, CANVAS_W - 120, detail_h), 24, 24)
        _text(painter, (100, detail_top + 26, 400, 36), "分项得分", 26, TEXT, True)

        y = detail_top + 78
        for item in details:
            title = str(item.get("item") or "")
            note = str(item.get("note") or "")
            painter.setPen(QPen(QColor(LINE), 1, Qt.PenStyle.DashLine))
            painter.drawLine(100, y + 40, CANVAS_W - 100, y + 40)
            _text(painter, (100, y, 580, 38), title, 22, TEXT)
            _text(painter, (700, y, 380, 38), note, 20, MUTED)
            _text(
                painter,
                (CANVAS_W - 200, y, 100, 38),
                _fmt_score(item.get("score")),
                22,
                PRIMARY,
                True,
                align="right",
            )
            y += 54

    if comment_h >= 120:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(SOFT))
        painter.drawRoundedRect(
            QRectF(60, comment_top, CANVAS_W - 120, comment_h), 20, 20
        )
        _text(painter, (100, comment_top + 22, 300, 34), "评语", 26, TEXT, True)
        _text(
            painter,
            (100, comment_top + 74, CANVAS_W - 200, comment_h - 96),
            comment_text,
            24,
            TEXT,
        )

    painter.setPen(QPen(QColor(LINE), 1))
    painter.drawLine(60, canvas_h - 110, CANVAS_W - 60, canvas_h - 110)
    _text(
        painter,
        (60, canvas_h - 86, CANVAS_W - 120, 36),
        f"GradeLab · 生成于 {datetime.now().strftime('%Y-%m-%d %H:%M')}",
        20,
        MUTED,
        align="center",
    )

    painter.end()

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    image.save(str(out_path), "PNG")
    return out_path
