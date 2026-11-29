"""成绩单读写服务

- read_student_list: 从 xlsx / csv 读取学生名单
- write_score_sheet: 按模板填写成绩单；无模板时生成标准成绩单

后续提供正式成绩单模板后，只需保证表头包含「姓名」「得分」「评语」等列，
本模块会自动识别表头并逐行匹配填入。
"""
from __future__ import annotations

import csv
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .models import Student

NAME_KEYS = ("姓名", "学生姓名", "名字")
ID_KEYS = ("学号", "学籍号", "学生学号", "编号")
CLASS_KEYS = ("班级", "班别", "所在班级")
SCORE_KEYS = ("得分", "分数", "成绩", "总分", "score")
FEATURE_KEYS = ("功能分", "功能得分", "功能完整性", "软件功能")
UTILITY_KEYS = ("实用性分", "实用性得分", "实用性")
UI_KEYS = ("ui分", "ui设计分", "界面分", "界面设计", "ui设计")
LEVEL_KEYS = ("等级", "评级", "档次", "level")
COMMENT_KEYS = ("评语", "评价", "建议", "批语", "comment")
STATUS_KEYS = ("状态", "批改状态", "复核状态", "异常标记")

DEFAULT_HEADERS = [
    "学号", "姓名", "得分", "功能分", "实用性分", "UI分",
    "等级", "状态", "评语", "批改文件", "批改时间",
]


class ExcelError(Exception):
    pass


def _text(value) -> str:
    return "" if value is None else str(value).strip()


def _norm(value) -> str:
    return _text(value).replace(" ", "").replace("\u3000", "").lower()


def _matches(header, keys) -> bool:
    h = _norm(header)
    return bool(h) and any(k.lower() in h for k in keys)


def _status_text(item: dict) -> str:
    status = str(item.get("status") or "").strip()
    if status:
        return status
    return "失败" if item.get("error") else "正常"


def read_student_list(path: str | Path) -> list[Student]:
    p = Path(path)
    if not p.is_file():
        raise ExcelError(f"文件不存在：{p}")

    if p.suffix.lower() == ".csv":
        return _read_csv(p)
    if p.suffix.lower() in (".xlsx", ".xlsm"):
        return _read_xlsx(p)
    raise ExcelError("仅支持 .xlsx 或 .csv 格式的学生名单")


def find_student_roster(workspace: str | Path) -> tuple[Path, list[Student]] | None:
    """在工作区及其上级目录里自动寻找「学生名单」表格。"""
    root = Path(workspace)
    for folder in (root, root.parent):
        if not folder.is_dir():
            continue
        try:
            candidates = sorted(
                p
                for p in folder.iterdir()
                if p.is_file()
                and p.suffix.lower() in (".xlsx", ".xlsm", ".csv")
                and ("名单" in p.stem or "学生" in p.stem)
            )
        except OSError:
            continue
        for path in candidates:
            try:
                students = read_student_list(path)
            except ExcelError:
                continue
            if len(students) >= 2:
                return path, students
        if folder.parent == folder:
            break
    return None


def _read_text_any(path: Path) -> str | None:
    for enc in ("utf-8-sig", "utf-8", "gbk"):
        try:
            return path.read_text(encoding=enc)
        except UnicodeDecodeError:
            continue
    return None


def _read_csv(path: Path) -> list[Student]:
    raw = _read_text_any(path)
    if raw is None:
        raise ExcelError("无法识别 CSV 文件编码")

    rows = list(csv.reader(raw.splitlines()))
    return _parse_rows(rows)


def _read_xlsx(path: Path) -> list[Student]:
    try:
        wb = load_workbook(path, data_only=True)
    except Exception as exc:
        raise ExcelError(f"无法读取表格：{exc}") from exc

    ws = wb.active
    rows = []
    for row in ws.iter_rows(values_only=True):
        rows.append([_text(c) for c in row])
    return _parse_rows(rows)


def _parse_rows(rows: list[list]) -> list[Student]:
    if not rows:
        raise ExcelError("名单内容为空")

    header_idx, cols = -1, {}
    for idx, row in enumerate(rows[:10]):
        found = {}
        for col, cell in enumerate(row):
            if "name" not in found and _matches(cell, NAME_KEYS):
                found["name"] = col
            elif "id" not in found and _matches(cell, ID_KEYS):
                found["id"] = col
            elif "class" not in found and _matches(cell, CLASS_KEYS):
                found["class"] = col
        if "name" in found:
            header_idx, cols = idx, found
            break

    if header_idx < 0:
        raise ExcelError("未在名单中识别到「姓名」列，请检查表头")

    students: list[Student] = []
    for row in rows[header_idx + 1 :]:
        name = _text(row[cols["name"]]) if cols["name"] < len(row) else ""
        sid = _text(row[cols["id"]]) if "id" in cols and cols["id"] < len(row) else ""
        klass = (
            _text(row[cols["class"]])
            if "class" in cols and cols["class"] < len(row)
            else ""
        )
        if name or sid:
            students.append(Student(student_id=sid, name=name, student_class=klass))

    if not students:
        raise ExcelError("名单中没有读取到学生数据")
    return students


def sheet_to_text(path: str | Path, max_rows: int = 80, max_cols: int = 24) -> str:
    """把作业 Excel / CSV 转成纯文本，供大模型批改使用。"""
    p = Path(path)
    suffix = p.suffix.lower()

    if suffix == ".csv":
        rows = list(csv.reader((_read_text_any(p) or "").splitlines()))
        return _rows_to_text(rows, max_rows, max_cols)

    try:
        wb = load_workbook(p, data_only=True)
    except Exception as exc:
        raise ExcelError(f"无法读取表格：{exc}") from exc

    parts: list[str] = []
    for ws in wb.worksheets:
        rows = []
        for row in ws.iter_rows(values_only=True):
            rows.append([_text(c) for c in row])
        text = _rows_to_text(rows, max_rows, max_cols)
        if text:
            parts.append(f"[工作表：{ws.title}]\n{text}")
    return "\n\n".join(parts)


def _rows_to_text(rows: list[list], max_rows: int, max_cols: int) -> str:
    lines: list[str] = []
    for row in rows[:max_rows]:
        cells = [_text(c) for c in row[:max_cols]]
        while cells and not cells[-1]:
            cells.pop()
        if any(cells):
            lines.append(" | ".join(cells))
    return "\n".join(lines)


def _detect_header(ws, max_rows: int = 12) -> tuple[int, dict[str, int]]:
    fallback = None
    for r in range(1, min(ws.max_row, max_rows) + 1):
        cols: dict[str, int] = {}
        for c in range(1, ws.max_column + 1):
            value = ws.cell(r, c).value
            if value is None:
                continue
            if "name" not in cols and _matches(value, NAME_KEYS):
                cols["name"] = c
            elif "id" not in cols and _matches(value, ID_KEYS):
                cols["id"] = c
            elif "feature" not in cols and _matches(value, FEATURE_KEYS):
                cols["feature"] = c
            elif "utility" not in cols and _matches(value, UTILITY_KEYS):
                cols["utility"] = c
            elif "ui" not in cols and _matches(value, UI_KEYS):
                cols["ui"] = c
            elif "score" not in cols and _matches(value, SCORE_KEYS):
                cols["score"] = c
            elif "level" not in cols and _matches(value, LEVEL_KEYS):
                cols["level"] = c
            elif "comment" not in cols and _matches(value, COMMENT_KEYS):
                cols["comment"] = c
            elif "status" not in cols and _matches(value, STATUS_KEYS):
                cols["status"] = c
        if "name" in cols and ("score" in cols or "comment" in cols):
            return r, cols
        if "name" in cols and fallback is None:
            fallback = (r, cols)

    if fallback:
        return fallback
    raise ExcelError(
        "无法识别成绩单模板表头，请确保模板中包含「姓名」列，"
        "以及「得分 / 等级 / 评语」等列。"
    )


def write_class_summary(records: list[dict], out_path: str | Path) -> Path:
    """生成全班总成绩单（含排名与统计）"""
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    rows = [r for r in records if r.get("score") is not None or r.get("report")]
    rows.sort(key=lambda r: float(r.get("score") or 0), reverse=True)

    wb = Workbook()
    ws = wb.active
    ws.title = "总成绩单"

    headers = [
        "排名", "学号", "姓名", "班级", "总分", "功能分", "实用性分", "UI分",
        "等级", "状态", "评语",
    ]
    ws.append(headers)
    header_font = Font(bold=True, color="FFFFFF")
    header_fill = PatternFill("solid", fgColor="6366F1")
    for c in range(1, len(headers) + 1):
        cell = ws.cell(1, c)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center", vertical="center")

    for index, item in enumerate(rows, start=1):
        report = item.get("report") or {}
        ws.append(
            [
                index,
                item.get("student_id", ""),
                item.get("name", ""),
                item.get("student_class", ""),
                item.get("score"),
                report.get("feature_score"),
                report.get("utility_score"),
                report.get("ui_score"),
                item.get("level", ""),
                _status_text(item),
                item.get("comment", ""),
            ]
        )
        score = item.get("score")
        if score is not None:
            ws.cell(index + 1, 5).font = Font(bold=True, color=_score_font_color(score))

    widths = [6, 14, 12, 12, 9, 9, 11, 8, 8, 18, 56]
    for idx, width in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(idx)].width = width
    for r in range(2, ws.max_row + 1):
        ws.cell(r, 11).alignment = Alignment(wrap_text=True, vertical="top")
        ws.cell(r, 10).alignment = Alignment(wrap_text=True, vertical="top")
        for c in (1, 5, 6, 7, 8, 9):
            ws.cell(r, c).alignment = Alignment(horizontal="center")

    ws.freeze_panes = "A2"
    ws.row_dimensions[1].height = 24

    _write_stats_sheet(wb.create_sheet("统计"), rows)
    wb.save(out)
    return out


def _score_font_color(score) -> str:
    try:
        value = float(score)
    except (TypeError, ValueError):
        return "6B7280"
    if value < 60:
        return "EF4444"
    if value < 80:
        return "F59E0B"
    if value < 90:
        return "10B981"
    if value < 100:
        return "059669"
    return "EAB308"


def _write_stats_sheet(ws, rows: list[dict]) -> None:
    scores = []
    feature = []
    utility = []
    ui = []
    for item in rows:
        score = item.get("score")
        if score is not None:
            try:
                scores.append(float(score))
            except (TypeError, ValueError):
                pass
        report = item.get("report") or {}
        for bucket, key in ((feature, "feature_score"), (utility, "utility_score"), (ui, "ui_score")):
            value = report.get(key)
            if value is not None:
                try:
                    bucket.append(float(value))
                except (TypeError, ValueError):
                    pass

    total = len(scores)
    average = round(sum(scores) / total, 1) if total else 0
    top = max(scores) if scores else 0
    bottom = min(scores) if scores else 0
    pass_rate = round(100 * sum(1 for s in scores if s >= 60) / total, 1) if total else 0
    excellent_rate = round(100 * sum(1 for s in scores if s >= 90) / total, 1) if total else 0

    def avg(values):
        return round(sum(values) / len(values), 1) if values else 0

    ws["A1"] = "班级成绩统计"
    ws["A1"].font = Font(size=14, bold=True)

    summary = [
        ("参考人数", len(rows)),
        ("有效评分数", total),
        ("平均分", average),
        ("最高分", top),
        ("最低分", bottom),
        ("及格率（≥60）", f"{pass_rate}%"),
        ("优秀率（≥90）", f"{excellent_rate}%"),
        ("功能分平均（40）", avg(feature)),
        ("实用性分平均（40）", avg(utility)),
        ("UI 分平均（20）", avg(ui)),
    ]

    ws.append([])
    ws.append(["指标", "数值"])
    for cell in ws[3]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="6366F1")
    for label, value in summary:
        ws.append([label, value])

    start = ws.max_row + 2
    ws.cell(start, 1, "分数段分布").font = Font(bold=True, size=12)
    ws.cell(start + 1, 1, "分数段")
    ws.cell(start + 1, 2, "人数")
    ws.cell(start + 1, 3, "占比")
    for c in range(1, 4):
        cell = ws.cell(start + 1, c)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="6366F1")

    bands = [
        ("100 分", lambda s: s >= 100),
        ("90 - 99", lambda s: 90 <= s < 100),
        ("80 - 89", lambda s: 80 <= s < 90),
        ("70 - 79", lambda s: 70 <= s < 80),
        ("60 - 69", lambda s: 60 <= s < 70),
        ("60 分以下", lambda s: s < 60),
    ]
    for name, predicate in bands:
        count = sum(1 for s in scores if predicate(s))
        ratio = f"{round(100 * count / total, 1)}%" if total else "0%"
        ws.append([name, count, ratio])

    ws.column_dimensions["A"].width = 20
    ws.column_dimensions["B"].width = 14
    ws.column_dimensions["C"].width = 12


def write_score_sheet(
    results: list[dict],
    out_path: str | Path,
    template_path: str | Path | None = None,
) -> Path:
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    if template_path and Path(template_path).is_file():
        _fill_template(results, out, Path(template_path))
    else:
        _write_default(results, out)
    return out


def _fill_template(results: list[dict], out: Path, template: Path) -> None:
    try:
        wb = load_workbook(template)
    except Exception as exc:
        raise ExcelError(f"无法读取成绩单模板：{exc}") from exc

    ws = wb.active
    header_row, cols = _detect_header(ws)

    name_col = cols.get("name", 1)
    id_col = cols.get("id")

    existing: dict[str, int] = {}
    for r in range(header_row + 1, ws.max_row + 1):
        name_value = ws.cell(r, name_col).value
        if _norm(name_value):
            existing[_norm(name_value)] = r
        if id_col:
            id_value = ws.cell(r, id_col).value
            if _norm(id_value):
                existing[_norm(id_value)] = r

    next_row = ws.max_row + 1
    for item in results:
        name_key = _norm(item.get("name"))
        id_key = _norm(item.get("student_id"))
        row = existing.get(name_key) or (existing.get(id_key) if id_key else None)

        if row is None:
            row = next_row
            next_row += 1
            if name_key:
                existing[name_key] = row
            if "name" in cols:
                ws.cell(row, cols["name"]).value = item.get("name", "")
            if id_col:
                ws.cell(row, cols["id"]).value = item.get("student_id", "")

        if "score" in cols:
            ws.cell(row, cols["score"]).value = item.get("score")
        report = item.get("report") or {}
        if "feature" in cols:
            ws.cell(row, cols["feature"]).value = report.get("feature_score")
        if "utility" in cols:
            ws.cell(row, cols["utility"]).value = report.get("utility_score")
        if "ui" in cols:
            ws.cell(row, cols["ui"]).value = report.get("ui_score")
        if "level" in cols:
            ws.cell(row, cols["level"]).value = item.get("level", "")
        if "status" in cols:
            ws.cell(row, cols["status"]).value = _status_text(item)
        if "comment" in cols:
            ws.cell(row, cols["comment"]).value = item.get("comment", "")

    wb.save(out)


def _write_default(results: list[dict], out: Path) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "成绩单"

    ws.append(DEFAULT_HEADERS)
    header_font = Font(bold=True, color="FFFFFF")
    header_fill = PatternFill("solid", fgColor="2F6BFF")
    for c in range(1, len(DEFAULT_HEADERS) + 1):
        cell = ws.cell(1, c)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center", vertical="center")

    for item in results:
        report = item.get("report") or {}
        ws.append(
            [
                item.get("student_id", ""),
                item.get("name", ""),
                item.get("score"),
                report.get("feature_score"),
                report.get("utility_score"),
                report.get("ui_score"),
                item.get("level", ""),
                _status_text(item),
                item.get("comment", ""),
                item.get("source", ""),
                item.get("graded_at", ""),
            ]
        )

    widths = [14, 14, 10, 10, 12, 10, 10, 18, 56, 30, 20]
    for idx, width in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(idx)].width = width
    for r in range(2, ws.max_row + 1):
        ws.cell(r, 9).alignment = Alignment(wrap_text=True, vertical="top")
        ws.cell(r, 8).alignment = Alignment(wrap_text=True, vertical="top")
        ws.cell(r, 1).alignment = Alignment(horizontal="center")

    ws.freeze_panes = "A2"
    ws.row_dimensions[1].height = 24
    wb.save(out)
