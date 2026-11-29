"""提交文件类型识别：代码 / 文档 / 表格 / 图片 / 混合材料。"""
from __future__ import annotations

from collections import Counter
from pathlib import Path

CODE_LANG = {
    ".py": "Python", ".pyw": "Python",
    ".c": "C", ".h": "C/C++", ".cpp": "C++", ".cc": "C++", ".hpp": "C++",
    ".java": "Java", ".kt": "Kotlin", ".kts": "Kotlin",
    ".js": "JavaScript", ".jsx": "JavaScript", ".ts": "TypeScript", ".tsx": "TypeScript",
    ".cs": "C#", ".go": "Go", ".rs": "Rust", ".rb": "Ruby", ".php": "PHP",
    ".swift": "Swift", ".m": "Objective-C", ".dart": "Dart", ".lua": "Lua",
    ".vue": "Vue", ".svelte": "Svelte", ".html": "HTML", ".htm": "HTML",
    ".css": "CSS", ".scss": "SCSS", ".less": "Less",
    ".sql": "SQL", ".sh": "Shell", ".bat": "Batch", ".ps1": "PowerShell",
    ".json": "JSON", ".xml": "XML", ".yml": "YAML", ".yaml": "YAML",
    ".toml": "TOML", ".ini": "INI", ".cfg": "Config", ".properties": "Properties",
    ".ipynb": "Jupyter",
    ".asm": "Assembly", ".s": "Assembly",
    ".vb": "Visual Basic", ".fs": "F#", ".scala": "Scala", ".groovy": "Groovy",
    ".pl": "Perl", ".r": "R", ".clj": "Clojure", ".sol": "Solidity",
    ".vhd": "VHDL", ".vhdl": "VHDL", ".ino": "Arduino",
}
CODE_EXT = set(CODE_LANG)
DOC_EXT = {".txt", ".md", ".docx", ".pdf"}
SHEET_EXT = {".xlsx", ".xlsm", ".csv"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".bmp", ".webp", ".tif", ".tiff"}
BINARY_EXT = {".exe", ".dll"}
BUILD_EXT = {
    ".sln", ".csproj", ".vbproj", ".fsproj", ".vcxproj", ".props", ".targets",
    ".rc", ".manifest", ".def", ".iss", ".nsi", ".mk", ".mak", ".pro", ".pri",
    ".cmake", ".spec", ".wxs", ".nuspec", ".gradle",
    ".podspec", ".xcodeproj", ".pbxproj",
}
SUPPORTED_EXT = CODE_EXT | DOC_EXT | SHEET_EXT | IMAGE_EXT | BINARY_EXT | BUILD_EXT
SUPPORTED_NAMES = {
    "Makefile", "makefile", "GNUmakefile", "CMakeLists.txt", "Dockerfile",
    "docker-compose.yml", "docker-compose.yaml", "gradlew", "gradlew.bat",
    "AndroidManifest.xml", "build.gradle", "build.gradle.kts",
    "settings.gradle", "settings.gradle.kts", "gradle.properties",
    "gradle-wrapper.properties", "local.properties",
    "proguard-rules.pro", "libs.versions.toml", "package.json", "tsconfig.json",
    "vite.config.ts", "vite.config.js", "webpack.config.js", "next.config.js",
    "requirements.txt", "pyproject.toml", "poetry.lock", "go.mod", "Cargo.toml",
    "pom.xml", "pubspec.yaml", "Podfile", "Info.plist",
}

KIND_LABEL = {
    "code": "工程代码",
    "doc": "设计文档",
    "sheet": "表格数据",
    "image": "图片扫描件",
    "binary": "可执行程序",
    "build": "构建配置",
    "other": "其他材料",
}

BUILD_LABEL = {
    "CMakeLists.txt": "CMake 构建脚本",
    "Makefile": "Make 构建脚本",
    "makefile": "Make 构建脚本",
    "GNUmakefile": "Make 构建脚本",
    "build.gradle": "Gradle 构建脚本",
    "build.gradle.kts": "Gradle 构建脚本",
    "settings.gradle": "Gradle 设置",
    "settings.gradle.kts": "Gradle 设置",
    "gradle.properties": "Gradle 属性",
    "libs.versions.toml": "Gradle 版本目录",
    "proguard-rules.pro": "ProGuard 规则",
    "AndroidManifest.xml": "Android 清单",
    "Dockerfile": "Docker 构建脚本",
    "package.json": "npm 包配置",
    "pom.xml": "Maven 构建配置",
    "Cargo.toml": "Cargo 构建配置",
    "go.mod": "Go 模块",
    "requirements.txt": "Python 依赖",
    "pyproject.toml": "Python 项目配置",
    "gradlew": "Gradle 启动脚本",
    "gradlew.bat": "Gradle 启动脚本",
    "gradle-wrapper.properties": "Gradle 包装器配置",
    "local.properties": "Android 本地配置",
    "tsconfig.json": "TypeScript 配置",
    "proguard-rules.pro": "ProGuard 规则",
    "Info.plist": "iOS 应用清单",
}
BUILD_SUFFIX_LABEL = {
    ".sln": "解决方案文件",
    ".csproj": "C# 项目文件",
    ".vbproj": "VB 项目文件",
    ".fsproj": "F# 项目文件",
    ".vcxproj": "C++ 项目文件",
    ".props": "MSBuild 属性",
    ".targets": "MSBuild 目标",
    ".rc": "Windows 资源脚本",
    ".manifest": "应用清单",
    ".def": "模块定义",
    ".iss": "Inno Setup 安装脚本",
    ".nsi": "NSIS 安装脚本",
    ".mk": "Make 片段",
    ".pro": "qmake 项目",
    ".pri": "qmake 片段",
    ".cmake": "CMake 模块",
    ".spec": "PyInstaller 打包配置",
    ".gradle": "Gradle 构建脚本",
    ".wxs": "WiX 安装脚本",
    ".nuspec": "NuGet 包配置",
    ".podspec": "CocoaPods 描述",
}
DOC_SUFFIX_LABEL = {".txt": "TXT", ".md": "Markdown", ".docx": "DOCX", ".pdf": "PDF"}
SHEET_SUFFIX_LABEL = {".xlsx": "XLSX", ".xlsm": "XLSM", ".csv": "CSV"}
IMAGE_SUFFIX_LABEL = {"image": "图片"}


def is_generated_output(name: str) -> bool:
    """批改产生的图片 / 表格，不应再次作为学生提交。"""
    lower = (name or "").lower()
    if lower.startswith(("成绩单_", "全班总成绩单_", "~$")):
        return True
    if lower in ("成绩报告单.png", "成绩报告单.jpg", "成绩报告单.jpeg"):
        return True
    return lower.endswith(
        ("_成绩报告单.png", "_成绩报告单.jpg", "_成绩报告单.jpeg", "_成绩报告单.webp")
    )


def is_build_file(path: Path) -> bool:
    return path.name in SUPPORTED_NAMES or path.suffix.lower() in BUILD_EXT


def file_kind(path: Path) -> str:
    if is_build_file(path):
        return "build"
    suffix = path.suffix.lower()
    if suffix in BINARY_EXT:
        return "binary"
    if suffix in CODE_EXT:
        return "code"
    if suffix in DOC_EXT:
        return "doc"
    if suffix in SHEET_EXT:
        return "sheet"
    if suffix in IMAGE_EXT:
        return "image"
    return "other"


def language_of(path: Path) -> str:
    return CODE_LANG.get(path.suffix.lower(), "")


def file_label(path: Path) -> str:
    kind = file_kind(path)
    suffix = path.suffix.lower()
    if kind == "build":
        return BUILD_LABEL.get(path.name) or BUILD_SUFFIX_LABEL.get(suffix) or "构建配置"
    if kind == "binary":
        return "可执行程序（静态分析）" if suffix == ".exe" else "动态库（静态分析）"
    if kind == "code":
        return f"{language_of(path) or '代码'} 源码"
    if kind == "doc":
        return f"{DOC_SUFFIX_LABEL.get(suffix, '文档')} 文档"
    if kind == "sheet":
        return f"{SHEET_SUFFIX_LABEL.get(suffix, '表格')} 表格"
    if kind == "image":
        return "图片（OCR）"
    return suffix.lstrip(".").upper() + " 文件" if suffix else "文件"


def classify(paths: list[Path]) -> tuple[str, list[str]]:
    """返回主类型与徽章列表，例如 ("工程代码", ["Python 3", "C 1"])。"""
    if not paths:
        return "空提交", []

    kinds = Counter(file_kind(path) for path in paths)
    total = sum(kinds.values())
    main = max(kinds.values())
    names = {path.name for path in paths}
    suffixes = {path.suffix.lower() for path in paths}

    if kinds["binary"] > max(1, total * 0.5):
        label = KIND_LABEL["binary"]
    elif "AndroidManifest.xml" in names or (
        ("build.gradle" in names or "build.gradle.kts" in names)
        and (".kt" in suffixes or ".java" in suffixes)
    ):
        label = "Android 工程"
    elif (
        ("CMakeLists.txt" in names or "Makefile" in names)
        and (".c" in suffixes or ".cpp" in suffixes or ".cc" in suffixes)
    ):
        label = "C/C++ 工程"
    elif ".sln" in suffixes or ".csproj" in suffixes or ".vcxproj" in suffixes:
        label = ".NET / Windows 工程"
    elif kinds["image"] > max(1, total * 0.5):
        label = KIND_LABEL["image"]
    elif kinds["code"] > max(1, total * 0.5):
        label = KIND_LABEL["code"]
    elif kinds["doc"] > max(1, total * 0.5):
        label = KIND_LABEL["doc"]
    elif kinds["sheet"] > max(1, total * 0.5):
        label = KIND_LABEL["sheet"]
    elif total > 1 and main < total:
        label = "混合材料"
    else:
        label = KIND_LABEL.get(next(iter(kinds)), "其他材料")

    badges: list[str] = []
    languages = Counter(
        language_of(path) for path in paths if file_kind(path) == "code" and language_of(path)
    )
    for name, count in languages.most_common():
        badges.append(f"{name} {count}")

    for kind, suffix_labels in (
        ("doc", DOC_SUFFIX_LABEL),
        ("sheet", SHEET_SUFFIX_LABEL),
    ):
        counts = Counter(
            suffix_labels.get(path.suffix.lower(), path.suffix.lstrip(".").upper())
            for path in paths
            if file_kind(path) == kind
        )
        for name, count in counts.most_common():
            badges.append(f"{name} {count}")

    if kinds["image"]:
        badges.append(f"图片 {kinds['image']}")
    if kinds["binary"]:
        badges.append(f"可执行文件 {kinds['binary']}")
    if kinds["build"]:
        badges.append(f"构建文件 {kinds['build']}")
    return label, badges
