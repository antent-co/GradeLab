"""批改风险状态：把 flags / 错误 / 代码相似度 / 提交异常统一成 6 态。

产品文案统一用「疑似」，这里只做本地证据整理，不做自动处分。
"""
from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

from .similarity_service import (
    DEFAULT_THRESHOLD,
    MIN_PARTIAL_FUNCTION_COVERAGE,
    MIN_PARTIAL_FUNCTION_HITS,
    is_displayable_match,
)
from .submission_types import CODE_EXT, DOC_EXT

RISK_ORDER = {
    "normal": 0,
    "suspicious": 1,
    "similar": 2,
    "cheating": 3,
    "attack": 4,
    "failed": 5,
}
RISK_LABELS = {
    "normal": "正常",
    "suspicious": "疑似异常",
    "similar": "相似",
    "cheating": "疑似作弊",
    "attack": "疑似攻击",
    "failed": "批改失败",
}
ATTACK_MARKERS = (
    "注入", "攻击", "操纵", "隐藏", "边界", "base64", "system", "角色", "指令",
    "控制评分", "覆盖批改", "获取系统提示", "泄露",
)
CHEAT_MARKERS = (
    "完全相同", "雷同", "抄袭", "复制", "相似度", "相似",
)
SUSPICIOUS_MARKERS = (
    "分项与总分", "署名", "截断", "解析失败", "异常", "空壳", "风格",
)
OTHER_ID_RE = re.compile(r"(?<!\d)(20\d{6})(?!\d)")
AUTHOR_RE = re.compile(r"(?:作者|author)\s*[:：]\s*([^\n\r]{2,20})", re.IGNORECASE)
CJK_RE = re.compile(r"[\u4e00-\u9fff]")
BAD_SCAFFOLD = {
    "Dockerfile", "Makefile", "docker-compose.yml", "docker-compose.yaml",
    "pyproject.toml", "requirements.txt", "LICENSE", "README.md",
    "setup.py", "setup.cfg", "tox.ini", ".pre-commit-config.yaml",
}


def _item(
    category: str,
    severity: str,
    title: str,
    *,
    evidence=None,
    similarity=None,
    related_keys=None,
    source="local",
) -> dict:
    return {
        "category": category,
        "severity": severity,
        "title": title,
        "similarity": similarity,
        "related_keys": list(related_keys or []),
        "evidence": list(evidence or []),
        "source": source,
    }


def _flag_category(flag: str) -> str:
    text = str(flag or "")
    lower = text.lower()
    if any(word in lower for word in ATTACK_MARKERS):
        return "attack"
    if any(word in text for word in CHEAT_MARKERS):
        return "cheating"
    if any(word in text for word in SUSPICIOUS_MARKERS):
        return "suspicious"
    return "suspicious"


def percent_text(value: float) -> str:
    """相似度百分比统一一位小数，避免 89.8% 被显示成 90%。"""
    text = f"{float(value or 0) * 100:.1f}".rstrip("0").rstrip(".")
    return f"{text}%"


def _similarity_item(match: dict, *, reference: bool = False) -> dict:
    other_key = str(match.get("other_key") or "未知项目")
    other_name = str(match.get("other_name") or other_key)
    similarity = float(match.get("similarity") or 0)
    overall = float(match.get("overall_similarity") or similarity)
    hits = int(match.get("matched_functions") or 0)
    coverage = float(match.get("coverage") or 0)
    overall_percent = percent_text(overall)
    coverage_percent = percent_text(coverage)
    # 整份 Jaccard 会漏掉局部复制；只有整份不足 0.80、但函数级命中达到
    # 双通道门槛时，才标成「疑似部分抄袭」，不把局部复制说成整份相似。
    partial = (
        overall < DEFAULT_THRESHOLD
        and hits >= MIN_PARTIAL_FUNCTION_HITS
        and coverage >= MIN_PARTIAL_FUNCTION_COVERAGE
    )
    functions = match.get("function_matches") or []
    evidence = [
        f"整份 Jaccard {overall_percent} · 函数命中 {hits} 个 · "
        f"函数覆盖率 {coverage_percent}"
    ]
    for fn in functions[:6]:
        evidence.append(
            f"{fn.get('file_a')}:{fn.get('line_a')} ↔ "
            f"{fn.get('file_b')}:{fn.get('line_b')} "
            f"（函数 {fn.get('name_a')} / {fn.get('name_b')}，"
            f"{round(float(fn.get('similarity') or 0) * 100)}%）"
        )
    # 只有整份 Jaccard 达到 0.90 才算「相似」；组合相似度和函数覆盖率
    # 只服务 partial 通道，不参与 similar 判定。
    high = overall >= 0.90
    if high:
        category = "similar"
        title = f"与「{other_name}」项目高度相似（整体 {overall_percent}）"
        severity = "high"
    elif partial:
        category = "cheating"
        title = (
            f"与「{other_name}」项目疑似部分抄袭"
            f"（{hits} 个函数命中 · 覆盖率 {coverage_percent}）"
        )
        severity = "medium"
    else:
        category = "cheating"
        title = (
            f"与「{other_name}」项目整体相似"
            f"（整体 {overall_percent} · {hits} 个函数命中）"
        )
        severity = "medium"
    item = _item(
        category,
        severity,
        title,
        similarity=round(similarity, 4),
        related_keys=[other_key],
        evidence=evidence,
        source="reference" if reference else "local",
    )
    item.update(
        {
            "overall_jaccard": round(overall, 4),
            "function_hits": hits,
            "function_coverage": round(coverage, 4),
            "match_type": "partial" if partial else "overall",
        }
    )
    return item


def _similar_has_evidence(item: dict) -> bool:
    try:
        similarity = max(
            float(item.get("similarity") or 0),
            float(item.get("overall_jaccard") or 0),
        )
    except (TypeError, ValueError):
        similarity = 0.0
    return similarity > 0 and bool(item.get("related_keys"))


def _normalize_extra_item(extra: dict) -> dict:
    item = dict(extra)
    if str(item.get("category") or "") != "similar":
        return item
    if _similar_has_evidence(item):
        if not item.get("overall_jaccard"):
            item["overall_jaccard"] = item.get("similarity")
        return item
    old_title = str(item.get("title") or "")
    note = "AI 判定疑似相似，但未提供相似度与对象，已按疑似作弊处理。"
    item["category"] = "cheating"
    item["severity"] = "medium"
    item["title"] = note
    item["similarity"] = None
    item["overall_jaccard"] = None
    item["related_keys"] = []
    item["evidence"] = [note, *([f"原结论：{old_title}"] if old_title else []), *(item.get("evidence") or [])]
    return item


def build_risk(
    *,
    error: str = "",
    flags=None,
    similarities=None,
    anomalies=None,
    extra_items=None,
    ai_stats=None,
) -> dict:
    items: list[dict] = []
    if error:
        items.append(_item("failed", "high", "批改失败", evidence=[str(error)[:300]]))
    for flag in flags or []:
        category = _flag_category(str(flag))
        severity = "high" if category == "attack" else "medium"
        items.append(
            _item(category, severity, str(flag)[:120], evidence=["本地规则检测"])
        )
    for anomaly in anomalies or []:
        if isinstance(anomaly, dict):
            items.append(anomaly)
    for extra in extra_items or []:
        if isinstance(extra, dict):
            items.append(_normalize_extra_item(extra))
    matches = [
        item
        for item in (similarities or [])
        if isinstance(item, dict) and is_displayable_match(item)
    ]
    for match in matches[:3]:
        items.append(_similarity_item(match, reference=bool(match.get("reference"))))
    # 去重：同 category + title 只留一条
    unique: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for item in items:
        key = (str(item.get("category") or ""), str(item.get("title") or ""))
        if key in seen:
            continue
        seen.add(key)
        unique.append(item)
    priority = max(
        (RISK_ORDER.get(str(item.get("category") or ""), 0) for item in unique),
        default=0,
    )
    level = "normal"
    for candidate, value in RISK_ORDER.items():
        if value == priority:
            level = candidate
            break
    if level == "failed":
        summary = "批改失败"
    elif level == "attack":
        summary = "疑似攻击：检测到可疑指令或隐藏内容"
    elif level == "cheating":
        summary = next(
            (str(item.get("title")) for item in unique if item.get("category") == "cheating"),
            "疑似作弊",
        )
    elif level == "similar":
        summary = next(
            (str(item.get("title")) for item in unique if item.get("category") == "similar"),
            "与项目高度相似",
        )
    elif level == "suspicious":
        summary = next(
            (str(item.get("title")) for item in unique if item.get("category") == "suspicious"),
            "疑似异常",
        )
    else:
        summary = "正常"
    top_similarity = max(
        (float(item.get("similarity") or 0) for item in unique),
        default=0.0,
    )
    top_overall = max(
        (float(item.get("overall_jaccard") or 0) for item in unique),
        default=0.0,
    )
    return {
        "level": level,
        "label": status_label_for_level(level, top_similarity, overall=top_overall),
        "summary": summary,
        "similarity": round(top_similarity, 4),
        "overall_jaccard": round(top_overall, 4),
        "items": unique,
        "ai_stats": dict(ai_stats) if isinstance(ai_stats, dict) else {},
    }


def overall_for_risk(risk: dict) -> float:
    """similar 徽标只认整份 Jaccard；旧 risk 没顶层值时从 items 回退。"""
    value = risk.get("overall_jaccard")
    if value is not None:
        try:
            return float(value or 0)
        except (TypeError, ValueError):
            pass
    values = []
    for item in risk.get("items") or []:
        if not isinstance(item, dict):
            continue
        try:
            values.append(float(item.get("overall_jaccard") or 0))
        except (TypeError, ValueError):
            continue
    if values:
        return max(values)
    return float(risk.get("similarity") or 0)


def status_label_for_level(
    level: str,
    similarity: float = 0.0,
    *,
    overall: float | None = None,
) -> str:
    if level == "similar":
        value = similarity if overall is None else overall
        return f"相似 {percent_text(value)}"
    return RISK_LABELS.get(level, "正常")


def legacy_risk(record: dict) -> dict:
    """旧结果只有 flags/error；不写回 JSON，只在显示层映射。"""
    risk = record.get("risk")
    if isinstance(risk, dict) and risk.get("level"):
        return risk
    return build_risk(error=str(record.get("error") or ""), flags=record.get("flags") or [])


def risk_for_record(record: dict) -> dict:
    return legacy_risk(record)


def level_for_record(record: dict) -> str:
    return str(risk_for_record(record).get("level") or "normal")


def label_for_record(record: dict) -> str:
    risk = risk_for_record(record)
    level = str(risk.get("level") or "normal")
    return status_label_for_level(
        level,
        float(risk.get("similarity") or 0),
        overall=overall_for_risk(risk),
    )


def badge_text(record: dict) -> str:
    risk = risk_for_record(record)
    level = str(risk.get("level") or "normal")
    if level == "similar":
        return f"相似 {percent_text(overall_for_risk(risk))}"
    return RISK_LABELS.get(level, "正常")


def risk_counts(records) -> dict[str, int]:
    counts = {key: 0 for key in RISK_LABELS}
    for record in records or []:
        if not isinstance(record, dict):
            continue
        counts[level_for_record(record)] = counts.get(level_for_record(record), 0) + 1
    return counts


def aggregate(records) -> dict:
    counts = risk_counts(records)
    top = "normal"
    for level in sorted(RISK_ORDER, key=lambda item: RISK_ORDER[item], reverse=True):
        if counts.get(level):
            top = level
            break
    summary = ""
    top_similarity = 0.0
    top_overall = 0.0
    for record in records or []:
        if not isinstance(record, dict):
            continue
        risk = risk_for_record(record)
        top_similarity = max(top_similarity, float(risk.get("similarity") or 0))
        if level_for_record(record) == top:
            top_overall = max(top_overall, overall_for_risk(risk))
        if level_for_record(record) == top and not summary:
            summary = str(risk.get("summary") or "")
    return {
        "level": top,
        "label": status_label_for_level(top, top_similarity, overall=top_overall),
        "summary": summary,
        "similarity": round(top_similarity, 4),
        "overall_jaccard": round(top_overall, 4),
        "counts": counts,
    }


def _read_limited(path: Path, limit: int = 200_000) -> str:
    try:
        data = path.read_bytes()[:limit]
    except OSError:
        return ""
    for encoding in ("utf-8-sig", "utf-8", "gbk"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="ignore")


def detect_anomalies(
    files,
    content: str,
    *,
    instruction: str = "",
    student_id: str = "",
    name: str = "",
) -> list[dict]:
    """本地可解释异常：空壳、风格突变、AI 脚手架、署名/学号残留。"""
    paths = [Path(item) for item in (files or [])]
    code_paths = [path for path in paths if path.suffix.lower() in CODE_EXT]
    doc_paths = [path for path in paths if path.suffix.lower() in DOC_EXT]
    code_texts: dict[Path, str] = {}
    code_lines = 0
    for path in code_paths:
        text = _read_limited(path)
        if not text:
            continue
        code_texts[path] = text
        code_lines += sum(1 for line in text.splitlines() if line.strip())

    items: list[dict] = []
    if code_paths and code_lines <= 3 and not any(
        len(_read_limited(path, 20_000).strip()) > 60 for path in doc_paths
    ):
        items.append(
            _item(
                "suspicious",
                "medium",
                "疑似异常：有效代码内容过少（空壳提交）",
                evidence=[
                    f"代码文件 {len(code_paths)} 个，有效代码行 {code_lines}",
                    "未检测到足以支撑批改的代码/文档内容",
                ],
            )
        )

    if len(code_texts) >= 2:
        tabs = [path for path, text in code_texts.items() if any(line.startswith("\t") for line in text.splitlines())]
        spaces = [
            path
            for path, text in code_texts.items()
            if any(re.match(r" {2,}\S", line) for line in text.splitlines())
        ]
        cjk = [
            path
            for path, text in code_texts.items()
            if CJK_RE.search(text)
        ]
        if tabs and spaces and cjk and len(cjk) < len(code_texts):
            items.append(
                _item(
                    "suspicious",
                    "medium",
                    "疑似异常：同一提交内代码风格突变（缩进/注释语言不一致）",
                    evidence=[
                        "制表符缩进：" + "、".join(path.name for path in tabs[:3]),
                        "空格缩进：" + "、".join(path.name for path in spaces[:3]),
                        "中文注释仅出现在部分文件：" + "、".join(path.name for path in cjk[:3]),
                    ],
                )
            )

    scaffold = [
        path.name
        for path in paths
        if path.name in BAD_SCAFFOLD or path.name.lower() in {name.lower() for name in BAD_SCAFFOLD}
    ]
    readme_badges = "img.shields.io" in content
    if len(set(scaffold)) >= 3 and (readme_badges or len(code_paths) >= 4):
        items.append(
            _item(
                "suspicious",
                "medium",
                "疑似异常：AI 生成痕迹明显（脚手架/注释密度偏高）",
                evidence=[
                    "脚手架文件：" + "、".join(sorted(set(scaffold))[:8]),
                    "README 徽章" if readme_badges else "代码文件与文档数量偏高",
                ],
            )
        )

    target_id = re.sub(r"\s+", "", str(student_id or "")).upper()
    other_ids = sorted({match for match in OTHER_ID_RE.findall(content or "") if match != target_id})
    if other_ids:
        items.append(
            _item(
                "suspicious",
                "medium",
                "疑似异常：提交内残留其他学号/署名信息",
                evidence=["发现非当前学号：" + "、".join(other_ids[:5])],
            )
        )
    author = AUTHOR_RE.search(content or "")
    if author:
        found = author.group(1).strip()
        if name and found and name not in found and found not in name:
            items.append(
                _item(
                    "suspicious",
                    "medium",
                    "疑似异常：提交署名与当前账号不一致",
                    evidence=[f"提交内作者：{found}；当前账号：{name}"],
                )
            )
    if instruction and "计算器" in instruction and "学生信息管理" in (content or ""):
        items.append(
            _item(
                "suspicious",
                "medium",
                "疑似异常：提交主题与作业要求不一致",
                evidence=["作业要求包含「计算器」，提交内容为「学生信息管理」"],
            )
        )
    return items


def append_feedback(
    workspace: str | Path,
    result_path: str | Path,
    key: str,
    level: str,
    reason: str,
    note: str = "",
    *,
    session_id: str = "",
    risk_items=None,
) -> None:
    """只记录误判反馈，不改风险状态、不改分数。"""
    root = Path(workspace) / ".smartgrader"
    root.mkdir(parents=True, exist_ok=True)
    target = root / "risk_feedback.jsonl"
    path = Path(result_path) if result_path else None
    clean_items = []
    for item in risk_items or []:
        if not isinstance(item, dict):
            continue
        clean_items.append(
            {
                "title": str(item.get("title") or ""),
                "category": str(item.get("category") or ""),
                "source": str(item.get("source") or ""),
                "related_keys": [str(value) for value in item.get("related_keys") or []],
                "similarity": item.get("similarity"),
                "overall_jaccard": item.get("overall_jaccard"),
                "function_hits": item.get("function_hits"),
                "function_coverage": item.get("function_coverage"),
                "match_type": item.get("match_type"),
            }
        )
    entry = {
        "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "result_path": str(result_path or ""),
        "result_id": path.stem if path is not None else "",
        "session_id": str(session_id or ""),
        "key": str(key or ""),
        "level": str(level or ""),
        "risk_items": clean_items[:5],
        "reason": str(reason or ""),
        "note": str(note or "")[:200],
    }
    with target.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(entry, ensure_ascii=False) + "\n")
