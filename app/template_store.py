"""模板存储：%APPDATA%/SmartGrader/templates

一个模板 = 一份 JSON（名称、模式、表格字段、生成好的批改要求）+ 一张预览 PNG。
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

from .config import app_dir

TEMPLATE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


class TemplateStore:
    def __init__(self, root: Path | None = None) -> None:
        self.root = Path(root) if root else (app_dir() / "templates")
        self.root.mkdir(parents=True, exist_ok=True)

    # ---------------------------------------------------------------- 查询
    def list(self) -> list[dict]:
        items: list[dict] = []
        for path in sorted(self.root.glob("*.json")):
            data = self._read(path)
            if data and data.get("id"):
                items.append(data)
        items.sort(key=lambda item: str(item.get("created_at", "")), reverse=True)
        return items

    def load(self, template_id: str) -> dict | None:
        if not template_id or not TEMPLATE_ID_RE.fullmatch(template_id):
            return None
        path = self.root / f"{template_id}.json"
        return self._read(path) if path.is_file() else None

    def preview_path(self, template: dict) -> Path | None:
        name = Path(str(template.get("preview") or "")).name
        if not name:
            return None
        path = (self.root / name).resolve()
        root = self.root.resolve()
        if root not in path.parents:
            return None
        return path if path.is_file() else None

    # ---------------------------------------------------------------- 写入
    def save(self, template: dict, preview=None) -> dict:
        data = dict(template)
        if not data.get("id"):
            data["id"] = self._unique_id()
        data.setdefault("created_at", time.strftime("%Y-%m-%d %H:%M"))

        if preview is not None:
            name = f"{data['id']}.png"
            preview.save(str(self.root / name), "PNG")
            data["preview"] = name

        (self.root / f"{data['id']}.json").write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return data

    def delete(self, template_id: str) -> None:
        if not TEMPLATE_ID_RE.fullmatch(template_id or ""):
            return
        data = self.load(template_id)
        (self.root / f"{template_id}.json").unlink(missing_ok=True)
        if data:
            preview = self.preview_path(data)
            if preview is not None:
                preview.unlink(missing_ok=True)

    def import_file(self, path: str) -> dict:
        """导入外部模板 JSON：复制内容并重新分配 id。"""
        source = Path(path)
        data = json.loads(source.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("模板文件格式不正确")
        data.pop("id", None)
        data["id"] = self._unique_id()
        data["created_at"] = time.strftime("%Y-%m-%d %H:%M")
        data["imported_from"] = source.name
        (self.root / f"{data['id']}.json").write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return data

    # ---------------------------------------------------------------- 内部
    def _read(self, path: Path) -> dict | None:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else None
        except Exception:
            return None

    def _unique_id(self) -> str:
        base = time.strftime("%Y%m%d_%H%M%S")
        candidate = base
        index = 2
        while (self.root / f"{candidate}.json").exists():
            candidate = f"{base}_{index}"
            index += 1
        return candidate
