"""工程与构建识别：语言、Android、CMake/MSBuild、可执行文件静态分析。"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from xml.etree import ElementTree

from .submission_types import CODE_EXT, CODE_LANG, is_build_file

ANDROID_NS = "{http://schemas.android.com/apk/res/android}"


@dataclass
class ProjectAnalysis:
    project_type: str = ""
    build_systems: list[str] = field(default_factory=list)
    frameworks: list[str] = field(default_factory=list)
    entry_points: list[str] = field(default_factory=list)
    components: list[str] = field(default_factory=list)

    def lines(self) -> list[str]:
        rows: list[str] = []
        if self.project_type:
            rows.append(f"【工程识别】{self.project_type}")
        if self.build_systems:
            rows.append("【构建系统】" + "、".join(self.build_systems[:4]))
        if self.frameworks:
            rows.append("【框架 / 技术栈】" + "、".join(self.frameworks[:5]))
        if self.entry_points:
            rows.append("【入口文件】" + "、".join(self.entry_points[:5]))
        if self.components:
            rows.append("【构建与组件】" + "；".join(self.components[:6]))
        return rows


def _read(path: Path, limit: int = 200_000) -> str:
    try:
        raw = path.read_bytes()[:limit]
    except OSError:
        return ""
    for encoding in ("utf-8", "utf-8-sig", "gbk", "latin-1"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "ignore")


def _detect_build_systems(paths: list[Path], names: set[str], suffixes: set[str]) -> list[str]:
    systems: list[str] = []
    if (
        {"build.gradle", "build.gradle.kts", "settings.gradle", "settings.gradle.kts", "gradlew"}
        & names
    ) or ".gradle" in suffixes:
        systems.append("Gradle")
    if "CMakeLists.txt" in names:
        systems.append("CMake")
    if {"Makefile", "makefile", "GNUmakefile"} & names or ".mk" in suffixes:
        systems.append("Make")
    if {".sln", ".csproj", ".vcxproj", ".props"} & suffixes:
        systems.append("MSBuild / Visual Studio")
    if ".iss" in suffixes:
        systems.append("Inno Setup")
    if ".nsi" in suffixes:
        systems.append("NSIS")
    if ".spec" in suffixes:
        systems.append("PyInstaller")
    if ".wxs" in suffixes:
        systems.append("WiX")
    if "package.json" in names:
        systems.append("npm")
    if "pom.xml" in names:
        systems.append("Maven")
    if "Cargo.toml" in names:
        systems.append("Cargo")
    if "go.mod" in names:
        systems.append("Go Modules")
    if {"requirements.txt", "pyproject.toml", "Pipfile"} & names:
        systems.append("Python 依赖")
    if {".pro", ".pri"} & suffixes and any(
        p.suffix.lower() in (".pro", ".pri") and p.name != "proguard-rules.pro"
        for p in paths
    ):
        systems.append("qmake")
    return systems


def _detect_frameworks(paths: list[Path], names: set[str], suffixes: set[str]) -> list[str]:
    frameworks: list[str] = []

    gradle_text = ""
    for path in paths:
        if path.name in ("build.gradle", "build.gradle.kts", "libs.versions.toml"):
            gradle_text += _read(path, 80_000)
    source_text = ""
    for path in paths:
        if path.suffix.lower() in (".kt", ".java", ".cs", ".py", ".ts", ".tsx", ".js", ".jsx", ".xaml"):
            source_text += _read(path, 40_000)
            if len(source_text) > 400_000:
                break

    if "AndroidManifest.xml" in names or (
        ("build.gradle" in names or "build.gradle.kts" in names) and (".kt" in suffixes or ".java" in suffixes)
    ):
        frameworks.append("Android SDK")
        if "compose" in gradle_text.lower() or "@Composable" in source_text:
            frameworks.append("Jetpack Compose")
        if "kotlin" in gradle_text.lower() or ".kt" in suffixes:
            frameworks.append("Kotlin")
    if "PySide6" in source_text or "PyQt" in source_text:
        frameworks.append("Qt / PySide6")
    if re.search(r"\bFlask\b", source_text):
        frameworks.append("Flask")
    if re.search(r"\bDjango\b", source_text):
        frameworks.append("Django")
    if re.search(r"\bFastAPI\b", source_text):
        frameworks.append("FastAPI")
    if "package.json" in names:
        pkg = next((p for p in paths if p.name == "package.json"), None)
        text = _read(pkg, 40_000) if pkg else ""
        if re.search(r'"(react|next)"', text):
            frameworks.append("React / Next")
        if re.search(r'"vue"', text):
            frameworks.append("Vue")
    if ".csproj" in suffixes:
        text = "".join(_read(p, 40_000) for p in paths if p.suffix.lower() == ".csproj")
        if "UseWPF" in text or "PresentationFramework" in text:
            frameworks.append("WPF")
        elif "WinForms" in text or "UseWindowsForms" in text:
            frameworks.append("WinForms")
    if "CMakeLists.txt" in names:
        cmake = "".join(_read(p, 40_000) for p in paths if p.name == "CMakeLists.txt")
        if "find_package(Qt" in cmake or "Qt6" in cmake:
            frameworks.append("Qt")
        if "OpenCV" in cmake:
            frameworks.append("OpenCV")
    if ".sln" in suffixes or ".vcxproj" in suffixes:
        frameworks.append("Windows 原生 / Visual C++")
    return list(dict.fromkeys(frameworks))


def _detect_entry_points(paths: list[Path]) -> list[str]:
    patterns = {
        "main.py", "app.py", "manage.py", "main.c", "main.cpp", "main.cc",
        "main.rs", "main.go", "main.kt", "main.java", "Program.cs", "index.js",
        "index.ts", "index.tsx", "App.kt", "App.java",
    }
    found = [p.name for p in paths if p.name in patterns]
    if not found:
        found = [
            p.name for p in paths
            if p.suffix.lower() in CODE_EXT and p.stem.lower() in ("mainactivity", "app", "main")
        ]
    return list(dict.fromkeys(found))[:5]


def _android_info(paths: list[Path]) -> tuple[list[str], list[str]]:
    components: list[str] = []
    details: list[str] = []
    manifest = next((p for p in paths if p.name == "AndroidManifest.xml"), None)
    if manifest is not None:
        try:
            root = ElementTree.fromstring(_read(manifest, 500_000))
            package = root.attrib.get("package", "")
            if package:
                details.append(f"包名 {package}")
            for node in root.iter("uses-sdk"):
                minimum = node.attrib.get(f"{ANDROID_NS}minSdkVersion", "")
                target = node.attrib.get(f"{ANDROID_NS}targetSdkVersion", "")
                if minimum:
                    details.append(f"minSdk {minimum}")
                if target:
                    details.append(f"targetSdk {target}")
            counts = {"activity": 0, "service": 0, "receiver": 0, "provider": 0}
            for node in root.iter():
                tag = node.tag.split("}")[-1]
                if tag in counts:
                    counts[tag] += 1
            active = [f"{name} {count}" for name, count in counts.items() if count]
            if active:
                components.append("Android 组件：" + "、".join(active))
            permissions = [
                node.attrib.get(f"{ANDROID_NS}name", "")
                for node in root.iter("uses-permission")
            ]
            permissions = [item for item in permissions if item]
            if permissions:
                components.append("权限：" + "、".join(item.split(".")[-1] for item in permissions[:6]))
        except Exception:
            details.append("AndroidManifest.xml 解析失败")

    gradle = next(
        (p for p in paths if p.name in ("build.gradle", "build.gradle.kts")),
        None,
    )
    if gradle is not None:
        text = _read(gradle, 120_000)
        values = []
        for key in ("applicationId", "namespace", "compileSdk", "minSdk", "targetSdk", "versionName"):
            match = re.search(rf"\b{key}\s*[=: ]\s*[^\n;}}]+", text)
            if match:
                values.append(match.group(0).strip())
        if values:
            details.append("Gradle：" + "；".join(values[:3]))
        deps = re.findall(r"implementation\s*\(?['\"]([^'\"]+)['\"]", text)
        if deps:
            components.append("主要依赖：" + "、".join(deps[:5]))
        if "compose" in text.lower():
            components.append("启用 Compose")
    build_files = [
        p.name for p in paths
        if is_build_file(p) and p.suffix.lower() in (".gradle", ".kts", ".xml", ".properties", ".toml", ".pro")
    ]
    if build_files:
        components.append("构建文件：" + "、".join(dict.fromkeys(build_files))[:120])
    return components, details


def _pe_summary(path: Path) -> str:
    try:
        size_mb = path.stat().st_size / 1024 / 1024
    except OSError:
        size_mb = 0.0
    try:
        import pefile

        pe = pefile.PE(str(path), fast_load=True)
        machine = {
            0x014C: "x86", 0x8664: "x64", 0x01C0: "ARM",
            0x01C4: "ARMv7", 0xAA64: "ARM64",
        }.get(pe.FILE_HEADER.Machine, hex(pe.FILE_HEADER.Machine))
        subsystem = {
            2: "GUI", 3: "Console", 1: "Native", 9: "Windows CE",
        }.get(pe.OPTIONAL_HEADER.Subsystem, str(pe.OPTIONAL_HEADER.Subsystem))
        is_dll = bool(pe.FILE_HEADER.Characteristics & 0x2000)
        dotnet = (
            len(pe.OPTIONAL_HEADER.DATA_DIRECTORY) > 14
            and pe.OPTIONAL_HEADER.DATA_DIRECTORY[14].VirtualAddress != 0
        )
        signed = (
            len(pe.OPTIONAL_HEADER.DATA_DIRECTORY) > 4
            and pe.OPTIONAL_HEADER.DATA_DIRECTORY[4].Size != 0
        )
        try:
            pe.parse_data_directories(
                directories=[
                    pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_IMPORT"],
                    pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_DELAY_IMPORT"],
                ]
            )
        except Exception:
            pass
        imports = []
        for entry in getattr(pe, "DIRECTORY_ENTRY_IMPORT", []) or []:
            name = entry.dll.decode("utf-8", "ignore")
            if name:
                imports.append(name)
        mode = "动态库" if is_dll else "可执行程序"
        tech = ".NET" if dotnet else "原生"
        signed_text = "已签名" if signed else "未签名"
        import_text = f"，导入 {len(imports)} 个 DLL（{', '.join(imports[:5])}）" if imports else ""
        pe.close()
        return f"{path.name}：{machine} {subsystem} {tech} {mode}，{signed_text}{import_text}，{size_mb:.1f} MB"
    except ImportError:
        return f"{path.name}：PE 文件，{size_mb:.1f} MB（未安装 pefile，仅识别类型）"
    except Exception as exc:
        return f"{path.name}：PE 解析失败（{exc}）"


def binary_summary(path: Path) -> str:
    return _pe_summary(Path(path))


def analyze(paths: list[Path]) -> ProjectAnalysis:
    names = {p.name for p in paths}
    suffixes = {p.suffix.lower() for p in paths}
    languages = sorted({CODE_LANG.get(s, "") for s in suffixes if CODE_LANG.get(s)})

    build_systems = _detect_build_systems(paths, names, suffixes)
    frameworks = _detect_frameworks(paths, names, suffixes)
    entry_points = _detect_entry_points(paths)

    project_type = ""
    if "AndroidManifest.xml" in names or (
        ("build.gradle" in names or "build.gradle.kts" in names) and (".kt" in suffixes or ".java" in suffixes)
    ):
        project_type = "Android 工程"
    elif {".sln", ".csproj", ".vcxproj"} & suffixes:
        project_type = ".NET / Windows 工程"
    elif {"CMakeLists.txt"} & names and ({".c", ".cpp", ".cc"} & suffixes):
        project_type = "C/C++ 工程"
    elif {"Makefile", "makefile", "GNUmakefile"} & names and ({".c", ".h", ".cpp"} & suffixes):
        project_type = "C/C++ 工程"
    elif ".py" in suffixes:
        project_type = "Python 工程"
    elif "package.json" in names and ({".js", ".ts", ".tsx", ".jsx"} & suffixes):
        project_type = "Web 前端工程"
    elif ".kt" in suffixes or ".java" in suffixes:
        project_type = "Java / Kotlin 工程"
    elif languages:
        project_type = languages[0] + " 工程"
    elif (".exe" in suffixes or ".dll" in suffixes):
        project_type = "Windows 可执行程序（静态分析）"
    elif any(is_build_file(p) for p in paths):
        project_type = "构建配置"

    components: list[str] = []
    details: list[str] = []
    if project_type == "Android 工程":
        android_components, android_details = _android_info(paths)
        components.extend(android_components)
        details.extend(android_details)

    if details:
        components.insert(0, "；".join(details))

    analysis = ProjectAnalysis(
        project_type=project_type,
        build_systems=build_systems,
        frameworks=frameworks,
        entry_points=entry_points,
        components=components,
    )
    return analysis


def analysis_lines(paths: list[Path]) -> list[str]:
    return analyze(paths).lines()
