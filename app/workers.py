"""后台线程：批改任务与 API 连通性测试"""
from __future__ import annotations

from PySide6.QtCore import QThread, Signal

from .grading_chat import GradingChatError, propose_revision
from .grading_service import GradingCancelled, GradingError, grade_project
from .llm_client import LLMError, chat
from .table_ai import parse_students_with_ai
from .template_ai import (
    build_preview_html,
    build_template,
    fill_fields,
    next_question,
    refresh_options,
    refresh_single_option,
)
from .update_check import UpdateCheckError, fetch_latest_release


class GradingWorker(QThread):
    progress = Signal(int, int, str)
    log = Signal(str)
    succeeded = Signal(dict)
    failed = Signal(str)
    aborted = Signal(str)
    paused = Signal()
    resumed = Signal()

    def __init__(self, params: dict, parent=None) -> None:
        super().__init__(parent)
        self._params = params
        self._cancel = False
        self._pause = False
        self._pause_announced = False

    def cancel(self) -> None:
        self._cancel = True
        self._pause = False

    def pause(self) -> None:
        self._pause = True

    def resume(self) -> None:
        self._pause = False
        self._pause_announced = False
        self.resumed.emit()

    def is_paused(self) -> bool:
        return self._pause

    def _should_pause(self) -> bool:
        if not self._pause:
            return False
        if not self._pause_announced:
            self._pause_announced = True
            self.paused.emit()
        return True

    def run(self) -> None:
        try:
            result = grade_project(
                **self._params,
                progress=lambda done, total, msg: self.progress.emit(done, total, msg),
                should_cancel=lambda: self._cancel,
                should_pause=self._should_pause,
                log=lambda msg: self.log.emit(msg),
            )
            self.succeeded.emit(result)
        except GradingCancelled:
            self.aborted.emit("批改已中止")
        except (GradingError, LLMError) as exc:
            self.failed.emit(str(exc))
        except Exception as exc:
            self.failed.emit(f"批改过程中出现异常：{exc}")


class AiImportWorker(QThread):
    """表格无法被规则识别时，调用 API 转写为学生名单"""

    succeeded = Signal(list)
    failed = Signal(str)

    def __init__(self, path: str, api: tuple[str, str, str], parent=None) -> None:
        super().__init__(parent)
        self._path = path
        self._api = api

    def run(self) -> None:
        try:
            students = parse_students_with_ai(self._path, self._api)
            self.succeeded.emit([s.to_dict() for s in students])
        except Exception as exc:
            self.failed.emit(str(exc))


class ApiTestWorker(QThread):
    succeeded = Signal(str)
    failed = Signal(str)

    def __init__(self, api: tuple[str, str, str], parent=None) -> None:
        super().__init__(parent)
        self._api = api

    def run(self) -> None:
        base_url, api_key, model = self._api
        try:
            reply = chat(
                [{"role": "user", "content": "只回复两个字：正常"}],
                base_url=base_url,
                api_key=api_key,
                model=model,
                timeout=30,
            )
            self.succeeded.emit(reply.strip()[:60])
        except Exception as exc:
            self.failed.emit(str(exc))


class TemplateQuestionWorker(QThread):
    """模板向导：生成下一问 / 换一组选项 / 换掉单个选项"""

    succeeded = Signal(dict)
    failed = Signal(str)

    def __init__(
        self,
        api: tuple[str, str, str],
        answers: list[dict],
        question: dict | None = None,
        only_index: int | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._api = api
        self._answers = answers
        self._question = question
        self._only_index = only_index

    def run(self) -> None:
        try:
            if self._question is None:
                self.succeeded.emit(next_question(self._api, self._answers))
            elif self._only_index is None:
                self.succeeded.emit(
                    {"options": refresh_options(self._api, self._question, self._answers)}
                )
            else:
                self.succeeded.emit(
                    {
                        "option": refresh_single_option(
                            self._api,
                            self._question,
                            self._answers,
                            self._only_index,
                        )
                    }
                )
        except Exception as exc:
            self.failed.emit(str(exc))


class TemplateBuildWorker(QThread):
    """模板页：把问答整理成表格 / 根据表格生成模板"""

    succeeded = Signal(dict)
    failed = Signal(str)

    def __init__(self, api: tuple[str, str, str], payload, mode: str, parent=None) -> None:
        super().__init__(parent)
        self._api = api
        self._payload = payload
        self._mode = mode

    def run(self) -> None:
        try:
            if self._mode == "fields":
                self.succeeded.emit(fill_fields(self._api, self._payload))
            elif self._mode == "preview":
                self.succeeded.emit({"html": build_preview_html(self._api, self._payload)})
            else:
                payload = self._payload or {}
                self.succeeded.emit(
                    build_template(
                        self._api,
                        payload.get("fields") or {},
                        sections_text=payload.get("sections_text") or "",
                    )
                )
        except Exception as exc:
            self.failed.emit(str(exc))


class UpdateCheckWorker(QThread):
    """检查 GitHub Release 是否有新版本。"""

    succeeded = Signal(dict)
    failed = Signal(str)

    def run(self) -> None:
        try:
            self.succeeded.emit(fetch_latest_release())
        except UpdateCheckError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:
            self.failed.emit(f"检查更新失败：{exc}")


class GradingChatWorker(QThread):
    """批改后复核：一轮用户消息，返回文字说明与可选单学生修订建议。"""

    succeeded = Signal(dict)
    failed = Signal(str)

    def __init__(
        self,
        session,
        *,
        student_key: str,
        user_text: str,
        attachment_ids: list[str],
        api: tuple[str, str, str],
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._session = session
        self._student_key = student_key
        self._user_text = user_text
        self._attachment_ids = list(attachment_ids or [])
        self._api = api

    def run(self) -> None:
        try:
            self.succeeded.emit(
                propose_revision(
                    self._session,
                    student_key=self._student_key,
                    user_text=self._user_text,
                    attachment_ids=self._attachment_ids,
                    api=self._api,
                )
            )
        except GradingChatError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:
            self.failed.emit(f"复核请求失败：{exc}")


class PreviewScanWorker(QThread):
    """扫描工作区并提取作业预览（含图片 OCR）。"""

    progress = Signal(int, int, str)
    succeeded = Signal(object)
    failed = Signal(str)

    def __init__(self, workspace: str, students: list[dict], parent=None) -> None:
        super().__init__(parent)
        self._workspace = workspace
        self._students = students
        self._cancel = False

    def cancel(self) -> None:
        self._cancel = True

    def run(self) -> None:
        try:
            from .submission_inspector import build_previews

            previews = build_previews(
                self._workspace,
                self._students,
                progress=lambda done, total, name: self.progress.emit(done, total, name),
                should_cancel=lambda: self._cancel,
            )
            self.succeeded.emit(previews)
        except Exception as exc:
            self.failed.emit(str(exc))
