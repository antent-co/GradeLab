"""成绩局域网发布：发布快照、学生成绩文件与报告路径校验。

发布目录固定在工作区 `.gradelab_submit/grades/`，不写进学生提交目录；
提交服务只读这里，不直接读取工作区实时文件。
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
from datetime import datetime
from pathlib import Path

from . import risk_service
from .report_renderer import render_report, render_teaching_report, safe_filename

STATE_VERSION = 1
GRADES_DIR = ".gradelab_submit/grades"
_STUDENT_ID_RE = re.compile(r"^[A-Za-z0-9]{2,32}$")


class PublishError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def normalize_student_id(value: str) -> str:
    return str(value or "").strip().upper()


def grades_root(workspace: str | Path) -> Path:
    return Path(workspace) / GRADES_DIR


def report_targets(records, roots, workspace: str | Path) -> list[dict]:
    """唯一的报告路径口径：单学生目录用固定名，根目录/多提交目录带 key 前缀。"""
    root = Path(workspace)
    roots = {str(key): Path(path) for key, path in (roots or {}).items()}
    folder_counts: dict[str, int] = {}
    for record in records or []:
        if not isinstance(record, dict):
            continue
        folder = roots.get(str(record.get("key") or ""), root)
        folder_counts[str(folder)] = folder_counts.get(str(folder), 0) + 1
    targets: list[dict] = []
    for record in records or []:
        if not isinstance(record, dict):
            continue
        if record.get("score") is None and not record.get("comment"):
            continue
        folder = roots.get(str(record.get("key") or ""), root)
        if folder_counts.get(str(folder), 0) > 1 or folder == root:
            base = str(record.get("key") or record.get("name") or "未命名")
            filename = safe_filename(base) + "_成绩报告单.png"
        else:
            filename = "成绩报告单.png"
        targets.append(
            {"record": record, "folder": str(folder), "filename": filename}
        )
    return targets


def latest_result_path(workspace: str | Path) -> Path | None:
    root = Path(workspace)
    candidates: list[Path] = []
    try:
        candidates.extend((root / ".smartgrader").glob("result_*.json"))
        candidates.extend((root / ".smartgrader" / "revisions").glob("*/r*.json"))
    except OSError:
        pass
    if not candidates:
        return None
    return max(candidates, key=lambda path: path.stat().st_mtime)


def _current_result_pointer(workspace: str | Path) -> Path:
    return Path(workspace) / ".smartgrader" / "current_result.json"


def set_current_result(
    workspace: str | Path,
    result_path: str | Path,
    revision: int = 0,
) -> None:
    """单一权威指针：批改完成、apply revision、undo 都更新这里。"""
    root = Path(workspace)
    path = Path(result_path)
    if not path.is_file():
        return
    _atomic_json(
        _current_result_pointer(root),
        {
            "result_path": str(path.resolve()),
            "revision": int(revision or 0),
            "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        },
    )


def current_result(workspace: str | Path) -> dict:
    """优先当前结果指针；只有指针缺失/失效才回退按 mtime 找最新文件。"""
    root = Path(workspace)
    pointer_path = _current_result_pointer(root)
    if pointer_path.is_file():
        try:
            pointer = json.loads(pointer_path.read_text(encoding="utf-8"))
        except Exception:
            pointer = None
        if isinstance(pointer, dict):
            path = Path(str(pointer.get("result_path") or ""))
            if path.is_file():
                return {
                    "result_path": path,
                    "revision": int(pointer.get("revision") or 0),
                    "updated_at": str(pointer.get("updated_at") or ""),
                    "source": "pointer",
                    "fallback": False,
                }
    fallback = latest_result_path(root)
    if fallback is None:
        return {}
    try:
        payload = _read_result(fallback)
        records = [
            item for item in (payload.get("results") or []) if isinstance(item, dict)
        ]
        revision = _revision(payload, records)
    except Exception:
        revision = 0
    return {
        "result_path": fallback,
        "revision": revision,
        "updated_at": "",
        "source": "fallback",
        "fallback": True,
    }


def load_student_record(
    workspace: str | Path,
    student_id: str,
    *,
    include_hidden: bool = False,
) -> dict | None:
    sid = normalize_student_id(student_id)
    if not sid:
        return None
    path = grades_root(workspace) / "students" / f"{sid}.json"
    if not path.is_file():
        return None
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(record, dict):
        return None
    if not include_hidden and not record.get("visible", True):
        return None
    return record


def _visible_count(workspace: str | Path) -> int:
    students = grades_root(workspace) / "students"
    count = 0
    try:
        for path in students.glob("*.json"):
            record = load_student_record(workspace, path.stem, include_hidden=True)
            if record and record.get("visible", True):
                count += 1
    except OSError:
        pass
    return count


def _read_result(path: str | Path) -> dict:
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception as exc:
        raise PublishError("bad_result", f"读取批改结果失败：{exc}") from exc
    if not isinstance(payload, dict):
        raise PublishError("bad_result", "批改结果格式不正确。")
    return payload


def _atomic_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(path)


def _revision(payload: dict, records: list[dict]) -> int:
    try:
        value = int(payload.get("revision") or 0)
    except (TypeError, ValueError):
        value = 0
    if value:
        return value
    values = []
    for record in records:
        try:
            values.append(int(record.get("revision") or 0))
        except (TypeError, ValueError):
            continue
    return max(values, default=0)


def _target_map(targets: list[dict]) -> dict[str, dict]:
    return {
        str((target.get("record") or {}).get("key") or ""): target
        for target in targets
        if isinstance(target.get("record"), dict)
    }


def _render_report(record: dict, target: Path, payload: dict, options: dict) -> None:
    mode = str(options.get("mode") or payload.get("mode") or "engineering")
    title = str(payload.get("title") or "作业批改")
    target.parent.mkdir(parents=True, exist_ok=True)
    if mode == "teaching":
        render_teaching_report(record, target, project_title=title)
    else:
        render_report(
            record,
            target,
            project_title=title,
            background=str(options.get("report_background") or ""),
        )


def publish_workspace(
    result_path: str,
    workspace: str,
    options: dict | None = None,
) -> dict:
    """发布一份结果；默认只发布 risk=normal 且学号可归一化的记录。"""
    options = dict(options or {})
    root = Path(workspace)
    if not root.is_dir():
        raise PublishError("workspace_missing", "当前工作区不存在，无法发布成绩。")
    payload = _read_result(result_path)
    result_workspace = Path(str(payload.get("workspace") or ""))
    try:
        same_workspace = result_workspace.resolve() == root.resolve()
    except OSError:
        same_workspace = False
    if not same_workspace and not options.get("confirm_workspace"):
        raise PublishError(
            "workspace_mismatch",
            "批改结果绑定的工作区与当前工作区不一致，请先确认发布到当前工作区。",
        )
    records = [item for item in (payload.get("results") or []) if isinstance(item, dict)]
    all_records = records
    source_revision = _revision(payload, all_records)
    selected_ids = options.get("student_ids")
    selected_norm = None
    if selected_ids is not None:
        selected_norm = {
            normalize_student_id(value)
            for value in selected_ids
            if normalize_student_id(value)
        }
        records = [
            record
            for record in records
            if normalize_student_id(record.get("student_id") or "") in selected_norm
        ]
    roots = dict(options.get("roots") or {})
    if not roots:
        for record in all_records:
            key = str(record.get("key") or "")
            folder = root / key if key else root
            roots[key] = folder if folder.is_dir() else root
    targets = _target_map(report_targets(records, roots, root))
    grades = grades_root(root)
    students_dir = grades / "students"
    reports_dir = grades / "reports"
    students_dir.mkdir(parents=True, exist_ok=True)
    reports_dir.mkdir(parents=True, exist_ok=True)
    published_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    published: list[dict] = []
    excluded: list[dict] = []
    keep_ids: set[str] = set()

    for record in records:
        student_id = normalize_student_id(record.get("student_id") or "")
        name = str(record.get("name") or record.get("key") or "")
        if not student_id or not _STUDENT_ID_RE.fullmatch(student_id):
            excluded.append(
                {"student_id": student_id, "name": name, "reason": "学号为空或无法归一化"}
            )
            continue
        risk_level = risk_service.level_for_record(record)
        if risk_level != "normal":
            label = risk_service.RISK_LABELS.get(risk_level, risk_level)
            excluded.append(
                {"student_id": student_id, "name": name, "reason": f"风险状态：{label}"}
            )
            continue
        if record.get("score") is None:
            excluded.append(
                {"student_id": student_id, "name": name, "reason": "没有有效分数"}
            )
            continue
        target = targets.get(str(record.get("key") or ""))
        report_file = ""
        report_sha = ""
        report_generated_at = ""
        dest = reports_dir / f"{student_id}.png"
        source = None
        if target is not None:
            source = Path(str(target.get("folder") or "")) / str(
                target.get("filename") or "成绩报告单.png"
            )
        result_mtime = 0.0
        try:
            result_mtime = Path(result_path).stat().st_mtime
        except OSError:
            result_mtime = 0.0
        try:
            source_fresh = bool(
                source is not None
                and source.is_file()
                and source.stat().st_size > 0
                and source.stat().st_mtime >= result_mtime
            )
            if source_fresh:
                # 学生目录只读：只有不早于当前结果的报告才复制，绝不回写学生目录。
                shutil.copy2(source, dest)
                report_generated_at = datetime.fromtimestamp(
                    source.stat().st_mtime
                ).strftime("%Y-%m-%d %H:%M:%S")
            elif options.get("render_reports", True):
                # 桌面发布可在发布侧生成；提交服务请求线程不得触发 Qt 渲染。
                _render_report(record, dest, payload, options)
                report_generated_at = published_at
            elif source is not None and source.is_file() and source.stat().st_size > 0:
                excluded.append(
                    {
                        "student_id": student_id,
                        "name": name,
                        "reason": "报告单为旧版本，请先在结果窗导出报告",
                    }
                )
                continue
            else:
                excluded.append(
                    {
                        "student_id": student_id,
                        "name": name,
                        "reason": "报告单未生成，请先在结果窗导出报告",
                    }
                )
                continue
            if dest.is_file() and dest.stat().st_size > 0:
                report_file = str(dest.relative_to(grades)).replace("\\", "/")
                report_sha = hashlib.sha256(dest.read_bytes()).hexdigest()
        except OSError:
            report_file = ""
            report_sha = ""
        except Exception:
            report_file = ""
            report_sha = ""
        entry = {
            "student_id": student_id,
            "name": name,
            "class": str(record.get("student_class") or ""),
            "title": str(payload.get("title") or "本次批改"),
            "score": record.get("score"),
            "level": str(record.get("level") or ""),
            "comment": str(record.get("comment") or ""),
            "details": [
                item for item in (record.get("details") or []) if isinstance(item, dict)
            ],
            "report_file": report_file,
            "report_sha256": report_sha,
            "report_source_revision": source_revision,
            "report_generated_at": report_generated_at,
            "published_at": published_at,
            "source_revision": source_revision,
            "source_result_path": str(Path(result_path).resolve()),
            "visible": True,
        }
        _atomic_json(students_dir / f"{student_id}.json", entry)
        keep_ids.add(student_id)
        published.append(entry)

    if selected_norm is not None:
        known = {
            normalize_student_id(record.get("student_id") or "")
            for record in all_records
        }
        for sid in sorted(selected_norm - known):
            excluded.append(
                {
                    "student_id": sid,
                    "name": "",
                    "reason": "当前批改结果中没有该学生",
                }
            )
    else:
        for old in students_dir.glob("*.json"):
            if old.stem.upper() not in keep_ids:
                try:
                    old.unlink()
                except OSError:
                    pass

    state = {
        "version": STATE_VERSION,
        "workspace": str(root.resolve()),
        "published_at": published_at,
        "result_path": str(Path(result_path).resolve()),
        "source_result_path": str(Path(result_path).resolve()),
        "source_revision": source_revision,
        "published_count": _visible_count(root),
        "report_kind": "png",
        "title": str(payload.get("title") or "本次批改"),
        "excluded_count": len(excluded),
    }
    _atomic_json(grades / "state.json", state)
    return {
        "ok": True,
        "published_count": len(published),
        "excluded_count": len(excluded),
        "excluded": excluded,
        "published": published,
        "state": state,
        "state_path": str(grades / "state.json"),
    }


def load_published_grade(workspace: str | Path, student_id: str) -> dict | None:
    sid = normalize_student_id(student_id)
    if not sid:
        return None
    grades = grades_root(workspace)
    if not (grades / "state.json").is_file():
        return None
    path = grades / "students" / f"{sid}.json"
    if not path.is_file():
        return None
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(record, dict) or not record.get("visible", True):
        return None
    return record


def grade_rows(workspace: str | Path) -> dict:
    """管理站成绩页数据：当前最新结果一行一个学生。"""
    root = Path(workspace)
    pointer = current_result(root)
    latest = pointer.get("result_path") if pointer else None
    if latest is None:
        return {
            "ok": True,
            "has_result": False,
            "workspace": str(root),
            "result_path": "",
            "result_source": "none",
            "fallback": False,
            "rows": [],
            "excluded": [],
            "publishable": 0,
            "published_count": 0,
            "workspace_mismatch": False,
        }
    payload = _read_result(latest)
    records = [item for item in (payload.get("results") or []) if isinstance(item, dict)]
    revision = _revision(payload, records)
    result_source = str(pointer.get("source") or "pointer")
    fallback = bool(pointer.get("fallback"))
    revision = int(pointer.get("revision") or revision)
    result_workspace = Path(str(payload.get("workspace") or ""))
    try:
        workspace_mismatch = result_workspace.resolve() != root.resolve()
    except OSError:
        workspace_mismatch = True
    state = {}
    state_path = grades_root(root) / "state.json"
    if state_path.is_file():
        try:
            loaded = json.loads(state_path.read_text(encoding="utf-8"))
            state = loaded if isinstance(loaded, dict) else {}
        except Exception:
            state = {}
    rows: list[dict] = []
    excluded: list[dict] = []
    seen: set[str] = set()
    for record in records:
        sid = normalize_student_id(record.get("student_id") or "")
        name = str(record.get("name") or record.get("key") or "")
        risk_level = risk_service.level_for_record(record)
        risk_label = risk_service.RISK_LABELS.get(risk_level, risk_level)
        reason = ""
        if not sid or not _STUDENT_ID_RE.fullmatch(sid):
            reason = "学号为空或无法归一化"
        elif risk_level != "normal":
            reason = f"风险状态：{risk_label}"
        elif record.get("score") is None:
            reason = "没有有效分数"
        stored = load_student_record(root, sid, include_hidden=True) if sid else None
        if reason:
            status = "excluded"
            excluded.append({"student_id": sid, "name": name, "reason": reason})
        elif stored is None:
            status = "unpublished"
        elif not stored.get("visible", True):
            status = "retracted"
        else:
            current_path = Path(str(latest)).resolve()
            stored_path = str(stored.get("source_result_path") or "")
            state_path = str(state.get("result_path") or "")
            source_path = stored_path or state_path
            try:
                same_result_path = (
                    not source_path
                    or Path(source_path).resolve() == current_path
                )
            except OSError:
                same_result_path = False
            same_revision = int(stored.get("source_revision") or 0) == revision
            status = "published" if same_result_path and same_revision else "updated"
        if sid and sid in seen:
            continue
        if sid:
            seen.add(sid)
        report_file = str((stored or {}).get("report_file") or "")
        report_path = resolve_report_path(root, report_file) if report_file else None
        report_ok = bool(report_path)
        if report_ok and stored is not None:
            stored_report_rev = stored.get("report_source_revision")
            if stored_report_rev is not None:
                report_ok = int(stored_report_rev or 0) == revision
            else:
                try:
                    report_ok = (
                        report_path.stat().st_mtime
                        >= Path(str(latest)).stat().st_mtime
                    )
                except OSError:
                    report_ok = False
        rows.append(
            {
                "key": str(record.get("key") or ""),
                "student_id": sid,
                "name": name,
                "class": str(record.get("student_class") or ""),
                "score": record.get("score"),
                "level": str(record.get("level") or ""),
                "risk": risk_level,
                "risk_label": risk_label,
                "status": status,
                "reason": reason,
                "report_available": report_ok,
                "source_revision": int((stored or {}).get("source_revision") or 0),
            }
        )
    rows.sort(key=lambda item: (item.get("student_id") or "", item.get("name") or ""))
    return {
        "ok": True,
        "has_result": True,
        "workspace": str(root),
        "result_workspace": str(result_workspace),
        "result_path": str(latest),
        "result_source": result_source,
        "fallback": fallback,
        "title": str(payload.get("title") or "本次批改"),
        "revision": revision,
        "published_at": str(state.get("published_at") or ""),
        "rows": rows,
        "excluded": excluded,
        "publishable": sum(1 for row in rows if not row.get("reason")),
        "published_count": sum(1 for row in rows if row.get("status") == "published"),
        "workspace_mismatch": workspace_mismatch,
    }


def retract_students(workspace: str | Path, student_ids) -> dict:
    """软撤回：只置 visible=false，成绩和报告文件保留。"""
    root = Path(workspace)
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    changed = 0
    for student_id in student_ids or []:
        sid = normalize_student_id(student_id)
        record = load_student_record(root, sid, include_hidden=True)
        if record is None:
            continue
        record["visible"] = False
        record["retracted_at"] = now
        _atomic_json(
            grades_root(root) / "students" / f"{sid}.json",
            record,
        )
        changed += 1
    state_path = grades_root(root) / "state.json"
    if state_path.is_file():
        try:
            state = json.loads(state_path.read_text(encoding="utf-8"))
        except Exception:
            state = None
        if isinstance(state, dict):
            state["published_count"] = _visible_count(root)
            _atomic_json(state_path, state)
    return {"ok": True, "retracted": changed}


def resolve_report_path(workspace: str | Path, report_file: str) -> Path | None:
    """只允许 grades 目录内的 PNG 相对路径。"""
    name = str(report_file or "").replace("\\", "/").strip("/")
    if not name or ".." in name.split("/"):
        return None
    grades = grades_root(workspace).resolve()
    try:
        path = (grades / name).resolve()
    except OSError:
        return None
    if not path.is_relative_to(grades):
        return None
    if path.suffix.lower() != ".png" or not path.is_file():
        return None
    return path


def publish_status(
    workspace: str | Path,
    result_path: str,
    revision: int = 0,
) -> str:
    """返回 unpublished / published / updated。"""
    grades = grades_root(workspace)
    state_path = grades / "state.json"
    if not state_path.is_file():
        return "unpublished"
    try:
        state = json.loads(state_path.read_text(encoding="utf-8"))
    except Exception:
        return "unpublished"
    try:
        same_path = str(Path(result_path).resolve()) == str(
            Path(str(state.get("result_path") or "")).resolve()
        )
    except OSError:
        same_path = False
    try:
        same_revision = int(revision or 0) <= int(state.get("source_revision") or 0)
    except (TypeError, ValueError):
        same_revision = False
    if same_path and same_revision:
        return "published"
    return "updated"
