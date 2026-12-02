"""局域网批改（Beta）· Flask 版

以本机为主机，把批改能力发布成局域网网页：
- 网页界面与桌面 App 同一套视觉与流程（工作台 / 模板 / 历史项目 / 设置）
- 访客需注册 / 登录，账号数据按用户隔离，互不相通
- 主机可选择共享自己的 API Key（服务端加密保存，不下发浏览器），访客也可用自己的

限制：Beta 功能，仅建议在可信局域网内开启；页面是 HTTP，没有证书。
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import io
import json
import re
import secrets
import shutil
import socket
import sys
import threading
import time
import zipfile
from datetime import datetime
from pathlib import Path

from flask import Flask, jsonify, request, send_file, send_from_directory, session
from werkzeug.serving import make_server

from .config import app_dir
from .excel_service import read_student_list
from .grading_service import grade_project
from .llm_client import LLMError, resolve_api_config
from .template_store import TemplateStore

USERNAME_RE = re.compile(r"^[\w\u4e00-\u9fa5\-]{2,24}$")
MAX_UPLOAD_BYTES = 80 * 1024 * 1024
MAX_UNZIP_BYTES = 300 * 1024 * 1024
MAX_UNZIP_FILES = 2000
RESERVED_NAMES = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}


def _bad_segment(name: str) -> bool:
    """Windows 下不安全的文件名/目录名：盘符、设备名、空名。"""
    if not name or name in (".", ".."):
        return True
    if ":" in name:
        return True
    return name.upper().split(".")[0] in RESERVED_NAMES


GATE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
GATE_LENGTH = 6
GATE_MAX_TRIES = 8
GATE_WINDOW = 60
GATE_MIN_INTERVAL = 10
GATE_MAX_INTERVAL = 9999


def _random_gate() -> str:
    """生成动态访问口令，去掉容易看错的 0/O/1/I。"""
    return "".join(secrets.choice(GATE_ALPHABET) for _ in range(GATE_LENGTH))


def _safe_extract_zip(payload: bytes, target: Path) -> int:
    """安全解压 zip：挡住路径穿越、跳过系统垃圾文件，并限制体积与数量。"""
    root = target.resolve()
    count = 0
    total = 0
    try:
        archive = zipfile.ZipFile(io.BytesIO(payload))
    except zipfile.BadZipFile as exc:
        raise ValueError("压缩包损坏或不是 zip 格式。") from exc

    with archive:
        for info in archive.infolist():
            if info.is_dir():
                continue
            name = info.filename.replace("\\", "/")
            parts = [part for part in name.split("/") if part not in ("", ".")]
            if not parts:
                continue
            if parts[0] == "__MACOSX" or parts[-1] == ".DS_Store":
                continue
            if any(part == ".." for part in parts):
                continue
            # Windows 下 "D:foo" 这类带盘符的段会跳出目标目录，连同设备名一起跳过
            if any(_bad_segment(part) for part in parts):
                continue
            # 符号链接条目只当普通文件写会留下可疑内容，直接跳过
            if (info.external_attr >> 16) & 0o170000 == 0o120000:
                continue
            destination = root.joinpath(*parts)
            try:
                resolved = destination.resolve()
            except OSError:
                continue
            if resolved != root and root not in resolved.parents:
                continue
            resolved.parent.mkdir(parents=True, exist_ok=True)
            # 以实际写入字节计数，避免 zip 头里声明的体积造假（zip 炸弹）
            with archive.open(info) as source, open(resolved, "wb") as output:
                while True:
                    chunk = source.read(1 << 16)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > MAX_UNZIP_BYTES:
                        raise ValueError("压缩包解压后体积过大，请拆分后再传。")
                    output.write(chunk)
            count += 1
            if count > MAX_UNZIP_FILES:
                raise ValueError("压缩包内文件过多，请拆分后再传。")
    if count == 0:
        raise ValueError("压缩包里没有可用文件。")
    return count


def lan_ip() -> str:
    """取本机在局域网中的地址。"""
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.settimeout(0.4)
        sock.connect(("8.8.8.8", 80))
        ip = sock.getsockname()[0]
        sock.close()
        return ip
    except Exception:
        try:
            return socket.gethostbyname(socket.gethostname())
        except Exception:
            return "127.0.0.1"


def _hash_password(password: str, salt: bytes) -> str:
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 200_000).hex()


def _xor_stream(data: bytes, key: bytes, nonce: bytes) -> bytes:
    out = bytearray()
    counter = 0
    while len(out) < len(data):
        block = hmac.new(key, nonce + counter.to_bytes(4, "big"), hashlib.sha256).digest()
        out.extend(block)
        counter += 1
    return bytes(a ^ b for a, b in zip(data, out))


def _web_dir() -> Path:
    here = Path(__file__).resolve().parent / "web"
    if here.is_dir():
        return here
    base = Path(getattr(sys, "_MEIPASS", here))
    for candidate in (base / "web", base / "app" / "web"):
        if candidate.is_dir():
            return candidate
    return here


class LanServer:
    def __init__(self) -> None:
        self.config = None
        self.httpd = None
        self.thread: threading.Thread | None = None
        self.port = 0
        self.jobs: dict[str, dict] = {}
        self.gate_static = ""
        self.gate_interval = 60
        self.gate_secret = b""
        self._gate_tries: dict[str, list[float]] = {}
        self._login_tries: dict[str, list[float]] = {}
        self._lock = threading.Lock()
        self._root = app_dir() / "lan"
        self._root.mkdir(parents=True, exist_ok=True)
        self.flask_app: Flask | None = None

    # ------------------------------------------------------------ 生命周期
    @property
    def running(self) -> bool:
        return self.httpd is not None

    def address(self) -> str:
        if not self.running:
            return ""
        return f"http://{lan_ip()}:{self.port}/"

    def start(self, config, port: int | None = None) -> str:
        if self.running:
            return self.address()
        self.config = config
        self.port = int(port or config.get("lan.port", 8765) or 8765)
        self._prepare_gate()
        self.flask_app = self._build_app()
        self.httpd = make_server("0.0.0.0", self.port, self.flask_app, threaded=True)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        return self.address()

    def stop(self) -> None:
        if self.httpd is None:
            return
        try:
            self.httpd.shutdown()
            self.httpd.server_close()
        except Exception:
            pass
        self.httpd = None
        self.thread = None
        self.gate_static = ""
        self.gate_secret = b""
        self._gate_tries.clear()
        self._login_tries.clear()

    # ------------------------------------------------------------ 访问口令
    def gate_enabled(self) -> bool:
        return bool(self.config.get("lan.gate", True)) if self.config else True

    def _gate_interval_seconds(self) -> int:
        try:
            value = int(self.config.get("lan.gate_interval", 60) or 60)
        except (TypeError, ValueError):
            value = 60
        return max(GATE_MIN_INTERVAL, min(GATE_MAX_INTERVAL, value))

    def _prepare_gate(self) -> None:
        """静态口令固定不变；动态口令按时间窗口轮换。"""
        self.gate_static = ""
        self.gate_secret = b""
        self.gate_interval = self._gate_interval_seconds()
        if not self.gate_enabled():
            return
        mode = str(self.config.get("lan.gate_mode", "dynamic") or "dynamic")
        static = str(self.config.get("lan.gate_code", "") or "").strip()
        if mode == "static" and static:
            self.gate_static = static
        else:
            self.gate_secret = self._secret()

    def _code_for_window(self, window: int) -> str:
        digest = hmac.new(
            self.gate_secret,
            f"{self.gate_interval}:{window}".encode("utf-8"),
            hashlib.sha256,
        ).digest()
        return "".join(GATE_ALPHABET[value % len(GATE_ALPHABET)] for value in digest[:GATE_LENGTH])

    def current_gate_code(self) -> str:
        if not self.gate_enabled():
            return ""
        if self.gate_static:
            return self.gate_static
        if not self.gate_secret:
            return ""
        window = int(time.time() // self.gate_interval)
        return self._code_for_window(window)

    @property
    def gate_code(self) -> str:
        """兼容设置页读取：始终返回当前有效的口令。"""
        return self.current_gate_code()

    def gate_attempt_allowed(self, ip: str) -> bool:
        """同一 IP 一分钟内最多试 8 次，挡一下暴力猜口令。"""
        now = time.time()
        with self._lock:
            hits = [item for item in self._gate_tries.get(ip, []) if now - item < GATE_WINDOW]
            if len(hits) >= GATE_MAX_TRIES:
                self._gate_tries[ip] = hits
                return False
            hits.append(now)
            self._gate_tries[ip] = hits
            return True

    def login_attempt_allowed(self, ip: str) -> bool:
        """登录 / 注册同样限流：同一 IP 每分钟最多 10 次。"""
        now = time.time()
        with self._lock:
            hits = [item for item in self._login_tries.get(ip, []) if now - item < GATE_WINDOW]
            if len(hits) >= 10:
                self._login_tries[ip] = hits
                return False
            hits.append(now)
            self._login_tries[ip] = hits
            return True

    def verify_gate(self, code: str) -> bool:
        if not self.gate_enabled():
            return True
        text = (code or "").strip().upper()
        if self.gate_static:
            return hmac.compare_digest(text, self.gate_static.strip().upper())
        if not self.gate_secret:
            return False
        window = int(time.time() // self.gate_interval)
        for candidate in (window, window - 1):
            if hmac.compare_digest(text, self._code_for_window(candidate)):
                return True
        return False

    # ------------------------------------------------------------ 用户数据
    def _users_path(self) -> Path:
        return self._root / "users.json"

    def _load_users(self) -> dict:
        try:
            data = json.loads(self._users_path().read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {"users": {}}
        except Exception:
            return {"users": {}}

    def _save_users(self, data: dict) -> None:
        self._users_path().write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    def _secret(self) -> bytes:
        path = self._root / "secret.bin"
        if not path.is_file():
            path.write_bytes(secrets.token_bytes(32))
        return path.read_bytes()

    def encrypt_key(self, text: str) -> str:
        if not text:
            return ""
        nonce = secrets.token_bytes(12)
        mask = _xor_stream(text.encode("utf-8"), self._secret(), nonce)
        return base64.b64encode(nonce + mask).decode("ascii")

    def decrypt_key(self, token: str) -> str:
        if not token:
            return ""
        try:
            raw = base64.b64decode(token.encode("ascii"))
            return _xor_stream(raw[12:], self._secret(), raw[:12]).decode("utf-8")
        except Exception:
            return ""

    def register(self, username: str, password: str) -> None:
        if not USERNAME_RE.match(username or ""):
            raise ValueError("用户名需 2~24 位，支持中英文、数字、下划线和短横线。")
        if len(password or "") < 6:
            raise ValueError("密码至少 6 位。")
        data = self._load_users()
        users = data.setdefault("users", {})
        if username in users:
            raise ValueError("这个用户名已被注册。")
        salt = secrets.token_bytes(16)
        users[username] = {
            "salt": salt.hex(),
            "hash": _hash_password(password, salt),
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "key_mode": "host",
            "key_enc": "",
        }
        self._save_users(data)
        self.user_dir(username)

    def verify(self, username: str, password: str) -> bool:
        record = (self._load_users().get("users") or {}).get(username)
        if not record:
            return False
        salt = bytes.fromhex(record.get("salt", ""))
        return hmac.compare_digest(record.get("hash", ""), _hash_password(password, salt))

    def key_settings(self, username: str) -> dict:
        record = (self._load_users().get("users") or {}).get(username) or {}
        return {
            "mode": str(record.get("key_mode") or "host"),
            "has_key": bool(record.get("key_enc")),
        }

    def save_key(self, username: str, mode: str, key: str) -> None:
        data = self._load_users()
        record = (data.get("users") or {}).get(username)
        if not record:
            raise ValueError("用户不存在。")
        record["key_mode"] = "own" if mode == "own" else "host"
        if mode == "own":
            if not (key or "").strip():
                raise ValueError("请填写自己的 API Key。")
            record["key_enc"] = self.encrypt_key(key.strip())
        self._save_users(data)

    def api_for(self, username: str) -> tuple[str, str, str]:
        mode = self.key_settings(username)
        if mode["mode"] == "own":
            if not mode["has_key"]:
                raise LLMError("请先在设置里填写你自己的 API Key 并保存。")
            record = (self._load_users().get("users") or {}).get(username, {})
            key = self.decrypt_key(record.get("key_enc", ""))
            if not key:
                raise LLMError("保存的 API Key 无法解密，请重新填写。")
            base_url, _, model = resolve_api_config(self.config)
            return base_url, key, model

        if not bool(self.config.get("lan.share_key", True)):
            raise LLMError("主机未共享 API Key，请在设置里改用你自己的 Key。")
        return resolve_api_config(self.config)

    # ------------------------------------------------------------ 文件管理
    def workspace_dir(self, username: str) -> Path:
        """用户的固定工作目录：解压与上传都落在这里，网页端可手动管理。"""
        path = self.user_dir(username) / "workspace"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def _prune_job_dirs(self, workspace: Path) -> None:
        """只保留最近 20 次批改目录，避免无限堆积。"""
        root = workspace / ".jobs"
        try:
            dirs = sorted(
                [item for item in root.iterdir() if item.is_dir()],
                key=lambda item: item.stat().st_mtime,
                reverse=True,
            )
        except OSError:
            return
        for old in dirs[20:]:
            shutil.rmtree(old, ignore_errors=True)

    def _resolve_workspace(self, username: str, rel: str) -> Path:
        """把相对路径解析到工作区内，挡住 ../ 越界。"""
        base = self.workspace_dir(username).resolve()
        text = (rel or "").replace("\\", "/").strip("/")
        target = (base / text).resolve() if text else base
        if target != base and base not in target.parents:
            raise ValueError("路径不合法。")
        return target

    def list_files(self, username: str, rel: str = "") -> dict:
        base = self.workspace_dir(username).resolve()
        target = self._resolve_workspace(username, rel)
        if not target.is_dir():
            raise ValueError("目录不存在。")
        items = []
        for child in sorted(target.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())):
            if child.name.startswith("."):
                continue
            try:
                stat = child.stat()
            except OSError:
                continue
            rel_path = child.relative_to(base).as_posix()
            items.append(
                {
                    "name": child.name,
                    "path": rel_path,
                    "dir": child.is_dir(),
                    "size": 0 if child.is_dir() else stat.st_size,
                    "mtime": datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M"),
                }
            )
        rel_text = "" if target == base else target.relative_to(base).as_posix()
        crumbs = [{"name": "工作区", "path": ""}]
        acc: list[str] = []
        for part in rel_text.split("/") if rel_text else []:
            acc.append(part)
            crumbs.append({"name": part, "path": "/".join(acc)})
        return {"path": rel_text, "crumbs": crumbs, "items": items}

    def save_uploads(
        self, username: str, rel: str, files: list[tuple[str, bytes]]
    ) -> int:
        target = self._resolve_workspace(username, rel)
        if target.exists() and not target.is_dir():
            raise ValueError("目标不是文件夹。")
        target.mkdir(parents=True, exist_ok=True)
        saved = 0
        for filename, payload in files:
            name = Path(filename or "").name
            if _bad_segment(name) or "/" in name or "\\" in name:
                continue
            (target / name).write_bytes(payload)
            saved += 1
        return saved

    def make_dir(self, username: str, rel: str, name: str) -> str:
        name = (name or "").strip()
        if _bad_segment(name) or "/" in name or "\\" in name:
            raise ValueError("文件夹名称不合法。")
        target = self._resolve_workspace(username, rel) / name
        if target.exists():
            raise ValueError("同名文件或文件夹已存在。")
        target.mkdir(parents=True)
        return name

    def delete_entry(self, username: str, rel: str) -> None:
        base = self.workspace_dir(username).resolve()
        target = self._resolve_workspace(username, rel)
        if target == base:
            raise ValueError("不能删除工作区根目录。")
        if target.is_dir():
            shutil.rmtree(target)
        elif target.is_file():
            target.unlink()
        else:
            raise ValueError("文件不存在。")

    # ------------------------------------------------------------ 任务
    def user_dir(self, username: str) -> Path:
        path = self._root / "users" / username
        path.mkdir(parents=True, exist_ok=True)
        return path

    def create_job(
        self,
        username: str,
        prompt: str,
        files: list[tuple[str, bytes]],
        mode: str = "engineering",
        template_prompt: str = "",
        roster_bytes: bytes | None = None,
        roster_name: str = "",
        archive_bytes: bytes | None = None,
    ) -> str:
        job_id = secrets.token_hex(8)
        workspace = self.workspace_dir(username)
        has_upload = bool(files or archive_bytes)
        # 每次批改独立目录，避免上一次的文件重复参与；未上传时沿用文件管理目录
        job_dir = (workspace / ".jobs" / job_id) if has_upload else workspace
        if has_upload:
            job_dir.mkdir(parents=True, exist_ok=True)

        extracted = 0
        if archive_bytes:
            extracted = _safe_extract_zip(archive_bytes, job_dir)

        for filename, payload in files:
            stem = Path(filename).stem or "提交"
            folder = job_dir / stem
            folder.mkdir(parents=True, exist_ok=True)
            (folder / (Path(filename).name or "submission.txt")).write_bytes(payload)

        if not has_upload:
            has_file = any(
                item.is_file()
                and not any(part.startswith(".") for part in item.relative_to(workspace).parts)
                for item in workspace.rglob("*")
            )
            if not has_file:
                raise ValueError("文件管理里还没有可批改的文件，请先上传提交或压缩包。")

        students: list[dict] = []
        if roster_bytes and roster_name:
            roster_path = job_dir / f".roster{Path(roster_name).suffix or '.xlsx'}"
            roster_path.write_bytes(roster_bytes)
            try:
                students = [item.to_dict() for item in read_student_list(roster_path)]
            except Exception:
                students = []

        job = {
            "id": job_id,
            "user": username,
            "status": "running",
            "done": 0,
            "total": len(files) or extracted,
            "message": (
                f"已解压 {extracted} 个文件，正在准备…" if archive_bytes else "正在准备…"
            ),
            "results": [],
            "error": "",
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "prompt": prompt,
            "mode": mode,
        }
        with self._lock:
            self.jobs[job_id] = job
            finished = [
                key
                for key, item in self.jobs.items()
                if item.get("user") == username and item.get("status") != "running"
            ]
            for key in finished[:-30]:
                self.jobs.pop(key, None)
        if has_upload:
            self._prune_job_dirs(workspace)

        threading.Thread(
            target=self._run_job,
            args=(job_id, username, prompt, str(job_dir), mode, template_prompt, students),
            daemon=True,
        ).start()
        return job_id

    def _run_job(
        self,
        job_id: str,
        username: str,
        prompt: str,
        job_dir: str,
        mode: str,
        template_prompt: str,
        students: list[dict],
    ) -> None:
        job = self.jobs.get(job_id)
        if job is None:
            return
        try:
            api = self.api_for(username)
        except LLMError as exc:
            job["status"] = "failed"
            job["error"] = str(exc)
            return

        def progress(done: int, total: int, message: str) -> None:
            job["done"] = done
            job["total"] = max(total, job["total"])
            job["message"] = message

        try:
            result = grade_project(
                workspace=job_dir,
                instruction=prompt,
                students=students,
                api=api,
                generate_sheet=False,
                generate_reports=False,
                generate_summary=False,
                mode="teaching" if mode == "teaching" else "engineering",
                template_prompt=template_prompt,
                risk_ai_review=bool(
                    (self.config or {}).get("grading.risk_ai_review", True)
                ),
                risk_ai_sample=int(
                    (self.config or {}).get("grading.risk_ai_sample", 10) or 0
                ),
                progress=progress,
            )
            records = []
            for item in result.get("results") or []:
                records.append(
                    {
                        "name": item.get("name") or "",
                        "score": item.get("score"),
                        "level": item.get("level") or "",
                        "comment": item.get("comment") or "",
                        "error": item.get("error") or "",
                        "details": item.get("details") or [],
                    }
                )
            job["results"] = records
            job["status"] = "done"
            job["message"] = "批改完成"
            self._append_history(
                username,
                {
                    "time": job["created_at"],
                    "prompt": prompt,
                    "mode": mode,
                    "count": len(records),
                    "average": result.get("average"),
                    "results": records,
                },
            )
        except Exception as exc:
            job["status"] = "failed"
            job["error"] = str(exc)

    # ------------------------------------------------------------ 历史
    def _history_path(self, username: str) -> Path:
        return self.user_dir(username) / "history.json"

    def _append_history(self, username: str, entry: dict) -> None:
        path = self._history_path(username)
        data: list[dict] = []
        try:
            if path.is_file():
                raw = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(raw, list):
                    data = raw
        except Exception:
            data = []
        data.insert(0, entry)
        path.write_text(
            json.dumps(data[:50], ensure_ascii=False, indent=2), encoding="utf-8"
        )

    def history(self, username: str) -> list[dict]:
        try:
            data = json.loads(self._history_path(username).read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except Exception:
            return []

    # ------------------------------------------------------------ Flask
    def _build_app(self) -> Flask:
        web = _web_dir()
        app = Flask(
            "gradelab_lan",
            static_folder=str(web),
            static_url_path="/assets",
        )
        app.secret_key = self._secret()
        app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_BYTES
        app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
        app.config["SESSION_COOKIE_HTTPONLY"] = True

        def current_user() -> str:
            return str(session.get("user") or "")

        def gate_ok() -> bool:
            if not self.gate_enabled():
                return True
            return bool(session.get("gate"))

        @app.before_request
        def require_gate():
            path = request.path or "/"
            if path.startswith("/assets/") or path in ("/", "/api/me", "/api/gate"):
                return None
            if gate_ok():
                return None
            return jsonify({"error": "请先输入访问口令", "gate": True}), 401

        def host_api_ready() -> bool:
            try:
                resolve_api_config(self.config)
                return True
            except Exception:
                return False

        @app.get("/")
        def index():
            return send_from_directory(web, "index.html")

        @app.get("/api/me")
        def me():
            user = current_user()
            if not user:
                return jsonify(
                    {
                        "user": "",
                        "host_api_ready": host_api_ready(),
                        "gate_required": self.gate_enabled(),
                        "gate_ok": gate_ok(),
                    }
                )
            settings = self.key_settings(user)
            return jsonify(
                {
                    "user": user,
                    "key_mode": settings["mode"],
                    "has_own_key": settings["has_key"],
                    "share_key": bool(self.config.get("lan.share_key", True)),
                    "host_api_ready": host_api_ready(),
                    "gate_required": self.gate_enabled(),
                    "gate_ok": gate_ok(),
                }
            )

        @app.post("/api/gate")
        def gate():
            if not self.gate_enabled():
                session["gate"] = True
                return jsonify({"ok": True})
            ip = request.remote_addr or "-"
            if not self.gate_attempt_allowed(ip):
                return jsonify({"error": "尝试次数过多，请一分钟后再试"}), 429
            payload = request.get_json(silent=True) or {}
            if not self.verify_gate(str(payload.get("code") or "")):
                return jsonify({"error": "访问口令不正确"}), 400
            session["gate"] = True
            return jsonify({"ok": True})

        @app.post("/api/register")
        def register():
            ip = request.remote_addr or "-"
            if not self.login_attempt_allowed(ip):
                return jsonify({"error": "尝试次数过多，请一分钟后再试"}), 429
            payload = request.get_json(silent=True) or {}
            username = str(payload.get("username") or "").strip()
            password = str(payload.get("password") or "")
            try:
                self.register(username, password)
            except ValueError as exc:
                return jsonify({"error": str(exc)}), 400
            session["user"] = username
            return jsonify({"ok": True, "user": username})

        @app.post("/api/login")
        def login():
            ip = request.remote_addr or "-"
            if not self.login_attempt_allowed(ip):
                return jsonify({"error": "尝试次数过多，请一分钟后再试"}), 429
            payload = request.get_json(silent=True) or {}
            username = str(payload.get("username") or "").strip()
            password = str(payload.get("password") or "")
            if not self.verify(username, password):
                return jsonify({"error": "用户名或密码不正确。"}), 400
            session["user"] = username
            return jsonify({"ok": True, "user": username})

        @app.post("/api/logout")
        def logout():
            session.clear()
            return jsonify({"ok": True})

        @app.post("/api/key")
        def save_key():
            user = current_user()
            if not user:
                return jsonify({"error": "请先登录"}), 401
            payload = request.get_json(silent=True) or {}
            try:
                self.save_key(user, str(payload.get("mode") or "host"), str(payload.get("key") or ""))
            except ValueError as exc:
                return jsonify({"error": str(exc)}), 400
            return jsonify({"ok": True})

        @app.get("/api/templates")
        def templates():
            if not current_user():
                return jsonify({"error": "请先登录"}), 401
            store = TemplateStore()
            items = []
            for item in store.list():
                items.append(
                    {
                        "id": item.get("id"),
                        "name": item.get("name"),
                        "mode": item.get("mode"),
                        "summary": item.get("summary") or "",
                        "has_preview": store.preview_path(item) is not None,
                    }
                )
            return jsonify({"items": items})

        @app.get("/api/template-preview/<template_id>")
        def template_preview(template_id: str):
            if not current_user():
                return jsonify({"error": "请先登录"}), 401
            store = TemplateStore()
            template = store.load(template_id)
            path = store.preview_path(template) if template else None
            if path is None:
                return jsonify({"error": "没有预览图"}), 404
            return send_file(str(path), mimetype="image/png")

        @app.get("/api/files")
        def files_list():
            user = current_user()
            if not user:
                return jsonify({"error": "请先登录"}), 401
            try:
                return jsonify(self.list_files(user, request.args.get("path") or ""))
            except ValueError as exc:
                return jsonify({"error": str(exc)}), 400

        @app.post("/api/files/upload")
        def files_upload():
            user = current_user()
            if not user:
                return jsonify({"error": "请先登录"}), 401
            uploads = request.files.getlist("files")
            payload: list[tuple[str, bytes]] = []
            for item in uploads:
                name = Path(item.filename or "").name
                if name:
                    payload.append((name, item.read()))
            if not payload:
                return jsonify({"error": "没有收到文件"}), 400
            try:
                saved = self.save_uploads(user, request.form.get("path") or "", payload)
            except ValueError as exc:
                return jsonify({"error": str(exc)}), 400
            return jsonify({"ok": True, "count": saved})

        @app.post("/api/files/mkdir")
        def files_mkdir():
            user = current_user()
            if not user:
                return jsonify({"error": "请先登录"}), 401
            body = request.get_json(silent=True) or {}
            try:
                name = self.make_dir(
                    user, str(body.get("path") or ""), str(body.get("name") or "")
                )
            except ValueError as exc:
                return jsonify({"error": str(exc)}), 400
            return jsonify({"ok": True, "name": name})

        @app.post("/api/files/delete")
        def files_delete():
            user = current_user()
            if not user:
                return jsonify({"error": "请先登录"}), 401
            body = request.get_json(silent=True) or {}
            try:
                self.delete_entry(user, str(body.get("path") or ""))
            except ValueError as exc:
                return jsonify({"error": str(exc)}), 400
            return jsonify({"ok": True})

        @app.post("/api/grade")
        def grade():
            user = current_user()
            if not user:
                return jsonify({"error": "请先登录"}), 401
            prompt = (request.form.get("prompt") or "").strip()
            if not prompt:
                return jsonify({"error": "请填写批改要求"}), 400

            uploads = request.files.getlist("files")
            archive_file = request.files.get("archive")
            archive_bytes = (
                archive_file.read()
                if archive_file is not None and archive_file.filename
                else None
            )
            files: list[tuple[str, bytes]] = []
            for item in uploads:
                filename = Path(item.filename or "").name
                if not filename:
                    continue
                files.append((filename, item.read()))

            mode = "teaching" if request.form.get("mode") == "teaching" else "engineering"

            template_prompt = ""
            template_id = (request.form.get("template_id") or "").strip()
            if template_id:
                template = TemplateStore().load(template_id)
                if template:
                    template_prompt = str(template.get("prompt") or "")

            roster_file = request.files.get("roster")
            roster_bytes = roster_file.read() if roster_file and roster_file.filename else None
            roster_name = roster_file.filename if roster_file else ""

            try:
                job_id = self.create_job(
                    user,
                    prompt,
                    files,
                    mode=mode,
                    template_prompt=template_prompt,
                    roster_bytes=roster_bytes,
                    roster_name=roster_name or "",
                    archive_bytes=archive_bytes,
                )
            except ValueError as exc:
                return jsonify({"error": str(exc)}), 400
            return jsonify({"ok": True, "job": job_id})

        @app.get("/api/job/<job_id>")
        def job(job_id: str):
            user = current_user()
            if not user:
                return jsonify({"error": "请先登录"}), 401
            item = self.jobs.get(job_id)
            if not item or item.get("user") != user:
                return jsonify({"error": "任务不存在"}), 404
            return jsonify(
                {
                    "status": item["status"],
                    "done": item["done"],
                    "total": item["total"],
                    "message": item["message"],
                    "results": item["results"],
                    "error": item["error"],
                }
            )

        @app.get("/api/history")
        def history():
            user = current_user()
            if not user:
                return jsonify({"error": "请先登录"}), 401
            return jsonify({"items": self.history(user)})

        @app.errorhandler(413)
        def too_large(_error):
            return jsonify({"error": "上传内容过大，请分批提交。"}), 413

        return app


lan_server = LanServer()
