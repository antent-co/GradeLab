"""高级创建表格的字段定义（成绩报告单模板的「大表格」）"""
from __future__ import annotations

FIELDS: list[dict] = [
    {"key": "name", "label": "模板名称", "hint": "例如：深色科技风 · 工程报告", "multiline": False},
    {"key": "mode", "label": "模板类型", "hint": "工程批改 或 教学批改", "multiline": False},
    {"key": "subject", "label": "科目 / 专业", "hint": "例如：语文、数学、物理，或计算机、机械、设计", "multiline": False},
    {"key": "theme", "label": "报告主题", "hint": "整体风格，例如：深色科技风、校园清新风", "multiline": True},
    {"key": "palette", "label": "配色与字体", "hint": "主色、辅助色、标题与正文字体", "multiline": True},
    {"key": "profile", "label": "个人信息区", "hint": "学号 / 姓名 / 班级怎么摆，字号与位置", "multiline": True},
    {"key": "score", "label": "分数与等级区", "hint": "总分、等级、及格线的展示方式", "multiline": True},
    {"key": "parts", "label": "分项评分展示", "hint": "分项名称、分值、进度条或列表样式", "multiline": True},
    {"key": "comment", "label": "评语区", "hint": "位置、语气、字数与结构", "multiline": True},
    {"key": "layout", "label": "版面结构", "hint": "从上到下的区块顺序", "multiline": True},
    {"key": "extra", "label": "其他要求", "hint": "自由补充", "multiline": True},
]

FIELD_KEYS = [item["key"] for item in FIELDS]


def empty_fields() -> dict[str, str]:
    return {item["key"]: "" for item in FIELDS}


def mode_label(value: str) -> str:
    """把 mode 字段统一成中文标签。"""
    text = (value or "").strip().lower()
    if text in ("teaching", "教学", "教学批改"):
        return "教学批改"
    if text in ("engineering", "工程", "工程批改"):
        return "工程批改"
    return (value or "").strip() or "工程批改"
