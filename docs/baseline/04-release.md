# GradeLab 发布基线 · 04 测试与发布（V1.0.1Beta）

- 实测日期：2026-11-29 17:23 ~ 18:20（Asia/Shanghai）
- 项目根目录：`C:\Users\27401\Desktop\开发\poject`
- 环境：Windows（本机）、Python 3.11.6、PySide6 6.12.0、PyInstaller 6.22.3、Inno Setup 6（ISCC 存在）、无 git 仓库、git/java 不在 PATH
- 本次只做验证：未执行 `pip install`、未修改任何源码/配置/版本号、未删除任何文件；新增文件仅本文件
- 证据目录（临时，未污染源码）：`%TEMP%\gradelab-smoke\`

---

## 0. 结论速览

| 项目 | 结论 | 证据位置 |
|---|---|---|
| 静态编译（main.py + app/ 共 38 个 .py） | ✅ 通过，0 失败 | §1 |
| 源码启动（offscreen，15 秒） | ✅ 通过，事件循环正常 | §2.1 |
| 源码 H5 渲染自检（offscreen） | ✅ 通过，PNG 1240×2306 / 129,260 B | §2.2 |
| 源码 H5 渲染自检（qwindows 默认平台） | ✅ 通过，PNG 435,516 B / 约 13 s | §2.3 |
| 打包版 GUI 启动 | ✅ 通过（进程存活 ≥10 s） | §2.4 |
| 打包版 `--render-report` 自检 | ❌ **失败**：约 4 s 静默退出，未生成 PNG，无 stderr、无崩溃事件 | §2.5 |
| 打包版 `--ocr-test` 自检 | ❌ **失败**：约 8 s 静默退出，无输出文件 | §2.5 |
| 打包版 offscreen 运行 | ❌ 必然崩溃（`0xc0000409`）——打包只保留 `qwindows.dll` | §2.6 |
| 依赖完整性 | ✅ 9 项 requirements 全部满足 | §3 |
| 版本号一致性 | ⚠️ 主体一致，存在日期冲突、exe 无版本资源、安卓 4 处硬编码 | §4 |
| 构建链路 | ⚠️ 桌面四步可用；便携包/源码包/APK/SHA256 不在 build.bat 内（手工步骤） | §5 |
| 发布资产完整性 | ✅ 1.0.1Beta 四个产物的 SHA-256 全部校验通过 | §7 |

> 一句话：**源码可用、打包产物自检不可信、发布脚本会删掉历史产物。**

---

## 1. 静态检查

命令：

```powershell
python -c "import sys;print(sys.version)"
python -m compileall -q main.py app
```

实测输出：

```
3.11.6 (tags/v3.11.6:8b6ee5b, Oct  2 2023, 14:57:12) [MSC v.1935 64 bit (AMD64)]
--- compileall ---
[exit=0]
```

- 覆盖范围：`main.py` + `app/`（33 个 .py）+ `app/pages/`（5 个 .py）= 38 个文件
- 失败项：**无**（`compileall -q` 无输出且 exit=0）
- 副作用：生成了 `__pycache__/`（构建缓存，非源码改动，已在 `.gitignore` 中忽略）

结论：语法层面健康，不存在语法错误/编码错误导致的启动隐患。

---

## 2. 启动与渲染冒烟

### 2.1 源码启动（offscreen，15 秒超时）

```powershell
$env:QT_QPA_PLATFORM = "offscreen"
python main.py      # 15 秒后判定
```

结果：**进程在 15 秒后仍在运行 → 事件循环启动成功**（随后强制终止）。

stderr（全文）：

```
...\site-packages\requests\__init__.py:113: RequestsDependencyWarning:
urllib3 (2.6.2) or chardet (7.4.3)/charset_normalizer (2.0.12) doesn't match a supported version!
QFontDatabase: Cannot find font directory ...\PySide6\lib\fonts.
Note that Qt no longer ships fonts. Deploy some ... or switch to fontconfig.
```

判读：
- `RequestsDependencyWarning` 是**真实存在的环境瑕疵**（urllib3 2.6.2 / charset_normalizer 2.0.12 与 requests 2.32.5 的版本声明不匹配），不影响启动，但会在用户机器上刷日志。
- `QFontDatabase` 报错只在 offscreen 平台出现（无系统字体后端），正常桌面启动不受影响。

### 2.2 源码渲染自检（offscreen）

```powershell
$env:QT_QPA_PLATFORM = "offscreen"
python main.py --render-report 报告模板_软件开发报告.html %TEMP%\gradelab-smoke\selfcheck3.png
```

结果：**✅ 通过**，生成 `selfcheck3.png` = **1240 × 2306，129,260 bytes**。

需要注意的两次前置失败（重要，会影响后续自动化测试的写法）：

| 尝试 | 结果 | 原因 |
|---|---|---|
| 在受限文件沙箱下（workspace-write）| ❌ `[...:FATAL:82] Check failed: . : 拒绝访问 (0x5)` + `GPUInfo not initialized on GpuInfoUpdate` | Chromium 子进程无法在临时目录/用户数据目录落盘，被文件沙箱拦截，**不是产品缺陷** |
| 放开文件权限后（danger-full-access）| ✅ 通过 | 同上反证 |

> 结论：`--render-report` 必须在**文件权限不受限制**的会话中运行；除此之外它对 offscreen 是兼容的。

### 2.3 源码渲染自检（默认 qwindows 平台，最接近真机）

```powershell
python main.py --render-report 报告模板_软件开发报告.html %TEMP%\gradelab-smoke\src_qwin.png
```

结果：**✅ 通过**，13 秒生成 `src_qwin.png` = **435,516 bytes**（同样版式，字体渲染比 offscreen 完整，故体积更大）。

stderr：除 `RequestsDependencyWarning` 外只有一条退出期提示：

```
Release of profile requested but WebEnginePage still not deleted. Expect troubles!
```

判读：`HtmlReportRenderer.close()` 只调用 `deleteLater()`，进程退出时 WebEngine profile 来不及回收 → 每条命令都会打这条警告。属**卫生问题**，若后续要批量渲染或进程内多次初始化 WebEngine，建议显式析构（交桌面工程师）。

### 2.4 打包版 GUI 启动

`dist\GradeLab\GradeLab.exe`（onedir，255 个文件 / 475.5 MB）：

结果：**✅ 进程存活 ≥10 秒**（随后由测试脚本终止），主窗口正常拉起。

### 2.5 打包版自检命令（关键问题 ❗）

```powershell
# 打包版 H5 渲染自检（CHANGELOG 与 README 都写的这条）
dist\GradeLab\GradeLab.exe --render-report 报告模板_软件开发报告.html out.png
# 打包版 OCR 自检
dist\GradeLab\GradeLab.exe --ocr-test 示例_成绩报告单.png ocr.txt
```

实测：

| 命令 | 耗时 | 退出 | 产物 | stderr | 系统崩溃事件 |
|---|---|---|---|---|---|
| `--render-report` | ≈4 s | 静默退出 | **无 PNG** | 空（windowed 程序 stdout/stderr 被丢弃） | 无 |
| `--ocr-test` | ≈8 s | 静默退出 | **无 txt** | 空 | 无 |

对照：**同样的命令在源码模式下成功**（§2.2、§2.3）。因此这是**打包链路特有**的问题，而非环境或机器问题。

已排除的方向（均有实测）：
- WebEngine 资源齐全：`icudtl.dat`、`v8_context_snapshot.bin`、`qtwebengine_resources*.pak`、`zh-CN/en-US` 语言包都在 `_internal\PySide6\resources|translations\`；
- `QtWebEngineProcess.exe`（802,104 B）在 `_internal\PySide6\`；
- `_internal\PySide6\qt.conf` 存在（`Prefix = .`）；
- 报告模板与输出路径均为绝对路径，排除了工作目录问题；
- 无 0xc0000409 之外的应用错误事件（说明不是崩溃，是**代码路径提前 return**）。

推断（待桌面工程师确认）：`HtmlReportRenderer.render()` 在 `loaded["ok"] == False`（`loadFinished(false)` 立即回调）或 `pixmap.save()` 返回 False 时返回 False，`main._render_probe` 随即 `sys.exit(1)`，在 windowed 构建下**不产生任何可见输出**——所以表现为「静默失败」。

### 2.6 打包版在 offscreen 下崩溃（已知且可解释）

```powershell
$env:QT_QPA_PLATFORM = "offscreen"
dist\GradeLab\GradeLab.exe --render-report ...
```

系统应用日志：

```
出错应用程序名称： GradeLab.exe，版本： 0.0.0.0
出错模块名称： Qt6Core.dll，版本： 6.12.0.0
异常代码： 0xc0000409（BEX64 / fail-fast）
错误偏移： 0x000000000001ce68
```

原因已定位（非缺陷）：`GradeLab.spec` 的 `PLUGIN_KEEP` 只保留 `platforms/qwindows.dll`，打包产物里**没有 `qoffscreen.dll`**：

```
dist\GradeLab\_internal\PySide6\plugins\platforms\  →  qwindows.dll（仅此一个）
源码环境 plugins\platforms\                        →  qdirect2d / qminimal / qoffscreen / qwindows
```

所以「打包版 + offscreen」= 找不到平台插件 → Qt `qFatal` → fail-fast。

⚠️ 副作用：这几次崩溃留下 **2 个被 Windows 错误报告挂起的 GradeLab.exe 进程**（PID 45256 创建于 17:44:05、PID 15784 创建于 17:44:21），`taskkill` 返回「拒绝访问」，属 WER 持有态，**重启或 WER 处理完毕后自行消失**，不影响后续构建。

**发布流程的含义**：打包版**无法**做离屏自动化验收。要做 CI 式自检，需要在构建里额外带上 `qoffscreen.dll`（约 112 KB），或把自检退回到源码模式。

---

## 3. 依赖核对（requirements.txt vs 实际安装）

| 声明 | 实际安装 | 结论 |
|---|---|---|
| `PySide6>=6.6` | 6.12.0 | ✅ 满足（版本较新，见风险 R5） |
| `requests>=2.31` | 2.32.5 | ✅ 满足 |
| `flask>=3.0` | 3.1.0 | ✅ 满足 |
| `openpyxl>=3.1` | 3.1.5 | ✅ 满足 |
| `python-docx>=1.1` | 1.2.0 | ✅ 满足 |
| `pypdf>=3.17` | 6.19.0 | ✅ 满足（大跨度升级） |
| `rapidocr_onnxruntime>=1.4.4` | 1.4.4 | ✅ 满足 |
| `pefile>=2023.2.7` | 2024.8.26 | ✅ 满足 |
| `pyinstaller>=6.3` | 6.22.3 | ✅ 满足 |
| （未声明，隐式依赖） | onnxruntime 1.28.0、opencv-python 5.0.0.93、numpy 2.4.6 | ⚠️ 未在 requirements 中固定 |

- 缺失：**无**
- 版本不符：**无**
- 隐患：`onnxruntime` / `opencv-python` / `numpy` 是 rapidocr 的传递依赖，未在 `requirements.txt` 中显式锁定。`opencv-python 5.x` + `numpy 2.x` 属于较新大版本，PyInstaller 会跟着它们变（`GradeLab.spec` 里对 `opencv_videoio_ffmpeg*` 有专门剔除规则，说明这条链路确实在变）。**换机器重建时容易出现「能装但打不出」**，建议后续由桌面工程师把这三项写进 requirements。

---

## 4. 版本一致性表

| # | 位置 | 实际值 | 一致 |
|---|---|---|---|
| 1 | `app/config.py:15` `APP_VERSION` | `1.0.1Beta` | ✅ 基准 |
| 2 | `installer.iss:5` `#define MyAppVersion` | `1.0.1Beta` | ✅ |
| 3 | `installer.iss:36` `VersionInfoVersion` | `1.0.1.0` | ✅（数字四段式，合规；非 Beta 字样） |
| 4 | `installer.iss:24` 产物名 | `GradeLab-Setup-{#MyAppVersion}` → `dist\GradeLab-Setup-1.0.1Beta.exe`（实际存在） | ✅ |
| 5 | `build.bat:31` 末尾提示 | `dist\GradeLab-Setup-1.0.1Beta.exe` | ✅ |
| 6 | `README.md:9` | `当前版本：**V1.0.1Beta**` | ✅ |
| 7 | `README.md:287` 版本小节 | `1.0.1 Beta：…` | ✅ |
| 8 | `CHANGELOG.md:3` 标题 | `## v1.0.1 Beta · 2026-10-28` | ⚠️ 日期 |
| 9 | `CHANGELOG.md:51` | 「当前 GitHub 最新 Release 为 `V0.9.7`…」 | ❌ 过期描述 |
| 10 | `版本合集\1.0.1Beta\更新说明.md:4` | `发布日期：2026-11-11` | ❌ 与 #8 冲突 |
| 11 | `androidstudio/app/build.gradle.kts:27` | `versionName = "1.0.1Beta"`；`versionCode = 101` | ✅ |
| 12 | `androidstudio/.../data/UpdateChecker.kt:11` | `CURRENT_VERSION = "1.0.1Beta"` | ✅（硬编码） |
| 13 | `androidstudio/.../ui/GradeLabApp.kt:255` | `text = "V1.0.1Beta"` | ✅（硬编码） |
| 14 | `androidstudio/app/src/main/assets/web/index.html:54` | `<span class="ver">V1.0.1Beta</span>` | ✅（硬编码） |
| 15 | `dist\GradeLab\GradeLab.exe` 文件版本资源 | **空**（FileVersion / ProductVersion / FileDescription 全空） | ❌ 缺 VERSIONINFO |

不一致清单：

1. **发布日期冲突**：CHANGELOG 写 `2026-10-28`，发布的 `更新说明.md` 写 `2026-11-11`（而 `dist` 里产物时间戳是 11-12）。下次写发布说明时必须二选一。
2. **CHANGELOG 里的「最新 Release」已过期**：正文仍写 GitHub 最新 Release 为 V0.9.7，发布 1.0.1Beta 后应更新或改写为不带时效的表述。
3. **`GradeLab.exe` 没有版本资源**：右键属性看不到版本，`AppVerName` 只在安装包上生效。PyInstaller 的 `EXE(...)` 没传 `version=` 参数。
4. **安卓端版本号 4 处硬编码**（gradle + Kotlin 2 处 + HTML 1 处），桌面端 6 处——改版本号是手工多点操作，高风险漏改。
5. **README「版本号位置」只列 3 处**（`app/config.py`、`installer.iss`、`build.bat`），漏了 `README` 自身、`CHANGELOG`、`installer.iss` 的 `VersionInfoVersion`、以及安卓 4 处。

---

## 5. 发布链路审计

### 5.1 桌面：build.bat 四步

| 步骤 | 命令 | 实测可用性 |
|---|---|---|
| [1/4] 安装依赖 | `python -m pip install -r requirements.txt` | 未执行（任务约束）；依赖其实已全部满足 |
| [2/4] 清理旧构建 | `if exist build rmdir /s /q build` / `if exist dist rmdir /s /q dist` | ⚠️ **危险**，见风险 R1 |
| [3/4] 打包 exe | `python -m PyInstaller --noconfirm --clean GradeLab.spec` | 工具链齐备（PyInstaller 6.22.3）；本次未执行（耗时 + 会清空 dist） |
| [4/4] 生成安装包 | `%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe installer.iss` | ✅ ISCC 存在于脚本预期的第一个路径 |

第 4 步的降级分支：找不到 ISCC 时输出「未找到 Inno Setup，跳过安装包」并 `goto :done`，**仍返回 exit 0** —— 构建脚本会在「缺安装包」的情况下报告成功。

### 5.2 GradeLab.spec（onedir + 裁剪）

- 入口 `main.py`，`COLLECT name='GradeLab'` → `dist\GradeLab\{GradeLab.exe, _internal\}`，实测 255 个文件 475.5 MB。
- `datas`：`icon.ico`、`app/web`、`rapidocr_onnxruntime` 数据文件。**注意：`报告模板_软件开发报告.html` 没有打进包**。
- 裁剪：`QT_KEEP` / `PLUGIN_KEEP` / `LOCALE_KEEP` / `TRANSLATION_KEEP` 白名单；排除 qml 目录、`opengl32sw.dll`、MySQL 的 `libcrypto/libssl`、opencv ffmpeg 后端；`optimize=2`；`upx=True`（本机未装 UPX 时自动跳过）。
- `EXE(... console=False ...)`：**无控制台 → 自检失败时无任何输出**（直接导致 §2.5 的「静默」现象），且**未设置 `version=`**。
- `excludes` 里排除 `cryptography` / `Crypto`，与 `build\GradeLab\warn-GradeLab.txt` 的提示一致（pypdf/flask 的可选加密后端降级，pypdf 加密 PDF 会受影响）。

### 5.3 installer.iss

- 来源：`dist\GradeLab\*` → `{app}`；额外带 `icon.ico`、`installer\readme-zh.txt`（→`使用说明-中文.txt`）、`installer\readme-en.txt`（→`README-English.txt`）。
- 引用文件实测全部存在：`wizard-0.bmp`~`wizard-7.bmp`、`ChineseSimplified.isl`、两份 readme、`icon.ico`。
- 安装位置 `{localappdata}\Programs\GradeLab`、`PrivilegesRequired=lowest`（当前用户安装，无需管理员）、`ArchitecturesAllowed=x64compatible`。
- 向导含 8 帧动态背景（`SetTimer` + `CreateCallback`），中英双语 + 使用说明页。
- `MyAppURL = https://github.com/antent-co/GradeLab`，与 `app/update_check.py` 的 `GITHUB_REPO = "antent-co/GradeLab"` **一致**。

### 5.4 build.bat 之外的手工步骤（链路缺口）

`dist\` 里存在但 `build.bat` **完全不产出**的东西：

| 产物 | 现状 | 说明 |
|---|---|---|
| `GradeLab-1.0.1Beta-Portable.zip`（201 MB） | 存在 | README 把它写成「产物」，但没有生成脚本 |
| `GradeLab-src-1.0.1Beta.zip`（2.0 MB） | 存在 | 源码包，无生成脚本 |
| `GradeLab-1.0.1Beta.apk`（1.8 MB） | 存在 | 安卓产物，桌面脚本不涉及 |
| `SHA256.txt` | 存在于 `版本合集\1.0.1Beta\` | 无生成脚本 |
| `更新说明.md` | 存在于 `版本合集\1.0.1Beta\` | 无生成脚本 |

仓库里只有 3 个 bat：`run.bat`、`build.bat`、`androidstudio\gradlew.bat`。**发布链路的「便携包 / 源码包 / 校验值 / 发布说明」四步目前是纯手工、无脚本、无记录**，这是「后续迭代升级搞错」的高发点。

### 5.5 安卓 assembleRelease 配置检查（未实际构建）

| 检查项 | 结果 |
|---|---|
| Gradle Wrapper | ✅ `gradlew` / `gradlew.bat` / `gradle\` 存在 |
| SDK 路径 | ✅ `local.properties` → `sdk.dir=F:\Sdk`，且 `F:\Sdk` 真实存在（含 `build-tools 33.0.1 ~ 36.1.0`） |
| JDK | ⚠️ 不在 PATH；`C:\Program Files\Android\Android Studio\jbr\bin\java.exe` **存在** → 构建前需设 `JAVA_HOME` |
| 签名 | ✅ `androidstudio\gradelab-release.jks` + `keystore.properties`（`storeFile/storePassword/keyAlias/keyPassword` 齐全，口令未打印、未落盘） |
| 版本 | `versionCode = 101`，`versionName = "1.0.1Beta"` |
| release 配置 | R8 `optimization.enable = true` + `proguard-android-optimize.txt`；有 keystore 时自动用 release 签名 |
| Compose / SDK | `compileSdk = release(37)`、`minSdk 26`、`targetSdk 37`、Compose BOM |
| 历史构建记录 | `androidstudio\build-log.txt`：`BUILD SUCCESSFUL in 33s`，但那是 **assembleDebug**，不是 release |
| 结论 | 配置层面可构建；本次按任务要求**未执行** assembleRelease（需联网拉依赖 + CJK 路径，耗时不可控） |

---

## 6. README 与代码一致性抽查

| # | README 说法 | 实际 | 判定 |
|---|---|---|---|
| 1 | 产物含 `dist/GradeLab-<版本>-Portable.zip` | 文件存在，但 `build.bat` 不生成 | ⚠️ 偏差（来源不明） |
| 2 | 流程「安装依赖 → 清理 → PyInstaller → Inno Setup」 | 与 `build.bat` 一致 | ✅ |
| 3 | 配置文件 `%APPDATA%\SmartGrader\config.json` | `app/config.py` `APP_ID="SmartGrader"` + `%APPDATA%` 优先 | ✅ |
| 4 | 历史项目 `%APPDATA%\SmartGrader\projects.json` | `store.py:12` `app_dir()/"projects.json"` | ✅ |
| 5 | 批改记录 `<工作区>\.smartgrader\result_*.json` | `grading_service.py:51,870` `INTERNAL_DIR=".smartgrader"`、`result_{stamp}.json` | ✅ |
| 6 | `<工作区>\成绩单_*.xlsx` / `全班总成绩单_*.xlsx` | `grading_service.py:889,900` | ✅ |
| 7 | `<学生目录>\成绩报告单.png` | `SKIP_PREFIXES` 含「成绩报告单」 | ✅ |
| 8 | 项目结构列出 `app/` 约 12 个模块 | 实际 `app/` 33 个 + `pages/` 5 个；缺 `ocr_service` `project_analysis` `submission_guard/inspector/types` `template_*`(6 个) `archive_service` `lan_server` `preview_dialog` `result_dialog` `update_check` `web_safety` 等 | ⚠️ 严重滞后 |
| 9 | 「打包后可验证：`GradeLab.exe --render-report 报告模板_软件开发报告.html out.png`」 | 模板 html **未打进包**，必须在源码根目录执行；且本机实测打包版该命令**不出图** | ❌ 偏差 + 实测失败 |
| 10 | 「版本号位置」3 处 | 实际 6+ 处（含安卓 4 处） | ⚠️ 不完整 |
| 11 | 支持 `.rar`/`.7z`？ | README 明说「.rar / .7z 暂不支持」 | ✅ 自洽（根目录 `学生.rar` 不可直接导入） |
| 12 | 报告占位符清单 | `main.py::_render_probe` 的 record 与 `report_html.py::build_values` 的 key 集合与 README 列表吻合 | ✅ |

额外发现：`测试数据\学生项目\.gradelab\organized\...` 这个目录名**在代码里不存在**（全仓库只有 `.smartgrader`）。它属于外部/历史工具留下的痕迹，**不要误认为本版数据格式**，做数据迁移时以 `.smartgrader` 为准。

---

## 7. 数据与发布资产清单

| 路径 | 大小 | 内容 | 性质 | 建议 |
|---|---|---|---|---|
| `dist\` | **1734.8 MB** | 见下 | 构建产物 + **唯一的历史发布副本** | 见风险 R1 |
| `dist\GradeLab\` | 475.5 MB / 255 文件 | onedir 免安装版 | 产物 | 可重建 |
| `dist\GradeLab-1.0.1Beta-Portable.zip` | 201 MB | 便携包 | 发布资产 | 保留 |
| `dist\GradeLab-Setup-0.9.0 / 0.9.1 / 0.9.2 / 0.9.7 / 0.97.exe` | 226+226+226+135+135 MB | 历史安装包 | **只在 dist 存在**（`版本合集` 里没有） | ⚠️ 必须备份/归档 |
| `dist\GradeLab-src-0.9.2.zip` / `-0.97.zip` | 1.7 / 1.8 MB | 历史源码包 | **只在 dist 存在** | ⚠️ 必须备份 |
| `dist\GradeLab-Setup-1.0.1Beta.exe` | 152 MB | 当前安装包 | 发布资产 | 保留（与版本合集重复） |
| `dist\GradeLab-1.0.1Beta.apk` | 1.8 MB | 安卓 release 包 | 发布资产 | 保留 |
| `dist\GradeLab-src-1.0.1Beta.zip` | 2.0 MB | 源码包 | 发布资产 | 保留 |
| `build\` | 35 MB | PyInstaller 中间件（含 `warn-GradeLab.txt` 40 KB、`xref-GradeLab.html` 2.4 MB） | 产物 | 可删；`warn-GradeLab.txt` 值得留档 |
| `installer\` | 1.2 MB | 8 帧向导背景、中英 readme、`ChineseSimplified.isl` | **发布必需，源码级资产** | 必须保留 |
| `版本合集\1.0.1Beta\` | 481.4 MB | 4 个产物 + `SHA256.txt` + `更新说明.md` | 发布归档（规范样本） | 保留，后续版本照此归档 |
| `版本合集\GradeLab-Preview-1.0.1Beta.zip` | 137.8 MB | 预览版包 | 发布资产 | 保留（用途待确认） |
| `preview\template-page.html` | 31 KB | 模板页样例 | 设计参考 | 保留 |
| `.screenshots\` | 0 MB | 仅一个空 `.tmp` 目录 | 无 | 可删 |
| `报告模板_软件开发报告.html` | 15.6 KB | H5 模板 + **自检必需** | 源码级资产 | 必须保留 |
| `icon.png` 1.5 MB / `icon.ico` 138 KB | — | 图标（打包与安装包都用 ico） | 源码级资产 | 保留 |
| `示例_成绩报告单.png` | 204 KB | 示例报告 | 文档资产 | 保留 |
| `学生.rar` / `测试数据\` | 3.8 MB / — | 测试数据（含虚构学生信息，已 gitignore） | 测试资产 | 保留 |
| `deepseek-harness-dsh-v0.2.1-rc.2\` + `.zip` | 45 MB | 第三方参考工程（gitignore 明确禁止提交） | 无关 | 移出项目目录更干净 |

**SHA-256 校验（实测）**：`版本合集\1.0.1Beta\SHA256.txt` 里 4 个产物逐一比对——

```
OK   GradeLab-Setup-1.0.1Beta.exe
OK   GradeLab-1.0.1Beta-Portable.zip
OK   GradeLab-1.0.1Beta.apk
OK   GradeLab-src-1.0.1Beta.zip
```

发布归档自身的完整性是可信的。

---

## 8. 已知风险与「迭代前必查」清单

### 8.1 风险清单（按严重度）

| 编号 | 风险 | 证据 | 影响 |
|---|---|---|---|
| **R1** | **`build.bat` 第 2 步 `rmdir /s /q dist` 会删掉唯一的历史发布产物** | `dist` 里 0.9.0 / 0.9.1 / 0.9.2 / 0.9.7 / 0.97 的安装包与 0.9.2 / 0.97 源码包**只在 dist 存在**（`版本合集` 只有 1.0.1Beta）；dist 合计 1734.8 MB | 一次正常打包就永久丢失历史版本，且无 git 可恢复 |
| **R2** | **打包版自检链路失效，发布质量闸门形同虚设** | `--render-report` ≈4 s 静默退出无 PNG；`--ocr-test` ≈8 s 无输出；`console=False` 导致无任何可读日志 | 打包后「报告图生成不了 / OCR 挂了」这类问题无法在发布前发现 |
| **R3** | **无版本控制 + 版本号多点硬编码** | 无 `.git`、git 不在 PATH；版本号分布在 config / iss 2 处 / build.bat / README 2 处 / CHANGELOG / 安卓 4 处 / 更新说明 | 迭代极易漏改，出现「安装包写的版本和程序里不一样」 |
| R4 | 打包版无法离屏自动化（缺 `qoffscreen.dll`） | §2.6，`platforms\` 只有 `qwindows.dll` | 无法做 CI 式冒烟，只能在有桌面会话时跑 |
| R5 | PySide6 6.12.0 远新于 `requirements.txt` 的 `>=6.6` | §3；`spec` 的 Qt 裁剪白名单按 6.x 闭包手写 | Qt 小版本升级可能新增 DLL/插件依赖，被白名单误裁 → 出现「本机能跑、打包崩」 |
| R6 | 传递依赖未固定（onnxruntime 1.28 / opencv 5.0 / numpy 2.4） | §3；spec 专门剔除 `opencv_*ffmpeg*` | 换机器重建结果不可复现 |
| R7 | 发布链路的手工步骤无脚本（便携包 / 源码包 / SHA256 / 更新说明） | §5.4 | 每次发版靠记忆，命名与内容易错位 |
| R8 | 版本日期与 CHANGELOG 时效性冲突 | CHANGELOG `2026-10-28` vs 更新说明 `2026-11-11`；CHANGELOG 仍称最新 Release 为 V0.9.7 | 对外发布说明自相矛盾 |
| R9 | `requests` 的 urllib3/charset_normalizer 版本不匹配告警 | §2.1 | 用户机日志噪声；极端情况下影响 requests 行为 |
| R10 | WebEngine profile 未释放 | `Release of profile requested but WebEnginePage still not deleted` | 批量渲染/进程内多次初始化时可能不稳定 |
| R11 | `GradeLab.exe` 无文件版本资源 | §4 #15 | 用户「属性」看不到版本，第三方工具无法核对 |

### 8.2 迭代前必查（源自 CHANGELOG 的高频问题）

**A. 每次改版本号必查（6 处）**

1. `app/config.py` → `APP_VERSION`
2. `installer.iss` → `#define MyAppVersion` **和** `VersionInfoVersion`
3. `build.bat` 第 31 行提示的文件名
4. `README.md` 第 9 行 + 第 287 行版本小节
5. `CHANGELOG.md` 标题与日期（并与 `版本合集\<ver>\更新说明.md` 的发布日期对齐）
6. 安卓 4 处：`app/build.gradle.kts`（`versionCode` 必须递增 + `versionName`）、`UpdateChecker.kt`、`GradeLabApp.kt`、`assets/web/index.html`

**B. 每次打包必查**

1. 先把 `dist\` 里历史产物移出/备份，**再**跑 `build.bat`（否则被 R1 清空）
2. `build\GradeLab\warn-GradeLab.txt` 有无新增的 `missing module`（尤其 rapidocr / onnxruntime / webengine / flask）
3. `dist\GradeLab\_internal\PySide6\plugins\platforms\qwindows.dll` 存在
4. `_internal\PySide6\QtWebEngineProcess.exe` + `resources\*.pak` + `translations\qtwebengine_locales\zh-CN.pak` 存在
5. `_internal` 里没有被误塞 MySQL 的 `libcrypto-3-x64.dll` / `libssl-3-x64.dll`
6. 打包体积：onedir 约 475 MB、安装包约 152 MB、便携包约 200 MB——明显偏离要查 spec 裁剪
7. 打包版 GUI 启动 10 秒不崩（本次 ✅）
8. 打包版 `--render-report` / `--ocr-test` 出结果（**当前 ❌，需先修**）

**C. 沿 CHANGELOG 历史高频问题回归**

| 历史问题 | 回归点 |
|---|---|
| 报告图过长 / 被 3000px 裁切、留白过多 | 长评语 + 空字段学生的 PNG 高度自适应；空区块是否被移除 |
| H5 模板回退 | 选一个坏模板，确认自动回退内置版式且不空白 |
| 成绩单姓名错乱 / 平铺分组错 | 平铺 `学号_姓名_题名.ext` 工作区；无名单时姓名解析 |
| 名单自动识别 | 无名单 / 有 `学生名单.xlsx` / 表格含合并单元格 |
| 压缩包提交 | `.zip`、`.tar.gz`、加密 zip、`.rar`（应跳过并标注原因） |
| Zip Slip / 路径越界（0.97 安全修复） | 局域网文件管理 `..\`、盘符、保留设备名 |
| 局域网访问口令 | 错误口令 400、正确放行、超限 429、未通过时业务接口 401 |
| API 404 / `/v1` | 接口地址带与不带 `/v1` |
| 反提示词注入 | `<<<SUBMISSION_START>>>` 中和、零宽字符、要求满分 |
| 分项与总分矛盾 | 以分项之和为准，状态写入 JSON 与 Excel「状态」列 |
| OCR 降级 | 删掉/替换 OCR 模型，确认只标注原因不阻断批改 |
| 安装包体积回退 | 215 MB → 129 MB 的历史优化不能被新依赖吃掉 |
| 主题/背景图 | 深/浅/跟随系统、GIF 背景、换机后路径失效回退 |

**D. 安卓发版前**

1. `JAVA_HOME` 指向 `C:\Program Files\Android\Android Studio\jbr`
2. `local.properties` 的 `sdk.dir=F:\Sdk` 有效
3. `keystore.properties` + `gradelab-release.jks` 与本机一致（**丢失后无法覆盖升级已装 release 包**）
4. `versionCode` 递增
5. `gradlew assembleRelease` 后用 `aapt dump badging` 核对 `versionName/versionCode`（本机 `F:\Sdk\build-tools\36.x\aapt.exe` 可用）

---

## 9. 附录：本次实测命令（可复现）

```powershell
# 1) 静态检查
python -m compileall -q main.py app

# 2) 源码启动冒烟（15 秒）
$env:QT_QPA_PLATFORM="offscreen"; python main.py

# 3) 源码渲染自检（offscreen，需文件权限不受限）
$env:QT_QPA_PLATFORM="offscreen"
python main.py --render-report 报告模板_软件开发报告.html $env:TEMP\selfcheck.png

# 4) 源码渲染自检（默认平台，最接近真机）
Remove-Item Env:QT_QPA_PLATFORM
python main.py --render-report 报告模板_软件开发报告.html $env:TEMP\selfcheck_win.png

# 5) 打包版自检（当前失败，留作回归对照）
dist\GradeLab\GradeLab.exe --render-report 报告模板_软件开发报告.html $env:TEMP\pkg.png
dist\GradeLab\GradeLab.exe --ocr-test 示例_成绩报告单.png $env:TEMP\ocr.txt

# 6) 依赖
python -c "import importlib.metadata as m;print(m.version('PySide6'))"

# 7) 发布资产校验
Get-Content 版本合集\1.0.1Beta\SHA256.txt | % { if ($_ -match '^([0-9a-f]{64})\s+(.+)$') { "$($matches[2]) " + ((Get-FileHash (Join-Path '版本合集\1.0.1Beta' $matches[2].Trim()) -Algorithm SHA256).Hash.ToLower() -eq $matches[1]) } }
```

> 环境提示：本机 `pwsh` 的 `Get-Content` 默认按 ANSI 解码，直接读 UTF-8 中文 md 会显示乱码（如 `鎵规敼`）。核对中文文件请加 `-Encoding UTF8` 或用编辑器打开，别误判为文件损坏——`版本合集\1.0.1Beta\更新说明.md` 实测是**正常 UTF-8**。
