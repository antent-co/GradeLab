"""压缩包读取：自动解压学生提交，加密包从 txt/md 与包名尝试密码。"""
from __future__ import annotations

import re
import tarfile
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

MAX_FILES = 2000
MAX_BYTES = 200 * 1024 * 1024

ARCHIVE_SUFFIXES = (
    ".zip",
    ".rar",
    ".7z",
    ".tar",
    ".tar.gz",
    ".tgz",
    ".tar.bz2",
    ".tar.xz",
)

PASSWORD_RE = re.compile(
    r"(?:密码|口令|解压码|password|passwd|pwd)\s*(?:是|为|[:：=])?\s*([^\s,，;；]{1,64})",
    re.IGNORECASE,
)


@dataclass
class ArchiveResult:
    files: list[Path] = field(default_factory=list)
    error: str = ""
    password: str = ""

    @property
    def ok(self) -> bool:
        return not self.error


def is_archive(path: Path) -> bool:
    return path.name.lower().endswith(ARCHIVE_SUFFIXES)


def display_rel(path: Path, root: Path) -> str:
    """展示路径：隐藏 .smartgrader/unpacked/<压缩包> 这段内部目录。"""
    try:
        rel = path.relative_to(root)
    except ValueError:
        return path.name
    parts = rel.parts
    if len(parts) >= 4 and parts[0] == ".smartgrader" and parts[1] == "unpacked":
        return "/".join(parts[3:])
    return rel.as_posix()


def extract_archive(
    archive_path: Path,
    target: Path,
    extra_dirs: list[Path] | None = None,
) -> ArchiveResult:
    """解压到 target；加密包从包名与 txt/md 中寻找密码，找不到则返回错误。"""
    name = archive_path.name.lower()
    if name.endswith(".zip"):
        return _extract_zip(archive_path, target, extra_dirs or [])
    if name.endswith((".tar", ".tar.gz", ".tgz", ".tar.bz2", ".tar.xz")):
        return _extract_tar(archive_path, target)
    if name.endswith((".rar", ".7z")):
        return ArchiveResult(error="暂不支持 rar/7z 压缩包，请改为 zip")
    return ArchiveResult(error="不支持的压缩格式")


# --------------------------------------------------------------------- zip
def _extract_zip(path: Path, target: Path, extra_dirs: list[Path]) -> ArchiveResult:
    try:
        archive = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError) as exc:
        return ArchiveResult(error=f"压缩包损坏或无法读取：{exc}")

    with archive:
        infos = [info for info in archive.infolist() if not info.is_dir()]
        if not infos:
            return ArchiveResult(error="压缩包里没有文件")

        encrypted = any(info.flag_bits & 0x1 for info in infos)
        candidates: list[str] = []
        if encrypted:
            candidates.extend(_password_candidates(path, extra_dirs))
            # 包内未加密的 txt/md 也可能写着密码
            for info in infos:
                if info.flag_bits & 0x1 or info.file_size > 2_000_000:
                    continue
                if not info.filename.lower().endswith((".txt", ".md")):
                    continue
                try:
                    text = archive.read(info).decode("utf-8", "ignore")
                except Exception:
                    continue
                candidates.extend(_passwords_from_text(text))

        chosen = ""
        chosen_bytes: bytes | None = None
        encrypted_infos = [info for info in infos if info.flag_bits & 0x1]
        if encrypted:
            for value in _dedupe(candidates):
                for encoding in ("utf-8", "gbk"):
                    try:
                        password = value.encode(encoding)
                    except UnicodeEncodeError:
                        continue
                    if _zip_password_ok(archive, encrypted_infos[0], password):
                        chosen = value
                        chosen_bytes = password
                        break
                if chosen:
                    break
            if not chosen:
                return ArchiveResult(
                    error="压缩包已加密，未在 txt/md 文件或压缩包名称中找到可用密码"
                )

        target.mkdir(parents=True, exist_ok=True)
        files: list[Path] = []
        total = 0
        for info in infos:
            parts = _safe_parts(info.filename)
            if not parts:
                continue
            destination = target.joinpath(*parts)
            try:
                resolved = destination.resolve()
                root = target.resolve()
                if resolved != root and root not in resolved.parents:
                    continue
            except OSError:
                continue
            resolved.parent.mkdir(parents=True, exist_ok=True)
            try:
                with archive.open(info, pwd=chosen_bytes) as source, open(resolved, "wb") as out:
                    while True:
                        chunk = source.read(1 << 16)
                        if not chunk:
                            break
                        total += len(chunk)
                        if total > MAX_BYTES:
                            return ArchiveResult(error="压缩包解压后体积过大")
                        out.write(chunk)
            except RuntimeError as exc:
                return ArchiveResult(error=f"解压失败：{exc}")
            except NotImplementedError:
                return ArchiveResult(error="压缩包使用了不受支持的加密 / 压缩方式")
            files.append(resolved)
            if len(files) > MAX_FILES:
                return ArchiveResult(error="压缩包内文件过多")
        if not files:
            return ArchiveResult(error="压缩包里没有可用文件")
        return ArchiveResult(files=files, password=chosen)


def _zip_password_ok(archive: zipfile.ZipFile, info: zipfile.ZipInfo, password: bytes) -> bool:
    try:
        with archive.open(info, pwd=password) as handle:
            handle.read(1)
        return True
    except Exception:
        return False


# --------------------------------------------------------------------- tar
def _extract_tar(path: Path, target: Path) -> ArchiveResult:
    try:
        archive = tarfile.open(path, "r:*")
    except (tarfile.TarError, OSError) as exc:
        return ArchiveResult(error=f"压缩包损坏或无法读取：{exc}")

    files: list[Path] = []
    total = 0
    with archive:
        for member in archive.getmembers():
            if not member.isfile():
                continue
            parts = _safe_parts(member.name)
            if not parts:
                continue
            destination = target.joinpath(*parts)
            try:
                resolved = destination.resolve()
                root = target.resolve()
                if resolved != root and root not in resolved.parents:
                    continue
            except OSError:
                continue
            resolved.parent.mkdir(parents=True, exist_ok=True)
            try:
                source = archive.extractfile(member)
                if source is None:
                    continue
                with source, open(resolved, "wb") as out:
                    while True:
                        chunk = source.read(1 << 16)
                        if not chunk:
                            break
                        total += len(chunk)
                        if total > MAX_BYTES:
                            return ArchiveResult(error="压缩包解压后体积过大")
                        out.write(chunk)
            except (tarfile.TarError, OSError) as exc:
                return ArchiveResult(error=f"解压失败：{exc}")
            files.append(resolved)
            if len(files) > MAX_FILES:
                return ArchiveResult(error="压缩包内文件过多")
    if not files:
        return ArchiveResult(error="压缩包里没有可用文件")
    return ArchiveResult(files=files)


# ----------------------------------------------------------------- helpers
def _safe_parts(name: str) -> list[str]:
    parts = [part for part in name.replace("\\", "/").split("/") if part not in ("", ".")]
    if not parts:
        return []
    if parts[0] == "__MACOSX" or parts[-1] == ".DS_Store":
        return []
    if any(part == ".." or _bad_segment(part) for part in parts):
        return []
    return parts


def _bad_segment(part: str) -> bool:
    if ":" in part:
        return True
    upper = part.upper().split(".")[0]
    return upper in {
        "CON", "PRN", "AUX", "NUL",
        "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8", "COM9",
        "LPT1", "LPT2", "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8", "LPT9",
    }


def _read_text(path: Path) -> str:
    try:
        raw = path.read_bytes()[:200_000]
    except OSError:
        return ""
    for encoding in ("utf-8-sig", "utf-8", "gbk"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "ignore")


def _passwords_from_text(text: str) -> list[str]:
    values: list[str] = []
    cleaned = (text or "").strip()
    if 0 < len(cleaned) <= 64:
        values.append(cleaned)
    for line in re.split(r"[\r\n]+", text or ""):
        line = line.strip()
        if 0 < len(line) <= 64:
            values.append(line)
        for match in PASSWORD_RE.finditer(line):
            values.append(match.group(1).strip())
    return values


def _password_candidates(path: Path, extra_dirs: list[Path]) -> list[str]:
    values: list[str] = [path.stem, path.name]
    for token in re.split(r"[_\-\s（）()]+", path.stem):
        if token:
            values.append(token)
    for match in re.finditer(r"[A-Za-z0-9_\-]{4,64}", path.stem):
        values.append(match.group(0))

    directories: list[Path] = [path.parent]
    for directory in extra_dirs:
        if directory not in directories:
            directories.append(directory)
    for directory in directories:
        try:
            entries = list(directory.iterdir())
        except OSError:
            continue
        for entry in entries:
            if not entry.is_file() or entry.suffix.lower() not in (".txt", ".md"):
                continue
            try:
                if entry.stat().st_size > 2_000_000:
                    continue
            except OSError:
                continue
            values.extend(_passwords_from_text(_read_text(entry)))
    return _dedupe(values)[:60]


def _dedupe(values: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for value in values:
        text = str(value or "").strip()
        if not text or len(text) > 64 or text in seen:
            continue
        seen.add(text)
        out.append(text)
    return out
