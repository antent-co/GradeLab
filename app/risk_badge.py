"""风险状态短徽标：文案始终保留，颜色只做辅助。"""
from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from . import theme

_COLORS = {
    "light": {
        "normal": ("#12805c", (34, 197, 94, 31)),
        "suspicious": ("#a15c00", (245, 158, 11, 36)),
        "cheating": ("#c62828", (236, 19, 19, 26)),
        "attack": ("#8e24aa", (156, 39, 176, 31)),
        "similar": ("#4f46e5", (79, 70, 229, 26)),
        "failed": ("#61666b", (97, 102, 107, 26)),
    },
    "dark": {
        "normal": ("#4ade80", (74, 222, 128, 36)),
        "suspicious": ("#fbbf24", (251, 191, 36, 36)),
        "cheating": ("#ff8a80", (242, 90, 90, 41)),
        "attack": ("#e879f9", (232, 121, 249, 36)),
        "similar": ("#a5b4fc", (165, 180, 252, 36)),
        "failed": ("#a1a1a6", (161, 161, 166, 31)),
    },
}


class RiskBadge(QWidget):
    clicked = Signal()

    def __init__(self, code: str = "normal", text: str = "正常", parent=None) -> None:
        super().__init__(parent)
        self._code = code
        self._text = text
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(20)
        self._sync_width()

    def _sync_width(self) -> None:
        self.setFixedWidth(max(64, self.sizeHint().width()))

    def set_status(self, code: str, text: str) -> None:
        self._code = str(code or "normal")
        self._text = str(text or "正常")
        self._sync_width()
        self.updateGeometry()
        self.update()

    def status(self) -> str:
        return self._code

    def sizeHint(self) -> QSize:
        font = QFont("Microsoft YaHei UI")
        font.setPixelSize(12)
        font.setWeight(QFont.Weight.DemiBold)
        width = QFontMetrics(font).horizontalAdvance(self._text) + 30
        return QSize(max(64, width), 20)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mouseReleaseEvent(event)

    def paintEvent(self, event) -> None:
        mode = "dark" if theme.current_mode() == "dark" else "light"
        fg, bg = _COLORS[mode].get(self._code, _COLORS[mode]["normal"])
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = self.rect().adjusted(0, 0, -1, -1)
        painter.setPen(QPen(QColor(fg), 1))
        painter.setBrush(QColor(*bg))
        painter.drawRoundedRect(rect, 10, 10)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(fg))
        painter.drawEllipse(QRectF(8, (self.height() - 6) / 2, 6, 6))
        font = QFont("Microsoft YaHei UI")
        font.setPixelSize(12)
        font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(font)
        painter.setPen(QColor(fg))
        painter.drawText(
            rect.adjusted(20, 0, -8, 0),
            int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
            self._text,
        )
