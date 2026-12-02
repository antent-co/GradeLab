# GradeLab · 智能批改台

面向教师的桌面批量批改工具：把学生提交整理成工作区，调用大模型逐份评分，自动生成个人成绩报告（PNG）、成绩单与全班总成绩单（Excel）。

- 界面：Python + PySide6（Qt Widgets），液态玻璃风格、背景缓慢流动、深/浅色主题
- 批改：DeepSeek 默认接口，也可接入任意 OpenAI 兼容接口；模型只接收文本，不接触文件系统
- 打包：PyInstaller（onedir）+ Inno Setup（安装包 / 便携版）

当前版本：**V1.0.2**

---

## 项目简介

一次作业往往有几十份提交。逐份打开、对照要求写评语、再汇总成绩，是大量重复劳动。GradeLab 把这条链路固定成一个可复用的流程：

1. 把学生提交按约定放进一个工作区（一人一目录，或 `学号_姓名_题名.py` 平铺）；
2. 导入名单，或让程序自动识别「学生名单」表格；
3. 用一段自然语言描述批改要求，按需附上评分规则、考卷、参考答案；
4. 程序在本地把每份提交转成文本，逐份调用大模型评分；
5. 自动生成个人报告 PNG（写回学生目录）、成绩单 Excel，以及带排名与统计的全班总成绩单。

### 适合场景

- 高校 / 培训机构的软件设计、程序设计类课程作业
- 需要批量批改客观题与主观题的普通作业、测验
- 希望把评分标准沉淀为固定流程的教研场景

### 两种批改模式

| 模式 | 适用 | 评分方式 | 附加材料 |
|---|---|---|---|
| 工程批改 | 软件项目、设计文档 | 功能 40 / 实用性 40 / UI 20 | 成绩单模板、H5 报告模板 |
| 教学批改 | 作业、试卷 | 按题号逐项给分 + 总分等级 | 考卷、参考答案 |

切换模式时，主页背景色调与底栏可选项会一起变化。

### 设计取向

- **本地优先**：文件读取、Excel 生成、报告渲染全部在本机完成；只有整理后的文本会发给模型，模型不接触文件系统
- **结果可追溯**：每次批改都会在工作区 `.smartgrader/result_*.json` 留下完整记录
- **模型可替换**：默认 DeepSeek，也可接任意 OpenAI 兼容接口，自动兼容带/不带 `/v1` 的路径
- **版式可替换**：内置工程版与教学版报告，工程模式还支持自定义 H5 模板
- **开箱可用**：提供免安装 exe 与安装包；安装包按当前用户安装，无需管理员权限，自带卸载程序

### 技术栈

Python 3.11 · PySide6（Qt Widgets / QPainter / Qt WebEngine） · openpyxl · python-docx · pypdf · PyInstaller · Inno Setup

---

## 功能一览

| 模块 | 说明 |
|---|---|
| 双模式 | 主页胶囊按钮切换「工程批改 / 教学批改」，背景色调与底栏选项随之变化 |
| 工程批改 | 按功能 40 / 实用性 40 / UI 20 三维评分，生成软件设计报告 |
| 教学批改 | 可额外提供考卷、参考答案，按题号逐项给分并生成教学版报告 |
| 批量批改 | 每个学生一份，自动识别学号、姓名、班级；批改时显示进度卡片，支持暂停 / 继续 |
| 批改结果 | 批改完成后逐人查看分数、等级、状态、评语、分项与报告要点；按需导出成绩单 Excel、总成绩单与 PNG 报告 |
| 作业预览 | 批改前按学生查看类型、工程识别、文件清单、文本与 OCR；支持搜索、统计卡片、工程分析页与一键复制 |
| 报告 | 全方位项目报告 PNG：概览、功能模块、技术实现、工程质量、实用性、UI、总结与展望；版式自适应内容高度 |
| 成绩单 | 按模板填充，无模板时生成标准成绩单；另生成含排名与统计的全班总成绩单 |
| 名单 | 从 xlsx / csv 读取；表格无法识别时可调用 API 转写；也可自动发现「学生名单」文件 |
| 可选材料 | 评分规则、考卷、参考答案、成绩单模板、H5 报告模板 |
| 历史项目 | 搜索、排序、查看批改详情、打开工作区；右键菜单支持删除、多选、取消，可批量删除 |
| 主题 | 深色 / 浅色 / 跟随系统；字体大小、显示大小、字体颜色、背景颜色、背景图片 |
| 背景图片 | 支持 png / jpg / jpeg / webp / bmp / gif，按窗口比例铺满并居中裁切 |

---

## 支持的文件与目录结构

### 可读取的文件

- 源码：`.py .c .h .cpp .cc .hpp .java .kt .cs .js .ts .vue .go .rs .swift .php .rb .sql .html .css .json .xml .yml .yaml .toml .ipynb .asm .s .vb .fs .scala .groovy .pl .r .sol .vhd .ino` 等
- 构建与工程配置：`Makefile`、`CMakeLists.txt`、`build.gradle(.kts)`、`settings.gradle(.kts)`、`AndroidManifest.xml`、`gradle.properties`、`libs.versions.toml`、`proguard-rules.pro`、`package.json`、`pom.xml`、`Cargo.toml`、`go.mod`、`*.sln`、`*.csproj`、`*.vcxproj`、`*.props`、`*.rc`、`*.spec`、`*.iss`、`*.nsi`、`*.pro`、`*.cmake`、`*.gradle` 等
- 可执行文件：`.exe .dll`，用 PE 静态分析读取架构、GUI/Console、.NET/原生、是否签名与导入 DLL，不解包、不运行
- 压缩包：`.zip`、`.tar`、`.tar.gz`、`.tgz`；加密 zip 会先尝试用压缩包名称、同目录与包内 txt/md 中的密码解压，找不到密码则跳过该压缩包。`.rar` / `.7z` 暂不支持
- 文档：`.txt .md .docx .pdf`
- 表格：`.xlsx .xlsm .csv`

PDF 依赖文本层；扫描件（纯图片 PDF）无法提取文字，会提示读取失败。

### 工程识别

批改前会在本地生成一段工程摘要，随提交内容一起交给模型，预览界面也会显示：

- 工程类型：Android、C/C++、.NET / Windows、Python、Web 前端、Java / Kotlin、构建配置、Windows 可执行程序
- 构建系统：Gradle、CMake、Make、MSBuild / Visual Studio、qmake、Maven、Cargo、Go Modules、npm、PyInstaller、Inno Setup、NSIS、WiX
- 框架 / 技术栈：Android SDK、Jetpack Compose、Kotlin、Qt、OpenCV、WPF、WinForms、React / Next、Vue、Flask、Django、FastAPI
- Android 工程：包名、minSdk / targetSdk、Activity / Service / Receiver / Provider 数量、权限、Gradle 关键配置与主要依赖
- 入口文件：`main.c`、`MainActivity.kt`、`Program.cs`、`main.py` 等
- 可执行文件：架构、子系统、.NET / 原生、EXE / DLL、签名状态、导入 DLL、体积

### 目录结构 A：一人一个文件夹

```
工作区/
  2024001_张伟/
    main.py
    utils.py
  2024002_王芳/
    main.py
```

### 目录结构 B：平铺提交（文件名带学号姓名）

```
学生/
  作业要求.txt
  学生名单.xlsx
  作业/
    2021010101_王心怡_成绩统计.py
    2021010102_李梓涵_成绩统计.py
```

程序会自动把 `学号_姓名_题名.ext` 的每个文件识别为一份提交；选择外层「学生」目录也会自动下钻到 `作业` 并拆分。

### 名单自动识别

若未手动导入名单，程序会在工作区及其上级目录寻找文件名含「名单 / 学生」的 `.xlsx/.xlsm/.csv`，读取成功即自动使用（界面「名单」显示人数）。
没有名单时，会从 `学号_姓名_题名` 文件名中解析学号与姓名（班级留空）。

---

## 快速开始（源码运行）

环境：Windows 10/11 x64，Python 3.11+。

```bat
pip install -r requirements.txt
python main.py
```

也可直接双击 `run.bat`。

### 使用流程

1. 主页选择模式（工程 / 教学）。
2. 点「工作区」选择学生提交所在目录（教学模式显示为「作答目录」）。
3. 点「名单」导入学生名单（可跳过，程序会尝试自动识别）。
4. 按需选择底栏可选项：成绩单模板、评分规则、考卷、参考答案、报告单模板。
5. 在输入框描述批改要求（Ctrl + Enter 发送），开始批改。
6. 批改完成后自动打开「批改结果」，逐人查看详情，并按需导出成绩单 Excel、全班总成绩单或 PNG 报告单。

---

## API 设置

- 默认：DeepSeek，接口地址 `https://api.deepseek.com`，默认模型 `deepseek-flash`
- 自定义：任意 OpenAI 兼容接口，填写接口地址、模型名称、API Key
- 设置页会显示「实际请求地址」；请求自动兼容带/不带 `/v1` 的路径，并对 429/500/503 自动重试
- 「查看 API 契约」可复制批改 JSON 契约与表格转写提示词，便于对接其他服务

模型只接收程序整理好的文本并返回 JSON，不会直接读取或写入任何文件；本地读写均由程序完成。

---

## 打包与安装包

```bat
build.bat
```

流程：安装依赖 → 清理 `build/`、`dist/` → PyInstaller 打包 → Inno Setup 生成安装包。

产物：

- `dist/GradeLab/GradeLab.exe`：免安装版（onedir，需连同 `_internal` 目录一起使用）
- `dist/GradeLab-<版本>-Portable.zip`：免安装便携包
- `dist/GradeLab-Setup-<版本>.exe`：安装包（当前用户安装到 `%LOCALAPPDATA%\Programs\GradeLab`，含开始菜单快捷方式，可选桌面快捷方式，自带卸载程序）

生成安装包需要 Inno Setup 6；未安装时可执行：

```bat
winget install JRSoftware.InnoSetup
```

### 版本号位置

升级版本时同步修改：

- `app/config.py` 的 `APP_VERSION`
- `installer.iss` 的 `#define MyAppVersion`
- `build.bat` 末尾提示的文件名

---

## 自定义 H5 报告模板

在底栏选择 `.html` 模板后，工程批改会用 Qt WebEngine 渲染整页并截图。模板中使用 `{{占位符}}`，未提供的占位符会被清空。

可用占位符：

```
student_id  student_name  student_class  total_score  score_color_class  level  comment
project_topic
software_name  software_subtitle  software_type  tech_stack  software_theme
project_overview  project_background
main_features  feature_modules  feature_highlights  feature_improvements
tech_architecture  core_implementation  code_quality
build_deploy  testing_quality  security_quality  innovation
target_scope  target_audience  utility_highlights  utility_improvements
ui_appearance  ui_evaluation  summary_outlook
feature_score  utility_score  ui_score
```

`score_color_class` 会按分数返回 `score-red / score-yellow / score-green / score-bright-green / score-gold`。
教学模式使用内置教学版式报告，不使用 H5 模板。

---

## 配置文件与数据

| 路径 | 内容 |
|---|---|
| `%APPDATA%\SmartGrader\config.json` | API、主题、上次工作区等设置 |
| `%APPDATA%\SmartGrader\projects.json` | 历史项目记录 |
| `<工作区>\.smartgrader\result_*.json` | 每次批改的完整结果 |
| `<工作区>\成绩单_*.xlsx` | 成绩单 |
| `<工作区>\全班总成绩单_*.xlsx` | 全班总成绩单（含排名、统计、分数段） |
| `<学生目录>\成绩报告单.png` | 个人报告（多人共用目录时文件名为 `学号_姓名_题名_成绩报告单.png`） |

---

## 常见问题

**提示接口 404**
接口地址填到 `/v1` 为止，不要带 `/chat/completions`；设置页的「实际请求地址」可用于核对。

**只识别到很少的提交**
确认工作区层级：要么每个学生一个子目录，要么使用 `学号_姓名_题名.ext` 的平铺命名。程序在识别过少时会自动下钻一层。

**姓名显示成整串文件名**
说明没有可用名单。导入「学生名单.xlsx」后重新批改即可；或确保文件名符合 `学号_姓名_题名`。

**报告是空白/生成失败**
H5 模板不可用时会自动回退到内置版式；若仍失败，检查模板占位符与图片路径。

**换电脑后背景图片丢失**
背景图以文件路径保存，原图移动或删除后会回落到默认渐变，重新选择即可。

---

## 项目结构

```
GradeLab/
  app/
    config.py           配置读写与默认值
    theme.py            调色板与全局 QSS
    widgets.py          液态玻璃控件、动态背景、模式胶囊、新建任务按钮
    main_window.py      主窗口与侧栏导航
    pages/
      home_page.py      工作台：模式切换、工作区/名单、批改流程
      history_page.py   历史项目
      settings_page.py  设置：API、主题、背景图片
    grading_service.py  扫描分组、读取文本、调用模型、生成成绩单与报告
    excel_service.py    名单读取、成绩单填充、总成绩单与统计
    report_renderer.py  内置报告 PNG 绘制（工程版 / 教学版）
    report_html.py      H5 模板渲染（Qt WebEngine）
    llm_client.py       OpenAI 兼容接口客户端
    workers.py          后台线程
    models.py / contract.py / store.py / table_ai.py
  main.py               程序入口（含 --render-report 自检）
  GradeLab.spec         PyInstaller 配置
  installer.iss         Inno Setup 配置
  build.bat / run.bat
  requirements.txt
  icon.png / icon.ico
  报告模板_软件开发报告.html
```

### 自检命令

打包后可验证 H5 渲染链路：

```bat
GradeLab.exe --render-report 报告模板_软件开发报告.html out.png
```

---

## 版本

- 1.0.2：设置页新增「AI 风险复核」开关与正常件抽检比例；教师管理站新增「成绩与下发 / 学生账号」页签（下发、软撤回、排除原因、报告预览、工作区一致性阻断）；学生端改为「提交作业 / 我的提交 / 我的成绩」三页签，成绩只显示本人最新已下发结果；新增当前结果指针，撤销后不下发旧版本；成绩 DOM 统一清空、退出登录与切换身份重置页签
- 1.0.1（正式版）：批改结果窗新增 AI 复核对话与单学生修订（可撤销）、六态风险状态与代码相似度检测、批改完成询问条与工作区变更守卫；新增成绩局域网发布与提交端「我的成绩」；桌面端加入动效层与自绘标题栏；完善局域网工作区提交端（账号注册 / 登录、访问口令、管理后台、分片续传）；修复结果窗状态徽标叠影与分数分布缺档位标签
- 1.0.1 Beta：设置页新增「关于」卡片，提供 GitHub 仓库 / Release 入口并可从 GitHub 拉取最新版本判断是否为旧版本；安卓端同步加入同一入口与检查更新，设置内页切换加入淡入淡出动画
- 0.97：新增「模板」页（AI 引导创建成绩报告单模板、H5 预览、管理模板、导入自定义 HTML）；新增局域网批改 Beta（Web 界面、注册登录、访问口令、文件管理、压缩包自动解压）；Web 端适配手机 / 平板；修复 Zip Slip 解压越界；安装包体积从 215 MB 降到约 129 MB
- 0.9.2：背景缓慢流动、模式切换改变背景色调、主题支持自定义背景图片（含 GIF）；修复平铺提交的分组、名单自动识别与总成绩单姓名错乱问题
- 0.9.1：支持「学号_姓名_题名」平铺提交
- 0.9.0：双模式（工程/教学）、模式胶囊、新建任务、教学版报告
