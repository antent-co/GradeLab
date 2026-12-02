"""应用配置：读写 JSON，支持点号路径访问。"""
from __future__ import annotations

import copy
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

APP_NAME = "GradeLab"
APP_ID = "SmartGrader"
APP_VERSION = "1.0.2"

DEFAULT_DEEPSEEK_BASE = "https://api.deepseek.com"
DEFAULT_DEEPSEEK_MODEL = "deepseek-flash"
LEGACY_MODELS = {"deepseek-chat", "deepseek-reasoner", "deepseek-coder"}

DEFAULTS: dict[str, Any] = {
    "api": {
        "provider": "deepseek",  # deepseek | custom
        "deepseek_api_key": "",
        "deepseek_base_url": DEFAULT_DEEPSEEK_BASE,
        "deepseek_model": DEFAULT_DEEPSEEK_MODEL,
        "custom_api_key": "",
        "custom_base_url": "",
        "custom_model": "",
    },
    "theme": {
        "mode": "system",  # dark | light | system
        "font_size": 14,
        "ui_scale": 100,
        "font_color": "",
        "background_color": "",
        "background_image": "",
    },
    "app": {
        "last_workspace": "",
        "template_path": "",
        "grade_template_id": "",
        "report_background": "",
        "rubric_path": "",
        "report_template_h5": "",
        "mode": "engineering",
        "exam_path": "",
        "answer_path": "",
    },
    "grading": {
        "risk_ai_review": True,
        "risk_ai_sample": 10,
    },
    "lan": {
        "enabled": False,
        "port": 8765,
        "share_key": True,
        "gate": True,  # 是否要求输入访问口令
        "gate_mode": "dynamic",  # dynamic（定时轮换）| static（固定口令）
        "gate_code": "",
        "gate_interval": 60,  # 动态口令轮换秒数，10~9999
        "submit_port": 8766,  # 局域网工作区提交页端口
        "submit_gate": True,  # 提交页是否要求口令
    },
}


_resolved_dir: Path | None = None


def _writable(path: Path) -> bool:
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / ".write-test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return True
    except OSError:
        return False


def app_dir() -> Path:
    """配置目录：优先 %APPDATA%/SmartGrader，被安全软件拦截时回退到程序目录。"""
    global _resolved_dir
    if _resolved_dir is not None:
        return _resolved_dir

    preferred: Path | None = None
    candidates: list[Path] = []
    env_dir = str(os.environ.get("GRADELAB_DATA_DIR", "") or "").strip()
    if env_dir:
        candidates.append(Path(env_dir))

    appdata = os.environ.get("APPDATA")
    if appdata:
        preferred = Path(appdata) / APP_ID
        candidates.append(preferred)

    if getattr(sys, "frozen", False):
        candidates.append(Path(sys.executable).resolve().parent / "data")
    else:
        candidates.append(Path(__file__).resolve().parent.parent / "data")
    candidates.append(Path.home() / f".{APP_ID.lower()}")
    candidates.append(Path(tempfile.gettempdir()) / APP_ID)

    for path in candidates:
        if not _writable(path):
            continue
        if (
            preferred is not None
            and path != preferred
            and (preferred / "config.json").is_file()
            and not (path / "config.json").exists()
        ):
            try:
                shutil.copy2(preferred / "config.json", path / "config.json")
            except OSError:
                pass
        _resolved_dir = path
        return path

    # 所有位置都不可写时返回最后一个候选，让上层给出明确错误
    _resolved_dir = candidates[-1]
    return _resolved_dir


def _merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = value
    return out


class Config:
    def __init__(self, path: Path | None = None) -> None:
        self.path = Path(path) if path else (app_dir() / "config.json")
        self.data: dict[str, Any] = copy.deepcopy(DEFAULTS)
        self.load()

    def load(self) -> None:
        try:
            if self.path.is_file():
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    self.data = _merge(DEFAULTS, raw)
        except Exception:
            self.data = copy.deepcopy(DEFAULTS)

        # 旧模型名已下线，自动迁移到当前可用模型
        api = self.data.get("api")
        if isinstance(api, dict):
            model = str(api.get("deepseek_model", "") or "")
            if not model or model in LEGACY_MODELS:
                api["deepseek_model"] = DEFAULT_DEEPSEEK_MODEL
            base = str(api.get("deepseek_base_url", "") or "").rstrip("/")
            if base.endswith("/v1"):
                api["deepseek_base_url"] = base[: -len("/v1")]

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    def get(self, dotted: str, default: Any = None) -> Any:
        node: Any = self.data
        for part in dotted.split("."):
            if not isinstance(node, dict) or part not in node:
                return default
            node = node[part]
        return node

    def set(self, dotted: str, value: Any) -> None:
        parts = dotted.split(".")
        node = self.data
        for part in parts[:-1]:
            nxt = node.get(part)
            if not isinstance(nxt, dict):
                nxt = {}
                node[part] = nxt
            node = nxt
        node[parts[-1]] = value

    def reset(self) -> None:
        self.data = copy.deepcopy(DEFAULTS)
        self.save()
