"""历史项目存储"""
from __future__ import annotations

import json
from pathlib import Path

from .config import app_dir


class ProjectStore:
    def __init__(self, path: Path | None = None) -> None:
        self.path = Path(path) if path else (app_dir() / "projects.json")
        self._items: list[dict] = []
        self.load()

    def load(self) -> None:
        try:
            if self.path.is_file():
                data = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(data, list):
                    self._items = [x for x in data if isinstance(x, dict)]
        except Exception:
            self._items = []

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            json.dumps(self._items, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    def all(self) -> list[dict]:
        return list(self._items)

    def add(self, record: dict) -> None:
        self._items.insert(0, record)
        self.save()

    def update(self, record: dict) -> None:
        """按 id 更新已有记录，用于导出后回填文件路径。"""
        target = str(record.get("id", ""))
        for index, item in enumerate(self._items):
            if str(item.get("id", "")) == target:
                self._items[index] = record
                self.save()
                return
        self.add(record)

    def delete(self, project_id: str) -> None:
        self._items = [r for r in self._items if r.get("id") != project_id]
        self.save()
