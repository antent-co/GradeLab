"""智能批改 - 程序入口"""
from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from app import theme
from app.config import APP_NAME, APP_VERSION, Config
from app.main_window import MainWindow
from app.store import ProjectStore


def _resource(name: str) -> Path:
    """打包后从临时解压目录取资源，源码运行时从项目目录取。"""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base / name


def _render_probe(template: str, out: str) -> int:
    """自检：用 H5 模板渲染一张示例报告，验证打包后的渲染链路。"""
    from app.report_html import HtmlReportRenderer

    record = {
        "student_id": "2024001",
        "name": "渲染自检",
        "student_class": "测试班",
        "score": 92,
        "level": "A",
        "comment": "H5 模板渲染自检。",
        "report": {
            "software_name": "智能待办清单",
            "software_subtitle": "轻量任务管理",
            "software_type": "桌面应用",
            "tech_stack": "Python / PySide6",
            "software_theme": "效率工具",
            "project_overview": "面向学生与教师的轻量待办工具，支持任务增删改查、提醒与统计，已形成完整使用闭环。",
            "project_background": "日常任务分散在聊天与便签中，容易遗漏；目标是提供一个离线、启动快、可批量整理的桌面工具。",
            "main_features": "任务增删改查与提醒。",
            "feature_modules": "任务模块负责增删改查与状态流转，提醒模块按时间触发通知，统计模块汇总完成率。",
            "feature_highlights": "功能闭环完整。",
            "feature_improvements": "增加批量操作。",
            "tech_architecture": "界面层使用 PySide6，业务层封装任务与统计逻辑，数据层以本地 JSON 持久化。",
            "core_implementation": "核心流程为输入任务、校验、写入存储、刷新列表；统计遍历任务状态聚合完成率。",
            "code_quality": "命名清晰，关键函数有注释；可补充类型标注。",
            "build_deploy": "使用 PyInstaller 打包为免安装目录，运行 exe 即可启动。",
            "testing_quality": "覆盖主要流程，边界情况仍需补充测试。",
            "security_quality": "本地文件读写做了路径校验，输入长度有限制。",
            "innovation": "将提醒与统计合并到同一任务模型，减少重复录入。",
            "target_scope": "个人任务",
            "target_audience": "学生",
            "utility_highlights": "启动快。",
            "utility_improvements": "增加同步。",
            "ui_appearance": "浅色卡片式布局。",
            "ui_evaluation": "层次清晰。",
            "summary_outlook": "整体完成度较高，建议优先补充批量操作与数据校验。",
            "feature_score": 38,
            "utility_score": 36,
            "ui_score": 18,
        },
    }
    renderer = HtmlReportRenderer(template)
    ok = renderer.render(record, out)
    renderer.close()
    return 0 if ok else 1


def _ocr_probe(image: str, out: str) -> int:
    """自检：对一张图片做离线 OCR，验证打包后的 OCR 链路。"""
    try:
        from app.ocr_service import extract_image_text

        text = extract_image_text(image)
        Path(out).write_text(text, encoding="utf-8")
    except Exception:
        return 1
    return 0 if text.strip() else 1


def main() -> None:
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setOrganizationName("SmartGrader")
    icon = _resource("icon.ico")
    if icon.is_file():
        app.setWindowIcon(QIcon(str(icon)))

    if len(sys.argv) >= 4 and sys.argv[1] == "--render-report":
        sys.exit(_render_probe(sys.argv[2], sys.argv[3]))
    if len(sys.argv) >= 4 and sys.argv[1] == "--ocr-test":
        sys.exit(_ocr_probe(sys.argv[2], sys.argv[3]))

    config = Config()
    theme.apply(app, config)

    store = ProjectStore()
    window = MainWindow(config, store)
    window.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
