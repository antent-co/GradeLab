"""本地代码相似度：标识符归一化 token → 5-gram shingle → Jaccard + 函数覆盖。

只比较代码文件；不读取文档、图片、二进制。产品 v1 只比当前工作区学生之间的
两两关系；`reference` 参数保留给后续参考项目库，不在批改主流程中启用。
"""
from __future__ import annotations

import ast
import collections
import io
import math
import re
import tokenize
from dataclasses import dataclass, field
from pathlib import Path

from .submission_types import CODE_EXT

SHINGLE_SIZE = 5
MIN_TOKENS = 40
MIN_FUNCTION_SHINGLES = 6
MIN_FUNCTION_SIMILARITY = 0.75
MIN_REFERENCE_SIMILARITY = 0.58
DEFAULT_THRESHOLD = 0.80
# 部分抄袭通道：整份 Jaccard 会漏掉局部复制，函数级命中达到门槛也展示。
MIN_PARTIAL_FUNCTION_HITS = 3
MIN_PARTIAL_FUNCTION_COVERAGE = 0.30
MAX_FILE_BYTES = 300_000
MAX_TOTAL_BYTES = 1_200_000

# 各语言共享的关键字；关键字保留，其余标识符统一为 ID，避免改名绕过。
KEYWORDS = set(
    """
    False None True and as assert async await break case class continue def del elif
    else except finally for from global if import in is lambda nonlocal not or pass
    raise return try while with yield abstract boolean break byte case catch char
    const continue default do double else enum extends final finally float for goto
    if implements import instanceof int interface long native new package private
    protected public return short static strictfp super switch synchronized this throw
    throws transient try void volatile while true false null var let function const
    export default typeof instanceof delete in of new this super async await yield
    struct typedef sizeof unsigned signed union extern register auto
    """.split()
)

_IDENT_RE = re.compile(r"[A-Za-z_$][A-Za-z0-9_$]*")
_NUMBER_RE = re.compile(r"(?:0[xX][0-9A-Fa-f]+|\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)")
_TWO_OPS = {
    "==", "!=", "<=", ">=", "&&", "||", "++", "--", "+=", "-=", "*=", "/=",
    "%=", "=>", "->", "::", "**", "//", "<<", ">>",
}

_METHOD_RE = re.compile(
    r"(?m)^[ \t]*(?:(?:public|private|protected|static|final|synchronized|native|"
    r"abstract|default)\s+)*"
    r"(?:[A-Za-z_$][\w$<>\[\].,? ]*)\s+"
    r"([A-Za-z_$][\w$]*)\s*\([^;{}]*\)\s*\{"
)


@dataclass
class Token:
    value: str
    line: int


@dataclass
class FunctionBlock:
    name: str
    start_line: int
    end_line: int
    body_start: int = 0
    body_end: int = 0
    shingles: set[tuple[str, ...]] = field(default_factory=set)
    full_shingles: set[tuple[str, ...]] = field(default_factory=set)


@dataclass
class CodeFile:
    rel: str
    suffix: str
    tokens: list[Token]
    shingles: set[tuple[str, ...]]
    functions: list[FunctionBlock]


@dataclass
class SubmissionFingerprint:
    key: str
    files: list[CodeFile] = field(default_factory=list)
    shingles: set[tuple[str, ...]] = field(default_factory=set)
    functions: list[FunctionBlock] = field(default_factory=list)


def _shingles(values: list[str], size: int = SHINGLE_SIZE) -> set[tuple[str, ...]]:
    if len(values) < size:
        return set()
    return {tuple(values[index : index + size]) for index in range(len(values) - size + 1)}


def _jaccard(left: set, right: set) -> float:
    if not left or not right:
        return 0.0
    union = len(left | right)
    return len(left & right) / union if union else 0.0


def is_displayable_match(match: dict, *, threshold: float = DEFAULT_THRESHOLD) -> bool:
    """双通道展示条件：整份相似，或函数级部分抄袭。

    单函数命中、覆盖率低于 30% 仍不展示，避免公共小函数造成误报。
    """
    overall = float(match.get("overall_similarity") or 0.0)
    hits = int(match.get("matched_functions") or 0)
    coverage = float(match.get("coverage") or 0.0)
    return overall >= threshold or (
        hits >= MIN_PARTIAL_FUNCTION_HITS
        and coverage >= MIN_PARTIAL_FUNCTION_COVERAGE
    )


def _shingle_cosine(left: set, right: set) -> float:
    """函数级用 shingle 余弦：对改名/结构差异比 Jaccard 更敏感。"""
    if not left or not right:
        return 0.0
    left_count = collections.Counter(left)
    right_count = collections.Counter(right)
    common = set(left_count) & set(right_count)
    dot = sum(left_count[item] * right_count[item] for item in common)
    left_norm = math.sqrt(sum(value * value for value in left_count.values()))
    right_norm = math.sqrt(sum(value * value for value in right_count.values()))
    if not left_norm or not right_norm:
        return 0.0
    return dot / (left_norm * right_norm)


def _normalize_ident(value: str) -> str:
    return value if value in KEYWORDS else "ID"


def _lex_python(text: str) -> list[Token]:
    tokens: list[Token] = []
    try:
        for item in tokenize.generate_tokens(io.StringIO(text).readline):
            if item.type in {
                tokenize.COMMENT,
                tokenize.NL,
                tokenize.NEWLINE,
                tokenize.INDENT,
                tokenize.DEDENT,
                tokenize.ENCODING,
                tokenize.ENDMARKER,
            }:
                continue
            if item.type == tokenize.NAME:
                tokens.append(Token(_normalize_ident(item.string), item.start[0]))
            elif item.type == tokenize.NUMBER:
                tokens.append(Token("NUM", item.start[0]))
            elif item.type == tokenize.STRING:
                tokens.append(Token("STR", item.start[0]))
            elif item.type == tokenize.OP:
                tokens.append(Token(item.string, item.start[0]))
        return tokens
    except (tokenize.TokenError, IndentationError, SyntaxError):
        return _lex_generic(text, python=True)


def _lex_generic(text: str, *, python: bool = False) -> list[Token]:
    """轻量词法器：注释跳过、字符串/数字/标识符归一化，保留结构符号。"""
    tokens: list[Token] = []
    index = 0
    line = 1
    length = len(text)
    while index < length:
        char = text[index]
        if char == "\n":
            line += 1
            index += 1
            continue
        if char.isspace():
            index += 1
            continue
        if text.startswith("//", index):
            end = text.find("\n", index)
            index = length if end < 0 else end
            continue
        if text.startswith("/*", index):
            end = text.find("*/", index + 2)
            if end < 0:
                line += text[index:].count("\n")
                break
            line += text[index : end + 2].count("\n")
            index = end + 2
            continue
        if python and char == "#":
            end = text.find("\n", index)
            index = length if end < 0 else end
            continue
        if char in ("'", '"'):
            quote = char
            triple = text.startswith(quote * 3, index)
            step = 3 if triple else 1
            index += step
            while index < length:
                if triple and text.startswith(quote * 3, index):
                    index += 3
                    break
                if not triple and text[index] == quote:
                    index += 1
                    break
                if text[index] == "\\":
                    index += 2
                    continue
                if text[index] == "\n":
                    line += 1
                index += 1
            tokens.append(Token("STR", line))
            continue
        number = _NUMBER_RE.match(text, index)
        if number is not None:
            tokens.append(Token("NUM", line))
            index = number.end()
            continue
        ident = _IDENT_RE.match(text, index)
        if ident is not None:
            tokens.append(Token(_normalize_ident(ident.group(0)), line))
            index = ident.end()
            continue
        two = text[index : index + 2]
        if two in _TWO_OPS:
            tokens.append(Token(two, line))
            index += 2
            continue
        tokens.append(Token(char, line))
        index += 1
    return tokens


def _lex(text: str, suffix: str) -> list[Token]:
    if suffix in {".py", ".pyw"}:
        return _lex_python(text)
    return _lex_generic(text)


def _read_text(path: Path) -> str:
    try:
        data = path.read_bytes()[:MAX_FILE_BYTES]
    except OSError:
        return ""
    if b"\x00" in data[:4096]:
        return ""
    for encoding in ("utf-8-sig", "utf-8", "gbk"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="ignore")


def _strip_for_braces(text: str) -> str:
    """把注释和字符串替换为空格，保留换行与花括号位置，供方法体定位。"""
    chars = list(text)
    index = 0
    line = 1
    length = len(chars)
    while index < length:
        char = chars[index]
        if char == "\n":
            line += 1
            index += 1
            continue
        if text.startswith("//", index):
            end = text.find("\n", index)
            end = length if end < 0 else end
            for pos in range(index, end):
                chars[pos] = " "
            index = end
            continue
        if text.startswith("/*", index):
            end = text.find("*/", index + 2)
            end = length if end < 0 else end + 2
            for pos in range(index, end):
                if chars[pos] != "\n":
                    chars[pos] = " "
            index = end
            continue
        if char == "#":
            end = text.find("\n", index)
            end = length if end < 0 else end
            for pos in range(index, end):
                chars[pos] = " "
            index = end
            continue
        if char in ("'", '"'):
            quote = char
            triple = text.startswith(quote * 3, index)
            end = index + (3 if triple else 1)
            while end < length:
                if triple and text.startswith(quote * 3, end):
                    end += 3
                    break
                if not triple and chars[end] == quote:
                    end += 1
                    break
                if chars[end] == "\\":
                    end += 2
                    continue
                end += 1
            for pos in range(index, min(end, length)):
                if chars[pos] != "\n":
                    chars[pos] = " "
            index = end
            continue
        index += 1
    return "".join(chars)


def _python_functions(text: str, tokens: list[Token]) -> list[FunctionBlock]:
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return []
    blocks: list[FunctionBlock] = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        start = int(getattr(node, "lineno", 0) or 0)
        end = int(getattr(node, "end_lineno", start) or start)
        if start <= 0:
            continue
        body_start = start
        if getattr(node, "body", None):
            body_start = int(getattr(node.body[0], "lineno", start) or start)
        values = [token.value for token in tokens if body_start <= token.line <= end]
        shingles = _shingles(values)
        full_values = [token.value for token in tokens if start <= token.line <= end]
        if len(shingles) >= MIN_FUNCTION_SHINGLES:
            blocks.append(
                FunctionBlock(
                    node.name, start, end, body_start, end, shingles,
                    _shingles(full_values),
                )
            )
    return blocks


def _generic_functions(text: str, tokens: list[Token]) -> list[FunctionBlock]:
    cleaned = _strip_for_braces(text)
    blocks: list[FunctionBlock] = []
    for match in _METHOD_RE.finditer(cleaned):
        name = match.group(1)
        if name in KEYWORDS or name in {"if", "for", "while", "switch", "catch"}:
            continue
        brace = match.end() - 1
        depth = 0
        end_pos = -1
        for pos in range(brace, len(cleaned)):
            char = cleaned[pos]
            if char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
                if depth == 0:
                    end_pos = pos
                    break
        if end_pos < 0:
            continue
        start_line = cleaned.count("\n", 0, match.start()) + 1
        end_line = cleaned.count("\n", 0, end_pos) + 1
        body_start = cleaned.count("\n", 0, brace) + 1
        body_end = max(body_start, cleaned.count("\n", 0, end_pos))
        values = [token.value for token in tokens if body_start <= token.line <= body_end]
        shingles = _shingles(values)
        full_values = [token.value for token in tokens if start_line <= token.line <= end_line]
        if len(shingles) >= MIN_FUNCTION_SHINGLES:
            blocks.append(
                FunctionBlock(
                    name, start_line, end_line, body_start, body_end, shingles,
                    _shingles(full_values),
                )
            )
    return blocks


def _file_code(path: Path, root: Path) -> CodeFile | None:
    if path.suffix.lower() not in CODE_EXT:
        return None
    text = _read_text(path)
    if not text.strip():
        return None
    tokens = _lex(text, path.suffix.lower())
    if len(tokens) < MIN_TOKENS:
        return None
    shingles = _shingles([token.value for token in tokens])
    if not shingles:
        return None
    functions = (
        _python_functions(text, tokens)
        if path.suffix.lower() in {".py", ".pyw"}
        else _generic_functions(text, tokens)
    )
    try:
        rel = path.relative_to(root).as_posix()
    except ValueError:
        rel = path.name
    return CodeFile(rel, path.suffix.lower(), tokens, shingles, functions)


def fingerprint_files(key: str, root: Path, files) -> SubmissionFingerprint:
    """为一份提交（或参考项目）建立代码指纹；只读取代码文件。"""
    root = Path(root)
    code_files: list[CodeFile] = []
    total = 0
    for path in files:
        item = Path(path)
        if item.suffix.lower() not in CODE_EXT:
            continue
        try:
            size = item.stat().st_size
        except OSError:
            continue
        if size <= 0 or size > MAX_FILE_BYTES or total + size > MAX_TOTAL_BYTES:
            continue
        code = _file_code(item, root)
        if code is None:
            continue
        code_files.append(code)
        total += size
    merged: set[tuple[str, ...]] = set()
    functions: list[FunctionBlock] = []
    for code in code_files:
        merged |= code.shingles
        functions.extend(code.functions)
    return SubmissionFingerprint(key=key, files=code_files, shingles=merged, functions=functions)


def _match_functions(
    left: SubmissionFingerprint,
    right: SubmissionFingerprint,
    *,
    threshold: float = MIN_FUNCTION_SIMILARITY,
    use_full: bool = False,
) -> list[dict]:
    candidates: list[tuple[float, object, object]] = []
    for first_file in left.files:
        for first in first_file.functions:
            first_shingles = first.full_shingles if use_full else first.shingles
            for second_file in right.files:
                for second in second_file.functions:
                    second_shingles = second.full_shingles if use_full else second.shingles
                    score = _shingle_cosine(first_shingles, second_shingles)
                    if score >= threshold:
                        candidates.append((score, (first_file, first), (second_file, second)))
    candidates.sort(key=lambda item: item[0], reverse=True)
    used_left: set[tuple[str, int]] = set()
    used_right: set[tuple[str, int]] = set()
    matches: list[dict] = []
    for score, first_pair, second_pair in candidates:
        first_file, first = first_pair
        second_file, second = second_pair
        left_key = (first_file.rel, first.start_line)
        right_key = (second_file.rel, second.start_line)
        if left_key in used_left or right_key in used_right:
            continue
        used_left.add(left_key)
        used_right.add(right_key)
        matches.append(
            {
                "file_a": first_file.rel,
                "line_a": first.start_line,
                "name_a": first.name,
                "file_b": second_file.rel,
                "line_b": second.start_line,
                "name_b": second.name,
                "similarity": round(score, 4),
            }
        )
    return matches


def _pair_match(
    left: SubmissionFingerprint,
    right: SubmissionFingerprint,
    *,
    function_threshold: float = MIN_FUNCTION_SIMILARITY,
    use_full_functions: bool = False,
) -> dict:
    overall = _jaccard(left.shingles, right.shingles)
    # 函数级比对是部分抄袭通道的依据，不能因为整份 Jaccard 低就跳过；
    # 只在双方都有函数时计算，结果仍由双通道条件决定是否展示。
    functions = (
        _match_functions(
            left,
            right,
            threshold=function_threshold,
            use_full=use_full_functions,
        )
        if left.functions and right.functions
        else []
    )
    left_functions = max(1, len(left.functions))
    right_functions = max(1, len(right.functions))
    coverage = min(1.0, len(functions) / min(left_functions, right_functions))
    # 有函数匹配时用函数覆盖率作为可解释的相似度；没有函数匹配才退回整体
    # Jaccard。整体 Jaccard 的 60% 作为下限，避免一个函数命中时百分比过低。
    similarity = max(coverage, overall * 0.6) if functions else overall
    return {
        "other_key": right.key,
        "similarity": round(similarity, 4),
        "overall_similarity": round(overall, 4),
        "function_matches": functions,
        "matched_functions": len(functions),
        "coverage": round(coverage, 4),
        "left_functions": len(left.functions),
        "right_functions": len(right.functions),
    }


def _reverse_match(match: dict, other_key: str) -> dict:
    return {
        "other_key": other_key,
        "similarity": match["similarity"],
        "overall_similarity": match["overall_similarity"],
        "function_matches": [
            {
                "file_a": item["file_b"],
                "line_a": item["line_b"],
                "name_a": item["name_b"],
                "file_b": item["file_a"],
                "line_b": item["line_a"],
                "name_b": item["name_a"],
                "similarity": item["similarity"],
            }
            for item in match["function_matches"]
        ],
        "matched_functions": match["matched_functions"],
        "coverage": match["coverage"],
        "left_functions": match["right_functions"],
        "right_functions": match["left_functions"],
    }


def find_similar_code(
    entries,
    *,
    reference: SubmissionFingerprint | None = None,
    threshold: float = DEFAULT_THRESHOLD,
    progress=None,
) -> dict[str, list[dict]]:
    """entries: [(key, root, files), ...] 只比学生之间；reference 为可选参考库。"""
    progress = progress or (lambda _message: None)
    fingerprints: list[SubmissionFingerprint] = []
    for key, root, files in entries:
        fingerprint = fingerprint_files(str(key), Path(root), files)
        if fingerprint.shingles:
            fingerprints.append(fingerprint)
    result: dict[str, list[dict]] = {item.key: [] for item in fingerprints}
    total = len(fingerprints)
    for index, left in enumerate(fingerprints):
        progress(f"正在比对代码相似度：{index + 1}/{total}")
        for right in fingerprints[index + 1 :]:
            match = _pair_match(left, right)
            if (
                not is_displayable_match(match, threshold=threshold)
                and match["similarity"] < 0.25
            ):
                continue
            result[left.key].append(match)
            result[right.key].append(_reverse_match(match, left.key))
        if reference is not None and reference.shingles:
            match = _pair_match(
                left,
                reference,
                function_threshold=MIN_REFERENCE_SIMILARITY,
                use_full_functions=True,
            )
            if is_displayable_match(match, threshold=threshold) or match["matched_functions"] >= 2:
                match["reference"] = True
                result[left.key].append(match)
    for key in result:
        result[key].sort(
            key=lambda item: (
                bool(item.get("reference")),
                float(item.get("similarity") or 0),
                int(item.get("matched_functions") or 0),
            ),
            reverse=True,
        )
    return result


def reference_from_path(key: str, root: str | Path) -> SubmissionFingerprint:
    """构建参考项目库指纹；产品主流程不调用，留给后续参考库接口/样本验证。"""
    root = Path(root)
    files: list[Path] = []
    try:
        for path in root.rglob("*"):
            if path.is_file() and path.suffix.lower() in CODE_EXT:
                files.append(path)
    except OSError:
        pass
    return fingerprint_files(key, root, files)
