"""高级创建的步骤定义（主题 / 个人信息 / 分数信息 / 部分评分 / 评语）"""
from __future__ import annotations

STEPS: list[dict] = [
    {
        "key": "theme",
        "title": "主题",
        "hint": "先定报告的整体主题与外观",
        "fields": [
            {"key": "theme_name", "label": "主题", "hint": "例如：深色科技风、校园清新风", "multiline": False},
            {"key": "subject", "label": "科目 / 专业", "hint": "例如：语文、数学、物理，或计算机、机械、设计", "multiline": False},
            {"key": "theme_look", "label": "外观", "hint": "配色、字体、卡片与图表风格", "multiline": True},
        ],
    },
    {
        "key": "profile",
        "title": "个人信息",
        "hint": "姓名、学号、班级这些信息怎么放",
        "fields": [
            {"key": "profile_look", "label": "外观", "hint": "字号、颜色、是否加图标", "multiline": True},
            {"key": "profile_pos", "label": "位置", "hint": "例如：页面顶部左侧", "multiline": False},
            {"key": "profile_extra", "label": "还要描述什么吗？", "hint": "例如：加班级人数与批改日期", "multiline": True},
        ],
    },
    {
        "key": "score",
        "title": "分数信息",
        "hint": "总分、等级、及格线怎么展示",
        "fields": [
            {"key": "score_look", "label": "外观", "hint": "字号、颜色、进度条或环形图", "multiline": True},
            {"key": "score_pos", "label": "位置", "hint": "例如：页面右上角", "multiline": False},
            {"key": "score_extra", "label": "还要描述什么吗？", "hint": "例如：同时显示班级平均分", "multiline": True},
        ],
    },
]

PART_FIELDS: list[dict] = [
    {"key": "name", "label": "评分项", "hint": "例如：功能完整性", "multiline": False},
    {"key": "score", "label": "分值", "hint": "例如：40 分", "multiline": False},
    {"key": "desc", "label": "评分要求", "hint": "这一项看什么、怎么扣分", "multiline": True},
]

COMMENT_STEP = {
    "key": "comment",
    "title": "评语设置",
    "hint": "报告里的评语放在哪、长什么样",
    "fields": [
        {"key": "comment_look", "label": "外观（可留空）", "hint": "字号、颜色、是否加边框", "multiline": True},
        {"key": "comment_pos", "label": "位置（可留空）", "hint": "例如：页面底部整块", "multiline": False},
        {"key": "comment_extra", "label": "还要描述什么吗？", "hint": "例如：最多 120 字", "multiline": True},
    ],
}

STEP_ORDER = ["theme", "profile", "score"]


def empty_values() -> dict[str, str]:
    values: dict[str, str] = {}
    for step in [*STEPS, COMMENT_STEP]:
        for item in step["fields"]:
            values[item["key"]] = ""
    return values


def section_text(values: dict[str, str], parts: list[dict], mode_text: str) -> str:
    """把步骤填写的内容拼成给模型的说明文本。"""
    lines = [f"模板类型：{mode_text}"]

    for step in STEPS:
        items = [
            (item["label"], values.get(item["key"], "").strip())
            for item in step["fields"]
        ]
        items = [(label, value) for label, value in items if value]
        if not items:
            continue
        lines.append(f"《{step['title']}》")
        lines.extend(f"- {label}：{value}" for label, value in items)

    parts = [part for part in parts if any(str(v).strip() for v in part.values())]
    if parts:
        lines.append("《部分评分》")
        for index, part in enumerate(parts, start=1):
            name = str(part.get("name") or "").strip()
            score = str(part.get("score") or "").strip()
            desc = str(part.get("desc") or "").strip()
            lines.append(f"- 第 {index} 部分：{name}（{score}）{desc}")

    comment_items = [
        (item["label"], values.get(item["key"], "").strip())
        for item in COMMENT_STEP["fields"]
    ]
    comment_items = [(label, value) for label, value in comment_items if value]
    if comment_items:
        lines.append(f"《{COMMENT_STEP['title']}》")
        lines.extend(f"- {label}：{value}" for label, value in comment_items)

    return "\n".join(lines)


def build_sections(values: dict[str, str], parts: list[dict], mode_text: str) -> list[dict]:
    """供预览图展示的结构化内容。"""
    sections: list[dict] = [{"title": "模板类型", "items": [{"label": "类型", "value": mode_text}]}]

    for step in STEPS:
        items = []
        for item in step["fields"]:
            value = values.get(item["key"], "").strip()
            if value:
                items.append({"label": item["label"], "value": value})
        if items:
            sections.append({"title": step["title"], "items": items})

    part_items = []
    for index, part in enumerate(parts, start=1):
        name = str(part.get("name") or "").strip()
        score = str(part.get("score") or "").strip()
        desc = str(part.get("desc") or "").strip()
        if not (name or score or desc):
            continue
        text = "　".join(piece for piece in (name, score, desc) if piece)
        part_items.append({"label": f"第 {index} 部分", "value": text})
    if part_items:
        sections.append({"title": "部分评分", "items": part_items})

    comment_items = []
    for item in COMMENT_STEP["fields"]:
        value = values.get(item["key"], "").strip()
        if value:
            comment_items.append({"label": item["label"], "value": value})
    if comment_items:
        sections.append({"title": COMMENT_STEP["title"], "items": comment_items})

    return sections
