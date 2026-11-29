"""作业预览：复用批改扫描与文本提取，输出每个学生的类型、文件与内容。"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .archive_service import display_rel
from .grading_service import (
    MAX_FILE_CHARS,
    MAX_OCR_IMAGES,
    MAX_STUDENT_CHARS,
    NAME_IN_KEY_RE,
    build_student_index,
    collect_submissions,
    extract_text,
    resolve_student,
)
from .models import Student
from .ocr_service import ocr_available
from .project_analysis import analysis_lines
from .submission_types import classify, file_kind, file_label

MAX_PREVIEW_CHARS = 120000


@dataclass
class FilePreview:
    rel: str
    size: int
    kind: str
    label: str
    chars: int = 0
    ocr: bool = False
    error: str = ""


@dataclass
class SubmissionPreview:
    key: str
    name: str
    student_id: str
    student_class: str
    label: str
    badges: list[str] = field(default_factory=list)
    files: list[FilePreview] = field(default_factory=list)
    text: str = ""
    warnings: list[str] = field(default_factory=list)
    ocr_used: bool = False
    analysis: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def _human_size(size: int) -> str:
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{size / 1024:.1f} KB"
    return f"{size / 1024 / 1024:.1f} MB"


def _priority(path: Path):
    order = {"build": 0, "code": 1, "doc": 2, "sheet": 3, "image": 4, "binary": 5}
    return (order.get(file_kind(path), 6), len(path.parts), path.name.lower())


def _rel(path: Path, root: Path) -> str:
    return display_rel(path, root)


def _build_text(
    files: list[FilePreview],
    texts: dict[str, str],
    label: str,
    badges: list[str],
    analysis: list[str],
    notes: list[str],
) -> str:
    type_line = f"【提交类型】{label}"
    if badges:
        type_line += "（" + "、".join(badges) + "）"
    listing = [
        f"- {item.rel}（{item.label}，{_human_size(item.size)}）"
        for item in files
    ]
    blocks = [
        type_line,
        *[f"【压缩包】{note}" for note in notes],
        *analysis,
        "【提交文件清单】\n" + "\n".join(listing),
    ]
    total = 0
    for item in files:
        text = texts.get(item.rel, "")
        if not text.strip():
            continue
        limit = min(MAX_FILE_CHARS, MAX_STUDENT_CHARS - total)
        if limit <= 0:
            blocks.append("…（提交内容较多，其余文件已省略）")
            break
        clipped = text[:limit]
        if len(text) > limit:
            clipped += "\n…（该文件内容过长已截断）"
        total += len(clipped)
        prefix = "【OCR 文本，供参考】\n" if item.ocr else ""
        blocks.append(f"【文件：{item.rel}（{item.label}）】\n{prefix}{clipped}")
    return "\n\n".join(blocks)


def build_previews(
    workspace: str | Path,
    students: list[dict] | list[Student] | None = None,
    progress=None,
    should_cancel=None,
    use_ocr: bool = True,
) -> list[SubmissionPreview]:
    root = Path(workspace)
    if not root.is_dir():
        raise ValueError("工作区目录不存在，请重新选择。")

    submissions = collect_submissions(root)
    if not submissions:
        return []

    student_list, student_map = build_student_index(root, students or [])
    ocr_ready = ocr_available() if use_ocr else False
    previews: list[SubmissionPreview] = []
    total = len(submissions)

    for index, submission in enumerate(submissions, start=1):
        if should_cancel is not None and should_cancel():
            break
        student = resolve_student(submission.key, student_map, student_list)
        student_id = student.student_id if student else ""
        name = student.name if student else submission.key
        student_class = student.student_class if student else ""
        if student is None:
            match = NAME_IN_KEY_RE.match(submission.key)
            if match:
                student_id = match.group(1)
                name = match.group(2)

        files = sorted(submission.files, key=_priority)
        label, badges = classify(files)
        analysis = analysis_lines(files)
        file_items: list[FilePreview] = []
        texts: dict[str, str] = {}
        warnings: list[str] = list(submission.notes)
        ocr_used = False
        image_count = 0

        for path in files:
            rel = _rel(path, submission.root)
            kind = file_kind(path)
            item = FilePreview(
                rel=rel,
                size=path.stat().st_size if path.is_file() else 0,
                kind=kind,
                label=file_label(path),
            )
            if kind == "image":
                image_count += 1
                if not use_ocr or not ocr_ready:
                    item.error = "OCR 组件不可用"
                elif image_count > MAX_OCR_IMAGES:
                    item.error = f"超出单份 OCR 图片上限（{MAX_OCR_IMAGES} 张）"

            if not item.error:
                try:
                    text = extract_text(path)
                except Exception as exc:
                    item.error = str(exc)
                    text = ""
                item.chars = len(text)
                if kind == "image" and text.strip():
                    item.ocr = True
                    ocr_used = True
                texts[rel] = text
            else:
                texts[rel] = ""

            if item.error:
                warnings.append(f"{rel}：{item.error}")
            file_items.append(item)

        if not ocr_ready and use_ocr and any(item.kind == "image" for item in file_items):
            warnings.insert(0, "OCR 组件不可用，图片只显示文件名与大小")
        if not any(texts.values()):
            warnings.append("没有提取到可读文本，批改时只能依据文件名与类型")

        preview_text = _build_text(
            file_items, texts, label, badges, analysis, submission.notes
        )[:MAX_PREVIEW_CHARS]
        previews.append(
            SubmissionPreview(
                key=submission.key,
                name=name,
                student_id=student_id,
                student_class=student_class,
                label=label,
                badges=badges,
                files=file_items,
                text=preview_text,
                warnings=list(dict.fromkeys(warnings)),
                ocr_used=ocr_used,
                analysis=analysis,
                notes=list(submission.notes),
            )
        )
        if progress is not None:
            progress(index, total, name)

    return previews
