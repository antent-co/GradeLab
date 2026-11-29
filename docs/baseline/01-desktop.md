# GradeLab 桌面端架构基线

| 项 | 内容 |
|---|---|
| 项目 | GradeLab（智能批改台）Windows 桌面端 |
| 根目录 | `C:\Users\27401\Desktop\开发\poject` |
| 版本 | V1.0.1Beta（`app/config.py::APP_VERSION`） |
| 环境 | Python 3.11.6 / PySide6 6.12.0 / Flask 3.1.0；openpyxl、python-docx、pypdf、rapidocr_onnxruntime、pefile 均已安装 |
| 调研范围 | `main.py` + `app/` 全部模块（39 个 Python 文件，约 14.2k 行）+ `app/web/` + 构建脚本 |
| 调研方式 | 只读通读 + 只读语法编译自检；**未修改任何源码、配置、版本号**；问题只记录不修 |
| 文档性质 | 架构基线（Baseline），后续改动的对照基准 |

---

## 0. 一页结论

1. **批改服务只负责"算分 + 落 JSON"**。桌面端调用 `grade_project(...)` 时固定传 `generate_sheet=False / generate_reports=False / generate_summary=False`，Excel 与 PNG/H5 报告单全部在 `GradingResultDialog._export()` 里现场生成。服务只额外产出 `report_targets`（谁、放在哪个目录、叫什么文件名）。
2. **"契约字段"是典型的多处镜像结构**：同一批字段同时存在于提示词 Schema、归一化函数、内置 PNG 渲染、H5 占位符、结果窗口详情、Excel 列识别 6 处以上；新增/改名一个字段需要同步改 6 处，漏改不会报错，只会静默显示为空。
3. **报告文件命名规则有两套实现**，`grading_service.grade_project` 与 `history_page._report_targets` 判定"是否需要文件名前缀"的逻辑不一致；教学批改与工程批改共用同名 `成绩报告单.png`，存在互相覆盖的实际风险。
4. **局域网批改是"可信局域网 + HTTP"模型**：Zip Slip/路径穿越/体积限制/限流做得比较完整，但无 TLS、无 CSRF token、注册开放、API Key 加密是无完整性校验的 XOR 流，只能在内网使用。
5. **主要技术债**：4 个千行级文件（`template_page.py` 1542、`home_page.py` 1356、`settings_page.py` 1016、`lan_server.py` 978）；报告渲染与 H5 预览在 UI 线程同步执行；退出时 `QThread.wait(3000)` 只有 3 秒上限，超时仍会销毁窗口。
6. **无自动化测试**：仓库内没有 pytest/unittest 用例，验证依赖 `py_compile`、`--render-report`、`--ocr-test` 三个人工/探针手段（本文第 8 章）。

---

## 1. 目录与文件职责

### 1.1 顶层文件

| 文件 | 职责 | 要点 |
|---|---|---|
| `main.py` | 程序入口 | 建 `QApplication`、设元信息与图标、解析 `--render-report` / `--ocr-test` 探针、组装 `Config`→`ProjectStore`→`MainWindow` |
| `run.bat` | 源码运行 | `python main.py` |
| `build.bat` | 一键打包 | pip 安装依赖 → 清 `build/dist` → `PyInstaller GradeLab.spec` → `ISCC installer.iss` |
| `GradeLab.spec` | PyInstaller 配置 | onedir 构建；裁剪 Qt 运行库/插件/语言包；`datas` 含 `icon.ico`、`app/web`、RapidOCR 数据 |
| `installer.iss` | Inno Setup | 中/英双语、8 帧动态背景、安装前使用说明页、版本号硬编码 |
| `requirements.txt` | 运行/构建依赖 | 9 项，见文件 |
| `报告模板_软件开发报告.html` | 内置 H5 报告模板 | 35 个 `{{占位符}}`，供 `--render-report` 与用户导入参考 |
| `README.md` / `CHANGELOG.md` | 文档 | 版本号、目录结构、自检命令 |
| `测试数据/学生项目/` | 样例工作区 | 20 个学生目录 + 平铺文件，可用于扫描/预览验证 |
| `dist/`、`build/`、`版本合集/` | 构建产物与历史发布 | 不参与运行逻辑 |

### 1.2 `app/` 核心模块

行数为通读计数（`≈`，含空行）。

| 模块 | 行数 | 职责 | 主要类 / 函数 |
|---|---|---|---|
| `config.py` | ≈183 | 配置目录解析、JSON 读写、点号路径访问、默认值合并、旧模型名迁移 | `app_dir()`、`Config`、`DEFAULTS`、`_merge()`、`_writable()` |
| `models.py` | ≈35 | 数据模型 | `Student`、`GradingResult`（dataclass，均带 `to_dict`） |
| `store.py` | ≈50 | 历史项目持久化（`projects.json`） | `ProjectStore.all/add/update/delete` |
| `theme.py` | ≈611 | 亮/暗调色板、全局 QSS 模板、系统深浅色探测 | `PALETTES`、`QSS_TEMPLATE`、`build_qss()`、`apply()`、`resolve_mode()`、`system_is_dark()` |
| `widgets.py` | ≈737 | 液态玻璃视觉控件与动效 | `GlassBackdrop`、`ModePill`、`ShimmerBar`、`NewTaskButton`、`fade_in()`；`GlassSwitch` 为**未被引用的死代码** |
| `main_window.py` | ≈191 | 主窗口骨架：侧栏导航 + 4 页 `QStackedWidget`、主题/背景应用、LAN 自启、退出清理 | `MainWindow`、`_build_ui()`、`navigate()`、`_apply_theme()`、`closeEvent()`、`refresh_api_status()` |
| `workers.py` | ≈236 | 全部后台线程（QThread + Signal） | `GradingWorker`（暂停/停止）、`AiImportWorker`、`ApiTestWorker`、`TemplateQuestionWorker`、`TemplateBuildWorker`、`UpdateCheckWorker`、`PreviewScanWorker` |
| `llm_client.py` | ≈153 | OpenAI 兼容客户端；URL 纠错、重试、降级、错误中文映射 | `chat()`、`resolve_api_config()`、`request_candidates()`、`normalize_base_url()`、`LLMError` |
| `contract.py` | ≈103 | 与模型的 JSON 契约与解析工具 | `GRADING_JSON_SCHEMA`、`TABLE_PARSE_SYSTEM`、`parse_json_object()`、`normalize_students()` |
| `grading_service.py` | ≈978 | 批改主流程：扫描分组→读文本→拼提示词→调模型→归一化→落 JSON→（可选）Excel/报告 | `collect_submissions()`、`_scan_groups()`、`_flat_submissions()`、`_expand_archives()`、`extract_text()`、`_submission_text()`、`_build_messages()`、`grade_project()`、`build_student_index()`、`resolve_student()`、`SYSTEM_PROMPT`、`TEACHING_SYSTEM_PROMPT`、`REPORT_TEXT_KEYS` |
| `submission_types.py` | ≈233 | 文件类型识别、语言/构建标签、提交类型分类、**生成物判定** | `CODE_LANG`、`SUPPORTED_EXT/NAMES`、`file_kind()`、`file_label()`、`classify()`、`is_generated_output()`、`language_of()` |
| `submission_guard.py` | ≈159 | 提交内容安全：零宽字符、边界标记中和、注入/作弊规则、Base64 解码探测、雷同检测 | `detect_flags()`、`neutralize_markers()`、`find_duplicates()`、`RULES` |
| `submission_inspector.py` | ≈212 | 作业预览：复用扫描与文本提取，产出结构化的 `SubmissionPreview` | `build_previews()`、`FilePreview`、`SubmissionPreview` |
| `archive_service.py` | ≈305 | 压缩包解压（zip/tar），加密 zip 口令猜测，Zip Slip 防护 | `extract_archive()`、`_extract_zip()`、`_extract_tar()`、`_safe_parts()`、`display_rel()`、`is_archive()` |
| `project_analysis.py` | ≈329 | 工程识别：语言/构建系统/框架/入口/Android 清单/PE 静态分析 | `analyze()`、`analysis_lines()`、`_android_info()`、`_pe_summary()`、`ProjectAnalysis` |
| `excel_service.py` | ≈521 | 名单读取、表格转文本、成绩单按模板填充/默认表、全班总成绩单与统计 | `read_student_list()`、`find_student_roster()`、`sheet_to_text()`、`write_score_sheet()`、`_fill_template()`、`_write_default()`、`write_class_summary()`、`_write_stats_sheet()`、`_detect_header()` |
| `ocr_service.py` | ≈157 | RapidOCR 懒加载、单例、串行推理、磁盘缓存与裁剪 | `extract_image_text()`、`ocr_available()`、`_load_engine()`、`_parse_output()`、`_prune_cache()` |
| `report_renderer.py` | ≈747 | 内置 PNG 报告单（QPainter 手绘）：工程版多维报告 + 教学版简版 | `render_report()`、`render_teaching_report()`、`safe_filename()`、`score_color()`、`metallic()`、`_estimate_canvas_height()` |
| `report_html.py` | ≈239 | H5 模板渲染：占位符填充 + WebEngine 截图 | `HtmlReportRenderer`、`build_values()`、`score_class()`、`COMPACT_CSS`、`CLEANUP_JS` |
| `web_safety.py` | ≈72 | 渲染不可信 HTML：去脚本/iframe/事件属性 + 全局拦截非内联请求 | `sanitize_html()`、`secure_view()`、`_BlockRemote` |
| `template_store.py` | ≈107 | 报告单模板持久化（JSON + 预览 PNG） | `TemplateStore.list/load/save/delete/import_file/preview_path` |
| `template_ai.py` | ≈377 | 模板创建向导的模型调用：下一问、换选项、填表、生成模板、生成 H5 预览 | `next_question()`、`refresh_options()`、`refresh_single_option()`、`fill_fields()`、`build_template()`、`build_preview_html()`、`TYPE_QUESTION`、`ENGINEERING_MOCK`、`TEACHING_MOCK` |
| `template_fields.py` | ≈32 | 高级创建"大表格"字段定义 | `FIELDS`、`FIELD_KEYS`、`empty_fields()`、`mode_label()` |
| `template_sections.py` | ≈134 | 分步创建的步骤与字段定义 | `STEPS`、`PART_FIELDS`、`COMMENT_STEP`、`empty_values()`、`section_text()`、`build_sections()` |
| `template_preview.py` | ≈422 | 模板预览：本地 QWidget 版式 + WebEngine 渲染 H5；导入 HTML 模板预览 | `render_template_preview()`、`render_html_preview()`、`render_imported_html()`、`IMPORT_MOCK` |
| `template_manager.py` | ≈256 | 管理模板对话框：列表、分组、切换当前、编辑、删除 | `TemplateManagerDialog` |
| `template_picker.py` | ≈127 | 工作台模板选择弹窗（含"系统默认"入口与导入） | `TemplatePickerPopup` |
| `table_ai.py` | ≈38 | 表格无法规则识别时用 API 转写名单 | `parse_students_with_ai()` |
| `update_check.py` | ≈64 | GitHub Release 检查与版本比较 | `fetch_latest_release()`、`version_key()`、`is_newer()`、`GITHUB_*` |
| `lan_server.py` | ≈978 | 局域网批改服务（Flask + 线程）：鉴权、口令、用户数据、文件管理、批改任务、历史 | `LanServer`（`start/stop`、`verify_gate`、`register/verify`、`create_job/_run_job`、`_safe_extract_zip`、`_build_app`）、单例 `lan_server` |

### 1.3 `app/pages/`

| 页面 | 行数 | 职责 | 关键信号 / 入口 |
|---|---|---|---|
| `home_page.py` | ≈1356 | 工作台：模式胶囊、工作区与名单、可选材料（考卷/答案/规则/两个模板）、聊天式批改、进度卡（暂停/继续/停止）、统计卡、结果窗口、导出回填 | `project_saved`、`mode_changed`；`_send()`、`_on_succeeded()`、`_apply_export_result()`、`start_new_task()`、`shutdown()`、`_preview_submissions()` |
| `template_page.py` | ≈1542 | 模板创建：落地页 / 选择方式 / AI 向导 / 确认页 / 大表格 / 分步创建 / 预览保存 | `TemplatePage`；`_start_wizard()`、`_next()`、`_build_from_fields()`、`_render_step()`、`_save_template()`、`_edit_template()` |
| `history_page.py` | ≈362 | 历史项目：搜索、排序、多选删除、右键菜单、复用结果窗口并回填导出 | `open_workspace`；`refresh()`、`_show_result()`、`_load_result()`、`_report_targets()` |
| `settings_page.py` | ≈1016 | 设置：API（DeepSeek/自定义 + 测试 + 契约查看）、局域网（开关/端口/口令/共享 Key/地址）、主题（深浅/字号/缩放/背景图/字色/底色）、关于（版本/仓库/检查更新） | `theme_changed`；`_sync_from_config()`、`_on_api_changed()`、`_on_lan_toggle()`、`_test_api()`、`_check_update()`、`_reset_all()` |

### 1.4 `app/web/`（局域网前端）

| 文件 | 行数 | 职责 |
|---|---|---|
| `index.html` | 218 | 单页应用骨架：登录/口令层 + 应用壳（工作台/模板/文件管理/历史/设置）；版本号 `V1.0.1Beta` 硬编码 |
| `app.js` | 702 | 主逻辑：`/api/*` 调用、批改表单、进度轮询（1.2s）、文件管理、历史、主题（localStorage）、30s 轮询 `/api/me` |
| `login.js` | 142 | 旧内核兼容登录脚本（ES5 + XHR），口令/登录/注册的兜底实现 |
| `app.css` | 457 | 视觉样式（含移动端断点） |

### 1.5 规模与"超大文件"初判

- 全仓 Python 约 **14.2k 行**（含 `pages/`）；前端约 1.5k 行。
- 单文件 >1000 行：`template_page.py`、`home_page.py`、`settings_page.py`。单文件 900~1000 行：`lan_server.py`、`grading_service.py`、`report_renderer.py`（747）。
- 单类过大：`TemplatePage` 一个类承载 7 个页面状态与 3 套创建流程；`LanServer` 一个类同时是数据层、业务层与路由层。
- 复制粘贴痕迹明显：`_human_size` 3 份、`_score_color`/分数色阶 4 份、生成物命名判定 2 份、报告 target 构造 2 份。

---

## 2. 启动链路

### 2.1 入口与命令行分支（`main.py`）

```
python main.py
  → QApplication(sys.argv)
  → setApplicationName(APP_NAME="GradeLab") / setApplicationVersion("1.0.1Beta") / setOrganizationName("SmartGrader")
  → 图标：_resource("icon.ico")（打包后取 sys._MEIPASS，源码取项目根）
  → 参数分支（注意：必须先有 QApplication，探针内部要用 Qt/WebEngine）
       argv[1] == "--render-report" 且 len(argv) >= 4 → _render_probe(argv[2] 模板, argv[3] 输出) → sys.exit(0|1)
       argv[1] == "--ocr-test"      且 len(argv) >= 4 → _ocr_probe(argv[2] 图片, argv[3] 输出) → sys.exit(0|1)
  → config = Config()                 # 解析数据目录 + 读 config.json + 合并默认值 + 旧模型名迁移
  → theme.apply(app, config)          # 设置全局 QSS 与字体
  → store = ProjectStore()            # 读 projects.json
  → window = MainWindow(config, store)
  → window.show()
  → sys.exit(app.exec())
```

要点：
- 探针分支在 `Config()` **之前**，因此不读用户配置、可离线验证渲染/OCR 链路。
- `--render-report` 用内置示例 `record`（含完整 `report` 字段）渲染指定 H5 模板，退出码 0/1 可直接用于打包后冒烟。
- `--ocr-test` 退出码要求 OCR 文本非空。

### 2.2 `MainWindow` 初始化顺序（`MainWindow._build_ui`）

1. `GlassBackdrop(theme.resolve_mode(config["theme.mode"]))` 作为 `Root`（环境光斑背景，50ms 重绘定时器在 `showEvent` 启动）。
2. `layout.addWidget(self._build_sidebar())`：品牌 + 版本 chip（`f"V{APP_VERSION}"`）+ 「新建任务」+ 4 个导航按钮 + 底部 API 状态点；内部调用 `refresh_api_status()`。
3. `QStackedWidget` 依次实例化并加入 4 个页面：
   - `HomePage(config, store)` —— 本层最重：`TemplateStore()`（创建模板目录）、构建 UI、`_restore_state()→_refresh_mode_texts()→_rebuild_presets()→_refresh_chips()`（会读模板 JSON）。
   - `TemplatePage(config)` —— 构建 7 个状态页（落地/方式/向导/确认/表格/预览/分步），不触发网络。
   - `HistoryPage(store)` —— 构造即 `refresh()`，把历史卡片一次性建出来。
   - `SettingsPage(config)` —— 构建 4 张卡片，`_sync_from_config()` 回填控件；`_syncing` 保证"回填不触发副作用"。
4. 若 `config["lan.enabled"]` 为真：`lan_server.start(config)`，**异常被静默吞掉**（`try/except: pass`）。
5. 信号连接：
   - `home.project_saved → history.refresh`
   - `history.open_workspace → MainWindow._open_project`（切到工作台并设工作区）
   - `settings.theme_changed → MainWindow._apply_theme`
   - `home.mode_changed → root.set_mode_theme`（工程=蓝紫冷色，教学=琥珀暖色）
6. 主题收尾：`home.set_glass_mode(mode)`、`btn_new_task.set_theme(mode)`、`root.set_mode_theme(config["app.mode"])`、`root.set_background_image(config["theme.background_image"])`。

> 顺序要点：页面全部构造完成后才尝试启动 LAN（第 4 步），因此设置页里的"局域网已启用"勾选状态与真实运行状态可能不一致（启动失败被静默吞掉）；进入设置页时 `navigate(3) → settings.refresh_lan_state()` 才会按实际运行状态刷新地址与口令显示。

### 2.3 页面/服务初始化顺序表

| 顺序 | 对象 | 构造副作用 | 是否触网/触盘 |
|---|---|---|---|
| 1 | `Config` | 决定数据目录（写探针 `.write-test`）、读 `config.json` | 磁盘 |
| 2 | `theme.apply` | 全局 QSS + `app.setFont` | 无 |
| 3 | `ProjectStore` | 读 `projects.json` | 磁盘 |
| 4 | `GlassBackdrop` | 无（首次 paint 生成底图/光斑缓存） | 无 |
| 5 | `HomePage` | 建模板目录、读当前模板 JSON、读 `last_workspace` 并校验 | 磁盘 |
| 6 | `TemplatePage` | 建 `TemplateStore` | 磁盘 |
| 7 | `HistoryPage` | 读 `projects.json` 并生成卡片 | 磁盘 |
| 8 | `SettingsPage` | 回填配置、启动 1s 口令刷新定时器 | 磁盘（save 由防抖定时器触发） |
| 9 | `lan_server.start`（可选） | 建 Flask app、生成/载入 `secret.bin`、`make_server(threaded=True)` + 守护线程 | 端口 + 磁盘 |
| 10 | `window.show` | 背景定时器启动 | 无 |

### 2.4 配置文件与数据文件位置

数据根目录由 `config.app_dir()` 决定，候选顺序（取第一个可写）：

| 优先级 | 路径 | 说明 |
|---|---|---|
| 1 | `%GRADELAB_DATA_DIR%` | 环境变量覆盖（部署/测试用） |
| 2 | `%APPDATA%\SmartGrader` | 正常首选 |
| 3 | 打包：`<exe目录>\data`；源码：`<项目根>\data` | 便携模式回退 |
| 4 | `%USERPROFILE%\.smartgrader` | 家目录回退 |
| 5 | `%TEMP%\SmartGrader` | 最后兜底（可能被清理） |

回退细节：若首选目录（`%APPDATA%\SmartGrader`）已有 `config.json` 而新目录没有，会**复制一份 config.json**（仅此一个文件，`projects.json`/模板/LAN 账号不迁移）。

| 文件/目录 | 位置 | 内容 | 写入方 |
|---|---|---|---|
| `config.json` | `<data>/config.json` | 全部设置（API/主题/应用/LAN） | `Config.save()` |
| `projects.json` | `<data>/projects.json` | 历史项目列表（含 `results_path`、`sheet_path`、`summary_path`） | `ProjectStore.save()` |
| `templates/<id>.json` + `<id>.png` | `<data>/templates/` | 报告单模板与预览图 | `TemplateStore.save()` |
| `lan/users.json` | `<data>/lan/` | 局域网账号（salt/hash/key_mode/key_enc） | `LanServer._save_users()` |
| `lan/secret.bin` | `<data>/lan/` | 32B 随机密钥（兼作 Flask `secret_key` 与 Key 加密流密钥） | `LanServer._secret()` |
| `lan/users/<用户名>/workspace/` | `<data>/lan/users/` | 该账号文件管理与批改目录 | `workspace_dir()` |
| `lan/users/<用户名>/history.json` | 同上 | 最近 50 条批改历史 | `_append_history()` |
| `lan/users/<用户名>/workspace/.jobs/<job_id>/` | 同上 | 每次上传批改的独立目录（保留最近 20 个） | `create_job()` |
| `ocr_cache/<sha1>.txt` | `<data>/ocr_cache/` | OCR 结果缓存（上限 300 份） | `ocr_service` |
| `.smartgrader/result_<YYYYmmdd_HHMMSS>.json` | **工作区根** | 批改结果全文（含 results/report） | `grade_project()` |
| `.smartgrader/unpacked/<压缩包名>/` | **每个学生根目录** | 压缩包解压产物 | `_expand_archives()` |
| `成绩单_<stamp>.xlsx` / `全班总成绩单_<stamp>.xlsx` | **工作区根** | 导出时生成 | `GradingResultDialog._export()` |
| `成绩报告单.png` / `<key>_成绩报告单.png` | 学生目录或工作区根 | PNG 报告单 | 同上 |
| `%TEMP%\gradelab_tpl_<template_id>.html` | 系统临时目录 | 自定义 H5 模板物化文件（不清理） | `HomePage._materialize_template_html()` |

### 2.5 配置项清单与读写方

| 键 | 默认 | 写入方 | 读取方 |
|---|---|---|---|
| `api.provider` | `deepseek` | 设置页 | `resolve_api_config()`、侧栏状态 |
| `api.deepseek_api_key/base_url/model` | 空 / `https://api.deepseek.com` / `deepseek-flash` | 设置页 | `resolve_api_config()` |
| `api.custom_api_key/base_url/model` | 空 | 设置页 | 同上 |
| `theme.mode` | `system` | 设置页 | `theme.apply()`、`GlassBackdrop` |
| `theme.font_size` / `ui_scale` | 14 / 100 | 设置页 | `build_qss()` |
| `theme.font_color` / `background_color` / `background_image` | 空 | 设置页 | `theme`、`MainWindow` |
| `app.last_workspace` | 空 | 工作台选目录 | `HomePage.__init__` |
| `app.template_path` | 空 | 工作台「成绩单模板」 | `grade_project()`、导出 |
| `app.grade_template_id` | 空 | 模板选择/管理 | 工作台 `_refresh_chips()`、`_send()` |
| `app.report_background` | 空 | **无写入方**（死配置，仅手改 JSON 生效） | `grade_project()`、导出 |
| `app.rubric_path` / `exam_path` / `answer_path` | 空 | 工作台 | `grade_project()` |
| `app.report_template_h5` | 空 | **无写入方**（死配置；实际 H5 来自 `grade_template_id`） | 工作台 `_send()` |
| `app.mode` | `engineering` | 模式胶囊 | 启动背景色调、`_send()` |
| `lan.enabled` | false | 设置页开关 | 启动自启、退出停止 |
| `lan.port` | 8765 | 设置页 | `lan_server.start()` |
| `lan.share_key` | true | 设置页 | `LanServer.api_for()` |
| `lan.gate` / `gate_mode` / `gate_code` / `gate_interval` | true / dynamic / 空 / 60 | 设置页 | `_prepare_gate()`、`verify_gate()` |

### 2.6 退出路径

`MainWindow.closeEvent` → `HomePage.shutdown()`（停计时器、`worker.cancel()` + `wait(3000)`、`import_worker.wait(1500)`）→ `lan_server.stop()`（`httpd.shutdown()` + `server_close()`）→ 父类。

风险见 §7：`wait(3000)` 超时后窗口仍会销毁，而线程可能还在等 HTTP 响应（最长 180s）。

---

## 3. 核心业务流

### 3.1 总览流水线

```
工作区目录
  └─ collect_submissions()            扫描 + 分组 + 解压
       ├─ _flat_submissions()         "学号_姓名_题名" 平铺提交
       ├─ _scan_groups()              一级子目录 = 一个学生；跳过 .git/node_modules/…
       └─ _expand_archives()          zip/tar → <学生根>/.smartgrader/unpacked/<名>/
  └─ build_student_index()            名单索引（name/id → Student），缺名单时 find_student_roster()
  └─ 每份提交 for:
       ├─ resolve_student()           匹配名单（精确 → 子串），平铺名再从 key 里解析学号/姓名
       ├─ _submission_text()          文件清单 + 工程识别 + 逐文件文本（含 OCR / Excel / docx / pdf / PE）
       ├─ detect_flags()              本地作弊/注入信号
       ├─ neutralize_markers()        中和 <<<SUBMISSION_START/END>>>
       ├─ _build_messages()           system prompt + 主题 + 模板/规则/考卷/答案 + 数据区
       ├─ chat(json_mode=True, ...)   LLM
       ├─ parse_json_object()         → _normalize_report()/_normalize_details()/_to_score()
       └─ 校核：分项和 vs 总分、署名 vs 名单、injection 标记
  └─ find_duplicates()                全文 SHA-256 雷同
  └─ 写 <工作区>/.smartgrader/result_<stamp>.json
  └─ 计算 report_targets（谁、目录、文件名）
  └─ return dict（results 记录 + 路径 + 统计）
```

桌面端还会在 `_send()` 里**先调一次** `collect_submissions()` 只为拿"份数"做进度条与提示，正式批改在 `GradingWorker` 里再扫一次（大目录会有双倍扫描开销）。

### 3.2 工作区扫描与提交分组（`grading_service.py`）

**入口**：`collect_submissions(root, exclude=None)`。

| 步骤 | 函数 | 规则 |
|---|---|---|
| 0 | 排除集 | `exclude` 为模板/规则/考卷/答案文件路径（`resolve()` 后比较），避免把教师材料当学生提交 |
| 1 | `_flat_submissions(root)` | 目录内文件若 ≥2 且 ≥60% 命中 `FLAT_NAME_RE = ^\d{6,}[_-]`，则**每个文件=一份提交**，`key=文件 stem` |
| 2 | `_scan_groups(root)` | `os.walk` 自顶向下剪枝：跳过 `.` 开头目录、`SKIP_DIR_NAMES`（`.git`/`node_modules`/`venv`/`build`/`dist`/`target`/`out`/`bin`/`obj`/`vendor`/`Pods`/`.smartgrader`/`成绩报告单` 等）；文件名以 `.`、`成绩单_`、`全班总成绩单_`、`~$` 开头或 `is_generated_output()` 为真则跳过；扩展名需在 `SUPPORTED_EXT` 或名称在 `SUPPORTED_NAMES` 或为压缩包 |
| 3 | 分组键 | 相对路径深度 >1 → `key = rel.parts[0]`（一级子目录名），学生根 = `root/key`；深度 =1 → `key = 文件 stem`，学生根 = `root` |
| 4 | 单学生兜底 | 根目录**没有子目录**且扫描到文件 → 整个根目录算一份提交（`key=目录名`） |
| 5 | 自动下钻 | 识别出的分组 ≤3 时：先看每个子目录是否是平铺提交（取命中最多者）；再看子目录内部是否"又套了一层学生目录"（`nested_dirs >= 3` 且分组数不减少），命中则改用子目录结果 |
| 6 | `_expand_archives` | 对每个压缩包调 `archive_service.extract_archive()`，成功则把可用文件并入同一份提交，并在 `notes` 里记录"已解压 …（N 个文件）"或失败原因；加密包会记录"已使用密码「…」" |

**已知边界**：默认"一级子目录 = 一个学生"，若学生目录里再套一层（如 `张三/项目/src`）文件仍归到 `张三`；若学生名就是一级文件名且目录名不含学号，`resolve_student` 只能靠姓名子串匹配。

### 3.3 读取：文本 / OCR / 压缩包 / Office

`extract_text(path)` 按扩展名分派：

| 类型 | 分支 | 实现要点 |
|---|---|---|
| `.exe` / `.dll` | `BINARY_EXT` | 不执行不脱壳；`project_analysis.binary_summary()` → `pefile` 读架构、GUI/Console、.NET/原生、签名、导入 DLL 数、体积；无 pefile 时降级为"仅识别类型" |
| 图片（png/jpg/bmp/webp/tif…） | `IMAGE_EXT` | `ocr_service.extract_image_text()`；缺组件抛 `OCRUnavailable`，失败抛 `OCRError`，均转为 `GradingError` |
| 表格（xlsx/xlsm/csv） | `SHEET_EXT` | `excel_service.sheet_to_text()`：逐 sheet、`max_rows=80`、`max_cols=24`、单元格用「 \| 」连接为一行 |
| `.docx` | python-docx | 段落 + 表格单元格（`\t` 连接） |
| `.pdf` | pypdf | 逐页 `extract_text()`（不支持扫描件，需图片走 OCR） |
| 其他文本 | `_read_text()` | 整文件读入内存，前 4096 字节含 `\x00` 判为二进制返回空；编码依次 `utf-8-sig`/`utf-8`/`gbk`，最后 `utf-8`+ignore |

OCR（`ocr_service.py`）：
- 可用性：`importlib.util.find_spec("rapidocr_onnxruntime")`。
- 约束：单图 ≤30MB、长边 >2000 时按 `INTER_AREA` 缩放、`MIN_SCORE=0.35` 过滤低置信行。
- 并发：引擎单例 + `_engine_lock`；推理 `_infer_lock` 串行（多线程安全但吞吐为 1）。
- 缓存：`SHA1(路径|mtime_ns|size|v1)` → `ocr_cache/*.txt`；超 300 份按 mtime 删旧。

压缩包（`archive_service.py`）：
- 支持 `.zip`、`.tar`、`.tar.gz`、`.tgz`、`.tar.bz2`、`.tar.xz`；`.rar`/`.7z` 明确返回"暂不支持，请改为 zip"。
- 加密 zip：先看 `flag_bits & 0x1`，密码候选来自**包名切分 + 同目录/上级目录/学生根的 txt/md + 包内未加密 txt/md**（正则 `密码|口令|解压码|password|passwd|pwd`），对第一个加密条目试 `utf-8`/`gbk`，成功才继续。
- 防护：`_safe_parts()` 过滤绝对路径/`..`/盘符/Windows 设备名（CON/PRN/AUX/NUL/COM1-9/LPT1-9）/`__MACOSX`/`.DS_Store`；写出前再 `resolve()` 校验目标在 target 内；流式写入并按**实际字节**累计，`MAX_FILES=2000`、`MAX_BYTES=200MB` 超限即错。
- 失败语义：返回 `ArchiveResult(error=...)`，不抛异常；**已写出的部分文件不会回滚**。

### 3.4 工程识别（`project_analysis.py`）

`analyze(paths)` → `ProjectAnalysis`：
- 构建系统：Gradle / CMake / Make / MSBuild / Inno Setup / NSIS / PyInstaller / WiX / npm / Maven / Cargo / Go Modules / Python 依赖 / qmake。
- 框架：Android SDK（含 Compose/Kotlin）、Qt/PySide6、Flask、Django、FastAPI、React/Next、Vue、WPF/WinForms、Qt(C++)、OpenCV、Windows 原生。
- 入口文件：`main.py`/`main.c`/`main.cpp`/`Program.cs`/`index.ts`/`MainActivity` 等。
- Android 细节：`AndroidManifest.xml`（包名、minSdk/targetSdk、组件计数、权限）+ `build.gradle`（applicationId/namespace/compileSdk/versionName、implementation 依赖、Compose）。
- 输出 `lines()` 形如 `【工程识别】… / 【构建系统】… / 【框架 / 技术栈】… / 【入口文件】… / 【构建与组件】…`，被 `_submission_text()` 与作业预览共同使用。

### 3.5 提示词组装与 LLM 调用

`_build_messages(instruction, content, template_text, rubric_text, mode=..., template_prompt=..., exam_text=..., answer_text=...)`：

| 块 | 工程模式 | 教学模式 |
|---|---|---|
| `【批改主题与要求】` | 有 | 有 |
| `【报告单评语、分区与排版要求】` | 有（`template_prompt`，≤4000 字） | 有（同） |
| `【评分规则】` | 有（≤6000 字） | 有（≤6000 字） |
| `【评分标准 / 成绩单参考】` | 有（Excel 转文字，≤3000 字） | 无 |
| `【考卷】` / `【参考答案】` | 无 | 有（各 ≤8000 字） |
| 数据区 | `<<<SUBMISSION_START>>> … <<<SUBMISSION_END>>>` | 同 |
| system | `SYSTEM_PROMPT`（三维度 40/40/20 + 报告字段约束 + 注入防护） | `TEACHING_SYSTEM_PROMPT`（逐题评分 + 注入防护） |

`llm_client.chat()`：
- 请求地址候选：`base+/chat/completions`，失败再试 `/v1` 的加/去变体；404 时抛出带"应填到 /v1"的提示。
- 重试：`429/500/503` 最多 3 次，退避 2s/4s；`400` 时**降级**（`max_tokens`>4096 → 4096，去掉 `response_format`/`thinking`）后重发一次。
- 默认参数：`temperature=0.2`、`timeout=180`、`json_mode=True`、`disable_thinking=True`、`max_tokens=6000`（批改）；模板向导 `temperature=0.8`、超时 90/120s。

### 3.6 JSON 契约、归一化与校核

契约（`contract.GRADING_JSON_SCHEMA`）字段分组：
- 身份/结果：`student_id`、`name`、`student_class`、`score`、`level`、`comment`
- 三维分：`feature_score`(0-40)、`utility_score`(0-40)、`ui_score`(0-20)
- 报告正文（25 项，见 `REPORT_TEXT_KEYS`）：`software_name/subtitle/type/tech_stack/software_theme`、`project_overview/background`、`main_features/feature_modules/feature_highlights/feature_improvements`、`tech_architecture/core_implementation/code_quality/build_deploy/testing_quality/security_quality/innovation`、`target_scope/target_audience`、`utility_highlights/utility_improvements`、`ui_appearance/ui_evaluation`、`summary_outlook`
- 安全：`injection_detected`、`injection_notes`
- 明细：`details[{item, score, note}]`

归一化（`grading_service.py`）：
- `parse_json_object()`：去掉 Markdown 代码围栏（三反引号 + 可选 `json` 标注）→ `json.loads` → 失败则正则抠第一个 `{...}`。
- `_to_score()`：数字/数字串/「得分：85」/「85分」→ 0~100 截断，保留 1 位；`bool` 与无法识别返回 `None`。
- `_normalize_details()`：最多 20 条（展示层再截断），键名兼容 `item/name`、`note/comment`。
- `_normalize_report()`：25 个字段逐项 `str().strip()[:600]`；三维分单独 `_to_score`；缺 `software_name/subtitle/theme/main_features` 时用批改主题/评语兜底。
- `level` **不做推导**，直接采信模型；`score` 为 `None` 时记"模型未返回可解析的分数"（`error`）。

校核与标记：
- 三维分齐全时求和，若 `abs(score - sum) > 10` 或 `score is None` → 以分项和为准并加标"分项与总分不一致（已按分项修正）"。
- 模型返回的 `student_id`/`name` 与名单不一致 → 标"提交署名与名单学号/姓名不一致"。
- `injection_detected` 为真 → 追加"模型标记：疑似注入（摘要）"。
- `detect_flags()` 本地规则：覆盖批改要求（中/英）、索取系统提示、要求满分、指定分数/等级、改写评分、泄露教师材料、伪造教师/管理员指令、声称优先级、夹带边界标记、≥3 个零宽字符、超长 Base64（≥120）或可解码 Base64 中含操纵词、伪造 `system:/assistant:` 角色。
- `find_duplicates()`：去掉文件清单/文件名/截断提示后，忽略空白大小写，`SHA-256` 相同且 ≥200 字 → 互标"内容与 X、Y 完全相同"。
- 最终 `flags` 去重截断 6 条，`status = 失败 / 需复核：… / 正常`。

### 3.7 结果落盘

`grade_project()` 末尾固定写：

```json
{
  "title": "批改要求前 60 字",
  "instruction": "…",
  "workspace": "…",
  "created_at": "YYYY-MM-DD HH:MM:SS",
  "average": 0.0,
  "total": 0,
  "flagged": 0,
  "results": [ {GradingResult 全字段 + graded_at}, … ]
}
```

路径：`<workspace>/.smartgrader/result_<YYYYmmdd_HHMMSS>.json`（每次批改一份，不覆盖）。
返回值额外带 `sheet_path/summary_path/reports_dir/report_count/report_targets/results_path`，桌面端把 `results_path` 等写进 `projects.json`。

`report_targets` 构造规则（服务内）：
- 跳过"无分且无评语"的记录；
- 同一目录下有多份提交，或目录就是工作区根 → 文件名 `<safe_filename(key)>_成绩报告单.png`；
- 否则 → `成绩报告单.png`（即"一个学生一个目录"的常规情形）。

### 3.8 成绩单 Excel（`excel_service.py`）

| 功能 | 函数 | 说明 |
|---|---|---|
| 读名单 | `read_student_list()` | xlsx/xlsm/csv；前 10 行找表头，需要「姓名」列；学号/班级可选；无数据报错 |
| 自动找名单 | `find_student_roster()` | 在工作区**及其父目录**找文件名含「名单 / 学生」的 xlsx/xlsm/csv，≥2 人才采用 |
| 表格转文本 | `sheet_to_text()` | 供模型阅读（考卷/规则/模板参考） |
| 填模板 | `write_score_sheet(..., template_path)` | 有模板 → `_fill_template()`：`_detect_header()` 按表头关键词定位列（姓名/学号/功能分/实用性分/UI分/得分/等级/评语/状态），按姓名或学号匹配已有行，找不到就追加；无模板 → `_write_default()`（11 列固定表头） |
| 全班总成绩 | `write_class_summary()` | 「总成绩单」sheet：排名（按分数倒序）、学号、姓名、班级、总分、三维分、等级、状态、评语；「统计」sheet：人数/有效评分/均分/最高/最低/及格率/优秀率/三维均分 + 分数段分布 |
| 状态列 | `_status_text()` | 优先 `status` 字段，否则 `失败 / 正常` |

分数配色（黑/红/橙/绿/深绿/金）在 `_score_font_color()` 内，与报告、结果窗、H5 的色阶**各写一份**。

### 3.9 报告 PNG / H5

| 产物 | 入口 | 版式 | 触发条件 |
|---|---|---|---|
| 工程 PNG | `report_renderer.render_report()` | QPainter 手绘 1240px 宽：头部（标题/副标题/学生信息/大分数金属渐变）+ 项目概览 + 软件功能分析(40) + 技术实现 + 构建测试安全 + 软件实用性(40) + 软件UI设计(20) + 总结；画布高度按文本量估算 3600~16000px | 工程模式且未选 H5 模板 |
| 教学 PNG | `report_renderer.render_teaching_report()` | 紫色头部 + 学生/学号/班级 + 大分数 + 等级胶囊 + 分项明细表 + 评语块 | 教学模式（H5 不参与） |
| H5 PNG | `report_html.HtmlReportRenderer` | 读模板 → 去脚本/iframe → 注入紧排版 CSS → `setHtml` → 等 `loadFinished`+600ms → 执行清理 JS → 量 `scrollHeight` → `view.grab()` 存 PNG | 工程模式且 `grade_template.kind/html` 存在（模板被物化为临时 `.html`） |
| 模板预览图 | `template_preview.render_template_preview()` / `render_html_preview()` / `render_imported_html()` | 本地 QWidget 版式或 WebEngine 截图 | 模板创建/导入时 |

关键约束：
- H5 渲染复用**同一个隐藏 `QWebEngineView`** 逐份渲染（`HtmlReportRenderer` 实例在导出循环外创建，循环后 `close()`）。
- 占位符：`{{key}}`；`build_values()` 把记录展平并 `html.escape`；未匹配占位符统一清空。
- `web_safety.sanitize_html()` 去 `<script>`/`iframe|object|embed|frame|frameset`/`meta refresh`/`on*=`/`javascript:`；`secure_view()` 关 JS 开窗、本地文件、远程、插件，并给 `defaultProfile` 装全局拦截器（只放行 `data`/`about`/`blob`）。
- 内置报告按 `_estimate_canvas_height()` 估高，`final_height = min(y, canvas_h)`——**估算不足会裁掉底部**，过低则会留白。

### 3.10 关键函数索引

| 关注点 | 文件::函数 |
|---|---|
| 提交分组 | `app/grading_service.py::collect_submissions` / `_scan_groups` / `_flat_submissions` |
| 解压 | `app/archive_service.py::extract_archive` / `_safe_parts` |
| 文本化 | `app/grading_service.py::extract_text` / `_submission_text` |
| OCR | `app/ocr_service.py::extract_image_text` |
| 工程识别 | `app/project_analysis.py::analyze` / `analysis_lines` |
| 提示词 | `app/grading_service.py::_build_messages` |
| 模型调用 | `app/llm_client.py::chat` |
| 契约/解析 | `app/contract.py::GRADING_JSON_SCHEMA` / `parse_json_object` |
| 归一化/校核 | `app/grading_service.py::_normalize_report` / `_to_score` / `_result_status` |
| 注入与雷同 | `app/submission_guard.py::detect_flags` / `neutralize_markers` / `find_duplicates` |
| 落盘 | `app/grading_service.py::grade_project`（末段） |
| Excel | `app/excel_service.py::write_score_sheet` / `write_class_summary` |
| PNG | `app/report_renderer.py::render_report` / `render_teaching_report` |
| H5 | `app/report_html.py::HtmlReportRenderer.render` |
| 导出编排 | `app/result_dialog.py::GradingResultDialog._export` / `_export_reports` |
| 局域网任务 | `app/lan_server.py::LanServer.create_job` / `_run_job` |

### 3.11 命名与产物对照

| 产物 | 命名 | 谁生成 | 谁过滤（防止再次当提交） |
|---|---|---|---|
| 结果 JSON | `result_<stamp>.json` | `grade_project` | 目录 `.smartgrader` 被 `SKIP_DIR_NAMES` + `.` 前缀双重跳过 |
| 成绩单 | `成绩单_<stamp>.xlsx` | 结果窗导出 | `SKIP_PREFIXES` + `is_generated_output()` |
| 总成绩单 | `全班总成绩单_<stamp>.xlsx` | 结果窗导出 | 同上 |
| 报告 PNG（单份目录） | `成绩报告单.png` | 结果窗导出 | `is_generated_output()` 精确名匹配 |
| 报告 PNG（多份/根目录） | `<safe_filename(key)>_成绩报告单.png` | 结果窗导出 | 后缀匹配 `_成绩报告单.png` |
| 解压目录 | `.smartgrader/unpacked/<压缩包名>` | 扫描阶段 | `.` 前缀 |

---

## 4. 工程批改 / 教学批改 双模式差异

### 4.1 差异落点

| 关注点 | 工程批改 | 教学批改 | 落点文件 |
|---|---|---|---|
| 模式存储 | `app.mode="engineering"` | `"teaching"` | `config.py`、`home_page.py::_on_mode_changed` |
| 界面文案 | 工作区 / 报告单模板 / 成绩单模板 | 作答目录 / 考卷 / 参考答案 | `home_page.py::_refresh_mode_texts`、`_refresh_chips` |
| 快捷提示 | 40/40/20 三维 | 按题号/参考答案/步骤给分 | `home_page.py::PRESETS` |
| 可见控件 | 预览按钮可见；考卷/答案隐藏 | 反之 | `_refresh_mode_texts`、`_set_busy` |
| 背景色调 | 蓝紫冷色 | 琥珀暖色 | `widgets.py::BACKDROPS`、`mode_changed → GlassBackdrop.set_mode_theme` |
| system prompt | 三维 + 25 字段报告 | 逐题评分，仅 score/level/comment/details | `grading_service.py::SYSTEM_PROMPT` / `TEACHING_SYSTEM_PROMPT` |
| 用户消息块 | 含 Excel 评分参考 | 含考卷 + 参考答案 | `_build_messages()` |
| `report` 字段 | `_normalize_report()` 生成 | **恒为空 dict** | `grade_project()` |
| 分值口径 | 三维分参与一致性校核 | 不校核三维分 | `grade_project()` |
| PNG 版式 | `render_report()` | `render_teaching_report()` | `report_renderer.py` |
| H5 模板 | 支持（`use_h5 = not teaching and …`） | **不支持** | `home_page._send()`、`result_dialog._export_reports()` |
| 作业预览 | 支持 | 不支持（按钮隐藏且 `_preview_submissions` 直接 return） | `home_page.py` |
| Excel 表现 | 三维分列有值 | 三维分列为空（`report` 空） | `excel_service.py`、`_write_default` |
| 单位措辞 | "个项目" | "份提交" | `grade_project()` 日志 |
| 报告文件 | `成绩报告单.png` 同名 | 同名 | **共用命名，见 §7 覆盖风险** |

### 4.2 模式相关但**未**分叉的地方（潜在坑）

- `template_page` 的模板可以分别标 `engineering`/`teaching`，但工作台只按 `app.grade_template_id` 取模板，**不校验模板 mode 与当前批改模式是否一致**（教学模式下选了一个工程模板，`template_prompt` 仍会注入）。
- 局域网同一套接口，`mode` 只影响 prompt 与报告字段；**文件管理目录在两个模式下共享**。
- Excel 的「功能分/实用性分/UI分」列在教学模式下留空，但表头仍存在。

---

## 5. 局域网批改（`lan_server.py` + `app/web`）

### 5.1 组件与线程模型

```
桌面进程（PySide6 主线程）
  └─ LanServer 单例 lan_server
       ├─ config（与桌面共享同一个 Config 对象）
       ├─ flask_app = _build_app()          # 路由 + 鉴权中间件
       ├─ httpd = make_server("0.0.0.0", port, app, threaded=True)
       ├─ thread = Thread(serve_forever, daemon=True)
       ├─ jobs: dict[job_id, job]           # 内存态，跨线程共享
       ├─ users.json / secret.bin / users/<name>/…
       └─ 每个批改任务：Thread(_run_job, daemon=True) → grade_project()
```

- 启动：`MainWindow` 自启（配置 `lan.enabled`）或设置页开关；`start()` 幂等（已运行直接返回地址）。
- 停止：`httpd.shutdown()` + `server_close()`；清空 `gate_static/gate_secret/限流表`；**在 UI 线程同步调用**，有活动请求时会等待。
- 任务并发：同一用户可发起多个任务；`jobs` 最多保留每用户 30 条已完成记录（创建时加锁清理），运行态字段（`done/total/message`）由批改线程直接写 dict，读端直接读（单字段赋值原子，存在短暂不一致）。
- 前端轮询：`/api/job/<id>` 每 1.2s；`/api/me` 每 30s（刷新主机 Key 状态）。

### 5.2 请求流（网页端批改）

```
POST /api/gate（口令）→ session["gate"]=True
POST /api/register | /api/login → session["user"]=<用户名>
POST /api/grade（multipart：prompt, mode, template_id, roster?, archive?, files[]）
  → LanServer.create_job()
       ├─ job_dir = workspace/.jobs/<job_id>（无上传则直接用 workspace 根）
       ├─ archive → _safe_extract_zip()（Zip Slip 防护）
       ├─ files  → job_dir/<文件 stem>/<文件名>
       ├─ roster → job_dir/.roster.<ext> → read_student_list()
       └─ Thread(_run_job)
             ├─ api_for(user) → 主机 Key 或用户自己的 Key
             └─ grade_project(workspace=job_dir, generate_sheet=False,
                              generate_reports=False, generate_summary=False,
                              mode=teaching|engineering, template_prompt=…)
GET /api/job/<id> → {status, done, total, message, results[{name,score,level,comment,error,details}], error}
  → 完成后 _append_history()（history.json，最多 50 条）
```

**注意**：局域网**不产出 Excel/总成绩单/PNG**（三个 `generate_*` 均为 False），也不传考卷/答案/规则路径；结果只保留精简字段（比桌面端少 `report`、`flags`、`status`）。网页端"报告单模板"页只读展示主机模板预览。

### 5.3 账号、口令与密钥

| 机制 | 实现 | 参数 |
|---|---|---|
| 注册 | `register()`：用户名正则 `^[\w\u4e00-\u9fa5\-]{2,24}$`，密码 ≥6 位，重名拒绝，建 `users/<name>/workspace` | — |
| 密码存储 | `PBKDF2-HMAC-SHA256`，随机 16B salt，20 万次迭代，`hmac.compare_digest` 校验 | `_hash_password` |
| 会话 | Flask session（签名 cookie），`secret_key = secret.bin`，`HttpOnly`，`SameSite=Lax` | 无 `Secure`（HTTP） |
| 访问口令-动态 | HMAC-SHA256(secret, `"{interval}:{window}"`) 取 6 位、去除易混字符（无 0/O/1/I），允许当前与上一窗口 | 间隔 10~9999s，默认 60 |
| 访问口令-静态 | `lan.gate_code`，比较时 `upper()` + `compare_digest` | 最长 32 字 |
| 限流-口令 | 每 IP 60s 内最多 8 次 | `gate_attempt_allowed` |
| 限流-登录/注册 | 每 IP 60s 内最多 10 次 | `login_attempt_allowed` |
| 主机 Key 共享 | `lan.share_key` 为真则访客默认用主机配置 | `api_for()` |
| 访客自带 Key | 服务端 `encrypt_key()`：`nonce(12B) + HMAC-SHA256-CTR 异或流`，base64；**不落浏览器、不返回明文** | `_xor_stream`、`decrypt_key()` |
| 密钥文件 | `lan/secret.bin`，`secrets.token_bytes(32)`，明文存盘，首次自动生成 | `_secret()` |

### 5.4 目录隔离与配额

| 对象 | 位置 | 隔离方式 |
|---|---|---|
| 用户工作区 | `lan/users/<用户名>/workspace` | 每用户独立目录；路径经 `_resolve_workspace()` 校验（`resolve()` 后必须在 base 之内） |
| 单次任务 | `workspace/.jobs/<16hex>` | 有上传才建；只保留最近 20 个；未上传时直接批改 `workspace` 根 |
| 名单 | `job_dir/.roster.<ext>` | `.` 前缀 → 扫描时被跳过，不会当学生提交 |
| 历史 | `users/<name>/history.json` | 每用户一份，最多 50 条 |
| 上传大小 | `MAX_CONTENT_LENGTH = 80MB` | 超限由 `413` 处理器返回中文提示 |
| 解压总量 | `MAX_UNZIP_BYTES = 300MB`、`MAX_UNZIP_FILES = 2000` | 按实际写出字节计数（防 zip 炸弹头造假） |
| 文件名 | `_bad_segment()`：`..`、`:`（盘符）、Windows 设备名、空名 | 上传/建目录/删除均校验 |

### 5.5 鉴权矩阵

| 路由 | 方法 | 访问口令 | 登录 | 说明 |
|---|---|---|---|---|
| `/`、`/assets/*` | GET | 否 | 否 | 静态页（登录层由前端 `/api/me` 驱动） |
| `/api/me` | GET | 否 | 否 | 返回 gate 状态、主机 Key 就绪、账号与 Key 模式 |
| `/api/gate` | POST | — | 否 | 校验口令，写 `session["gate"]` |
| `/api/register`、`/api/login` | POST | **是** | 否 | `before_request` 统一拦截 |
| `/api/logout`、`/api/key`、`/api/files*`、`/api/grade`、`/api/job/*`、`/api/templates*`、`/api/history` | — | **是** | 是（`/api/logout` 只依赖会话，不校验登录） | 未登录返回 401 |

### 5.6 安全防护清单

| 威胁 | 防护 | 位置 | 覆盖度 |
|---|---|---|---|
| Zip Slip / 路径穿越 | 拒绝 `..`、盘符、设备名、空段；符号链接条目跳过；`resolve()` 后再确认在目标内；写出前建父目录 | `_safe_extract_zip()` | 较完整 |
| Zip 炸弹 | 按实际写入字节累计 300MB、文件数 2000 | 同上 | 有 |
| 上传超大 | `MAX_CONTENT_LENGTH=80MB` + `413` 中文提示 | `_build_app()` | 有 |
| 路径越界（文件管理） | `_resolve_workspace()`：`resolve()` 后必须 `==base` 或 base 在 parents | `list_files/save_uploads/make_dir/delete_entry` | 有 |
| 文件名注入 | `Path(name).name` + `_bad_segment()` | `save_uploads()` | 有 |
| 口令暴力破解 | 6 位（约 32^6）、每 IP 8 次/分、动态轮换 | `_prepare_gate()`、`gate_attempt_allowed()` | 有 |
| 撞库/批量注册 | 每 IP 10 次/分 | `login_attempt_allowed()` | 弱（仅按 IP） |
| 密码泄露 | PBKDF2 20 万次 + salt + 恒时比较 | `_hash_password()`、`verify()` | 有 |
| API Key 泄露给浏览器 | 只回 `has_key` 布尔，密钥仅服务端解密使用 | `/api/me`、`api_for()` | 有 |
| Key 落盘明文 | 异或流 + base64（**非 AEAD，无完整性校验**） | `encrypt_key()`、`_xor_stream()` | 弱 |
| 模板/HTML 注入脚本 | `sanitize_html()` 去脚本、iframe、`on*`、`javascript:`；WebEngine 侧禁本地文件/远程资源 | `web_safety.py` | 有（H5 渲染侧） |
| 前端 XSS | 结果/历史用 `textContent` 写入；模板卡片用 `textContent` | `app.js` | 有 |
| 跨站请求伪造 | 仅靠 `SameSite=Lax` | `_build_app()` | 无 token |
| 传输窃听 | 无（HTTP） | — | **无 TLS** |

### 5.7 安全边界与已知缺口（只记录，未修改）

1. **无 TLS**：文档与设置页均声明"仅建议可信局域网"，口令/密码/API Key 在网线上明文。
2. **无 CSRF token**：依赖 `SameSite=Lax`；同站/局域网内被诱导的 POST 理论上可借用户会话。
3. **注册开放**：通过口令后任何人都能注册账号；无邀请码/白名单/管理员审批。
4. **Key 加密无完整性**：HMAC-CTR 异或流可被篡改（bit-flip），解密失败仅返回空串；`secret.bin` 明文存放，能读该文件即可解密。
5. **`secret.bin` 一钥多用**：同时是 Flask session 签名密钥与 Key 加密流密钥。
6. **模板跨用户可见**：`/api/templates` 与 `/api/template-preview/<id>` 读主机 `TemplateStore`，所有登录用户可看主机全部模板（产品设计为"共享"，但无"仅自己可见"）。
7. **限流表只增不删**：`_gate_tries`/`_login_tries` 以 IP 为键，旧 IP 记录永不清理（长期运行内存缓慢增长）。
8. **无审计日志**：登录、口令失败、删除操作均不留痕。
9. **删除为物理删除**：`delete_entry` 直接 `rmtree/unlink`，无回收站；同名上传直接覆盖（`write_bytes`）。
10. **任务目录清理按数量**：只保留最近 20 个任务目录，历史记录里的结果文件可能已被删（网页端历史只存精简结果，不受影响）。
11. **`/api/job` 的 `results` 精简**：不含 `report`/`flags`，与桌面端结果窗口字段不对等。
12. **主机 Key 状态 30s 轮询**：主机改配置后网页端最多延迟 30s 才反映。

### 5.8 前端契约（`app/web`）

- 状态：`state = {user, mode, files[], archive, roster, templateId, templates[], polling, gateRequired, gateOk, shareKey, hostApiReady, keyMode, hasOwnKey}`。
- 请求：`api(path, options)` 统一 JSON + 错误抛出；上传走 `FormData`（`/api/grade`、`/api/files/upload`）。
- 主题：`localStorage["gradelab_theme"]`（light/dark），仅前端，不影响桌面/服务端。
- 兼容：`login.js` 用 ES5 + `XMLHttpRequest`，`app.js` 加载失败时登录/注册仍可用（`window.boot` 存在则优先用 `app.js`）。

---

## 6. 耦合点清单（改一处必须同步改哪些）

### 6.1 任务契约字段（新增/改名一个报告字段）

| 必改位置 | 作用 |
|---|---|
| `app/contract.py::GRADING_JSON_SCHEMA` | 提示词里告诉模型输出该字段 |
| `app/grading_service.py::REPORT_TEXT_KEYS` | 归一化白名单（不在其中会被丢弃） |
| `app/grading_service.py::_normalize_report()` | 兜底与截断逻辑（如需特殊处理） |
| `app/report_renderer.py::render_report()` | 内置 PNG 的区块与 `_estimate_canvas_height()` 的 keys |
| `app/report_html.py::build_values()` | H5 占位符映射 |
| `报告模板_软件开发报告.html`（及用户模板） | `{{占位符}}` 实际位置 |
| `app/result_dialog.py::REPORT_KEYS` | 结果窗口详情展示 |
| `app/template_preview.py::IMPORT_MOCK`（可选） | 导入 HTML 模板的预览示例数据 |
| `app/excel_service.py`（仅当要进 Excel） | 列定义 `FEATURE_KEYS` 等 + `DEFAULT_HEADERS` + 宽度/对齐索引 |
| `app/lan_server.py::_run_job`（仅当网页端要展示） | 精简 records 字段 |

漏改表现：字段为空、模板上出现空白块、结果窗口缺详情——**不会报错**。

### 6.2 报告占位符

- 占位符集合 = `build_values()` 的键：`student_id/student_name/student_class/total_score/score_color_class/level/comment/project_topic` + 25 个 report 字段 + 3 个三维分。
- 改模板/改字段时必须同时确认：`build_values()` 有该键、模板里有 `{{key}}`、`score_class()` 的色阶类名（`score-red/yellow/green/bright-green/gold`）与 H5 模板 CSS 一致。

### 6.3 Excel 列

| 改动 | 必须同步 |
|---|---|
| 改默认表头 | `DEFAULT_HEADERS`、`_write_default()` 的行顺序、`widths`、居中/换行索引（1/8/9 列等硬编码） |
| 改列识别关键词 | `NAME_KEYS/ID_KEYS/CLASS_KEYS/SCORE_KEYS/FEATURE_KEYS/UTILITY_KEYS/UI_KEYS/LEVEL_KEYS/COMMENT_KEYS/STATUS_KEYS` 与 `_detect_header()` 的 `elif` 顺序（顺序决定同名列归属） |
| 改总成绩单 | `write_class_summary()` 的 headers、行顺序、`widths`、统计 sheet 的指标文案 |
| 改分制（40/40/20） | `excel_service` 列名与统计文案、`report_renderer` 区块标题、`GRADING_JSON_SCHEMA`、`SYSTEM_PROMPT`、`template_ai` 示例、`web/index.html` 占位文案、README |

### 6.4 版本号

| 位置 | 形式 |
|---|---|
| `app/config.py::APP_VERSION` | `"1.0.1Beta"`（唯一代码源） |
| `app/web/index.html`（侧栏） | 硬编码 `V1.0.1Beta`（**不读 config**） |
| `installer.iss` | `MyAppVersion "1.0.1Beta"` + `VersionInfoVersion=1.0.1.0` |
| `build.bat` | 末尾 echo 的安装包名 |
| `README.md` / `CHANGELOG.md` | 文案 |
| `版本合集/<版本>/更新说明.md` | 发布说明与产物名 |
| `androidstudio/app/src/main/assets/web/index.html` | 安卓端内嵌页 |
| `dist/`、`build/` | 构建产物，不手改 |

改版本号属于发布流程动作，本基线调研未做，且需主控批准。

### 6.5 生成物命名（防止自我污染）

`submission_types.py::is_generated_output()` 与 `grading_service.py::SKIP_PREFIXES` 是两处独立实现；`result_dialog`/`grade_project`/`history_page` 产出的文件名必须与这两处**同时**匹配，否则下一次批改会把成绩单/报告当成学生提交。

### 6.6 模板 JSON 结构

`TemplateStore` 里的模板对象被以下位置消费，新增键要全线确认：
`template_page`（创建/编辑/预览）、`template_manager`（列表/切换/删除）、`template_picker`（选择）、`home_page`（当前模板 → `template_prompt` / HTML 物化）、`result_dialog`（`context["h5_template"]`）、`lan_server`（`/api/templates` 精简字段、`/api/grade` 里 `template.prompt`）。

### 6.7 打包

| 改动 | 必须同步 |
|---|---|
| 新增 Qt 模块（如 `QtCharts`） | `GradeLab.spec::QT_KEEP`/`PLUGIN_KEEP`/`excludes`，否则运行时报缺 DLL 或体积暴涨 |
| 新增 Python 依赖 | `requirements.txt` + `hiddenimports` + 可能的 `datas`（模型/字体） |
| 新增静态资源 | `datas=[('app/web','app/web')]`（web 已在）、`icon.ico` |
| 修改入口参数 | `main.py` 探针 + README「自检命令」+ 打包后冒烟 |

---

## 7. 易错点、风险与技术债

> 分级：P0 = 可能崩/丢数据/安全问题；P1 = 明显功能缺陷或高维护成本；P2 = 体验/整洁度。

### 7.1 并发、线程与 UI

| 级别 | 问题 | 证据 | 影响 |
|---|---|---|---|
| P0 | 退出时线程等待上限 3s，超时后窗口销毁而 `GradingWorker` 仍可能在等 HTTP（timeout 180s） | `home_page.shutdown()`、`main_window.closeEvent()` | 退出卡顿/`QThread: Destroyed while thread is still running` 崩溃或残留进程 |
| P1 | 报告与 H5 渲染在 UI 线程同步执行，仅靠 `processEvents(ExcludeUserInputEvents)` 刷新 | `result_dialog._export()` / `_export_reports()`、`template_page._on_preview_html()` | 导出 N 份时界面假死，无法取消 |
| P1 | `HtmlReportRenderer` 使用嵌套 `QEventLoop`（loadFinished / runJavaScript / QTimer 超时），在已有事件循环（dialog.exec）中再嵌套 | `report_html.py::render/_content_height/_run_js` | 极端情况下重入、超时后仍继续截图的半成品 |
| P1 | WebEngine 加载超时 20s 后 `loop.quit()`，但 `loaded["ok"]` 为假直接返回 False，导出记失败；批量时逐份 20s 会放大 | `report_html.py` | 大批量导出耗时长 |
| P1 | 暂停是 worker 线程 `time.sleep(0.2)` 忙等；暂停只在"上一份完成"后生效，无法中断当前 HTTP | `grading_service.grade_project` 暂停循环、`workers.GradingWorker` | 用户以为立即停，实际要等当前请求（最长 180s） |
| P1 | 局域网 `stop()` 在 UI 线程 `shutdown()`，有长请求（批改线程不受 httpd 管）时关闭可能等待 | `lan_server.stop()` | 关闭设置/退出窗口卡顿 |
| P2 | 局域网 job 字典运行态无锁写、读端直接读 | `_run_job` / `/api/job` | 进度短暂不一致（非崩溃） |

### 7.2 异常兜底与"静默失败"

| 级别 | 问题 | 证据 |
|---|---|---|
| P0 | 报告生成失败被 `except Exception: continue` 吞掉，用户只看到"生成 0 张" | `grade_project()` 报告循环 |
| P1 | `MainWindow` 自启 LAN 失败静默（`except: pass`），设置页复选框仍显示已启用 | `main_window._build_ui()` |
| P1 | `Config.load()` 任何异常都回退默认值：**config.json 损坏 = API Key 丢失**且无提示、无备份 | `config.py::load` |
| P1 | `projects.json` 损坏 → 历史清空（内存中重置后下一次写入即覆盖） | `store.py::load` |
| P1 | `_save_users`/`_append_history`/`save` 都是非原子 `write_text`，断电/并发写可能截断 | `config/store/lan` |
| P1 | 解压失败不回滚，残留半份文件；加密 zip 只用"第一个加密条目"验密码，后续条目失败则整体报错但文件已写 | `archive_service._extract_zip` |
| P2 | 模板预览失败回退本地版式时，提示被塞进 `lbl_preview_status`，用户可能直接保存"本地版式预览图" | `template_page._on_preview_failed` |
| P2 | `result_dialog._export` 里 Excel 失败只写错误串，仍继续导出报告 | 同文件 |

### 7.3 路径与文件系统

| 级别 | 问题 |
|---|---|
| P1 | 报告文件名两套规则：`grade_project` 与 `history_page._report_targets` 判定"是否加前缀"不一致 → 历史页重导可能覆盖/散落文件 |
| P1 | 教学报告与工程报告同名 `成绩报告单.png`；同一学生目录先导工程再导教学会**覆盖** |
| P1 | `safe_filename()` 去掉非法字符后可能重名，直接覆盖已有 PNG |
| P1 | 长路径：深层目录 + 中文名 + 压缩包嵌套未加 `\\?\` 前缀，可能超 260 字符 |
| P2 | 自定义 H5 模板物化为 `%TEMP%\gradelab_tpl_<id>.html`，不清理（长期堆积） |
| P2 | 背景图片/模板/规则只存绝对路径，文件移动后静默失效（有 `is_file()` 判断，回落到默认） |
| P2 | 工作区移动后，`projects.json` 里旧的 `results_path`/`sheet_path` 失效，历史详情打不开（有提示） |

### 7.4 数据与评分正确性

| 级别 | 问题 |
|---|---|
| P1 | `level` 完全采信模型，不按 `score` 推导 → 可能出现 95 分 / C 级；Excel、报告、H5 都直接展示 |
| P1 | 名单匹配用"姓名/学号子串 in key"，短姓名易误匹配（如"王"命中"王芳/王强"），重名时 `student_map` 后者覆盖前者 |
| P1 | 平铺提交解析 `NAME_IN_KEY_RE` 只认 `^\d{6,}[_\-\s]+姓名`，学号位数不足 6 或分隔符不同会漏 |
| P2 | `_to_score` 静默截断到 0~100，模型给 120 分变 100 分且无标记 |
| P2 | 分项和修正阈值 10 分：相差 8 分不修正，可能留下"分项与总分不符"的报表 |
| P2 | 平均值排除 `score=None`，`average` 与"总人数"口径不同（UI 文案已注明"平均分"） |
| P2 | 预扫份数与实际份数口径不同：`HomePage._send()` 只排除成绩单模板，而 `grade_project()` 还排除规则/考卷/答案；这些文件若放在工作区内，进度卡初始总数会与实际不一致 |

### 7.5 渲染与版面

| 级别 | 问题 |
|---|---|
| P1 | 内置 PNG 画布高度靠 `2600 + 字数*1.8` 估算并 `min(y, canvas_h)` 裁剪 → 长文本被裁；估算过大则底部大片空白 |
| P1 | H5 截图无高度上限：模板很长时 `view.grab()` 可能超过 GPU/纹理上限（常见 16384px），得到灰块/空白 |
| P2 | H5 全局拦截器装在 `defaultProfile` 上：所有 WebEngine 视图共享；模板里的网络图片/外链字体一律不加载（模板必须内联） |
| P2 | `sanitize_html` 是正则清洗，非 HTML 解析；畸形标签/`<svg onload>` 变体可能绕过（当前只渲染本地模板，风险可控） |
| P2 | 内置报告固定 1240px、字体固定像素，不受 `theme.ui_scale`/字体大小影响（有意为之，但需知晓） |

### 7.6 结构性与技术债

| 级别 | 问题 |
|---|---|
| P1 | 4 个千行文件 + `TemplatePage` 单类承担 7 个状态机；`LanServer` 单类兼具数据层/业务层/路由层 |
| P1 | 契约字段 6 处镜像（见 §6.1），无单一事实源、无生成/校验脚本 |
| P1 | 分数色阶 4 份、`_human_size` 3 份、生成物判定 2 份、报告 target 2 份 → 改配色/命名要全仓搜 |
| P1 | 无自动化测试；核心链路（分组/解压/归一化/Excel 填充）全靠人工 |
| P2 | 死代码/死配置：`widgets.GlassSwitch` 未被引用；`app.report_template_h5`、`app.report_background` 只读不写（后者只能手改 JSON 生效） |
| P2 | `home_page._send()` 预扫一次 + worker 再扫一次，大目录双倍 IO |
| P2 | `app/web/index.html` 版本号硬编码，与 `APP_VERSION` 无联动 |
| P2 | `theme.PALETTES` 与 `widgets.BACKDROPS`、模板预览 `DOC_QSS`、报告 `report_renderer` 常量各有一套色值，无统一色板 |
| P2 | `SettingsPage` 与 `HomePage` 大量逐控件 enable/disable 手写清单（`_set_busy`/`_set_form_busy`），新增控件易漏 |

### 7.7 安全相关（桌面侧）

| 级别 | 问题 |
|---|---|
| P1 | API Key 明文存 `config.json`（JSON 可读），无 DPAPI/凭据管理器保护 |
| P2 | 模板/HTML 来自模型或网络，靠正则清洗 + WebEngine 限制兜底；若未来放开远程资源，需重新评估 |
| P2 | `QDesktopServices.openUrl` 打开用户/记录中的任意本地路径（记录来自本机，风险低） |

### 7.8 动效与对话框生命周期（2026-11-29 新增，真实平台必看）

**现象**：带进 / 退场动画的 `QDialog`（`transitions.AnimatedDialog`）在关闭动画结束、对话框被销毁后，进程直接以 `0xC0000409`（STATUS_STACK_BUFFER_OVERRUN / fail-fast）退出；`QT_QPA_PLATFORM=offscreen` 的探针完全正常，`compileall` 也发现不了。

**触发条件（最小复现）**：

1. `AnimatedDialog.exec()` 显示对话框并播放 `QPropertyAnimation` / `QParallelAnimationGroup` 进 / 退场；
2. 退出动画的 `QParallelAnimationGroup.finished` 回调里执行 `self._exit_group.deleteLater()`；
3. `exec()` 返回后，调用方局部变量出作用域，PySide 销毁对话框；
4. 事件循环下一轮处理被延后删除的动画组时，访问已被父对象回收的动画状态 → 访问冲突。

不触发的情况：动画组不 `deleteLater`、只随对话框一起销毁；或关闭时直接 `done()` 不走动画。离屏平台因为窗口销毁 / 合成路径与真实 Windows 不同，这个析构顺序不会发生，所以离屏探针“全绿”不代表安全。

**正确做法**（`app/transitions.py::AnimatedDialog._finish` 内已留注释）：

- 动画组、`QPropertyAnimation` 一律作为对话框（或页面级 `StaggerRunner`）的子对象，随父对象回收；
- **不要**在 `finished` 回调里 `deleteLater` 动画组 / 动画对象；需要摘 `QGraphicsEffect` 时用 `QTimer.singleShot(0, ...)` 推到下一次事件循环；
- 同理适用于 Toast、错峰 runner、hover 阴影：动画对象只移除 Python 引用，不主动销毁。

**同类时序点（2026-11-29 复核后一并加固）**：

| 位置 | 原写法（风险） | 现写法 |
|---|---|---|
| `widgets.py::Toast._finish` | 退出动画 `group.finished` 直接连 `_finish`，内部 `self.deleteLater()` | `finished` 只 `QTimer.singleShot(0, self._finish)`；`_finish` 内 `deleteLater` 也延后一轮 |
| `transitions.py::dismiss_widget` | `group.finished` 内同步摘 effect 并 `on_finished()`（调用方会 refresh 删卡片） | `finished` 只调度 `QTimer.singleShot(0, _after)`；effect 摘除与列表重建都在下一轮事件循环 |
| `transitions.py::StaggerRunner` | 完成后在 `finished` 里 `deleteLater` 动画 | 只把动画移出活动列表；下一次 `start/cancel` 在事件循环外统一回收 |
| `widgets.py::HoverLift` | 离开动画结束即删 effect | 延迟 200ms 由定时器摘除；新 hover 先 `_force_drop` 旧 effect |

**为什么离屏探针不复现**：`QT_QPA_PLATFORM=offscreen` 不创建真实 Windows 窗口的销毁 / 合成路径，析构顺序与真实窗口不同；仓库探针又需要保持对象引用来断言属性，因此覆盖不到“exec 返回后局部变量出作用域 → 事件循环再处理动画组”的时序。**离屏全绿只能证明属性与像素，不能证明窗口析构安全。**

**验证要求**：涉及 `AnimatedDialog`、Toast、`dismiss_widget`、错峰 / hover 的改动，除离屏 `tests/motion_probe.py` 外，必须做一次真实窗口冒烟，至少各 3 轮：

1. 弹窗 `exec()` → 关闭 → 局部变量出作用域 → 事件循环再跑 ≥500ms；
2. Toast 连发 → 到期自动清理 → 再触发；
3. `dismiss_widget` + `on_finished` 重建列表 → 容器销毁。

以上均不得出现 `0xC0000409`。

---

## 8. 改动后如何验证

### 8.1 语法与导入自检（每次必做）

```bat
:: 全量语法编译（会写 __pycache__，属正常构建产物）
python -m compileall -q app main.py

:: 只读语法检查（编译到内存、不落盘；有语法错误会非 0 退出）
python -c "import glob;files=['main.py']+[p for p in glob.glob('app/**/*.py',recursive=True) if '__pycache__' not in p];print('compiled',sum(1 for p in files if compile(open(p,encoding='utf-8').read(),p,'exec')))"

:: 关键模块导入（会加载 QtWebEngine，耗时数秒）
python -c "import app.main_window, app.pages.home_page, app.pages.template_page, app.pages.settings_page, app.pages.history_page, app.lan_server, app.report_html; print('imports ok')"
```

注意：`python -m py_compile app\pages\home_page.py` 等单文件写法也可，但 Windows 下 `app/*.py` 通配需由 PowerShell/cmd 展开，跨平台脚本建议 `compileall`。

### 8.2 启动自检

```bat
python main.py
```

人工检查清单：
1. 窗口 1180×780 出现，侧栏显示 `GradeLab` + `V1.0.1Beta`，底部 API 状态点颜色正确。
2. 四个导航页可切换（工作台/报告单模板/历史项目/设置），背景光斑缓慢流动、模式胶囊可切换且背景色调变化。
3. 设置页：API 输入回填、`实际请求地址` 提示、`测试连接` 可用（需 Key）。
4. 设置页：局域网开关、端口、口令方式、动态口令每秒刷新显示。
5. 关闭窗口无 `QThread` 警告、进程退出干净。

### 8.3 渲染 / OCR 探针

```bat
:: H5 报告渲染链路（模板 → PNG），退出码 0 为通过
python main.py --render-report 报告模板_软件开发报告.html out.png

:: 打包后同样可用，用于验证 WebEngine/资源是否打全
dist\GradeLab\GradeLab.exe --render-report 报告模板_软件开发报告.html out.png

:: 离线 OCR 链路（图片 → 文本），退出码 0 且文件非空为通过
:: 可用根目录的示例图，任选一张文字清晰的图片
python main.py --ocr-test 示例_成绩报告单.png out.txt
```

### 8.4 按改动类型的验证矩阵

| 改动类型 | 必跑 | 附加检查 |
|---|---|---|
| 任何 Python 改动 | `compileall` + `python main.py` 启动 | 相关页面手动走一遍 |
| 契约字段 / 提示词 | `compileall` + 一次真实批改（有 Key）或构造假 JSON 跑 `_normalize_report` | 结果窗口详情、Excel、PNG、H5 四处都出现新字段 |
| 报告版式（内置） | `python main.py` 后导出一份 PNG | 检查是否被裁切、长文本换行、分数色阶 |
| H5 模板 / 渲染 | `--render-report` + 带自定义模板导出 | 占位符无残留、无空白卡片、高度完整 |
| Excel 列 / 统计 | 导出成绩单 + 总成绩单 | 表头/列宽/换行/排名/统计数值 |
| 扫描分组 / 解压 | 用 `测试数据\学生项目` 走「预览」 | 份数、学生匹配、压缩包笔记、OCR 标记 |
| 双模式 | 两种模式各批改一次（或各导出一次） | 报告版式、Excel 三维分列、H5 是否被禁用 |
| 局域网 | 设置页开启 → 浏览器访问 → 口令 → 注册 → 上传 zip → 批改 → 历史 | 越权路径（`?path=../`）、超限文件、错误口令限流 |
| 模板创建 | 快速创建 + 高级创建 + 导入 HTML | 预览图、保存、管理页切换当前、删除后回退系统默认 |
| 打包相关 | `build.bat` | `dist\GradeLab\GradeLab.exe --render-report …`、安装包安装后启动 |

### 8.5 建议补的自动化（不在本次范围）

- 纯函数单测：`_to_score`、`normalize_students`、`parse_json_object`、`_safe_parts`、`_detect_header`、`version_key`、`_report_targets` 一致性。
- 目录夹具测试：`测试数据/学生项目` 上的 `collect_submissions`（份数/键名/排序）快照。
- 契约一致性测试：`REPORT_TEXT_KEYS` ⊆ `build_values()` keys ⊆ 模板占位符集合。
- 冒烟：`--render-report` 与 `--ocr-test` 纳入 CI。

### 8.6 本次调研已执行的检查

| 检查 | 结果 |
|---|---|
| 39 个 Python 文件只读 `compile()` | 全部通过，0 语法错误 |
| 依赖探测 | PySide6 6.12.0、Flask 3.1.0、Python 3.11.6；rapidocr_onnxruntime / pefile / python-docx / pypdf 均存在 |
| 环境告警 | 导入 requests 时提示 `urllib3 2.6.2 or chardet 7.4.3/charset_normalizer 2.0.12 doesn't match a supported version`（仅告警，不影响运行） |
| 未执行 | 未启动 GUI（避免写配置/缓存）、未真实调用 API、未打包 |

---

## 附录 A：运行时目录树

```
%APPDATA%\SmartGrader\
  config.json
  projects.json
  templates\
    <id>.json
    <id>.png
  ocr_cache\
    <sha1>.txt
  lan\
    users.json
    secret.bin
    users\<用户名>\
      history.json
      workspace\
        .jobs\<job_id>\…
        <用户上传的目录/文件>

<工作区>\
  学生A\ …\            # 或平铺「学号_姓名_题名.ext」
  学生B\ …\
  .smartgrader\
    result_<stamp>.json
    unpacked\<压缩包名>\…   # 若压缩包在学生目录下，位置为学生根\.smartgrader
  成绩单_<stamp>.xlsx
  全班总成绩单_<stamp>.xlsx
  <key>_成绩报告单.png
```

## 附录 B：阈值与常量速查

| 常量 | 值 | 位置 |
|---|---|---|
| 单文件送入模型上限 | 20000 字符 | `grading_service.MAX_FILE_CHARS` |
| 单份提交上限 | 60000 字符 | `MAX_STUDENT_CHARS` |
| 文件清单条数 | 80 | `MAX_LISTED_FILES` |
| 单份 OCR 图片数 | 10 | `MAX_OCR_IMAGES` |
| 扫描跳过目录 | `.git/.svn/.hg/.idea/.vscode/__pycache__/node_modules/venv/.venv/env/dist/build/target/out/bin/obj/.gradle/.next/.nuxt/coverage/.pytest_cache/.mypy_cache/vendor/packages/Pods/.smartgrader/成绩报告单` | `SKIP_DIR_NAMES` |
| 压缩包文件数/解压总量 | 2000 / 200MB | `archive_service.MAX_FILES/MAX_BYTES` |
| OCR 图片大小/长边/置信度 | 30MB / 2000px / 0.35 | `ocr_service` |
| OCR 缓存条数 | 300 | `CACHE_LIMIT` |
| 报告画布宽 | 1240 | `report_renderer.W` |
| 报告画布高 | 3600~16000（估算） | `_estimate_canvas_height` |
| H5 页面宽/加载超时/稳定延时 | 1240 / 20s / 600ms | `report_html` |
| 预览最大字符 | 120000 | `submission_inspector.MAX_PREVIEW_CHARS` |
| 模板向导最多问 | 6 | `template_ai.MAX_STEPS` |
| 上传上限 | 80MB | `lan_server.MAX_UPLOAD_BYTES` |
| 解压上限 | 300MB / 2000 文件 | `MAX_UNZIP_BYTES/FILES` |
| 口令长度/尝试/窗口 | 6 位 / 8 次 / 60s | `GATE_LENGTH/MAX_TRIES/WINDOW` |
| 登录注册限流 | 10 次 / 60s / IP | `login_attempt_allowed` |
| 口令轮换间隔 | 10~9999s，默认 60 | `GATE_MIN/MAX_INTERVAL` |
| 局域网端口 | 1024~65535，默认 8765 | 设置页、`config` |
| 历史保留 | 桌面不限 / 网页 50 条 / 任务目录 20 个 | `_append_history`、`_prune_job_dirs` |
| 批改请求超时/重试 | 180s / 429·500·503 共 3 次 | `llm_client.chat` |

## 附录 C：死代码与未接线配置

| 项 | 状态 | 说明 |
|---|---|---|
| `widgets.GlassSwitch` | 未被任何模块引用 | 玻璃开关控件，实际界面用 `QCheckBox` |
| `config["app.report_template_h5"]` | 只读不写 | 工作台 `_send()` 会读，但无 UI 写入；H5 实际由 `grade_template_id` 的模板 `html` 物化 |
| `config["app.report_background"]` | 只读不写 | 报告背景图参数链路完整（service→dialog→renderer），但没有任何设置入口 |
| `grading_service.INTERNAL_DIR` vs `SKIP_DIR_NAMES` | 重复表达 | `.smartgrader` 同时以常量与目录名出现 |
| `SKIP_PREFIXES` vs `is_generated_output` | 两套规则 | 新增产物名要同时改两处 |
| `_report_targets`（history）vs `report_targets`（service） | 两套实现 | 见 §7.3 |
| `template_page` 的 `FORM` 状态与分步 `STEP` 状态 | 并存 | 两套"高级创建"入口（大表格 / 分步向导），字段结构不同（`fields` vs `step_values/sections`） |
| `测试数据/学生项目/.gradelab/organized/` | 与运行时代码无关 | 内含 `NN_orig/` 与平铺副本；应用只认 `.smartgrader`，该目录会被 `.` 前缀跳过，不会影响扫描。疑为外部整理脚本遗留，后续清理前需确认来源 |
