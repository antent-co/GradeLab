"""离线 OCR：RapidOCR（rapidocr_onnxruntime），懒加载与本地缓存。"""
from __future__ import annotations

import hashlib
import importlib.util
import threading
from pathlib import Path

from .config import app_dir

MAX_IMAGE_BYTES = 30 * 1024 * 1024
MAX_IMAGE_SIDE = 2000
MIN_SCORE = 0.35
CACHE_LIMIT = 300

_engine = None
_engine_error = ""
_engine_lock = threading.Lock()
_infer_lock = threading.Lock()


class OCRUnavailable(Exception):
    pass


class OCRError(Exception):
    pass


def ocr_available() -> bool:
    return importlib.util.find_spec("rapidocr_onnxruntime") is not None


def ocr_status() -> tuple[bool, str]:
    if not ocr_available():
        return False, "未安装 RapidOCR 组件"
    if _engine_error:
        return False, _engine_error
    return True, "RapidOCR 离线可用"


def _load_engine():
    global _engine, _engine_error
    if _engine is not None:
        return _engine
    with _engine_lock:
        if _engine is not None:
            return _engine
        try:
            from rapidocr_onnxruntime import RapidOCR
        except Exception as exc:
            _engine_error = f"OCR 组件不可用：{exc}"
            raise OCRUnavailable(_engine_error) from exc
        try:
            _engine = RapidOCR()
        except Exception as exc:
            _engine_error = f"OCR 初始化失败：{exc}"
            raise OCRUnavailable(_engine_error) from exc
        _engine_error = ""
        return _engine


def _cache_dir() -> Path:
    path = app_dir() / "ocr_cache"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _cache_path(path: Path) -> Path:
    stat = path.stat()
    raw = f"{path.resolve()}|{stat.st_mtime_ns}|{stat.st_size}|v1"
    digest = hashlib.sha1(raw.encode("utf-8", "ignore")).hexdigest()
    return _cache_dir() / f"{digest}.txt"


def _prune_cache() -> None:
    try:
        files = sorted(_cache_dir().glob("*.txt"), key=lambda p: p.stat().st_mtime)
        if len(files) <= CACHE_LIMIT:
            return
        for old in files[: len(files) - CACHE_LIMIT]:
            old.unlink(missing_ok=True)
    except OSError:
        return


def _read_image(path: Path):
    import cv2
    import numpy as np

    data = np.fromfile(str(path), dtype=np.uint8)
    image = cv2.imdecode(data, cv2.IMREAD_COLOR)
    if image is None:
        raise OCRError("无法读取图片，可能是格式损坏或不受支持")
    height, width = image.shape[:2]
    longest = max(height, width)
    if longest > MAX_IMAGE_SIDE:
        scale = MAX_IMAGE_SIDE / longest
        image = cv2.resize(
            image,
            (max(1, int(width * scale)), max(1, int(height * scale))),
            interpolation=cv2.INTER_AREA,
        )
    return image


def _parse_output(output) -> str:
    if isinstance(output, tuple):
        output = output[0]
    if not output:
        return ""
    lines: list[str] = []
    for row in output:
        if not isinstance(row, (list, tuple)) or len(row) < 3:
            continue
        text = str(row[1] or "").strip()
        try:
            score = float(row[2])
        except (TypeError, ValueError):
            score = 0.0
        if text and score >= MIN_SCORE:
            lines.append(text)
    return "\n".join(lines)


def extract_image_text(path: str | Path, use_cache: bool = True) -> str:
    image_path = Path(path)
    if not image_path.is_file():
        raise OCRError(f"图片不存在：{image_path.name}")
    if image_path.stat().st_size > MAX_IMAGE_BYTES:
        raise OCRError("图片超过 30MB，已跳过 OCR")

    cache_file = None
    if use_cache:
        try:
            cache_file = _cache_path(image_path)
            if cache_file.is_file():
                return cache_file.read_text(encoding="utf-8")
        except OSError:
            cache_file = None

    engine = _load_engine()
    image = _read_image(image_path)
    with _infer_lock:
        try:
            output = engine(image)
        except Exception as exc:
            raise OCRError(f"OCR 识别失败：{exc}") from exc
    text = _parse_output(output)

    if cache_file is not None:
        try:
            cache_file.write_text(text, encoding="utf-8")
            _prune_cache()
        except OSError:
            pass
    return text
