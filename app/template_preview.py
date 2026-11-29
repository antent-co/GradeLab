"""模板预览：把 API 生成的 H5 报告单渲染成 PNG（失败时回退到本地版式）"""
from __future__ import annotations

import re

from PySide6.QtCore import QEventLoop, QTimer, Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from .report_html import build_values
from .template_fields import FIELDS, mode_label
from .web_safety import sanitize_html, secure_view

PREVIEW_WIDTH = 860
HTML_WIDTH = 900
LOAD_TIMEOUT_MS = 20000

DOC_QSS = """
QWidget#PreviewDoc { background: transparent; }
QFrame#PreviewCard {
    background: #ffffff;
    border: 1px solid rgba(15, 17, 21, 0.08);
    border-radius: 26px;
}
QLabel#DocBrand { color: #9aa0a6; font-size: 12px; letter-spacing: 2px; }
QLabel#DocName { color: #0f1115; font-size: 30px; font-weight: 700; }
QLabel#DocChip {
    color: #4176e6; background: rgba(65, 118, 230, 0.10);
    border-radius: 8px; padding: 3px 10px; font-size: 12px; font-weight: 600;
}
QLabel#DocMeta { color: #9aa0a6; font-size: 12px; }
QLabel#DocSummary { color: #61666b; font-size: 15px; }
QLabel#DocKey { color: #9aa0a6; font-size: 12px; }
QLabel#DocValue { color: #0f1115; font-size: 14px; }
QLabel#DocSection { color: #0f1115; font-size: 14px; font-weight: 700; }
QFrame#DocPrompt {
    background: #f6f8fc;
    border: 1px solid rgba(15, 17, 21, 0.06);
    border-radius: 16px;
}
QLabel#DocPromptText { color: #3d434b; font-size: 13px; }
QFrame#DocLine { background: rgba(15, 17, 21, 0.07); max-height: 1px; min-height: 1px; }
QLabel#DocSampleName { color: #0f1115; font-size: 20px; font-weight: 700; }
QLabel#DocSampleMeta { color: #9aa0a6; font-size: 12px; }
QLabel#DocSampleCaption { color: #9aa0a6; font-size: 11px; letter-spacing: 1px; }
QLabel#DocScore { color: #4176e6; font-size: 34px; font-weight: 700; }
QLabel#DocLevel {
    color: #4176e6; background: rgba(65, 118, 230, 0.10);
    border-radius: 8px; padding: 2px 9px; font-size: 12px; font-weight: 600;
}
QLabel#DocPartKey { color: #9aa0a6; font-size: 12px; }
QLabel#DocPartValue { color: #0f1115; font-size: 13px; font-weight: 600; }
QLabel#DocComment { color: #3d434b; font-size: 13px; }
QFrame#DocMock {
    background: #f7f9fd;
    border: 1px solid rgba(15, 17, 21, 0.07);
    border-radius: 18px;
}
QFrame#DocLine2 { background: rgba(15, 17, 21, 0.07); max-height: 1px; min-height: 1px; }
QLabel#DocFooter { color: #9aa0a6; font-size: 12px; }
"""


def render_template_preview(template: dict) -> QPixmap:
    """渲染模板预览图（离屏渲染，不弹窗）。"""
    fields = template.get("fields") or {}
    name = str(template.get("name") or fields.get("name") or "未命名模板")
    summary = str(template.get("summary") or "")
    prompt = str(template.get("prompt") or "")

    host = QWidget()
    host.setObjectName("PreviewDoc")
    host.setStyleSheet(DOC_QSS)
    host.setFixedWidth(PREVIEW_WIDTH)

    outer = QVBoxLayout(host)
    outer.setContentsMargins(0, 0, 0, 0)

    card = QFrame()
    card.setObjectName("PreviewCard")
    outer.addWidget(card)

    lay = QVBoxLayout(card)
    lay.setContentsMargins(48, 44, 48, 36)
    lay.setSpacing(0)

    brand = QLabel("GRADELAB · 成绩报告单模板")
    brand.setObjectName("DocBrand")
    lay.addWidget(brand)
    lay.addSpacing(10)

    title = QLabel(name)
    title.setObjectName("DocName")
    title.setWordWrap(True)
    lay.addWidget(title)
    lay.addSpacing(10)

    chip = QLabel(mode_label(str(template.get("mode") or fields.get("mode") or "")))
    chip.setObjectName("DocChip")
    chip.setAlignment(Qt.AlignmentFlag.AlignCenter)
    lay.addWidget(chip, 0, Qt.AlignmentFlag.AlignLeft)

    if summary:
        lay.addSpacing(12)
        summary_label = QLabel(summary)
        summary_label.setObjectName("DocSummary")
        summary_label.setWordWrap(True)
        lay.addWidget(summary_label)

    # ---------- 示例报告（虚构数据，让预览像一张真实的成绩报告单） ----------
    lay.addSpacing(18)
    caption = QLabel("示例预览 · 以下为虚构数据")
    caption.setObjectName("DocSampleCaption")
    lay.addWidget(caption)
    lay.addSpacing(8)

    mock = QFrame()
    mock.setObjectName("DocMock")
    mock_lay = QVBoxLayout(mock)
    mock_lay.setContentsMargins(20, 16, 20, 16)
    mock_lay.setSpacing(10)

    head = QHBoxLayout()
    left = QVBoxLayout()
    left.setSpacing(2)
    sample_name = QLabel("张同学")
    sample_name.setObjectName("DocSampleName")
    left.addWidget(sample_name)
    sample_meta = QLabel("学号 2024001　·　软件工程 2 班")
    sample_meta.setObjectName("DocSampleMeta")
    left.addWidget(sample_meta)
    head.addLayout(left, 1)

    right = QVBoxLayout()
    right.setSpacing(2)
    score = QLabel("88")
    score.setObjectName("DocScore")
    score.setAlignment(Qt.AlignmentFlag.AlignRight)
    right.addWidget(score)
    level = QLabel("B+　良好")
    level.setObjectName("DocLevel")
    right.addWidget(level, 0, Qt.AlignmentFlag.AlignRight)
    head.addLayout(right)
    mock_lay.addLayout(head)

    line2 = QFrame()
    line2.setObjectName("DocLine2")
    mock_lay.addWidget(line2)

    parts = [
        (str(part.get("name") or "").strip(), str(part.get("score") or "").strip())
        for part in (template.get("parts") or [])
        if isinstance(part, dict)
    ]
    parts = [(label, value) for label, value in parts if label or value]
    if not parts:
        parts = [
            ("功能完整性", "36 / 40"),
            ("实用性", "34 / 40"),
            ("界面设计", "18 / 20"),
        ]
    parts = parts[:3]

    part_row = QHBoxLayout()
    part_row.setSpacing(14)
    for label, value in parts:
        block = QVBoxLayout()
        block.setSpacing(1)
        key_label = QLabel(label)
        key_label.setObjectName("DocPartKey")
        block.addWidget(key_label)
        value_label = QLabel(value)
        value_label.setObjectName("DocPartValue")
        block.addWidget(value_label)
        part_row.addLayout(block, 1)
    mock_lay.addLayout(part_row)

    comment_key = QLabel("评语")
    comment_key.setObjectName("DocKey")
    mock_lay.addWidget(comment_key)
    comment = QLabel(
        "功能实现完整，异常处理到位，界面层次清晰；"
        "建议补充数据校验，并为关键函数补上注释。"
    )
    comment.setObjectName("DocComment")
    comment.setWordWrap(True)
    mock_lay.addWidget(comment)

    lay.addWidget(mock)

    lay.addSpacing(20)
    line = QFrame()
    line.setObjectName("DocLine")
    lay.addWidget(line)
    lay.addSpacing(18)

    sections = template.get("sections") or []
    if sections:
        setup_title = QLabel("模板设置")
        setup_title.setObjectName("DocSection")
        lay.addWidget(setup_title)
        lay.addSpacing(8)
        for section in sections:
            title_label = QLabel(str(section.get("title") or ""))
            title_label.setObjectName("DocSection")
            lay.addWidget(title_label)
            lay.addSpacing(6)

            for entry in section.get("items") or []:
                value = str(entry.get("value") or "").strip()
                if not value:
                    continue
                key_label = QLabel(str(entry.get("label") or ""))
                key_label.setObjectName("DocKey")
                lay.addWidget(key_label)
                lay.addSpacing(2)
                value_label = QLabel(value)
                value_label.setObjectName("DocValue")
                value_label.setWordWrap(True)
                lay.addWidget(value_label)
                lay.addSpacing(10)
            lay.addSpacing(6)
    else:
        for item in FIELDS:
            key = item["key"]
            if key in ("name", "mode"):
                continue
            value = str(fields.get(key) or "").strip()
            if not value:
                continue
            key_label = QLabel(item["label"])
            key_label.setObjectName("DocKey")
            lay.addWidget(key_label)
            lay.addSpacing(3)
            value_label = QLabel(value)
            value_label.setObjectName("DocValue")
            value_label.setWordWrap(True)
            lay.addWidget(value_label)
            lay.addSpacing(14)

    if prompt:
        prompt_box = QFrame()
        prompt_box.setObjectName("DocPrompt")
        box_lay = QVBoxLayout(prompt_box)
        box_lay.setContentsMargins(16, 14, 16, 14)
        box_lay.setSpacing(6)

        section = QLabel("报告单写法")
        section.setObjectName("DocSection")
        box_lay.addWidget(section)

        text = prompt if len(prompt) <= 620 else prompt[:620].rstrip() + "…"
        prompt_label = QLabel(text)
        prompt_label.setObjectName("DocPromptText")
        prompt_label.setWordWrap(True)
        box_lay.addWidget(prompt_label)

        lay.addWidget(prompt_box)
        lay.addSpacing(18)

    footer = QLabel(f"生成于 {template.get('created_at', '')}　·　GradeLab")
    footer.setObjectName("DocFooter")
    lay.addWidget(footer)

    host.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
    host.show()
    app = QApplication.instance()
    if app is not None:
        for _ in range(3):
            app.processEvents()
    host.adjustSize()
    pixmap = host.grab()
    host.close()
    host.deleteLater()
    return pixmap


def _measure_js(view: QWebEngineView, script: str, timeout_ms: int = 4000) -> int:
    """执行一段返回数字的 JS，拿不到就返回 0。"""
    result = {"value": 0}
    loop = QEventLoop()

    def on_value(value) -> None:
        result["value"] = value
        loop.quit()

    view.page().runJavaScript(script, on_value)
    QTimer.singleShot(timeout_ms, loop.quit)
    loop.exec()
    try:
        return int(result["value"] or 0)
    except (TypeError, ValueError):
        return 0


def render_html_preview(html_text: str, width: int = HTML_WIDTH) -> QPixmap | None:
    """把 H5 报告单渲染成 PNG（离屏 WebEngine，按内容高度截图）。"""
    if not html_text.strip():
        return None
    html_text = sanitize_html(html_text)

    view = QWebEngineView()
    secure_view(view)
    view.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
    view.resize(width, 900)
    view.show()

    loaded = {"ok": False}
    loop = QEventLoop()

    def on_load(ok: bool) -> None:
        loaded["ok"] = bool(ok)
        QTimer.singleShot(500, loop.quit)

    view.loadFinished.connect(on_load)
    view.setHtml(html_text)
    QTimer.singleShot(LOAD_TIMEOUT_MS, loop.quit)
    loop.exec()
    try:
        view.loadFinished.disconnect(on_load)
    except Exception:
        pass

    if not loaded["ok"]:
        view.deleteLater()
        return None

    height = _measure_js(
        view,
        "(() => { const b = document.body.getBoundingClientRect();"
        " return Math.ceil(Math.max(b.bottom, b.height + b.top, 200)); })()",
    )
    content_width = _measure_js(
        view,
        "(() => { const b = document.body.getBoundingClientRect();"
        " return Math.ceil(Math.max(b.right, b.width + b.left,"
        " document.documentElement.scrollWidth)); })()",
    )

    final_width = max(width, content_width) if content_width else width
    view.resize(final_width, max(200, height))
    settle = QEventLoop()
    QTimer.singleShot(500, settle.quit)
    settle.exec()

    pixmap = view.grab()
    view.close()
    view.deleteLater()
    return pixmap


IMPORT_MOCK = {
    "engineering": {
        "student_id": "2024001",
        "name": "张同学",
        "student_class": "软件工程 2 班",
        "score": 88,
        "level": "B+",
        "comment": "功能实现完整，异常处理到位，界面层次清晰；建议补充数据校验。",
        "report": {
            "software_name": "智能待办清单",
            "software_subtitle": "轻量任务管理",
            "software_type": "桌面应用",
            "tech_stack": "Python / PySide6",
            "software_theme": "效率工具",
            "project_overview": "面向学生与教师的轻量待办工具，支持任务增删改查、提醒与统计，已形成完整使用闭环。",
            "project_background": "日常任务分散在聊天与便签中，容易遗漏；目标是提供一个离线、启动快、可批量整理的桌面工具。",
            "main_features": "任务增删改查、提醒与统计。",
            "feature_modules": "任务模块负责增删改查与状态流转，提醒模块按时间触发通知，统计模块汇总完成率与分类占比。",
            "feature_highlights": "功能闭环完整，异常处理到位。",
            "feature_improvements": "可补充批量操作。",
            "tech_architecture": "采用分层结构：界面层使用 PySide6，业务层封装任务与统计逻辑，数据层以本地 JSON 持久化。",
            "core_implementation": "核心流程为「输入任务 → 校验 → 写入存储 → 刷新列表」，统计通过遍历任务状态聚合完成率。",
            "code_quality": "命名清晰，关键函数有注释；建议补充类型标注与统一异常处理。",
            "build_deploy": "使用 PyInstaller 打包为免安装目录，运行 GradeLab.exe 即可启动，无需额外依赖。",
            "testing_quality": "覆盖了新增、删除与提醒触发等主流程，边界情况（空输入、重复任务）仍需补充测试。",
            "security_quality": "本地文件读写做了路径校验，输入长度有限制；暂未涉及账号与网络权限。",
            "innovation": "将提醒与统计合并到同一任务模型，减少重复录入，便于后续扩展。",
            "target_scope": "个人任务",
            "target_audience": "学生与教师",
            "utility_highlights": "启动快，占用低。",
            "utility_improvements": "可增加云端同步。",
            "ui_appearance": "浅色卡片式布局，层次清晰。",
            "ui_evaluation": "排版规整，重点突出。",
            "summary_outlook": "整体完成度较高，建议优先补充批量操作与数据校验，再考虑云端同步与多端协作。",
            "feature_score": 36,
            "utility_score": 34,
            "ui_score": 18,
        },
    },
    "teaching": {
        "student_id": "2024036",
        "name": "李同学",
        "student_class": "高一（3）班",
        "score": 92,
        "level": "A-",
        "comment": "文言文理解准确，答题条理清晰；作文立意不错，建议补充论据支撑。",
        "report": {"software_theme": "语文"},
    },
}


def render_imported_html(html_text: str, mode: str = "engineering") -> QPixmap | None:
    """渲染导入的 HTML 模板：占位符用示例数据填充，其余清空。"""
    record = IMPORT_MOCK["teaching" if mode == "teaching" else "engineering"]
    try:
        values = build_values(record)
    except Exception:
        values = {}
    text = html_text
    for key, value in values.items():
        text = text.replace("{{" + key + "}}", value)
    text = re.sub(r"\{\{[^{}]*\}\}", "", text)
    return render_html_preview(text)
