"""模板创建助手：让模型一次只提一个问题，并给出可选答案

约定：
- 第 1 问固定为模板类型（本地写死），从第 2 问开始由模型生成
- 模型只返回 JSON，便于「换一个」「换掉某个选项」后局部替换
"""
from __future__ import annotations

import re

from .contract import parse_json_object
from .llm_client import LLMError, chat
from .template_fields import FIELD_KEYS, FIELDS, mode_label

MAX_STEPS = 6

TYPE_QUESTION = {
    "title": "先选择模板类型",
    "hint": "工程批改面向代码与项目，教学批改面向试卷与作业",
    "options": ["工程批改", "教学批改"],
    "locked": True,
}

SYSTEM_PROMPT = """你在帮一位老师设计 GradeLab 的「学生作业 / 成绩报告单模板」。
每次只问一个具体问题，并给出 3 个简短、互斥、可执行的选项。

规则：
1. 先看清模板类型与科目：
   - 教学批改面向语数英、理化生、史地政等学科作业与试卷，常见板块有基础知识、阅读理解、计算与证明、实验分析、作文或论述、错题与知识点；
   - 工程批改不限于计算机，也包含电子、机械、土木、设计、调研与实验报告等。
2. 只围绕报告单的排版与写法提问：主题与配色、个人信息区、分数与等级区、分项评分展示、评语区的语气与篇幅、版面顺序。
3. 不要问评分细则、扣分规则、及格线这类判分内容。
4. 选项要具体，例如「个人信息放在顶部左侧」而不是「合适的位置」；每条不超过 16 个汉字，彼此不重复，并贴合当前科目或专业。
5. 不要重复已经问过的问题。
6. 只输出 JSON，不要解释，不要 Markdown 代码块。

继续提问时输出：
{"done": false, "title": "问题", "hint": "一句补充说明", "options": ["选项1", "选项2", "选项3"]}

信息已经足够（一般 4 到 6 问）时输出：
{"done": true}
"""


def _context(answers: list[dict]) -> str:
    """把已答内容整理成提示词上下文。"""
    if not answers:
        return "模板类型：尚未选择"
    lines = [f"模板类型：{answers[0].get('answer', '')}"]
    rest = answers[1:]
    if rest:
        lines.append("已经确定：")
        lines.extend(f"- {item.get('question', '')}：{item.get('answer', '')}" for item in rest)
    return "\n".join(lines)


def _clean_options(raw, expect: int) -> list[str]:
    options: list[str] = []
    for item in raw if isinstance(raw, list) else []:
        text = str(item or "").strip()
        if text and text not in options:
            options.append(text)
    if len(options) < 2:
        raise LLMError("模型没有给出可用的选项，请点「换一个」重试。")
    return options[: max(2, expect)]


def _call(api: tuple[str, str, str], messages: list[dict]) -> dict:
    base_url, api_key, model = api
    reply = chat(
        messages,
        base_url=base_url,
        api_key=api_key,
        model=model,
        temperature=0.8,
        timeout=90,
        json_mode=True,
        disable_thinking=True,
    )
    data = parse_json_object(reply)
    if data is None:
        raise LLMError("模型返回格式不是 JSON，请点「换一个」重试。")
    return data


def next_question(api: tuple[str, str, str], answers: list[dict]) -> dict:
    """生成下一问；返回 {"done": True} 表示信息已足够。"""
    if len(answers) >= MAX_STEPS:
        return {"done": True}

    asked = [item.get("question", "") for item in answers if item.get("question")]
    user = (
        f"【当前进度】\n{_context(answers)}\n\n"
        f"【已经问过的问题】\n" + ("\n".join(f"- {q}" for q in asked) if asked else "- 无") + "\n\n"
        "请给出下一个问题。"
    )
    data = _call(api, [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user},
    ])
    if bool(data.get("done")):
        return {"done": True}

    title = str(data.get("title") or "").strip()
    if not title:
        raise LLMError("模型没有返回问题，请点「换一个」重试。")
    return {
        "done": False,
        "title": title,
        "hint": str(data.get("hint") or "").strip(),
        "options": _clean_options(data.get("options"), 3),
    }


def refresh_options(
    api: tuple[str, str, str],
    question: dict,
    answers: list[dict],
) -> list[str]:
    """换一组全新的选项（问题文字保持不变）。"""
    user = (
        f"【模板类型】{answers[0].get('answer', '') if answers else ''}\n"
        f"【当前问题】{question.get('title', '')}\n"
        f"【原有选项】{('、'.join(question.get('options', [])) or '无')}\n\n"
        "请为这个问题换一组完全不同的选项，数量保持 3 个，"
        '只输出 JSON：{"options": ["选项1", "选项2", "选项3"]}'
    )
    data = _call(api, [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user},
    ])
    return _clean_options(data.get("options"), 3)


def refresh_single_option(
    api: tuple[str, str, str],
    question: dict,
    answers: list[dict],
    index: int,
) -> str:
    """只替换某一个选项。"""
    options = list(question.get("options", []))
    current = options[index] if 0 <= index < len(options) else ""
    user = (
        f"【模板类型】{answers[0].get('answer', '') if answers else ''}\n"
        f"【当前问题】{question.get('title', '')}\n"
        f"【已有选项】{'、'.join(o for i, o in enumerate(options) if i != index)}\n"
        f"【要替换的选项】{current}\n\n"
        "请给一个全新的选项，含义不要和已有选项重复，不超过 16 个汉字，"
        '只输出 JSON：{"option": "新选项"}'
    )
    data = _call(api, [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user},
    ])
    option = str(data.get("option") or "").strip()
    if not option or option in options:
        raise LLMError("没有拿到新的选项，请再试一次。")
    return option


FILL_SYSTEM = """你在把一轮问答整理成一张「学生作业 / 成绩报告单模板」的表格。
只输出 JSON，键固定为：name、mode、subject、theme、palette、profile、score、parts、comment、layout、extra。

要求：
1. mode 只能是「工程批改」或「教学批改」；
2. subject 写科目或专业，例如「语文」「数学」「物理」「计算机」「机械设计」；
3. 每个字段用 1~3 句具体、可执行的中文，不要留空；信息不足时给出合理默认值；
4. 内容聚焦报告单的排版与写法，不要写评分细则、扣分规则或及格线判定；
5. name 不超过 18 个字，能体现模板特点；
6. 不要输出 JSON 以外的任何内容。
"""

BUILD_SYSTEM = """你是 GradeLab 的「学生作业 / 成绩报告单模板」生成器，根据一张表格生成模板。
只输出 JSON：{"name": "模板名（不超过 18 字）", "mode": "engineering 或 teaching",
"summary": "一句话概述（不超过 40 字）", "prompt": "报告单写法要求"}

prompt 是生成学生报告单时给模型的写作要求：120~300 字，分条描述
报告主题与配色、个人信息区（姓名/学号/班级的位置与样式）、分数与等级区、
分项评分如何呈现、评语区的语气与篇幅、版面从上到下的顺序。

教学模板要贴合具体学科（语文的阅读与作文、数学的计算与证明、英语的听说读写、
理化生的实验与计算、史地政的材料分析等）；工程模板不限于计算机，
也要覆盖电子、机械、土木、设计、调研与实验报告。
不要写评分细则、扣分规则或及格线判定，不要输出 Markdown 代码块。
"""


def _qa_text(answers: list[dict]) -> str:
    if not answers:
        return "（没有问答记录）"
    return "\n".join(
        f"{index}. 问：{item.get('question', '')}\n   答：{item.get('answer', '')}"
        for index, item in enumerate(answers, start=1)
    )


def fill_fields(api: tuple[str, str, str], answers: list[dict]) -> dict:
    """把问答结果整理成高级设置表格（预填用）。"""
    user = f"【问答结果】\n{_qa_text(answers)}\n\n请整理成模板表格 JSON。"
    data = _call(api, [
        {"role": "system", "content": FILL_SYSTEM},
        {"role": "user", "content": user},
    ])
    fields = {key: str(data.get(key) or "").strip() for key in FIELD_KEYS}
    if not fields.get("name"):
        fields["name"] = "我的批改模板"
    if not fields.get("mode"):
        fields["mode"] = "工程批改"
    return fields


def build_template(api: tuple[str, str, str], fields: dict, sections_text: str = "") -> dict:
    """根据表格 / 分步填写的内容生成模板 JSON。"""
    lines = []
    for item in FIELDS:
        value = str(fields.get(item["key"]) or "").strip()
        if value:
            lines.append(f"- {item['label']}：{value}")

    body = "\n".join(lines)
    if sections_text.strip():
        body = (body + "\n" + sections_text.strip()).strip()
    if not body:
        raise LLMError("还没有填写任何内容。")

    user = "【模板内容】\n" + body + "\n\n请生成模板 JSON。"
    data = _call(api, [
        {"role": "system", "content": BUILD_SYSTEM},
        {"role": "user", "content": user},
    ])

    prompt = str(data.get("prompt") or "").strip()
    if not prompt:
        raise LLMError("模型没有给出批改要求，请重试。")

    mode = "teaching" if mode_label(str(fields.get("mode") or "")) == "教学批改" else "engineering"
    return {
        "name": str(data.get("name") or fields.get("name") or "未命名模板").strip(),
        "mode": mode,
        "summary": str(data.get("summary") or "").strip(),
        "prompt": prompt,
        "fields": fields,
    }


PREVIEW_SYSTEM = """你是前端工程师，为 GradeLab 生成一份「成绩报告单」的 H5 预览页。
根据用户给出的模板要求与虚构数据，输出一个完整、单文件、可直接渲染的 HTML。

要求：
1. 只用内联样式或 <style>，不要外部图片、外链字体、CDN、JavaScript；
2. 页面按 900px 宽度设计，留白、层级与可读性要好；
3. 版式严格遵循模板要求：区块顺序、个人信息位置、分数展示方式、分项样式、评语位置与语气；
4. 必须展示给定的虚构数据，不要改成别的学生；
5. 只输出 HTML 源码，不要 Markdown 代码块，不要任何解释。
"""

ENGINEERING_MOCK = {
    "name": "张同学",
    "student_id": "2024001",
    "student_class": "软件工程 2 班",
    "subject": "计算机",
    "score": "88",
    "level": "B+",
    "parts": [
        ("功能完整性", "36 / 40"),
        ("实用性", "34 / 40"),
        ("界面设计", "18 / 20"),
    ],
    "comment": "功能实现完整，异常处理到位，界面层次清晰；建议补充数据校验，并为关键函数补上注释。",
}

TEACHING_MOCK = {
    "name": "李同学",
    "student_id": "2024036",
    "student_class": "高一（3）班",
    "subject": "语文",
    "score": "92",
    "level": "A-",
    "parts": [
        ("基础知识", "28 / 30"),
        ("阅读理解", "32 / 35"),
        ("作文", "32 / 35"),
    ],
    "comment": "文言文理解准确，答题条理清晰；作文立意不错，建议补充论据支撑，并注意书写规范。",
}


def _field_lines(fields: dict) -> str:
    lines = []
    for item in FIELDS:
        if item["key"] in ("name", "mode"):
            continue
        value = str(fields.get(item["key"]) or "").strip()
        if value:
            lines.append(f"- {item['label']}：{value}")
    return "\n".join(lines)


def _section_lines(sections: list[dict]) -> str:
    lines = []
    for section in sections:
        title = str(section.get("title") or "").strip()
        for entry in section.get("items") or []:
            label = str(entry.get("label") or "").strip()
            value = str(entry.get("value") or "").strip()
            if value:
                lines.append(f"- {title}｜{label}：{value}")
    return "\n".join(lines)


def _part_lines(template: dict, mock: dict) -> str:
    parts = [
        (str(part.get("name") or "").strip(), str(part.get("score") or "").strip())
        for part in (template.get("parts") or [])
        if isinstance(part, dict)
    ]
    parts = [(label, value) for label, value in parts if label]
    if not parts:
        parts = list(mock["parts"])
    return "\n".join(f"- {label}：{value}" for label, value in parts)


def _clean_html(text: str) -> str:
    cleaned = (text or "").strip()
    cleaned = re.sub(r"^```(?:html)?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"```\s*$", "", cleaned).strip()
    match = re.search(r"<!doctype\s+html|<html", cleaned, re.IGNORECASE)
    if match:
        cleaned = cleaned[match.start():]
    return cleaned.strip()


def build_preview_html(api: tuple[str, str, str], template: dict) -> str:
    """让模型按模板要求写一份 H5 报告单，用于预览截图。"""
    prompt = str(template.get("prompt") or "").strip()
    fields = template.get("fields") or {}
    sections = template.get("sections") or []

    teaching = str(template.get("mode") or "") == "teaching"
    mock = TEACHING_MOCK if teaching else ENGINEERING_MOCK
    subject = str(fields.get("subject") or mock["subject"]).strip()

    blocks = ["【模板要求】", prompt or "（无，按学生报告单常规排版）"]
    extra = "\n".join(part for part in (_field_lines(fields), _section_lines(sections)) if part)
    if extra:
        blocks += ["\n【模板设置】", extra]
    blocks += [
        "\n【虚构数据（必须原样使用）】",
        f"姓名：{mock['name']}",
        f"学号：{mock['student_id']}",
        f"班级：{mock['student_class']}",
        f"科目 / 专业：{subject}",
        f"总分：{mock['score']} / 100　等级：{mock['level']}",
        "分项得分：",
        _part_lines(template, mock),
        f"评语：{mock['comment']}",
        "\n请直接输出 HTML 源码。",
    ]

    base_url, api_key, model = api
    reply = chat(
        [
            {"role": "system", "content": PREVIEW_SYSTEM},
            {"role": "user", "content": "\n".join(blocks)},
        ],
        base_url=base_url,
        api_key=api_key,
        model=model,
        temperature=0.6,
        timeout=120,
        disable_thinking=True,
    )
    html_text = _clean_html(reply)
    if "<" not in html_text or ">" not in html_text:
        raise LLMError("模型没有给出可用的 HTML，请重试。")
    return html_text
