"""主题与全局样式（对齐 DeepSeek Harness 的视觉语言）

取色与几何参考 `deepseek-harness-dsh-*/packages/client/ui-theme/src/styles/design-platform.css`：
- 亮色：背景 #ffffff，侧栏 #f9fafb，主按钮为墨色 #0f1115，业务蓝 rgb(65,118,230)
- 暗色：背景 #151517，层级 #232324 / #2c2c2e，主按钮为近白 #f9fafb
- 描边为 6%~16% 透明度的发丝线，圆角 8 / 12 / 20 / 28
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path
from string import Template

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPixmap, QPolygonF
from PySide6.QtWidgets import QApplication

_CURRENT_MODE = "light"

FONT_FAMILY = "Microsoft YaHei UI"

PALETTES: dict[str, dict[str, str]] = {
    "light": {
        "bg": "#f2f4f9",
        "sidebar": "#f9fafb",
        "sidebar_glass": "rgba(255, 255, 255, 178)",
        "surface": "#ffffff",
        "surface_alt": "#f9fafb",
        "glass_top": "rgba(255, 255, 255, 240)",
        "glass_bottom": "rgba(255, 255, 255, 206)",
        "glass_border": "rgba(255, 255, 255, 200)",
        "hover": "#f1f3f5",
        "chip": "#f1f3f5",
        "chip_glass": "rgba(255, 255, 255, 165)",
        "chip_active": "rgba(255, 255, 255, 238)",
        "input_bg": "#ffffff",
        "input_glass": "rgba(255, 255, 255, 215)",
        "border": "#e6e7ea",
        "text": "#0f1115",
        "text_muted": "#61666b",
        "text_caption": "#9aa0a6",
        "primary": "#0f1115",
        "primary_hover": "#43454a",
        "primary_soft": "#ebeeF2",
        "primary_text": "#ffffff",
        "ghost_bg": "#f1f3f5",
        "ghost_bg_hover": "#e8eaef",
        "ghost_bg_press": "#dde0e6",
        "accent": "#4176e6",
        "accent_hover": "#3564cc",
        "accent_soft": "rgba(65, 118, 230, 0.10)",
        "scroll": "#d9dade",
        "success": "#22c55e",
        "danger": "#ec1313",
        "user_bubble": "#f1f3f5",
        "user_glass": "rgba(255, 255, 255, 195)",
        "user_text": "#0f1115",
    },
    "dark": {
        "bg": "#0f1115",
        "sidebar": "#232324",
        "sidebar_glass": "rgba(28, 30, 36, 200)",
        "surface": "#232324",
        "surface_alt": "#2c2c2e",
        "glass_top": "rgba(48, 50, 58, 232)",
        "glass_bottom": "rgba(33, 35, 41, 222)",
        "glass_border": "rgba(255, 255, 255, 26)",
        "hover": "#2b2b2d",
        "chip": "#2c2c2e",
        "chip_glass": "rgba(255, 255, 255, 18)",
        "chip_active": "rgba(255, 255, 255, 30)",
        "input_bg": "#232324",
        "input_glass": "rgba(255, 255, 255, 10)",
        "border": "#3a3a3d",
        "text": "#f9fafb",
        "text_muted": "#a1a1a6",
        "text_caption": "#77787d",
        "primary": "#f9fafb",
        "primary_hover": "#e5e7eb",
        "primary_soft": "#353537",
        "primary_text": "#0f1115",
        "ghost_bg": "rgba(255, 255, 255, 0.08)",
        "ghost_bg_hover": "rgba(255, 255, 255, 0.12)",
        "ghost_bg_press": "rgba(255, 255, 255, 0.16)",
        "accent": "#7aaaff",
        "accent_hover": "#93b9ff",
        "accent_soft": "rgba(122, 170, 255, 0.14)",
        "scroll": "#4a4a4d",
        "success": "#4ade80",
        "danger": "#f25a5a",
        "user_bubble": "#2c2c2e",
        "user_glass": "rgba(255, 255, 255, 16)",
        "user_text": "#f9fafb",
    },
}

QSS_TEMPLATE = Template("""
* {
    font-family: "Microsoft YaHei UI", "Segoe UI", "PingFang SC", sans-serif;
    outline: none;
}
QWidget {
    color: $text;
    font-size: ${fs}px;
}
QWidget#Root { background: transparent; }

QWidget#Sidebar {
    background: $sidebar_glass;
    border-right: 1px solid $border;
}
QLabel#Logo { font-size: ${fs_lg}px; font-weight: 700; }
QLabel#VersionChip {
    font-size: ${fs_sm}px;
    color: $text_muted;
    background: $chip;
    border-radius: ${rs}px;
    padding: 1px 7px;
}

QLabel#PageTitle { font-size: ${fs_xxl}px; font-weight: 600; }
QLabel#HeroBig { font-size: ${fs_hero}px; font-weight: 600; letter-spacing: 0.5px; }
QLabel#PageSub { font-size: ${fs_sm}px; color: $text_muted; }
QLabel#HeroTitle { font-size: ${fs_xxl}px; font-weight: 600; }
QLabel#HeroSub { font-size: ${fs}px; color: $text_muted; }
QLabel#SectionTitle { font-size: ${fs_lg}px; font-weight: 600; }
QLabel#GroupTitle { font-size: ${fs}px; font-weight: 600; color: $text; }
QLabel#ItemTitle { font-size: ${fs_lg}px; font-weight: 600; }
QLabel#FieldLabel { font-size: ${fs_sm}px; color: $text_muted; }
QLabel#Muted { font-size: ${fs_sm}px; color: $text_muted; }
QLabel#Caption { font-size: ${fs_sm}px; color: $text_caption; }
QLabel#Muted[state="success"] { color: $success; }
QLabel#Muted[state="danger"] { color: $danger; }

QFrame#Card {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 $glass_top, stop:1 $glass_bottom);
    border: 1px solid $glass_border;
    border-radius: ${rl}px;
}
QFrame#Composer {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 $glass_top, stop:1 $glass_bottom);
    border: 1px solid $glass_border;
    border-radius: ${rx}px;
}
QFrame#StatCard { background: transparent; border: none; }
QLabel#StatValue { font-size: ${fs_xl}px; font-weight: 600; color: $text; }
QLabel#StatCaption { font-size: ${fs_sm}px; color: $text_muted; }
QFrame#Divider { background: $border; border: none; max-height: 1px; min-height: 1px; }

/* 模板创建向导 */
QFrame#WizardCard {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 $glass_top, stop:1 $glass_bottom);
    border: 1px solid $glass_border;
    border-radius: ${rl}px;
}
QLabel#StepChip {
    font-size: ${fs_sm}px;
    color: $accent;
    background: $accent_soft;
    border-radius: ${rs}px;
    padding: 2px 9px;
}
QPushButton#OptionCard {
    text-align: left;
    padding: 0 16px;
    min-height: 48px;
    border: 1px solid $border;
    border-radius: ${r}px;
    background: $chip_glass;
    color: $text;
    font-size: ${fs}px;
}
QPushButton#OptionCard:hover { background: $hover; }
QPushButton#OptionCard:checked {
    border: 1px solid $accent;
    background: $accent_soft;
    color: $text;
    font-weight: 600;
}
QPushButton#OptionCard:disabled { color: $text_caption; }
QFrame#OptionRow {
    background: $chip_glass;
    border: 1px solid $border;
    border-radius: ${r}px;
    min-height: 48px;
}
QFrame#OptionRow:hover { background: $hover; }
QFrame#OptionRow[selected="true"] {
    background: $accent_soft;
    border: 1px solid $accent;
}
QFrame#OptionRow QLabel {
    background: transparent;
    color: $text;
    font-size: ${fs}px;
}
QFrame#OptionRow[selected="true"] QLabel { font-weight: 600; }
QPushButton#InlineRefresh {
    background: transparent;
    border: none;
    border-radius: ${rs}px;
    color: $text_muted;
    font-size: ${fs_lg}px;
}
QPushButton#InlineRefresh:hover { background: $hover; color: $text; }
QPushButton#InlineRefresh:disabled { color: $text_caption; }
QPushButton#MiniGhost {
    min-width: 34px;
    max-width: 34px;
    min-height: 34px;
    max-height: 34px;
    border: none;
    border-radius: ${rs}px;
    background: $ghost_bg;
    color: $text_muted;
    font-size: ${fs}px;
}
QPushButton#MiniGhost:hover { background: $ghost_bg_hover; color: $text; }
QPushButton#MiniGhost:pressed { background: $ghost_bg_press; }
QPushButton#MiniGhost:focus { background: $ghost_bg_hover; }
QPushButton#MiniGhost:disabled { background: $ghost_bg; color: $text_caption; }

QPushButton#NavButton {
    text-align: left;
    padding: 0 12px;
    min-height: 34px;
    border: none;
    border-radius: ${r}px;
    background: transparent;
    color: $text_muted;
    font-size: ${fs}px;
}
QPushButton#NavButton:hover { background: $hover; color: $text; }
QPushButton#NavButton:checked {
    /* 选中底由侧栏滑动指示器（widgets.SlidingIndicator）绘制，这里保持透明 */
    background: transparent;
    color: $text;
    font-weight: 600;
}

QPushButton#Primary {
    background: $primary;
    color: $primary_text;
    border: none;
    border-radius: ${r}px;
    padding: 0 16px;
    min-height: 36px;
    font-weight: 600;
}
QPushButton#Primary:hover { background: $primary_hover; }
QPushButton#Primary:disabled { background: $chip; color: $text_caption; }

QPushButton#Ghost {
    background: $ghost_bg;
    color: $text;
    border: none;
    border-radius: ${r}px;
    padding: 0 16px;
    min-height: 34px;
}
QPushButton#Ghost:hover { background: $ghost_bg_hover; }
QPushButton#Ghost:pressed { background: $ghost_bg_press; }
QPushButton#Ghost:focus { background: $ghost_bg_hover; }
QPushButton#Ghost:disabled { background: $ghost_bg; color: $text_caption; }

QPushButton#Chip {
    background: $chip_glass;
    color: $text_muted;
    border: 1px solid $glass_border;
    border-radius: ${rs}px;
    padding: 0 10px;
    min-height: 28px;
    max-height: 28px;
    font-size: ${fs_sm}px;
}
QPushButton#Chip:hover { background: $hover; color: $text; }
QPushButton#Chip:checked {
    background: $chip_active;
    border: 1px solid $glass_border;
    color: $text;
    font-weight: 600;
}
QPushButton#Chip:disabled { color: $text_caption; }

QPushButton#SendCircle {
    background: $accent;
    color: #ffffff;
    border: none;
    border-radius: 17px;
    min-width: 34px;
    max-width: 34px;
    min-height: 34px;
    max-height: 34px;
    font-size: ${fs_lg}px;
    font-weight: 700;
}
QPushButton#SendCircle:hover { background: $accent_hover; }
QPushButton#SendCircle:disabled { background: $chip; color: $text_caption; }

QPushButton#BubbleAction {
    background: transparent;
    border: none;
    color: $accent;
    font-size: ${fs_sm}px;
    font-weight: 600;
    padding: 2px 0;
    text-align: left;
    min-height: 20px;
}
QPushButton#BubbleAction:hover { color: $accent_hover; }

QLineEdit, QPlainTextEdit {
    background: $input_glass;
    border: 1px solid $border;
    border-radius: ${r}px;
    padding: 8px 11px;
    color: $text;
    selection-background-color: $accent;
    selection-color: #ffffff;
    font-size: ${fs}px;
}
QComboBox {
    background: $input_glass;
    border: 1px solid $border;
    border-radius: ${r}px;
    padding: 6px 30px 6px 10px;
    min-height: 22px;
    color: $text;
    font-size: ${fs}px;
}
QComboBox:hover { border-color: $accent; }
QComboBox:focus { border: 1px solid $accent; }
QComboBox::drop-down {
    subcontrol-origin: padding;
    subcontrol-position: top right;
    width: 26px;
    border: none;
    background: transparent;
}
QSpinBox, QDoubleSpinBox, QAbstractSpinBox {
    background: $input_glass;
    border: 1px solid $border;
    border-radius: ${r}px;
    padding: 6px 30px 6px 10px;
    min-height: 22px;
    color: $text;
    font-size: ${fs}px;
    selection-background-color: $accent;
    selection-color: #ffffff;
}
QSpinBox:hover, QDoubleSpinBox:hover, QAbstractSpinBox:hover,
QSpinBox:focus, QDoubleSpinBox:focus, QAbstractSpinBox:focus {
    border-color: $accent;
}
QSpinBox::up-button, QDoubleSpinBox::up-button, QAbstractSpinBox::up-button,
QSpinBox::down-button, QDoubleSpinBox::down-button, QAbstractSpinBox::down-button {
    subcontrol-origin: border;
    width: 24px;
    height: 17px;
    border: none;
    background: transparent;
}
QSpinBox::up-button, QDoubleSpinBox::up-button, QAbstractSpinBox::up-button {
    subcontrol-position: top right;
    border-top-right-radius: ${r}px;
}
QSpinBox::down-button, QDoubleSpinBox::down-button, QAbstractSpinBox::down-button {
    subcontrol-position: bottom right;
    border-bottom-right-radius: ${r}px;
}
QSpinBox::up-button:hover, QDoubleSpinBox::up-button:hover,
QAbstractSpinBox::up-button:hover,
QSpinBox::down-button:hover, QDoubleSpinBox::down-button:hover,
QAbstractSpinBox::down-button:hover { background: $hover; }
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow, QAbstractSpinBox::up-arrow {
    image: url("$arrow_up");
    width: 9px; height: 5px;
    background: transparent;
}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow, QAbstractSpinBox::down-arrow {
    image: url("$arrow_down");
    width: 9px; height: 5px;
    background: transparent;
}
QComboBox::down-arrow {
    image: url("$arrow_down");
    width: 9px; height: 5px;
    background: transparent;
}
QComboBox QAbstractItemView {
    background: $surface;
    color: $text;
    border: 1px solid $border;
    border-radius: ${rs}px;
    selection-background-color: $hover;
    selection-color: $text;
    outline: none;
}
QLineEdit:focus, QPlainTextEdit:focus { border: 1px solid $accent; }
QLineEdit:disabled, QPlainTextEdit:disabled { color: $text_caption; }

QPlainTextEdit#ComposerInput {
    background: transparent;
    border: none;
    padding: 0;
    font-size: ${fs}px;
}

QCheckBox, QRadioButton { font-size: ${fs}px; spacing: 8px; background: transparent; }

QRadioButton::indicator {
    width: 16px; height: 16px;
    border-radius: 8px;
    border: 1px solid $border;
    background: $input_bg;
}
QRadioButton::indicator:hover { border-color: $accent; }
QRadioButton::indicator:checked {
    width: 6px; height: 6px;
    border: 5px solid $accent;
    border-radius: 8px;
    background: $surface;
}

QSlider::groove:horizontal { height: 3px; background: $border; border-radius: 2px; }
QSlider::sub-page:horizontal { background: $accent; border-radius: 2px; }
QSlider::handle:horizontal {
    width: 14px; height: 14px;
    margin: -6px 0;
    border-radius: 7px;
    background: $surface;
    border: 2px solid $accent;
}
QSlider::handle:horizontal:hover { border-color: $accent_hover; }

QFrame#UserBubble {
    background: $user_glass;
    border: 1px solid $glass_border;
    border-radius: ${rl}px;
}
QFrame#UserBubble QLabel { color: $user_text; background: transparent; }
QFrame#AiBubble { background: transparent; border: none; }
QFrame#AiBubble QLabel { background: transparent; }
QLabel#BubbleText { font-size: ${fs}px; }
QLabel#InfoText { font-size: ${fs_sm}px; color: $text_muted; }

QScrollArea#ChatScroll, QScrollArea#HistoryScroll, QScrollArea#SettingsScroll,
QScrollArea#FormScroll, QScrollArea#PreviewScroll, QScrollArea#PickerScroll {
    background: transparent;
    border: none;
}
QScrollArea#ChatScroll > QWidget > QWidget,
QScrollArea#HistoryScroll > QWidget > QWidget,
QScrollArea#SettingsScroll > QWidget > QWidget,
QScrollArea#FormScroll > QWidget > QWidget,
QScrollArea#PreviewScroll > QWidget > QWidget,
QScrollArea#PickerScroll > QWidget > QWidget { background: transparent; }

/* 模板选择弹窗 */
QFrame#TemplatePopup {
    background: $surface;
    border: 1px solid $border;
    border-radius: 14px;
}
QPushButton#TemplateRow {
    text-align: left;
    padding: 0 12px;
    min-height: 38px;
    border: 1px solid transparent;
    border-radius: 9px;
    background: transparent;
    color: $text;
    font-size: ${fs}px;
}
QPushButton#TemplateRow:hover { background: $hover; border-color: $glass_border; }

/* 作业预览 */
QListWidget#PreviewList {
    background: $input_glass;
    border: 1px solid $border;
    border-radius: ${r}px;
    padding: 4px;
    color: $text;
    font-size: ${fs}px;
}
QListWidget#PreviewList::item { padding: 9px 10px; border-radius: ${rs}px; }
QListWidget#PreviewList::item:hover { background: $hover; }
QListWidget#PreviewList::item:selected { background: $chip_active; color: $text; }
QTreeWidget#PreviewTree {
    background: transparent;
    border: none;
    color: $text;
    font-size: ${fs_sm}px;
}
QTreeWidget#PreviewTree::item { min-height: 26px; }
QTreeWidget#PreviewTree::item:selected { background: $chip_active; color: $text; }

QFrame#PreviewStat {
    background: $input_glass;
    border: 1px solid $border;
    border-radius: ${rs}px;
}
QLabel#PreviewStatValue {
    font-size: ${fs_lg}px;
    font-weight: 700;
    color: $text;
}
QLabel#PreviewStatTitle {
    font-size: ${fs_sm}px;
    color: $text_muted;
}
QFrame#PreviewPanel {
    background: $surface_alt;
    border: 1px solid $border;
    border-radius: ${rs}px;
}
QFrame#PreviewWarn {
    background: rgba(245, 158, 11, 0.10);
    border: 1px solid rgba(245, 158, 11, 0.30);
    border-radius: ${rs}px;
}
QFrame#CompletionBar {
    background: $accent_soft;
    border: 1px solid $accent;
    border-radius: ${r}px;
}
QProgressBar#ScoreDistBar {
    background: $chip;
    border: none;
    border-radius: 3px;
}
QProgressBar#ScoreDistBar::chunk {
    background: $accent;
    border-radius: 3px;
}
QLabel#PreviewChip {
    background: $chip;
    color: $text_muted;
    border-radius: ${rs}px;
    padding: 2px 8px;
    font-size: ${fs_sm}px;
}
QLineEdit#PreviewSearch {
    background: $input_glass;
    border: 1px solid $border;
    border-radius: ${rs}px;
    padding: 7px 10px;
    color: $text;
    font-size: ${fs_sm}px;
}
QLineEdit#PreviewSearch:focus { border-color: $accent; }
QPlainTextEdit#PreviewAnalysis {
    background: transparent;
    border: none;
    color: $text;
    font-size: ${fs_sm}px;
}

/* 批改进度卡片 */
QFrame#ProgressCard {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 $glass_top, stop:1 $glass_bottom);
    border: 1px solid $glass_border;
    border-radius: ${r}px;
}
QProgressBar#GradeProgress {
    background: $chip;
    border: none;
    border-radius: 6px;
    text-align: center;
    color: $text_muted;
    font-size: ${fs_sm}px;
}
QProgressBar#GradeProgress::chunk {
    background: $accent;
    border-radius: 6px;
}
QTableWidget#ResultTable {
    background: transparent;
    border: none;
    color: $text;
    font-size: ${fs_sm}px;
    selection-background-color: $chip_active;
    selection-color: $text;
}
QTableWidget#ResultTable::item { padding: 7px 9px; }
QHeaderView::section {
    background: $chip;
    color: $text_muted;
    border: none;
    padding: 6px 8px;
    font-size: ${fs_sm}px;
}
QTabWidget::pane {
    border: 1px solid $border;
    border-radius: ${r}px;
    top: -1px;
}
QTabWidget#InspectorTabs::pane {
    border: none;
    background: transparent;
    top: -1px;
}
QTabBar::tab {
    background: transparent;
    color: $text_muted;
    padding: 7px 14px;
    font-size: ${fs_sm}px;
}
QTabBar::tab:selected { color: $text; border-bottom: 2px solid $accent; }

QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar::handle:vertical { background: $scroll; border-radius: 4px; min-height: 28px; }
QScrollBar::handle:vertical:hover { background: $text_caption; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
QScrollBar:horizontal { height: 0; }

QMenu {
    background: $surface;
    border: 1px solid $border;
    border-radius: ${rl}px;
    padding: 4px;
}
QMenu::item { padding: 7px 22px 7px 12px; border-radius: ${rs}px; color: $text; }
QMenu::item:selected { background: $hover; }

QToolTip {
    background: #2c2c2e;
    color: #f9fafb;
    border: none;
    border-radius: 6px;
    padding: 4px 7px;
}

QMessageBox, QFileDialog, QColorDialog, QDialog { background: $surface; }
QMessageBox QLabel { font-size: ${fs}px; }
""")


def system_is_dark() -> bool:
    if sys.platform.startswith("win"):
        try:
            import winreg

            key = winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
            )
            value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            return int(value) == 0
        except Exception:
            return False
    return False


def resolve_mode(mode: str) -> str:
    if mode == "system":
        return "dark" if system_is_dark() else "light"
    return "dark" if mode == "dark" else "light"


def current_mode() -> str:
    return _CURRENT_MODE


_ARROW_CACHE: dict[tuple[str, str], str] = {}


def _ensure_arrow_icon(color: str, direction: str) -> str:
    """QSS 不支持 CSS 三角/data URI，运行时生成主题色小箭头供 url() 使用。"""
    key = (str(color), direction)
    cached = _ARROW_CACHE.get(key)
    if cached:
        return cached
    safe = "".join(ch for ch in str(color).lstrip("#") if ch.isalnum()) or "muted"
    path = Path(tempfile.gettempdir()) / f"gradelab_arrow_{direction}_{safe}.png"
    try:
        if not path.is_file():
            pixmap = QPixmap(18, 10)
            pixmap.fill(Qt.GlobalColor.transparent)
            painter = QPainter(pixmap)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(color))
            if direction == "up":
                points = [QPointF(9, 1), QPointF(17, 9), QPointF(1, 9)]
            else:
                points = [QPointF(1, 1), QPointF(17, 1), QPointF(9, 9)]
            painter.drawPolygon(QPolygonF(points))
            painter.end()
            if not pixmap.save(str(path), "PNG"):
                return ""
    except Exception:
        return ""
    _ARROW_CACHE[key] = path.as_posix()
    return _ARROW_CACHE[key]


def build_qss(
    palette: dict,
    font_size: int,
    scale: float,
    font_color: str = "",
    bg_color: str = "",
    arrow_up: str = "",
    arrow_down: str = "",
) -> str:
    p = dict(palette)
    if font_color:
        p["text"] = font_color
    if bg_color:
        p["bg"] = bg_color

    def s(value: float) -> int:
        return max(1, int(round(value * scale)))

    return QSS_TEMPLATE.substitute(
        **p,
        fs=s(font_size),
        fs_sm=s(max(10, font_size - 2)),
        fs_lg=s(font_size + 2),
        fs_xl=s(font_size + 6),
        fs_xxl=s(font_size + 10),
        fs_hero=s(font_size + 16),
        rs=s(8),
        r=s(12),
        rl=s(20),
        rx=s(28),
        arrow_up=arrow_up,
        arrow_down=arrow_down,
    )


def apply(app: QApplication, config) -> None:
    mode = str(config.get("theme.mode", "system") or "system")
    font_size = int(config.get("theme.font_size", 14) or 14)
    scale = max(0.7, int(config.get("theme.ui_scale", 100) or 100) / 100.0)
    font_color = str(config.get("theme.font_color") or "")
    bg_color = str(config.get("theme.background_color") or "")

    palette = PALETTES[resolve_mode(mode)]
    global _CURRENT_MODE
    _CURRENT_MODE = resolve_mode(mode)
    arrow_up = _ensure_arrow_icon(palette["text_muted"], "up")
    arrow_down = _ensure_arrow_icon(palette["text_muted"], "down")
    app.setStyleSheet(
        build_qss(
            palette,
            font_size,
            scale,
            font_color,
            bg_color,
            arrow_up,
            arrow_down,
        )
    )

    font = QFont(FONT_FAMILY)
    font.setPixelSize(max(10, int(round(font_size * scale))))
    app.setFont(font)

