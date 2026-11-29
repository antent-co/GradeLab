"""H5 报告模板渲染

把 {{占位符}} 替换为真实数据后，用 Qt WebEngine 渲染整页并截图保存。
仅在用户选择了自定义 H5 模板时启用；默认使用内置版式（与示例 H5 一致）。
"""
from __future__ import annotations

import html as html_lib
import re
from pathlib import Path

from PySide6.QtCore import QEventLoop, QTimer, Qt
from PySide6.QtWebEngineWidgets import QWebEngineView

from .web_safety import sanitize_html, secure_view

PAGE_WIDTH = 1240
MIN_HEIGHT = 600
LOAD_TIMEOUT_MS = 20000
SETTLE_MS = 600

# 统一收紧 H5 模板的间距，避免模板留白过多导致报告图片过长
COMPACT_CSS = """
<style id="gradelab-compact">
html, body { overflow-x: hidden !important; }
::-webkit-scrollbar { width: 0 !important; height: 0 !important; }
body { padding: 24px 16px !important; }
.container { max-width: 1040px !important; }
.header { margin-bottom: 18px !important; }
.header-left { padding: 24px 28px !important; }
.header-left h1 { font-size: 28px !important; }
.header-left .subtitle { margin-bottom: 14px !important; }
.header-right { padding: 24px 28px !important; min-width: 200px !important; }
.student-info { gap: 8px 20px !important; }
.score-value { font-size: 64px !important; }
.section-card {
    padding: 20px 26px !important;
    margin-bottom: 14px !important;
    border-radius: 16px !important;
}
.section-title { margin-bottom: 12px !important; font-size: 18px !important; }
.info-grid {
    padding: 12px 14px !important;
    margin-bottom: 12px !important;
    gap: 10px 18px !important;
}
.content-block { margin-bottom: 12px !important; }
.content-block h4 { margin-bottom: 6px !important; font-size: 14px !important; }
.content-block p { line-height: 1.65 !important; font-size: 13.5px !important; }
.eval-list li {
    padding: 8px 12px 8px 32px !important;
    margin-bottom: 8px !important;
    line-height: 1.6 !important;
}
</style>
"""

# 去掉空的内容块与空卡片，避免模板把空白区块也画出来
CLEANUP_JS = """
(() => {
  const clean = (root) => {
    root.querySelectorAll('.content-block').forEach((block) => {
      const label = (block.querySelector('h4') || {}).textContent || '';
      const text = (block.textContent || '').trim();
      if (!text || text === label.trim()) block.remove();
    });
    root.querySelectorAll('.eval-list li').forEach((item) => {
      if (!(item.textContent || '').trim()) item.remove();
    });
  };
  clean(document);
  document.querySelectorAll('.section-card').forEach((card) => {
    if (!card.querySelector('.content-block, .info-grid, .eval-list')) card.remove();
  });
})();
"""


def score_class(score) -> str:
    try:
        value = float(score)
    except (TypeError, ValueError):
        return "score-green"
    if value < 60:
        return "score-red"
    if value < 80:
        return "score-yellow"
    if value < 90:
        return "score-green"
    if value < 100:
        return "score-bright-green"
    return "score-gold"


def build_values(record: dict) -> dict[str, str]:
    report = record.get("report") or {}
    score = record.get("score")

    def fmt(value) -> str:
        if value is None:
            return ""
        if isinstance(value, float) and abs(value - int(value)) < 1e-6:
            return str(int(value))
        return str(value)

    values = {
        "student_id": record.get("student_id", ""),
        "student_name": record.get("name", ""),
        "student_class": record.get("student_class", ""),
        "total_score": fmt(score),
        "score_color_class": score_class(score),
        "level": record.get("level", ""),
        "comment": record.get("comment", ""),
        "project_topic": report.get("software_theme", ""),
    }
    for key in (
        "software_name",
        "software_subtitle",
        "software_type",
        "tech_stack",
        "software_theme",
        "project_overview",
        "project_background",
        "main_features",
        "feature_modules",
        "feature_highlights",
        "feature_improvements",
        "tech_architecture",
        "core_implementation",
        "code_quality",
        "build_deploy",
        "testing_quality",
        "security_quality",
        "innovation",
        "target_scope",
        "target_audience",
        "utility_highlights",
        "utility_improvements",
        "ui_appearance",
        "ui_evaluation",
        "summary_outlook",
        "feature_score",
        "utility_score",
        "ui_score",
    ):
        values[key] = fmt(report.get(key))
    return {k: html_lib.escape(str(v)) for k, v in values.items()}


class HtmlReportRenderer:
    """复用同一个隐藏的 WebEngine 视图，逐份渲染。"""

    def __init__(self, template_path: str | Path) -> None:
        self.template = Path(template_path)
        raw = sanitize_html(self.template.read_text(encoding="utf-8", errors="ignore"))
        self.html = self._inject_compact(raw)
        self.view = QWebEngineView()
        secure_view(self.view)
        self.view.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
        self.view.resize(PAGE_WIDTH, 900)
        self.view.show()

    @staticmethod
    def _inject_compact(html_text: str) -> str:
        if re.search(r"</head>", html_text, re.IGNORECASE):
            return re.sub(
                r"</head>",
                COMPACT_CSS + "</head>",
                html_text,
                count=1,
                flags=re.IGNORECASE,
            )
        return COMPACT_CSS + html_text

    def close(self) -> None:
        try:
            self.view.deleteLater()
        except Exception:
            pass

    def _fill(self, record: dict) -> str:
        values = build_values(record)
        html = self.html
        for key, value in values.items():
            html = html.replace("{{" + key + "}}", value)
        # 未提供的占位符留空，避免把 {{xxx}} 直接印在报告上
        return re.sub(r"\{\{[^{}]*\}\}", "", html)

    def _content_height(self) -> int:
        result = {"height": 0}
        loop = QEventLoop()

        def done(value):
            result["height"] = int(value or 0)
            loop.quit()

        self.view.page().runJavaScript("document.documentElement.scrollHeight", done)
        QTimer.singleShot(4000, loop.quit)
        loop.exec()
        return result["height"]

    def _run_js(self, script: str) -> None:
        loop = QEventLoop()
        self.view.page().runJavaScript(script, lambda _result: loop.quit())
        QTimer.singleShot(3000, loop.quit)
        loop.exec()

    def render(self, record: dict, out_path: str | Path) -> bool:
        loaded = {"ok": False}
        loop = QEventLoop()

        def on_load(ok: bool) -> None:
            loaded["ok"] = bool(ok)
            QTimer.singleShot(SETTLE_MS, loop.quit)

        self.view.loadFinished.connect(on_load)
        self.view.setHtml(self._fill(record))
        QTimer.singleShot(LOAD_TIMEOUT_MS, loop.quit)
        loop.exec()
        try:
            self.view.loadFinished.disconnect(on_load)
        except Exception:
            pass

        if not loaded["ok"]:
            return False

        self._run_js(CLEANUP_JS)
        height = max(MIN_HEIGHT, self._content_height())
        self.view.resize(PAGE_WIDTH, height)

        settle = QEventLoop()
        QTimer.singleShot(900, settle.quit)
        settle.exec()

        out_path = Path(out_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        pixmap = self.view.grab()
        return pixmap.save(str(out_path), "PNG")
