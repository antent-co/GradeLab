"""数据模型"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Optional


@dataclass
class Student:
    student_id: str = ""
    name: str = ""
    student_class: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class GradingResult:
    key: str
    student_id: str = ""
    name: str = ""
    score: Optional[float] = None
    level: str = ""
    comment: str = ""
    source: str = ""
    error: str = ""
    details: list = field(default_factory=list)
    student_class: str = ""
    report: dict = field(default_factory=dict)
    status: str = ""
    flags: list = field(default_factory=list)
    risk: dict = field(default_factory=dict)
    session_id: str = ""
    revision: int = 0

    def to_dict(self) -> dict:
        return asdict(self)
