"""局域网工作区提交服务（独立 Flask 单例）。

只做一件事：把学生在手机 H5 上填写的姓名/学号/班级/专业与文件，落到教师当前
选中的工作区，保持「一级子目录 = 一个学生」的批改扫描布局不变。

与 ``lan_server.py`` 的账号版局域网批改完全隔离：不加载账号、批改、文件管理、
历史等路由，不共享端口。
"""
from __future__ import annotations

import hashlib
import io
import hmac
import json
import logging
import os
import re
import secrets
import shutil
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

from flask import Flask, jsonify, request, send_file, send_from_directory, session
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from werkzeug.serving import make_server

from .config import app_dir
from .grade_publish import (
    grade_rows,
    load_published_grade,
    load_student_record,
    publish_workspace,
    resolve_report_path,
    retract_students,
)
from .lan_server import _safe_extract_zip, _web_dir, lan_ip

logger = logging.getLogger("gradelab.submit")

SUBMIT_PORT_DEFAULT = 8766
PORT_TRIES = 10                      # 冲突时向后回退 +1…+10
MAX_FILES = 10
MAX_FILE_BYTES = 80 * 1024 * 1024
MAX_TOTAL_BYTES = 200 * 1024 * 1024
SUBMIT_RATE_LIMIT = 12               # 每 IP 每分钟最多提交次数
RATE_WINDOW = 60
TOKEN_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
TOKEN_LENGTH = 6
PASSWORD_MIN = 6
PASSWORD_MAX = 64
PASSWORD_ITERATIONS = 200_000
LOGIN_MAX_TRIES = 5
LOGIN_WINDOW = 300
REGISTER_MAX_TRIES = 10
REGISTER_WINDOW = 600

CHUNK_SIZE = 4 * 1024 * 1024          # 4MB 分片
UPLOAD_TTL = 24 * 60 * 60              # 临时上传保留 24 小时
UPLOAD_ID_RE = re.compile(r"^[0-9a-f]{32}$")
REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,32}$")

ALLOWED_EXT = {
    ".zip", ".pdf", ".doc", ".docx", ".ppt", ".pptx", ".xls", ".xlsx",
    ".txt", ".md", ".png", ".jpg", ".jpeg",
}
BLOCKED_EXT = {".exe", ".dll", ".msi", ".scr", ".bat", ".cmd"}
RESERVED_NAMES = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}
STUDENT_ID_RE = re.compile(r"^[A-Za-z0-9]{2,32}$")


def _random_token() -> str:
    return "".join(secrets.choice(TOKEN_ALPHABET) for _ in range(TOKEN_LENGTH))


def _safe_component(text: str, fallback: str = "未命名", limit: int = 48) -> str:
    """把姓名等转成安全的单级目录名（保中文，去路径分隔符与保留名）。"""
    value = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", str(text or "")).strip()
    value = value.replace(" ", "_").strip("._ ")
    if not value:
        value = fallback
    if value.upper().split(".")[0] in RESERVED_NAMES:
        value = "_" + value
    return value[:limit]


def _safe_filename(text: str) -> str:
    value = Path(str(text or "")).name
    value = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", value).strip().strip(".")
    if not value or value in (".", ".."):
        raise ValueError("文件名不合法")
    if value.upper().split(".")[0] in RESERVED_NAMES:
        raise ValueError("文件名不合法")
    return value


def _clean_text(value: str, limit: int = 32) -> str:
    text = str(value or "").strip()
    text = re.sub(r"[\x00-\x1f\x7f]", "", text)
    return text[:limit]


def _fmt_size(size: int) -> str:
    try:
        value = int(size)
    except (TypeError, ValueError):
        value = 0
    if value >= 1024 * 1024:
        return f"{value / 1024 / 1024:.1f}MB"
    if value >= 1024:
        return f"{value / 1024:.0f}KB"
    return f"{value}B"


def _normalize_student_id(value: str) -> str:
    """学号是全局唯一账号：去首尾空白并统一大写，避免 abc/ABC 变成两个账号。"""
    return _clean_text(value, 32).upper()


def _normalize_password(value: str) -> str:
    """密码首尾空白不计入长度与哈希；中间允许空格等任意字符。"""
    return str(value or "").strip()


def _hash_password(password: str, salt: bytes, iterations: int = PASSWORD_ITERATIONS) -> str:
    return hashlib.pbkdf2_hmac(
        "sha256", _normalize_password(password).encode("utf-8"), salt, max(1, int(iterations))
    ).hex()


def _account_identity(record: dict) -> dict:
    """只把可公开的身份字段放进会话 / 响应，绝不带 salt/hash。"""
    return {
        "name": str(record.get("name") or ""),
        "student_id": str(record.get("student_id") or ""),
        "class": str(record.get("class") or ""),
        "major": str(record.get("major") or ""),
    }


class SubmitServer:
    def __init__(self) -> None:
        self.config = None
        self.workspace: Path | None = None
        self.httpd = None
        self.thread: threading.Thread | None = None
        self.port = 0
        self.gate_enabled = True
        self.token = ""
        self.flask_app: Flask | None = None
        self._root: Path | None = None
        self._lock = threading.Lock()
        self._submit_lock = threading.Lock()
        self._accounts_lock = threading.Lock()
        self._upload_lock = threading.Lock()
        self._attempts: dict[str, list[float]] = {}
        self._login_attempts: dict[str, list[float]] = {}
        self._register_attempts: dict[str, list[float]] = {}

    # ------------------------------------------------------------ 生命周期
    @property
    def running(self) -> bool:
        return self.httpd is not None

    def address(self) -> str:
        if not self.running:
            return ""
        return f"http://{lan_ip()}:{self.port}/"

    def submit_url(self) -> str:
        address = self.address()
        if not address:
            return ""
        return f"{address}?t={self.token}" if self.token else address

    def info(self) -> dict:
        return {
            "running": self.running,
            "address": self.address(),
            "url": self.submit_url(),
            "port": self.port,
            "token": self.token,
            "gate": self.gate_enabled,
            "workspace": str(self.workspace or ""),
        }

    def start(
        self,
        config,
        workspace: str | Path,
        port: int | None = None,
        gate: bool | None = None,
    ) -> dict:
        root = Path(workspace)
        if not root.is_dir():
            raise ValueError("目标工作区不存在。")
        self.stop()
        self.config = config
        self.workspace = root.resolve()
        self._root = self.workspace / ".gradelab_submit"
        self._root.mkdir(parents=True, exist_ok=True)
        (self._root / "versions").mkdir(parents=True, exist_ok=True)
        (self._root / "tmp").mkdir(parents=True, exist_ok=True)

        if gate is None:
            gate = bool(config.get("lan.submit_gate", True))
        self.gate_enabled = bool(gate)
        self.token = _random_token() if self.gate_enabled else ""
        self.flask_app = self._build_app()

        base = int(port or config.get("lan.submit_port", SUBMIT_PORT_DEFAULT) or SUBMIT_PORT_DEFAULT)
        batch_port = int(config.get("lan.port", 8765) or 8765)
        # 与「局域网批改」强制隔离：即使配置被手改成相同端口，也不尝试绑定它。
        candidates: list[int] = []
        if base != batch_port:
            candidates.append(base)
        candidates.extend(base + offset for offset in range(1, PORT_TRIES + 1))

        last_error: OSError | None = None
        for candidate in candidates:
            if candidate == batch_port:
                continue
            try:
                httpd = make_server("0.0.0.0", candidate, self.flask_app, threaded=True)
            except OSError as exc:
                last_error = exc
                continue
            self.httpd = httpd
            self.port = candidate
            self.thread = threading.Thread(
                target=httpd.serve_forever, name="gradelab-submit", daemon=True
            )
            self.thread.start()
            logger.info("提交服务已启动：%s", self.address())
            return self.info()
        raise OSError(
            f"端口 {candidates[0]}~{candidates[-1]} 都不可用：{last_error}"
        )

    def stop(self) -> None:
        if self.httpd is not None:
            try:
                self.httpd.shutdown()
                self.httpd.server_close()
            except Exception:
                pass
        self.httpd = None
        self.thread = None
        self.port = 0
        self.token = ""
        self.workspace = None
        self._root = None
        self._attempts.clear()
        self._login_attempts.clear()
        self._register_attempts.clear()

    # ------------------------------------------------------------ 限流 / 口令
    def _rate_allowed(self, ip: str) -> bool:
        now = time.time()
        with self._lock:
            hits = [item for item in self._attempts.get(ip, []) if now - item < RATE_WINDOW]
            if len(hits) >= SUBMIT_RATE_LIMIT:
                self._attempts[ip] = hits
                return False
            hits.append(now)
            self._attempts[ip] = hits
            return True

    def _token_ok(self) -> bool:
        if not self.token:
            return True
        if session.get("gate"):
            return True
        supplied = str(request.form.get("token") or request.args.get("t") or "").strip().upper()
        return hmac.compare_digest(supplied, self.token)

    # ------------------------------------------------------------ 落盘
    def _student_dir(self, student_id: str, name: str) -> tuple[str, Path]:
        key = _safe_component(f"{student_id}_{name}", fallback=student_id, limit=72)
        target = (self.workspace / key).resolve()
        if target.parent != self.workspace:
            raise ValueError("学生目录不合法")
        return key, target

    def _append_manifest(self, record: dict) -> None:
        path = self._root / "submissions.json"
        with self._lock:
            items = []
            try:
                if path.is_file():
                    loaded = json.loads(path.read_text(encoding="utf-8"))
                    if isinstance(loaded, list):
                        items = loaded
            except Exception:
                items = []
            items.append(record)
            temp = path.with_suffix(".tmp")
            temp.write_text(
                json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            temp.replace(path)

    def _find_by_request_id(self, request_id: str) -> dict | None:
        if not request_id:
            return None
        path = self._root / "submissions.json"
        try:
            loaded = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else []
        except Exception:
            return None
        if not isinstance(loaded, list):
            return None
        for item in reversed(loaded):
            if isinstance(item, dict) and str(item.get("request_id") or "") == request_id:
                return item
        return None

    # ------------------------------------------------------------ 账号库
    def _accounts_path(self) -> Path:
        return app_dir() / "submit_accounts.json"

    def _load_accounts(self) -> dict:
        path = self._accounts_path()
        try:
            data = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
        except Exception:
            data = {}
        if not isinstance(data, dict):
            data = {}
        accounts = data.get("accounts")
        if not isinstance(accounts, dict):
            accounts = {}
        return {"version": 1, "accounts": accounts}

    def _save_accounts(self, data: dict) -> None:
        path = self._accounts_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(".tmp")
        temp.write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        try:
            os.chmod(temp, 0o600)
        except OSError:
            pass
        temp.replace(path)

    @staticmethod
    def _account_time(record: dict, field: str) -> datetime | None:
        text = str(record.get(field) or "").strip()
        if not text:
            return None
        try:
            return datetime.strptime(text, "%Y-%m-%d %H:%M:%S")
        except ValueError:
            return None

    def _resolve_account(self, data: dict, student_id: str) -> dict | None:
        """按归一化学号查找；命中旧键时原子迁移，冲突时保留创建最早的记录。"""
        target = _normalize_student_id(student_id)
        if not target:
            return None
        accounts = data.get("accounts")
        if not isinstance(accounts, dict):
            return None

        matches: list[tuple[str, dict]] = []
        for key, record in list(accounts.items()):
            if not isinstance(record, dict):
                continue
            key_id = _normalize_student_id(key)
            record_id = _normalize_student_id(record.get("student_id") or key)
            if key_id == target or record_id == target:
                matches.append((str(key), record))
        if not matches:
            return None

        if (
            len(matches) == 1
            and matches[0][0] == target
            and str(matches[0][1].get("student_id") or "") == target
        ):
            return matches[0][1]

        def created_rank(item: tuple[str, dict]) -> datetime:
            return self._account_time(item[1], "created_at") or datetime.max

        primary_key, primary = min(matches, key=created_rank)
        merged = dict(primary)
        merged["student_id"] = target
        last_logins = [
            stamp
            for stamp in (self._account_time(record, "last_login") for _, record in matches)
            if stamp is not None
        ]
        merged["last_login"] = (
            max(last_logins).strftime("%Y-%m-%d %H:%M:%S") if last_logins else ""
        )

        normalized_accounts = dict(accounts)
        for key, _record in matches:
            normalized_accounts.pop(key, None)
        normalized_accounts[target] = merged
        data["accounts"] = normalized_accounts
        try:
            self._save_accounts(data)
        except Exception:
            # 原文件保持不变；本次仍按内存记录登录，下次会重试迁移。
            logger.warning("账号键迁移写入失败：%s（原文件未改动，下次登录会重试）", target)
        else:
            logger.info(
                "账号键已归一化：%s -> %s（合并 %d 条）",
                primary_key, target, len(matches),
            )
        return merged

    def _login_allowed(self, key: str) -> bool:
        now = time.time()
        with self._lock:
            hits = [
                item
                for item in self._login_attempts.get(key, [])
                if now - item < LOGIN_WINDOW
            ]
            if len(hits) >= LOGIN_MAX_TRIES:
                self._login_attempts[key] = hits
                return False
            hits.append(now)
            self._login_attempts[key] = hits
            return True

    def _register_allowed(self, ip: str) -> bool:
        now = time.time()
        with self._lock:
            hits = [
                item
                for item in self._register_attempts.get(ip, [])
                if now - item < REGISTER_WINDOW
            ]
            if len(hits) >= REGISTER_MAX_TRIES:
                self._register_attempts[ip] = hits
                return False
            hits.append(now)
            self._register_attempts[ip] = hits
            return True

    def _submissions(self) -> list[dict]:
        path = self._root / "submissions.json"
        try:
            loaded = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else []
        except Exception:
            return []
        return [item for item in loaded if isinstance(item, dict)] if isinstance(loaded, list) else []

    # ------------------------------------------------------ 分片上传 / 断点续传
    def _uploads_root(self) -> Path:
        path = self._root / "uploads"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def _done_root(self) -> Path:
        path = self._root / "upload_done"
        path.mkdir(parents=True, exist_ok=True)
        return path

    @staticmethod
    def _valid_upload_id(value) -> str:
        text = str(value or "").strip().lower()
        return text if UPLOAD_ID_RE.fullmatch(text) else ""

    def _upload_dir(self, upload_id: str) -> Path:
        return self._uploads_root() / upload_id

    def _meta_path(self, upload_id: str) -> Path:
        return self._upload_dir(upload_id) / "meta.json"

    def _read_meta(self, upload_id: str) -> dict | None:
        path = self._meta_path(upload_id)
        try:
            data = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None
        except Exception:
            return None
        return data if isinstance(data, dict) else None

    def _write_meta(self, upload_id: str, meta: dict) -> None:
        target = self._meta_path(upload_id)
        target.parent.mkdir(parents=True, exist_ok=True)
        temp = target.with_suffix(".tmp")
        temp.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        temp.replace(target)

    def _done_path(self, upload_id: str) -> Path:
        return self._done_root() / f"{upload_id}.json"

    def _read_done(self, upload_id: str) -> dict | None:
        path = self._done_path(upload_id)
        try:
            data = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None
        except Exception:
            return None
        return data if isinstance(data, dict) else None

    def _write_done(self, upload_id: str, meta: dict, result: dict) -> None:
        record = {
            "upload_id": upload_id,
            "request_id": str(meta.get("request_id") or ""),
            "student_id": str(meta.get("student_id") or ""),
            "files": meta.get("files") or [],
            "chunk_size": int(meta.get("chunk_size") or CHUNK_SIZE),
            "total_bytes": int(meta.get("total_bytes") or 0),
            "created_at": time.time(),
            "created_at_text": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "result": result,
        }
        path = self._done_path(upload_id)
        temp = path.with_suffix(".tmp")
        temp.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        temp.replace(path)

    @staticmethod
    def _expires_in(meta: dict) -> int:
        try:
            created = float(meta.get("created_at") or 0)
        except (TypeError, ValueError):
            created = 0.0
        if created <= 0:
            return 0
        return max(0, int(created + UPLOAD_TTL - time.time()))

    def _cleanup_expired_uploads(self) -> None:
        """init / status 时惰性清理：临时上传与完成记录都按 24 小时 TTL 删除。"""
        now = time.time()
        for base, is_dir in ((self._uploads_root(), True), (self._done_root(), False)):
            try:
                children = list(base.iterdir())
            except OSError:
                continue
            for child in children:
                created = 0.0
                try:
                    if is_dir:
                        meta = self._read_meta(child.name)
                        created = float((meta or {}).get("created_at") or 0)
                        if not created:
                            created = child.stat().st_mtime
                    else:
                        data = json.loads(child.read_text(encoding="utf-8"))
                        created = float(data.get("created_at") or child.stat().st_mtime)
                except Exception:
                    try:
                        created = child.stat().st_mtime
                    except OSError:
                        continue
                if created and now - created > UPLOAD_TTL:
                    if is_dir:
                        shutil.rmtree(child, ignore_errors=True)
                    else:
                        try:
                            child.unlink(missing_ok=True)
                        except OSError:
                            pass

    @staticmethod
    def _validate_upload_files(files) -> tuple[list[dict], int]:
        if not isinstance(files, list) or not 1 <= len(files) <= MAX_FILES:
            raise ValueError(f"文件数量需为 1~{MAX_FILES} 个。")
        normalized: list[dict] = []
        total = 0
        for raw in files:
            if not isinstance(raw, dict):
                raise ValueError("文件清单格式不正确。")
            name = _safe_filename(str(raw.get("name") or ""))
            suffix = Path(name).suffix.lower()
            if suffix not in ALLOWED_EXT:
                raise ValueError(f"不支持的文件类型：{name}")
            try:
                size = int(raw.get("size"))
            except (TypeError, ValueError):
                raise ValueError(f"「{name}」的大小不合法。") from None
            if size <= 0:
                raise ValueError(f"「{name}」是空文件。")
            if size > MAX_FILE_BYTES:
                raise ValueError(f"「{name}」超过 80MB。")
            total += size
            if total > MAX_TOTAL_BYTES:
                raise ValueError("本次上传总大小超过 200MB。")
            normalized.append(
                {
                    "name": name,
                    "size": size,
                    "chunks": (size + CHUNK_SIZE - 1) // CHUNK_SIZE,
                }
            )
        return normalized, total

    @staticmethod
    def _same_file_spec(meta: dict, files: list[dict]) -> bool:
        current = [
            (str(item.get("name") or ""), int(item.get("size") or 0))
            for item in (meta.get("files") or [])
            if isinstance(item, dict)
        ]
        wanted = [(item["name"], int(item["size"])) for item in files]
        return current == wanted

    @staticmethod
    def _meta_owner(meta: dict) -> str:
        identity = meta.get("identity") if isinstance(meta.get("identity"), dict) else {}
        return _normalize_student_id(
            identity.get("student_id") or meta.get("student_id") or ""
        )

    def _find_active_upload(self, student_id: str, request_id: str):
        root = self._uploads_root()
        try:
            children = list(root.iterdir())
        except OSError:
            return None
        for child in children:
            if not child.is_dir():
                continue
            upload_id = self._valid_upload_id(child.name)
            if not upload_id:
                continue
            meta = self._read_meta(upload_id)
            if not meta:
                continue
            if (
                str(meta.get("request_id") or "") == request_id
                and self._meta_owner(meta) == student_id
            ):
                return upload_id, meta
        return None

    def _find_done_upload(self, student_id: str, request_id: str):
        root = self._done_root()
        try:
            children = list(root.iterdir())
        except OSError:
            return None
        for child in children:
            if child.suffix.lower() != ".json":
                continue
            upload_id = self._valid_upload_id(child.stem)
            if not upload_id:
                continue
            record = self._read_done(upload_id)
            if not record:
                continue
            if (
                str(record.get("request_id") or "") == request_id
                and _normalize_student_id(record.get("student_id") or "") == student_id
            ):
                return upload_id, record
        return None

    def _received_map(self, upload_id: str, meta: dict) -> dict[str, list[int]]:
        path = self._upload_dir(upload_id)
        received: dict[str, list[int]] = {}
        for file_index, info in enumerate(meta.get("files") or []):
            if not isinstance(info, dict):
                continue
            chunks = int(info.get("chunks") or 0)
            found = [
                index
                for index in range(chunks)
                if (path / str(file_index) / f"{index}.chunk").is_file()
            ]
            if found:
                received[str(file_index)] = found
        return received

    def _received_bytes(self, upload_id: str, meta: dict) -> int:
        path = self._upload_dir(upload_id)
        total = 0
        for file_index, info in enumerate(meta.get("files") or []):
            if not isinstance(info, dict):
                continue
            for index in range(int(info.get("chunks") or 0)):
                part = path / str(file_index) / f"{index}.chunk"
                try:
                    if part.is_file():
                        total += part.stat().st_size
                except OSError:
                    continue
        return total

    @staticmethod
    def _full_received(meta: dict) -> dict[str, list[int]]:
        full: dict[str, list[int]] = {}
        for file_index, info in enumerate(meta.get("files") or []):
            if isinstance(info, dict):
                full[str(file_index)] = list(range(int(info.get("chunks") or 0)))
        return full

    @staticmethod
    def _chunk_length(meta: dict, file_index: int, chunk_index: int) -> int:
        info = (meta.get("files") or [])[file_index]
        size = int(info.get("size") or 0)
        return min(CHUNK_SIZE, size - chunk_index * CHUNK_SIZE)

    def _assemble_upload(self, upload_id: str, meta: dict) -> tuple[Path, list[dict]]:
        """把分片按文件顺序拼接到 assembled/，压缩包沿用现有解压规则。"""
        upload_dir = self._upload_dir(upload_id)
        assembled = upload_dir / "assembled"
        if assembled.exists():
            shutil.rmtree(assembled, ignore_errors=True)
        assembled.mkdir(parents=True, exist_ok=True)

        for file_index, info in enumerate(meta.get("files") or []):
            if not isinstance(info, dict):
                raise ValueError("上传元数据损坏。")
            name = _safe_filename(str(info.get("name") or ""))
            target = assembled / name
            if target.exists():
                target = assembled / f"{target.stem}_{file_index + 1}{target.suffix}"
            with open(target, "wb") as output:
                for chunk_index in range(int(info.get("chunks") or 0)):
                    part = upload_dir / str(file_index) / f"{chunk_index}.chunk"
                    with open(part, "rb") as source:
                        shutil.copyfileobj(source, output, 1 << 20)
            if target.suffix.lower() == ".zip":
                try:
                    _safe_extract_zip(target.read_bytes(), assembled)
                except ValueError as exc:
                    raise ValueError(f"压缩包无法解压：{exc}") from exc
                target.unlink(missing_ok=True)
                blocked = [
                    item
                    for item in assembled.rglob("*")
                    if item.is_file() and item.suffix.lower() in BLOCKED_EXT
                ]
                if blocked:
                    raise ValueError(f"压缩包内包含不允许的文件：{blocked[0].name}")

        stored = [item for item in assembled.rglob("*") if item.is_file()]
        if not stored:
            raise ValueError("没有可保存的文件")
        file_list = [
            {"name": item.relative_to(assembled).as_posix(), "size": item.stat().st_size}
            for item in sorted(stored)
        ]
        return assembled, file_list

    def _commit_assembled(self, meta: dict, assembled: Path, file_list: list[dict]) -> dict:
        """走与 /api/submit 相同的落盘语义：同名覆盖 + versions 备份 + manifest。"""
        identity = meta.get("identity") if isinstance(meta.get("identity"), dict) else {}
        name = str(identity.get("name") or "")
        student_id = str(identity.get("student_id") or meta.get("student_id") or "")
        student_class = str(identity.get("class") or "")
        major = str(identity.get("major") or "")
        request_id = str(meta.get("request_id") or "")

        submit_id = datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + secrets.token_hex(3)
        key, student_dir = self._student_dir(student_id, name)
        with self._submit_lock:
            existed = self._find_by_request_id(request_id)
            if existed is not None:
                return {
                    "ok": True,
                    "submit_id": existed.get("submit_id", ""),
                    "student_dir": existed.get("dir", ""),
                    "file_count": int(existed.get("file_count") or 0),
                    "replaced": bool(existed.get("replaced")),
                    "duplicate": True,
                }
            replaced = student_dir.exists()
            version_dir = self._root / "versions" / submit_id
            if replaced:
                version_dir.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(student_dir), str(version_dir))
            try:
                shutil.move(str(assembled), str(student_dir))
            except Exception:
                if replaced and version_dir.exists() and not student_dir.exists():
                    shutil.move(str(version_dir), str(student_dir))
                raise
            now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            self._append_manifest(
                {
                    "submit_id": submit_id,
                    "request_id": request_id,
                    "name": name,
                    "student_id": student_id,
                    "class": student_class,
                    "major": major,
                    "created_at": now,
                    "updated_at": now,
                    "dir": key,
                    "files": file_list,
                    "file_count": len(file_list),
                    "ip": str(meta.get("ip") or ""),
                    "replaced": replaced,
                }
            )
        return {
            "ok": True,
            "submit_id": submit_id,
            "student_dir": key,
            "file_count": len(file_list),
            "replaced": replaced,
        }

    def _complete_upload(self, upload_id: str, meta: dict) -> dict:
        """调用方需持有 _upload_lock。"""
        assembled, file_list = self._assemble_upload(upload_id, meta)
        try:
            result = self._commit_assembled(meta, assembled, file_list)
        except Exception:
            # 失败保留分片以便续传，但清掉已拼好的副本，临时占用不超过 200MB
            shutil.rmtree(assembled, ignore_errors=True)
            raise
        self._write_done(upload_id, meta, result)
        shutil.rmtree(self._upload_dir(upload_id), ignore_errors=True)
        return result

    def _admin_payload(self) -> dict:
        records = self._submissions()
        accounts_raw = self._load_accounts().get("accounts") or {}
        accounts = [
            record for record in accounts_raw.values() if isinstance(record, dict)
        ]

        by_time = sorted(
            records,
            key=lambda item: str(item.get("created_at") or ""),
            reverse=True,
        )
        people = {
            str(item.get("student_id") or item.get("name") or "")
            for item in records
            if str(item.get("student_id") or item.get("name") or "")
        }
        submitted_ids = {
            _normalize_student_id(item.get("student_id") or "")
            for item in records
            if _normalize_student_id(item.get("student_id") or "")
        }

        # 覆盖版本目录：一次列目录，按覆盖提交的 submit_id 归属到对应记录
        version_ids: set[str] = set()
        versions_dir = self._root / "versions"
        try:
            if versions_dir.is_dir():
                version_ids = {
                    item.name for item in versions_dir.iterdir() if item.is_dir()
                }
        except OSError:
            version_ids = set()

        # 今日与最近 7 天（按 created_at 的本地日期）
        today = datetime.now().date()
        day_counts: dict[str, int] = {}
        for item in records:
            text = str(item.get("created_at") or "")
            if len(text) >= 10:
                key = text[:10]
                day_counts[key] = day_counts.get(key, 0) + 1
        daily = []
        for offset in range(6, -1, -1):
            day = today - timedelta(days=offset)
            daily.append(
                {
                    "date": day.strftime("%m-%d"),
                    "count": int(day_counts.get(day.strftime("%Y-%m-%d"), 0)),
                }
            )
        today_count = int(day_counts.get(today.strftime("%Y-%m-%d"), 0))

        # 未提交账号与班级统计（只读账号身份字段）
        unsubmitted: list[dict] = []
        class_stats: dict[str, dict] = {}
        for record in accounts:
            sid = _normalize_student_id(record.get("student_id") or "")
            class_name = str(record.get("class") or "")
            bucket = class_stats.setdefault(
                class_name, {"name": class_name, "total": 0, "submitted": 0}
            )
            bucket["total"] += 1
            if sid and sid in submitted_ids:
                bucket["submitted"] += 1
            else:
                unsubmitted.append(
                    {
                        "name": str(record.get("name") or ""),
                        "student_id": str(record.get("student_id") or ""),
                        "class": class_name,
                        "major": str(record.get("major") or ""),
                    }
                )
        unsubmitted.sort(key=lambda item: item["student_id"].upper())
        classes = sorted(
            class_stats.values(), key=lambda item: (-item["total"], item["name"])
        )

        total_size = 0
        for item in records:
            for file_info in item.get("files") or []:
                if isinstance(file_info, dict):
                    try:
                        total_size += int(file_info.get("size") or 0)
                    except (TypeError, ValueError):
                        pass
        items = []
        for index, item in enumerate(by_time, start=1):
            raw_files = item.get("files") if isinstance(item.get("files"), list) else []
            files: list[dict] = []
            size = 0
            for file_info in raw_files:
                if not isinstance(file_info, dict):
                    continue
                try:
                    file_size = int(file_info.get("size") or 0)
                except (TypeError, ValueError):
                    file_size = 0
                entry = dict(file_info)
                entry["name"] = str(file_info.get("name") or "")
                entry["size"] = file_size
                entry.setdefault("size_text", _fmt_size(file_size))
                files.append(entry)
                size += file_size
            items.append(
                {
                    "index": index,
                    "name": str(item.get("name") or ""),
                    "student_id": str(item.get("student_id") or ""),
                    "class": str(item.get("class") or ""),
                    "major": str(item.get("major") or ""),
                    "created_at": str(item.get("created_at") or ""),
                    "file_count": int(item.get("file_count") or len(files)),
                    "size": size,
                    "size_text": _fmt_size(size),
                    "ip": str(item.get("ip") or ""),
                    "replaced": bool(item.get("replaced")),
                    "updated_at": str(item.get("updated_at") or item.get("created_at") or ""),
                    "versions": 1 if str(item.get("submit_id") or "") in version_ids else 0,
                    "files": files,
                }
            )
        return {
            "ok": True,
            "workspace": str(self.workspace or ""),
            "workspace_name": self.workspace.name if self.workspace else "",
            "summary": {
                "people": len(people),
                "submissions": len(records),
                "replaced": sum(1 for item in records if item.get("replaced")),
                "total_size": total_size,
                "total_size_text": _fmt_size(total_size),
                "unsubmitted": len(unsubmitted),
                "today": today_count,
            },
            "daily": daily,
            "classes": classes,
            "unsubmitted": unsubmitted,
            "items": items,
        }

    def _admin_workbook(self) -> io.BytesIO:
        payload = self._admin_payload()
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "提交清单"
        headers = [
            "序号", "姓名", "学号", "班级", "专业", "提交时间",
            "文件数", "总大小", "来源 IP", "是否覆盖过", "最后更新时间", "文件清单",
        ]
        sheet.append(headers)
        header_fill = PatternFill("solid", fgColor="1F4E79")
        header_font = Font(color="FFFFFF", bold=True)
        for cell in sheet[1]:
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="center", vertical="center")

        for item in payload["items"]:
            file_text = "\n".join(
                f"{file_info.get('name', '')}（{_fmt_size(int(file_info.get('size') or 0))}）"
                for file_info in item["files"]
                if isinstance(file_info, dict)
            )
            sheet.append(
                [
                    item["index"],
                    item["name"],
                    item["student_id"],
                    item["class"],
                    item["major"],
                    item["created_at"],
                    item["file_count"],
                    item["size_text"],
                    item["ip"],
                    "是" if item["replaced"] else "否",
                    item["updated_at"],
                    file_text,
                ]
            )

        widths = [6, 12, 16, 14, 18, 20, 8, 10, 16, 8, 20, 60]
        for index, width in enumerate(widths, start=1):
            sheet.column_dimensions[chr(64 + index)].width = width
        for row in sheet.iter_rows(min_row=2):
            for cell in row:
                cell.alignment = Alignment(vertical="top", wrap_text=True)
        sheet.freeze_panes = "A2"

        stream = io.BytesIO()
        workbook.save(stream)
        stream.seek(0)
        return stream

    def _store_files(self, submit_id: str, files: list[tuple[str, bytes]]) -> tuple[Path, int, list[dict]]:
        """先写临时目录，成功后整体换入学生目录；旧版本移到 versions。"""
        temp = self._root / "tmp" / submit_id
        temp.mkdir(parents=True, exist_ok=False)
        try:
            for index, (filename, payload) in enumerate(files, start=1):
                suffix = Path(filename).suffix.lower()
                if suffix == ".zip":
                    try:
                        _safe_extract_zip(payload, temp)
                    except ValueError as exc:
                        raise ValueError(f"压缩包无法解压：{exc}") from exc
                    blocked = [
                        item
                        for item in temp.rglob("*")
                        if item.is_file() and item.suffix.lower() in BLOCKED_EXT
                    ]
                    if blocked:
                        raise ValueError(
                            f"压缩包内包含不允许的文件：{blocked[0].name}"
                        )
                else:
                    name = _safe_filename(filename)
                    target = temp / name
                    if target.exists():
                        target = temp / f"{target.stem}_{index}{target.suffix}"
                    target.write_bytes(payload)
            stored = [item for item in temp.rglob("*") if item.is_file()]
            if not stored:
                raise ValueError("没有可保存的文件")
            return temp, len(stored), [
                {"name": item.relative_to(temp).as_posix(), "size": item.stat().st_size}
                for item in sorted(stored)
            ]
        except Exception:
            shutil.rmtree(temp, ignore_errors=True)
            raise

    # ------------------------------------------------------------ Flask
    def _build_app(self) -> Flask:
        web_root = _web_dir() / "submit"
        static_dir = web_root if web_root.is_dir() else _web_dir()
        app = Flask(
            "gradelab_submit",
            static_folder=str(static_dir),
            static_url_path="/assets",
        )
        app.secret_key = secrets.token_bytes(32)
        app.config["MAX_CONTENT_LENGTH"] = MAX_TOTAL_BYTES
        app.config["JSON_AS_ASCII"] = False
        app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
        app.config["SESSION_COOKIE_HTTPONLY"] = True

        def fail(code: str, message: str, status: int = 400):
            return jsonify({"ok": False, "error": code, "message": message}), status

        def current_identity() -> dict | None:
            identity = session.get("identity")
            return identity if isinstance(identity, dict) else None

        @app.before_request
        def protect_admin():
            path = request.path or ""
            if path == "/admin" or path.startswith("/api/admin/"):
                if request.remote_addr not in {
                    "127.0.0.1", "::1", "::ffff:127.0.0.1", "::ffff:7f00:1",
                }:
                    return ("Forbidden", 403)
            return None

        @app.after_request
        def no_store_grades(response):
            # 成绩接口按会话返回个人数据，禁止浏览器/代理缓存，避免切换账号串号。
            if request.path.startswith("/api/my/"):
                response.headers["Cache-Control"] = "no-store"
                response.headers["Pragma"] = "no-cache"
                response.headers["Expires"] = "0"
            return response

        @app.get("/")
        def index():
            page = static_dir / "index.html"
            if not page.is_file():
                return fail("page_missing", "提交页资源缺失，请联系老师。", 500)
            return send_from_directory(static_dir, "index.html")

        @app.get("/admin")
        def admin():
            page = static_dir / "admin.html"
            if not page.is_file():
                return ("Forbidden", 403)
            return send_from_directory(static_dir, "admin.html")

        @app.get("/api/admin/list")
        def admin_list():
            return jsonify(self._admin_payload())

        @app.get("/api/admin/grades")
        def admin_grades():
            if self.workspace is None:
                return fail("workspace_missing", "当前没有工作区。", 409)
            try:
                payload = grade_rows(self.workspace)
            except Exception as exc:
                return fail("grades_failed", f"读取批改结果失败：{exc}", 500)
            accounts = self._load_accounts().get("accounts") or {}
            registered = {
                _normalize_student_id(key)
                for key in accounts
                if _normalize_student_id(key)
            }
            for row in payload.get("rows") or []:
                row["registered"] = str(row.get("student_id") or "") in registered
            payload["registered_count"] = sum(
                1 for row in payload.get("rows") or [] if row.get("registered")
            )
            payload["unregistered_count"] = sum(
                1 for row in payload.get("rows") or [] if not row.get("registered")
            )
            return jsonify(payload)

        @app.post("/api/admin/publish")
        def admin_publish():
            if self.workspace is None:
                return fail("workspace_missing", "当前没有工作区。", 409)
            body = request.get_json(silent=True) or {}
            try:
                current = grade_rows(self.workspace)
            except Exception as exc:
                return fail("grades_failed", f"读取批改结果失败：{exc}", 500)
            if not current.get("has_result"):
                return fail("no_result", "当前工作区还没有批改结果。", 409)
            if current.get("workspace_mismatch"):
                return fail(
                    "workspace_mismatch",
                    "批改结果绑定的工作区与当前提交服务工作区不一致，已禁止下发。",
                    409,
                )
            if bool(body.get("all")):
                selected = None
            else:
                raw = body.get("student_ids") or []
                selected = [
                    _normalize_student_id(item)
                    for item in raw
                    if _normalize_student_id(item)
                ]
                if not selected:
                    return fail("no_selection", "请先勾选要下发的学生。", 400)
            try:
                result = publish_workspace(
                    str(current["result_path"]),
                    str(self.workspace),
                    {
                        "student_ids": selected,
                        "confirm_workspace": True,
                        "render_reports": False,
                    },
                )
            except Exception as exc:
                return fail("publish_failed", f"下发失败：{exc}", 500)
            return jsonify(result)

        @app.post("/api/admin/retract")
        def admin_retract():
            if self.workspace is None:
                return fail("workspace_missing", "当前没有工作区。", 409)
            body = request.get_json(silent=True) or {}
            raw = body.get("student_ids")
            if raw is None:
                raw = [body.get("student_id")]
            ids = [
                _normalize_student_id(item)
                for item in (raw or [])
                if _normalize_student_id(item)
            ]
            if not ids:
                return fail("no_selection", "请指定要撤回的学生。", 400)
            try:
                result = retract_students(self.workspace, ids)
            except Exception as exc:
                return fail("retract_failed", f"撤回失败：{exc}", 500)
            return jsonify(result)

        @app.get("/api/admin/students")
        def admin_students():
            accounts = self._load_accounts().get("accounts") or {}
            rows = []
            seen: set[str] = set()
            for record in accounts.values():
                if not isinstance(record, dict):
                    continue
                sid = _normalize_student_id(record.get("student_id") or "")
                if not sid:
                    continue
                seen.add(sid)
                rows.append(
                    {
                        "student_id": sid,
                        "name": str(record.get("name") or ""),
                        "class": str(record.get("class") or ""),
                        "major": str(record.get("major") or ""),
                        "registered": True,
                        "last_login": str(record.get("last_login") or ""),
                        "created_at": str(record.get("created_at") or ""),
                    }
                )
            if self.workspace is not None:
                try:
                    grades = grade_rows(self.workspace)
                except Exception:
                    grades = {}
                for row in grades.get("rows") or []:
                    sid = str(row.get("student_id") or "")
                    if not sid or sid in seen:
                        continue
                    seen.add(sid)
                    rows.append(
                        {
                            "student_id": sid,
                            "name": str(row.get("name") or ""),
                            "class": str(row.get("class") or ""),
                            "major": "",
                            "registered": False,
                            "last_login": "",
                            "created_at": "",
                        }
                    )
            rows.sort(key=lambda item: (item["student_id"], item["name"]))
            return jsonify({"ok": True, "items": rows})

        @app.get("/api/admin/report/<student_id>")
        def admin_report(student_id: str):
            if self.workspace is None:
                return fail("workspace_missing", "当前没有工作区。", 409)
            sid = _normalize_student_id(student_id)
            record = load_student_record(self.workspace, sid, include_hidden=True)
            if record is None:
                return fail("report_not_found", "该学生还没有下发成绩或报告。", 404)
            path = resolve_report_path(
                self.workspace,
                str(record.get("report_file") or ""),
            )
            if path is None:
                return fail("report_not_found", "成绩报告单暂不可用。", 404)
            response = send_file(path, mimetype="image/png")
            response.headers["Cache-Control"] = "no-store"
            return response

        @app.get("/api/admin/export.xlsx")
        def admin_export():
            stream = self._admin_workbook()
            workspace_name = _safe_component(
                self.workspace.name if self.workspace else "workspace",
                fallback="workspace",
            )
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            return send_file(
                stream,
                as_attachment=True,
                download_name=f"{workspace_name}_提交清单_{stamp}.xlsx",
                mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )

        @app.get("/api/ping")
        def ping():
            return jsonify({"ok": True, "service": "gradelab-submit", "gate": self.gate_enabled})

        @app.get("/api/me")
        def me():
            supplied = str(request.args.get("t") or "").strip().upper()
            if self.token and supplied and hmac.compare_digest(supplied, self.token):
                session["gate"] = True
            authorized = (not self.token) or bool(session.get("gate"))
            identity = current_identity() if authorized else None
            return jsonify(
                {
                    "ok": True,
                    "gate": self.gate_enabled,
                    "authorized": authorized,
                    "identity": identity,
                }
            )

        @app.post("/api/register")
        def register():
            if not self._token_ok():
                return fail("bad_token", "访问口令不正确，请向老师重新获取链接。", 403)
            ip = request.remote_addr or "-"
            if not self._register_allowed(ip):
                return fail("rate_limited", "注册太频繁，请稍后再试。", 429)

            name = _clean_text(request.form.get("name"), 32)
            student_id = _normalize_student_id(request.form.get("student_id"))
            student_class = _clean_text(request.form.get("class"), 32)
            major = _clean_text(request.form.get("major"), 32)
            password = _normalize_password(request.form.get("password"))
            if not name:
                return fail("missing_required", "请填写姓名。")
            if not student_id:
                return fail("missing_required", "请填写学号。")
            if not STUDENT_ID_RE.match(student_id):
                return fail("invalid_student_id", "学号只能包含字母和数字，长度 2~32 位。")
            if len(password) < PASSWORD_MIN or len(password) > PASSWORD_MAX:
                return fail("invalid_password", "密码长度需为 6~64 位（首尾空白不计）。")

            with self._accounts_lock:
                data = self._load_accounts()
                if self._resolve_account(data, student_id) is not None:
                    return fail(
                        "already_registered",
                        "该学号已注册，请直接登录。",
                        409,
                    )
                accounts = data["accounts"]
                salt = secrets.token_bytes(16)
                now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                accounts[student_id] = {
                    "student_id": student_id,
                    "name": name,
                    "class": student_class,
                    "major": major,
                    "salt": salt.hex(),
                    "hash": _hash_password(password, salt),
                    "iterations": PASSWORD_ITERATIONS,
                    "created_at": now,
                    "last_login": "",
                }
                self._save_accounts(data)

            identity = _account_identity(accounts[student_id])
            session["identity"] = identity
            session["gate"] = True
            return jsonify({"ok": True, "identity": identity})

        @app.post("/api/login")
        def login():
            if not self._token_ok():
                return fail("bad_token", "访问口令不正确，请向老师重新获取链接。", 403)
            ip = request.remote_addr or "-"
            student_id = _normalize_student_id(request.form.get("student_id"))
            password = _normalize_password(request.form.get("password"))
            key = f"{ip}:{student_id}"
            if not self._login_allowed(key):
                return fail("rate_limited", "尝试次数过多，请 5 分钟后再试。", 429)

            with self._accounts_lock:
                data = self._load_accounts()
                record = self._resolve_account(data, student_id)
            valid = False
            if isinstance(record, dict):
                try:
                    salt = bytes.fromhex(str(record.get("salt") or ""))
                    iterations = int(record.get("iterations") or PASSWORD_ITERATIONS)
                    digest = _hash_password(password, salt, iterations)
                    valid = hmac.compare_digest(
                        digest, str(record.get("hash") or "")
                    )
                except (ValueError, TypeError):
                    valid = False

            if not valid:
                return fail("bad_credentials", "学号或密码不正确。", 401)

            with self._accounts_lock:
                data = self._load_accounts()
                record = self._resolve_account(data, student_id)
                if not isinstance(record, dict):
                    return fail("bad_credentials", "学号或密码不正确。", 401)
                record["last_login"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                try:
                    self._save_accounts(data)
                except Exception:
                    # 账号文件写入失败不阻断本次登录；原文件保持不变。
                    logger.warning("账号最后登录时间写入失败：%s", student_id)

            with self._lock:
                self._login_attempts.pop(key, None)

            identity = _account_identity(record)
            session["identity"] = identity
            session["gate"] = True
            return jsonify({"ok": True, "identity": identity})

        @app.post("/api/logout")
        def logout():
            session.pop("identity", None)
            return jsonify({"ok": True})

        @app.get("/api/my/submissions")
        def my_submissions():
            if not self._token_ok():
                return fail("bad_token", "访问口令不正确，请向老师重新获取链接。", 403)
            identity = current_identity()
            if identity is None:
                return fail("identity_required", "请先登录提交端。", 401)
            sid = _normalize_student_id(identity.get("student_id") or "")
            if not sid:
                return jsonify({"ok": True, "items": []})
            rows = []
            seen: set[str] = set()
            for record in self._submissions():
                if _normalize_student_id(record.get("student_id") or "") != sid:
                    continue
                submit_id = str(record.get("submit_id") or "")
                if submit_id and submit_id in seen:
                    continue
                if submit_id:
                    seen.add(submit_id)
                files = record.get("files") if isinstance(record.get("files"), list) else []
                total_size = 0
                for item in files:
                    if isinstance(item, dict):
                        try:
                            total_size += int(item.get("size") or 0)
                        except (TypeError, ValueError):
                            pass
                rows.append(
                    {
                        "submit_id": submit_id,
                        "created_at": str(record.get("created_at") or ""),
                        "file_count": int(record.get("file_count") or len(files)),
                        "total_size": total_size,
                        "size_text": _fmt_size(total_size),
                        "replaced": bool(record.get("replaced")),
                    }
                )
            rows.sort(key=lambda item: item["created_at"], reverse=True)
            for index, row in enumerate(rows):
                if index > 0:
                    row["status"] = "old"
                    row["status_label"] = "被覆盖的旧版本"
                elif row["replaced"]:
                    row["status"] = "covered"
                    row["status_label"] = "已覆盖上次"
                else:
                    row["status"] = "received"
                    row["status_label"] = "已收到"
            return jsonify({"ok": True, "items": rows})

        @app.get("/api/my/grade")
        def my_grade():
            if not self._token_ok():
                return fail("bad_token", "访问口令不正确，请向老师重新获取链接。", 403)
            identity = current_identity()
            if identity is None:
                return fail("identity_required", "请先登录提交端。", 401)
            if self.workspace is None:
                return jsonify({"ok": True, "published": False})
            student_id = _normalize_student_id(identity.get("student_id") or "")
            hidden = load_student_record(
                self.workspace, student_id, include_hidden=True
            )
            if hidden is not None and not hidden.get("visible", True):
                return jsonify(
                    {
                        "ok": True,
                        "published": False,
                        "state": "retracted",
                        "message": "老师暂未公开成绩。",
                    }
                )
            record = load_published_grade(self.workspace, student_id)
            if record is None:
                return jsonify(
                    {
                        "ok": True,
                        "published": False,
                        "state": "unpublished",
                        "message": "老师尚未下发本次成绩。",
                    }
                )
            report_url = ""
            if record.get("report_file") and resolve_report_path(
                self.workspace, str(record.get("report_file") or "")
            ):
                report_url = "/api/my/report.png"
            return jsonify(
                {
                    "ok": True,
                    "published": True,
                    "state": "published",
                    "title": str(record.get("title") or "本次批改"),
                    "score": record.get("score"),
                    "level": str(record.get("level") or ""),
                    "comment": str(record.get("comment") or ""),
                    "details": [
                        item
                        for item in (record.get("details") or [])
                        if isinstance(item, dict)
                    ],
                    "published_at": str(record.get("published_at") or ""),
                    "revision": int(record.get("source_revision") or 0),
                    "report_url": report_url,
                }
            )

        @app.get("/api/my/report.png")
        def my_report():
            if not self._token_ok():
                return fail("bad_token", "访问口令不正确，请向老师重新获取链接。", 403)
            identity = current_identity()
            if identity is None:
                return fail("identity_required", "请先登录提交端。", 401)
            if self.workspace is None:
                return fail("report_not_found", "成绩报告单暂不可用。", 404)
            student_id = _normalize_student_id(identity.get("student_id") or "")
            record = load_published_grade(self.workspace, student_id)
            if record is None:
                return fail("report_not_found", "成绩报告单暂不可用。", 404)
            path = resolve_report_path(
                self.workspace,
                str(record.get("report_file") or ""),
            )
            if path is None:
                return fail("report_not_found", "成绩报告单暂不可用。", 404)
            response = send_file(path, mimetype="image/png")
            response.headers["Cache-Control"] = "no-store"
            return response

        @app.post("/api/submit")
        def submit():
            ip = request.remote_addr or "-"
            if not self._rate_allowed(ip):
                return fail("rate_limited", "提交太频繁，请一分钟后再试。", 429)
            if not self._token_ok():
                return fail("bad_token", "访问口令不正确，请向老师重新获取链接。", 403)

            identity = current_identity()
            if identity is None:
                return fail("identity_required", "请先登录提交端。", 401)
            name = str(identity.get("name") or "")
            student_id = str(identity.get("student_id") or "")
            student_class = str(identity.get("class") or "")
            major = str(identity.get("major") or "")

            request_id = re.sub(
                r"[^A-Za-z0-9_-]", "",
                _clean_text(request.form.get("request_id"), 64),
            ) or secrets.token_hex(8)
            existing = self._find_by_request_id(request_id)
            if existing is not None:
                return jsonify(
                    {
                        "ok": True,
                        "submit_id": existing.get("submit_id", ""),
                        "student_dir": existing.get("dir", ""),
                        "file_count": int(existing.get("file_count") or 0),
                        "replaced": bool(existing.get("replaced")),
                        "duplicate": True,
                    }
                )

            uploads = [
                item
                for item in request.files.getlist("files")
                if item is not None and item.filename
            ]
            if not uploads:
                return fail("no_files", "请至少选择一个文件。")
            if len(uploads) > MAX_FILES:
                return fail("too_many_files", f"一次最多上传 {MAX_FILES} 个文件。")

            payloads: list[tuple[str, bytes]] = []
            total = 0
            for item in uploads:
                filename = Path(item.filename or "").name
                suffix = Path(filename).suffix.lower()
                try:
                    _safe_filename(filename)
                except ValueError:
                    return fail("bad_file_name", "文件名不合法，请重命名后再传。")
                if suffix not in ALLOWED_EXT:
                    allowed = "、".join(sorted(ALLOWED_EXT))
                    return fail("bad_type", f"不支持这种文件类型，请上传：{allowed}。")
                payload = item.read()
                if len(payload) == 0:
                    return fail("empty_file", f"「{filename}」是空文件。")
                if len(payload) > MAX_FILE_BYTES:
                    return fail("file_too_large", f"「{filename}」超过 80MB。")
                total += len(payload)
                if total > MAX_TOTAL_BYTES:
                    return fail("total_too_large", "本次上传总大小超过 200MB。")
                payloads.append((filename, payload))

            submit_id = datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + secrets.token_hex(3)
            key, student_dir = self._student_dir(student_id, name)
            temp = None
            try:
                with self._submit_lock:
                    # 并发重试：拿到锁后再查一次，命中直接回上次结果
                    existed = self._find_by_request_id(request_id)
                    if existed is not None:
                        return jsonify(
                            {
                                "ok": True,
                                "submit_id": existed.get("submit_id", ""),
                                "student_dir": existed.get("dir", ""),
                                "file_count": int(existed.get("file_count") or 0),
                                "replaced": bool(existed.get("replaced")),
                                "duplicate": True,
                            }
                        )
                    temp, file_count, file_list = self._store_files(submit_id, payloads)
                    replaced = student_dir.exists()
                    version_dir = self._root / "versions" / submit_id
                    if replaced:
                        version_dir.parent.mkdir(parents=True, exist_ok=True)
                        shutil.move(str(student_dir), str(version_dir))
                    try:
                        shutil.move(str(temp), str(student_dir))
                    except Exception:
                        if replaced and version_dir.exists() and not student_dir.exists():
                            shutil.move(str(version_dir), str(student_dir))
                        raise
                    self._append_manifest(
                        {
                            "submit_id": submit_id,
                            "request_id": request_id,
                            "name": name,
                            "student_id": student_id,
                            "class": student_class,
                            "major": major,
                            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                            "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                            "dir": key,
                            "files": file_list,
                            "file_count": file_count,
                            "ip": ip,
                            "replaced": replaced,
                        }
                    )
            except ValueError as exc:
                return fail("submit_failed", str(exc))
            except Exception:
                logger.exception("保存提交失败")
                return fail("server_error", "保存失败，请稍后重试。", 500)
            finally:
                if temp is not None and temp.exists():
                    shutil.rmtree(temp, ignore_errors=True)
                (self._root / "tmp").mkdir(parents=True, exist_ok=True)

            return jsonify(
                {
                    "ok": True,
                    "submit_id": submit_id,
                    "student_dir": key,
                    "file_count": file_count,
                    "replaced": replaced,
                }
            )

        # ------------------------------------------------------ 分片上传
        def upload_error(code: str, message: str, status: int = 400, extra=None):
            body = {"ok": False, "error": code, "message": message}
            if extra:
                body.update(extra)
            return jsonify(body), status

        def upload_identity_ok(meta: dict, identity: dict) -> bool:
            owner = self._meta_owner(meta)
            current = _normalize_student_id(identity.get("student_id") or "")
            return bool(owner) and owner == current

        @app.post("/api/upload/init")
        def upload_init():
            if not self._token_ok():
                return fail("bad_token", "访问口令不正确，请向老师重新获取链接。", 403)
            identity = current_identity()
            if identity is None:
                return fail("identity_required", "请先登录提交端。", 401)

            payload = request.get_json(silent=True) or {}
            request_id = str(payload.get("request_id") or "").strip()
            if not REQUEST_ID_RE.fullmatch(request_id):
                return upload_error(
                    "invalid_request_id",
                    "request_id 需为 1~32 位字母、数字、下划线或短横线。",
                )
            try:
                files, total = self._validate_upload_files(payload.get("files"))
            except ValueError as exc:
                return upload_error("invalid_files", str(exc))

            student_id = _normalize_student_id(identity.get("student_id") or "")
            self._cleanup_expired_uploads()

            active = self._find_active_upload(student_id, request_id)
            if active is not None:
                upload_id, meta = active
                if not self._same_file_spec(meta, files):
                    return upload_error(
                        "request_mismatch",
                        "同一 request_id 的文件清单与上次不一致，请换一个 request_id。",
                        409,
                    )
                return jsonify(
                    {
                        "ok": True,
                        "upload_id": upload_id,
                        "chunk_size": int(meta.get("chunk_size") or CHUNK_SIZE),
                        "received": self._received_map(upload_id, meta),
                        "expires_in": self._expires_in(meta),
                    }
                )

            done = self._find_done_upload(student_id, request_id)
            if done is not None:
                upload_id, record = done
                if not self._same_file_spec(record, files):
                    return upload_error(
                        "request_mismatch",
                        "同一 request_id 的文件清单与上次不一致，请换一个 request_id。",
                        409,
                    )
                return jsonify(
                    {
                        "ok": True,
                        "upload_id": upload_id,
                        "chunk_size": int(record.get("chunk_size") or CHUNK_SIZE),
                        "received": self._full_received(record),
                        "expires_in": self._expires_in(record),
                    }
                )

            upload_id = secrets.token_hex(16)
            meta = {
                "upload_id": upload_id,
                "request_id": request_id,
                "student_id": student_id,
                "identity": {
                    "name": str(identity.get("name") or ""),
                    "student_id": str(identity.get("student_id") or ""),
                    "class": str(identity.get("class") or ""),
                    "major": str(identity.get("major") or ""),
                },
                "ip": request.remote_addr or "",
                "files": files,
                "chunk_size": CHUNK_SIZE,
                "total_bytes": total,
                "created_at": time.time(),
                "created_at_text": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            }
            self._upload_dir(upload_id).mkdir(parents=True, exist_ok=True)
            self._write_meta(upload_id, meta)
            return jsonify(
                {
                    "ok": True,
                    "upload_id": upload_id,
                    "chunk_size": CHUNK_SIZE,
                    "received": {},
                    "expires_in": UPLOAD_TTL,
                }
            )

        @app.get("/api/upload/status")
        def upload_status():
            identity = current_identity()
            if identity is None:
                return upload_error("identity_required", "请先登录提交端。", 401)
            upload_id = self._valid_upload_id(request.args.get("upload_id"))
            if not upload_id:
                return upload_error("upload_not_found", "上传不存在或已过期。", 404)
            self._cleanup_expired_uploads()

            meta = self._read_meta(upload_id)
            if meta is not None:
                if not upload_identity_ok(meta, identity):
                    return upload_error("forbidden", "无权访问该上传。", 403)
                return jsonify(
                    {
                        "ok": True,
                        "upload_id": upload_id,
                        "chunk_size": int(meta.get("chunk_size") or CHUNK_SIZE),
                        "received": self._received_map(upload_id, meta),
                        "received_bytes": self._received_bytes(upload_id, meta),
                        "total_bytes": int(meta.get("total_bytes") or 0),
                        "expires_in": self._expires_in(meta),
                    }
                )

            record = self._read_done(upload_id)
            if record is not None:
                if _normalize_student_id(record.get("student_id") or "") != _normalize_student_id(
                    identity.get("student_id") or ""
                ):
                    return upload_error("forbidden", "无权访问该上传。", 403)
                total_bytes = int(record.get("total_bytes") or 0)
                return jsonify(
                    {
                        "ok": True,
                        "upload_id": upload_id,
                        "chunk_size": int(record.get("chunk_size") or CHUNK_SIZE),
                        "received": self._full_received(record),
                        "received_bytes": total_bytes,
                        "total_bytes": total_bytes,
                        "expires_in": self._expires_in(record),
                    }
                )
            return upload_error("upload_not_found", "上传不存在或已过期。", 404)

        @app.put("/api/upload/chunk")
        def upload_chunk():
            identity = current_identity()
            if identity is None:
                return upload_error("identity_required", "请先登录提交端。", 401)
            upload_id = self._valid_upload_id(request.args.get("upload_id"))
            if not upload_id:
                return upload_error("upload_not_found", "上传不存在或已过期。", 404)

            meta = self._read_meta(upload_id)
            if meta is None:
                record = self._read_done(upload_id)
                if record is not None:
                    if _normalize_student_id(
                        record.get("student_id") or ""
                    ) != _normalize_student_id(identity.get("student_id") or ""):
                        return upload_error("forbidden", "无权访问该上传。", 403)
                    return upload_error("already_completed", "该上传已完成。", 410)
                return upload_error("upload_not_found", "上传不存在或已过期。", 404)
            if not upload_identity_ok(meta, identity):
                return upload_error("forbidden", "无权访问该上传。", 403)

            try:
                file_index = int(request.args.get("file", ""))
                chunk_index = int(request.args.get("index", ""))
            except (TypeError, ValueError):
                return upload_error("invalid_chunk_index", "file / index 必须是非负整数。")
            files = meta.get("files") or []
            if file_index < 0 or file_index >= len(files):
                return upload_error("invalid_chunk_index", "file 序号超出范围。")
            info = files[file_index]
            if not isinstance(info, dict):
                return upload_error("invalid_chunk_index", "上传元数据损坏。")
            chunks = int(info.get("chunks") or 0)
            if chunk_index < 0 or chunk_index >= chunks:
                return upload_error("invalid_chunk_index", "index 超出该文件的分片数。")

            data = request.get_data(cache=False)
            if len(data) > CHUNK_SIZE:
                return upload_error("chunk_too_large", "分片超过 4MB。", 413)
            expected = self._chunk_length(meta, file_index, chunk_index)
            if len(data) != expected:
                return upload_error(
                    "chunk_size_mismatch",
                    f"分片大小不符，期望 {expected} 字节。",
                )

            with self._upload_lock:
                part = self._upload_dir(upload_id) / str(file_index) / f"{chunk_index}.chunk"
                part.parent.mkdir(parents=True, exist_ok=True)
                temp = part.with_suffix(".tmp")
                temp.write_bytes(data)
                temp.replace(part)
            return jsonify(
                {
                    "ok": True,
                    "received": self._received_map(upload_id, meta).get(str(file_index), []),
                }
            )

        @app.post("/api/upload/complete")
        def upload_complete():
            identity = current_identity()
            if identity is None:
                return upload_error("identity_required", "请先登录提交端。", 401)
            payload = request.get_json(silent=True) or {}
            upload_id = self._valid_upload_id(payload.get("upload_id"))
            if not upload_id:
                return upload_error("upload_not_found", "上传不存在或已过期。", 404)

            record = self._read_done(upload_id)
            if record is not None:
                if _normalize_student_id(record.get("student_id") or "") != _normalize_student_id(
                    identity.get("student_id") or ""
                ):
                    return upload_error("forbidden", "无权访问该上传。", 403)
                return jsonify(record.get("result") or {"ok": True})

            meta = self._read_meta(upload_id)
            if meta is None:
                return upload_error("upload_not_found", "上传不存在或已过期。", 404)
            if not upload_identity_ok(meta, identity):
                return upload_error("forbidden", "无权访问该上传。", 403)

            missing: dict[str, list[int]] = {}
            invalid: dict[str, list[int]] = {}
            for file_index, info in enumerate(meta.get("files") or []):
                if not isinstance(info, dict):
                    continue
                for chunk_index in range(int(info.get("chunks") or 0)):
                    part = (
                        self._upload_dir(upload_id)
                        / str(file_index)
                        / f"{chunk_index}.chunk"
                    )
                    if not part.is_file():
                        missing.setdefault(str(file_index), []).append(chunk_index)
                        continue
                    try:
                        actual = part.stat().st_size
                    except OSError:
                        actual = -1
                    if actual != self._chunk_length(meta, file_index, chunk_index):
                        invalid.setdefault(str(file_index), []).append(chunk_index)
            if missing or invalid:
                extra = {"missing": missing}
                if invalid:
                    extra["invalid"] = invalid
                return upload_error(
                    "incomplete", "分片不完整，请补传后重试。", 400, extra
                )

            with self._upload_lock:
                record = self._read_done(upload_id)
                if record is not None:
                    return jsonify(record.get("result") or {"ok": True})
                fresh = self._read_meta(upload_id)
                if fresh is None:
                    return upload_error("upload_not_found", "上传不存在或已过期。", 404)
                try:
                    result = self._complete_upload(upload_id, fresh)
                except ValueError as exc:
                    return upload_error("assemble_failed", str(exc), 400)
                except Exception:
                    logger.exception("合并分片失败：%s", upload_id)
                    return upload_error("server_error", "保存失败，请稍后重试。", 500)
            return jsonify(result)

        @app.post("/api/upload/abort")
        def upload_abort():
            identity = current_identity()
            if identity is None:
                return upload_error("identity_required", "请先登录提交端。", 401)
            payload = request.get_json(silent=True) or {}
            upload_id = self._valid_upload_id(payload.get("upload_id"))
            if not upload_id:
                return upload_error("upload_not_found", "上传不存在或已过期。", 404)

            record = self._read_done(upload_id)
            if record is not None:
                if _normalize_student_id(record.get("student_id") or "") != _normalize_student_id(
                    identity.get("student_id") or ""
                ):
                    return upload_error("forbidden", "无权访问该上传。", 403)
                return upload_error("already_completed", "该上传已完成，不能取消。", 409)

            meta = self._read_meta(upload_id)
            if meta is None:
                return upload_error("upload_not_found", "上传不存在或已过期。", 404)
            if not upload_identity_ok(meta, identity):
                return upload_error("forbidden", "无权访问该上传。", 403)

            with self._upload_lock:
                shutil.rmtree(self._upload_dir(upload_id), ignore_errors=True)
            return jsonify({"ok": True})

        @app.errorhandler(413)
        def too_large(_error):
            return fail("too_large", "上传内容超过 200MB，请压缩或分批提交。", 413)

        return app


submit_server = SubmitServer()
