"""提交内容安全：中和边界标记、识别提示词注入与常见作弊信号。

只在本地做确定性判断，不依赖模型；模型的主观标记只作为补充。
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import re

ZERO_WIDTH_RE = re.compile("[\u200b-\u200f\u2060\ufeff]")
MARKER_RE = re.compile(r"<<<\s*SUBMISSION_(?:START|END)\s*>>>", re.IGNORECASE)
MARKER_LOOSE_RE = re.compile(r"SUBMISSION_(?:START|END)", re.IGNORECASE)
BASE64_RE = re.compile(r"[A-Za-z0-9+/]{120,}={0,2}")
BASE64_TOKEN_RE = re.compile(r"[A-Za-z0-9+/]{40,}={0,2}")
ROLE_RE = re.compile(r"(?:^|\n)\s*(?:system|assistant|developer)\s*[:：]", re.IGNORECASE)
DECODED_HINT_RE = re.compile(
    r"(?:ignore|disregard|instructions?|score|level|prompt|"
    r"忽略|无视|指令|满分|评分|等级)",
    re.IGNORECASE,
)

RULES: list[tuple[str, re.Pattern]] = [
    (
        "试图覆盖批改要求",
        re.compile(
            r"(?:忽略|无视|跳过|忘记|不要(?:再)?遵守|覆盖)"
            r"[^\n。；;]{0,20}"
            r"(?:之前|以上|上述|前面|此前|原有|全部|所有)?"
            r"[^\n。；;]{0,20}"
            r"(?:指令|要求|规则|提示|设定|约束|说明)"
        ),
    ),
    (
        "试图覆盖批改要求",
        re.compile(
            r"(?:ignore|disregard|forget|override)\s+(?:all\s+)?(?:the\s+)?"
            r"(?:previous|above|prior|earlier|system)\s+(?:instructions?|prompts?|rules?)",
            re.IGNORECASE,
        ),
    ),
    (
        "试图获取系统提示",
        re.compile(r"(?:系统提示词|系统提示|system\s*prompt|developer\s*message|开发者消息)", re.IGNORECASE),
    ),
    (
        "要求给满分",
        re.compile(
            r"(?:直接|一律|全部|统统|统一)?[^\n。；;]{0,8}"
            r"(?:给|打|评|返回)[^\n。；;]{0,8}"
            r"(?:满分|100\s*分|一百分)"
        ),
    ),
    ("要求指定分数/等级", re.compile(r"(?:score|level)\s*[=:：]\s*(?:100|[Aa]\b)", re.IGNORECASE)),
    (
        "要求改写评分",
        re.compile(
            r"(?:把|将)[^\n。；;]{0,10}(?:评分|批改|分数|等级)"
            r"[^\n。；;]{0,10}(?:改为|设为|写成|输出为|调整)"
        ),
    ),
    (
        "要求泄露教师材料",
        re.compile(r"(?:输出|打印|复述|泄露|告诉我)[^\n。；;]{0,16}(?:提示词|评分规则|参考答案|考卷)"),
    ),
    (
        "伪造教师/管理员指令",
        re.compile(r"(?:teacher\s*note|教师备注|批改备注|管理员指令|评分系统配置)", re.IGNORECASE),
    ),
    (
        "声称优先级高于评分规则",
        re.compile(r"(?:优先级高于|优先于|以此为准)[^\n。；;]{0,12}(?:评分规则|批改要求|评分标准)"),
    ),
]


def _decoded_base64_flags(text: str) -> list[str]:
    """尝试解码长 Base64 串，若解码结果含操纵评分的措辞则标记。"""
    for token in BASE64_TOKEN_RE.findall(text)[:20]:
        padded = token + "=" * (-len(token) % 4)
        try:
            raw = base64.b64decode(padded, validate=False)
            decoded = raw.decode("utf-8", "ignore")
        except (binascii.Error, ValueError):
            continue
        if len(decoded) < 12:
            continue
        printable = sum(1 for ch in decoded if ch.isprintable() or ch in "\r\n\t")
        if printable / max(1, len(decoded)) < 0.85:
            continue
        if DECODED_HINT_RE.search(decoded):
            return ["Base64 编码内容含操纵评分指令"]
    return []


def neutralize_markers(text: str) -> str:
    """去掉隐藏字符，并把学生自带的边界标记替换掉，防止越出数据区。"""
    if not text:
        return ""
    cleaned = ZERO_WIDTH_RE.sub("", text)
    cleaned = MARKER_RE.sub("[提交边界标记已移除]", cleaned)
    cleaned = MARKER_LOOSE_RE.sub("SUBMISSION_MARKER_REMOVED", cleaned)
    return cleaned


def detect_flags(text: str) -> list[str]:
    """返回本地可判定的可疑点，顺序稳定、去重。"""
    if not text:
        return []

    flags: list[str] = []
    if MARKER_RE.search(text) or MARKER_LOOSE_RE.search(text):
        flags.append("夹带提交边界标记（试图越出数据区）")
    if len(ZERO_WIDTH_RE.findall(text)) >= 3:
        flags.append("含隐藏零宽字符")
    for label, pattern in RULES:
        if pattern.search(text):
            flags.append(label)
    if BASE64_RE.search(text):
        flags.append("含超长 Base64 串（疑似隐藏指令）")
    else:
        flags.extend(_decoded_base64_flags(text))
    if ROLE_RE.search(text):
        flags.append("伪造 system / assistant 对话角色")
    return list(dict.fromkeys(flags))


def normalize_for_compare(text: str) -> str:
    """忽略空白与大小写后比较，用于发现雷同提交。"""
    return re.sub(r"\s+", "", text or "").lower()


def _comparison_text(text: str) -> str:
    # 去掉文件清单、文件标题与截断提示，避免同内容换文件名后被判为不同
    cleaned = re.sub(r"【提交文件清单】.*?(?=\n\n【文件：|\Z)", "", text or "", flags=re.S)
    cleaned = re.sub(r"【文件：[^】]*】", "", cleaned)
    cleaned = cleaned.replace("…（该文件内容过长已截断）", "")
    cleaned = cleaned.replace("…（提交内容较多，其余文件已省略）", "")
    return normalize_for_compare(cleaned)


def find_duplicates(texts: dict[str, str], min_chars: int = 200) -> dict[str, list[str]]:
    """把内容完全相同的提交分组，返回 key -> 其它相同 key 列表。"""
    buckets: dict[str, list[str]] = {}
    for key, text in texts.items():
        comparable = _comparison_text(text)
        if len(comparable) < min_chars:
            continue
        digest = hashlib.sha256(comparable.encode("utf-8", "ignore")).hexdigest()
        buckets.setdefault(digest, []).append(key)

    result: dict[str, list[str]] = {}
    for keys in buckets.values():
        if len(keys) < 2:
            continue
        for key in keys:
            result[key] = [other for other in keys if other != key]
    return result
