"""Excel 无法被规则识别时，用 API 转写为统一 JSON 名单"""
from __future__ import annotations

from pathlib import Path

from .contract import normalize_students, parse_json_object, table_parse_messages
from .excel_service import ExcelError, sheet_to_text
from .llm_client import chat
from .models import Student


def parse_students_with_ai(path: str | Path, api: tuple[str, str, str]) -> list[Student]:
    table_text = sheet_to_text(path, max_rows=300, max_cols=16)
    if not table_text.strip():
        raise ExcelError("表格中没有可读取的内容")

    base_url, api_key, model = api
    reply = chat(
        table_parse_messages(table_text),
        base_url=base_url,
        api_key=api_key,
        model=model,
        json_mode=True,
    )

    payload = parse_json_object(reply)
    rows = normalize_students(payload)
    if not rows:
        raise ExcelError("API 未能从表格中解析出学生记录，请检查表格内容或改用标准名单。")

    return [
        Student(
            student_id=row["student_id"],
            name=row["name"],
            student_class=row["student_class"],
        )
        for row in rows
    ]
