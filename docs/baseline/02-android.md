# GradeLab 安卓端架构基线

> 调研范围：`C:\Users\27401\Desktop\开发\poject\androidstudio`（包名 `st.agent.gradelab`）
> 对照对象：桌面端 `app/`（Python + PySide6），版本 `V1.0.1Beta`
> 方式：只读静态阅读源码与构建产物，**未执行构建**，**未读取 `keystore.properties` 与 `.jks` 内容**
> 基线日期：2026-11-29

---

## 0. 一句话结论

安卓端是「Compose 单 Activity + 四个页面 + 两个前台服务」的原生实现：本地批改走 SAF + `GradingEngine`，局域网批改走 NanoHTTPD + `LocalGradingEngine`；与桌面端**批改提示词、LAN 接口协议、模板 JSON 字段保持一致**，但**导出能力（Excel/名单/预览/OCR/历史）明显滞后于桌面端**，且 Web 静态资源落后桌面一版。

---

## 1. 工程结构与 Gradle 配置

### 1.1 目录与模块

```
androidstudio/
  settings.gradle.kts        rootProject.name = "GradeLab"；include(":app")  —— 单模块
  build.gradle.kts           仅声明插件 apply false
  gradle.properties          -Xmx2048m、UTF-8、configuration-cache=true
  gradle/libs.versions.toml  版本目录（AGP/Kotlin/Compose BOM 等）
  gradle/wrapper/            Gradle 9.5.0（bin，带 distributionSha256Sum）
  local.properties           sdk.dir=F:\Sdk（不入库）
  keystore.properties        签名口令（不入库，本次未读取）
  gradelab-release.jks       发布签名（不入库，本次未读取）
  build-log.txt              上一次构建日志
  app/
    build.gradle.kts
    proguard-rules.pro
    src/main/AndroidManifest.xml
    src/main/keepRules/rules.keep        AGP 9 自动合并的 keep 规则（当前为空模板）
    src/main/assets/web/{index.html,app.css,app.js}   局域网网页
    src/main/java/st/agent/gradelab/...  源码
    src/main/res/...                     图标、主题、备份规则
    src/test/...                         单元测试（Multipart 解析、Zip Slip）
    src/androidTest/...                  仪器测试样板
```

### 1.2 关键构建项（`app/build.gradle.kts`）

| 项 | 值 | 说明 |
|---|---|---|
| namespace / applicationId | `st.agent.gradelab` | 两者相同 |
| compileSdk | `release(37)` | AGP 9 新 DSL 写法 |
| minSdk / targetSdk | 26 / 37 | Android 8.0 起 |
| versionCode / versionName | `101` / `"1.0.1Beta"` | 与桌面端一致 |
| Java 源/目标 | 11 | `sourceCompatibility/targetCompatibility` |
| Compose | `buildFeatures.compose = true` | 配合 `kotlin-compose` 插件 |
| 插件 | `com.android.application` 9.3.0、`org.jetbrains.kotlin.plugin.compose` 2.2.10 | **没有** 单独的 `kotlin-android`（AGP 9 内置 Kotlin 支持） |
| 资源语言 | `localeFilters = ["zh","en"]` | 仅中文/英文资源保留 |
| Gradle | 9.5.0 | wrapper 校验 sha256、网络超时 10s |

### 1.3 依赖清单（`gradle/libs.versions.toml`）

- Compose：`compose-bom 2026.02.01`、`material3`、`material-icons-core`、`ui`、`ui-graphics`、`ui-tooling-preview`（debug 加 `ui-tooling`、`ui-test-manifest`）
- 基础：`core-ktx 1.10.1`、`activity-compose 1.8.0`、`lifecycle-runtime-ktx 2.6.1`
- SAF：`androidx.documentfile 1.0.1`
- 网络：`okhttp 4.12.0`（LLM 调用 + GitHub 检查更新）
- HTTP 服务端：`org.nanohttpd:nanohttpd 2.3.1`
- 加密：`androidx.security:security-crypto 1.1.0-alpha06`（**alpha**）
- 协程：`kotlinx-coroutines-android 1.9.0`
- 测试：`junit 4.13.2`、`androidx.test.ext:junit 1.1.5`、`espresso 3.5.1`、`compose ui-test-junit4`

> 未引入：Room / Navigation-Compose / Hilt / Retrofit / Glide-Coil / Excel 库 / PDF 库。没有数据库、没有导航图、没有 DI 框架——路由是 `when(index)` 手写，依赖容器是 `object AppGraph`。

### 1.4 R8 与混淆

- `buildTypes.release` 使用 AGP 9 的新 DSL：`optimization { enable = true }`（**不再写 `isMinifyEnabled`**），并挂 `proguard-android-optimize.txt` + `app/proguard-rules.pro`。
- `proguard-rules.pro` 只有一条：`-dontwarn com.google.errorprone.annotations.**`（`security-crypto` 引入的编译期注解）。
- `src/main/keepRules/rules.keep` 是 AGP 9 默认模板文件，目前**没有生效规则**。
- 产物侧证据：`app/build/outputs/mapping/release/` 下有 `mapping.txt`（36 MB）、`usage.txt`、`resources.txt`，说明 R8 代码压缩与资源裁剪确实执行过。
- 注意：R8 后崩溃栈需要 `mapping.txt` 才能还原，该文件体积很大且属于构建产物（`/build` 未入库）。

### 1.5 签名配置

- `app/build.gradle.kts` 用 `java.util.Properties` 读取 `rootProject/file("keystore.properties")`，键为 `storeFile` / `storePassword` / `keyAlias` / `keyPassword`，在 `signingConfigs.create("release")` 中直接使用。
- **仅当 `keystore.properties` 存在时**才创建 release 签名并绑定到 `release` 构建；文件缺失时会静默得到一个未签名的 release 变体（`assembleRelease` 仍可能成功但产物无法覆盖安装）。
- 密钥库 `gradelab-release.jks` 与口令文件都在 `androidstudio/` 根目录；根 `.gitignore` 显式忽略 `androidstudio/keystore.properties`、`androidstudio/*.jks`、`androidstudio/*.keystore`。
- 迁移/重建注意：换签名后无法覆盖升级已安装的 release 包（CHANGELOG 0.97 段已记录）。

### 1.6 AndroidManifest 要点

- 权限：`INTERNET`、`POST_NOTIFICATIONS`、`FOREGROUND_SERVICE`、`FOREGROUND_SERVICE_DATA_SYNC`。
- 组件：`MainActivity`（launcher、`adjustResize`、`exported=true`）；`GradingService` 与 `LanService`（`exported=false`、`foregroundServiceType="dataSync"`）；`FileProvider`（authority `${applicationId}.fileprovider`）。
- `allowBackup="true"` + 空的 `backup_rules.xml` / `data_extraction_rules.xml` → **全量参与系统备份**（详见 §6.4）。
- **没有** `android:usesCleartextTraffic`，也**没有** `networkSecurityConfig` → targetSdk ≥ 28 下客户端默认禁止明文 HTTP。

---

## 2. 源码职责表

包结构：`root`（应用骨架）→ `domain`（批改领域）→ `data`（设置/模板/LLM/更新）→ `lan`（局域网服务）→ `service`（前台服务）→ `ui`（Compose）→ `util`（渲染/导出/内容安全）。

### 2.1 应用骨架

| 文件 | 职责 | 主要函数/成员 |
|---|---|---|
| `MainActivity.kt` | 唯一 Activity。启动时若 `lanEnabled()` 为真则尝试拉起 `LanService`；`enableEdgeToEdge()`；`setContent { GradeLabApp() }` | `onCreate` |
| `GradeLabApplication.kt` | 进程入口：`AppGraph.init(this)` + `AppThemeState.load()` | `onCreate` |
| `AppGraph.kt` | 极简依赖容器（单例 object）：`settings: SettingsStore`、`templates: TemplateStore` | `init(context)` |

### 2.2 domain/

| 文件 | 职责 | 主要函数/要点 |
|---|---|---|
| `Models.kt` | 领域模型：`GradeDetail(item, score, note)`、`StudentResult(key, studentId, name, score, level, comment, details, error, status, flags)`、`Submission(key, files: List<Uri>, folder: Uri?)` | 纯数据类 |
| `GradingEngine.kt` | **本机批量批改主链路**：SAF 扫描 → 读材料 → 逐份读文本 → `SubmissionGuard` 中和/标记 → 调 `LlmClient` → 解析 JSON → 重复内容标记 | `run(tree, instruction, teaching, config, exam, answer, rule, templatePrompt, onProgress)`；`buildMessages`；`parseReply`；`extractJson`；常量 `ENGINEERING_SYSTEM` / `TEACHING_SYSTEM` |
| `SubmissionScanner.kt` | SAF 工作区扫描与文本提取：一人一目录 / 平铺 `学号_姓名_题名.ext` / 自动下钻一层（depth ≤ 2）；跳过 `.git`、`node_modules`、`build` 等 | `scan`、`scanDirectory`、`collectFiles`、`readDocument`、`readSpreadsheet`(xlsx sharedStrings)、`readContent`（单文件 20k / 合计 60k 字）、`extractText`、`readDocx`（zip 内 `word/document.xml` 去标签）、`parseName` |
| 支持格式 | 代码类扩展名全集 + `txt/md/csv` + `docx` | **不含** xlsx / pdf / zip（与 LAN 侧不同） |

`GradingEngine.run` 细节：考卷/参考答案各截断 8000 字、评分规则 6000 字；`score` 统一 `coerceIn(0,100)`；模型可回填 `student_id` / `name` / `injection_detected` / `injection_notes`；`status` 由 `SubmissionGuard.statusOf` 决定（`正常` / `需复核：…` / `失败`）；重复内容（SHA-256 相同且 ≥200 字）追加「内容与 X 完全相同」标记。

### 2.3 data/

| 文件 | 职责 | 主要函数/要点 |
|---|---|---|
| `LlmClient.kt` | OpenAI 兼容 Chat Completions 客户端（单例 object） | `complete(config, system, user, jsonMode)`：自动拼 `/chat/completions`，同时尝试带/不带 `/v1`；`response_format` 返回 400 时去掉重试一次；超时 20/180/60s；`messageFor` 把 401/402/429 译成中文；`extractContent` 取 `choices[0].message.content` |
| `SettingsStore.kt` | 配置存储。优先 `EncryptedSharedPreferences("gradelab_secure", AES256_SIV/GCM)`，初始化失败回退普通 `gradelab_prefs` | `ApiConfig(baseUrl, model, apiKey)`；`provider/setProvider`（deepseek/custom）；`config/saveConfig`（键前缀 `deepseek_*` / `custom_*`）；`themeMode`、`generateSheet`、`generateReports`、`gradeTemplateId`；`lanEnabled/lanPort(8765)/lanShareKey/lanGate/lanGateMode/lanGateCode/lanGateInterval(60)` |
| `TemplateStore.kt` | 模板持久化：`filesDir/templates/<id>.json` + `<id>.png` 预览 | `list`、`load`（id 白名单 `^[A-Za-z0-9_-]{1,64}$`）、`save(json, preview)`、`delete`、`importJson`、`importHtml`、`uniqueName`、`previewFile`（canonical 路径校验防穿越） |
| `TemplateModels.kt` | 模板数据模型与目录：11 个字段（name/mode/subject/theme/palette/profile/score/parts/comment/layout/extra）、分步向导字段、分项字段 | `TemplateCatalog`（FIELDS、modeLabel/modeKey、SUBJECT_OPTIONS）、`TemplateSteps`（STEPS/COMMENT_STEP/PART_FIELDS、sectionText、buildSections）、`GradeTemplate(json)`、`TemplateJson`（stripCodeFence/extractObject/cleanHtml） |
| `TemplateAi.kt` | 模板创建助手：逐问逐答 → 汇总表格 → 生成模板 → 生成 H5 预览 | `nextQuestion`（MAX_STEPS 6）、`refreshOptions`、`refreshSingleOption`、`fillFields`、`buildTemplate`、`buildPreviewHtml`（内置工程/教学虚构数据 mock）；四个 system prompt |
| `TemplatePreviewRenderer.kt` | 用离屏 WebView 把 H5 渲成 PNG（900px 宽，高度靠 JS 量 scrollHeight，400~8000 夹取，20s 超时） | `render(context, html, width)`；安全设置：`blockNetworkImage/Loads`、`allowFileAccess/ContentAccess=false`、`MIXED_CONTENT_NEVER_ALLOW`；先 `HtmlSanitizer.sanitize` |
| `HtmlSanitizer.kt` | 正则清洗 HTML：去 `<script>`、`iframe/object/embed/frame`、`meta refresh`、`on*` 属性、`javascript:` URL | `sanitize`（**启发式**，非安全边界） |
| `UpdateChecker.kt` | GitHub Release 检查 | `CURRENT_VERSION="1.0.1Beta"`、`REPO="antent-co/GradeLab"`、`REPO_URL/RELEASES_URL/LATEST_API`、`versionKey`（使 `0.9.7 == 0.97`）、`isNewer`、`fetchLatest`（404/403 给中文提示） |

### 2.4 service/

| 文件 | 职责 | 要点 |
|---|---|---|
| `GradingService.kt` | 前台服务跑批量批改，锁屏不中断 | `ACTION_START/ACTION_CANCEL`；extras：`tree/prompt/teaching/exam/answer/rule/template_prompt`；通知渠道 `grading`、通知 ID 1001、带「取消」动作与进度条；进度写入 `GradingStateHolder`；`START_NOT_STICKY`；结束 `stopForeground(STOP_FOREGROUND_REMOVE)` |
| `LanService.kt` | 局域网前台服务，保持网页与接口可用 | 通知渠道 `lan`、ID 1002、文案含访问地址与当前口令；`onDestroy` 调 `LanHub.stop()`；`start/stop(context)` |
| `GradingState.kt` | 进程内批改状态 | `sealed interface GradingState { Idle / Running(done,total,current) / Finished(results) / Failed(message) }` + `GradingStateHolder.state: MutableStateFlow` |

### 2.5 lan/

| 文件 | 职责 | 主要函数/要点 |
|---|---|---|
| `LanHub.kt` | 全局唯一服务实例管理 | `start(context)`（端口 `coerceIn(1024,65535)`，先 stop 再起，`start(5000,false)`）、`stop`、`isRunning`、`address()`（`http://<ip>:<port>/`）、`gateCode()` |
| `LanServer.kt` | 整个 Web 后端（NanoHTTPD 子类，~690 行） | `serve()` 路由分发；会话/口令；账号；模板列表与预览；文件管理；批改任务；历史；静态资源；`localIp()` |
| `LanStore.kt` | 局域网数据：账号、工作区、历史、自有 Key 加密 | `register/verify`（PBKDF2-SHA256 200k、Base64 salt/hash）、`keySettings/saveKey/ownKey`（AndroidKeyStore AES-GCM）、`userDir/workspaceDir`、`gateSecret()`（`gate_secret.bin`）、`resolve()`（canonical 前缀校验）、`history/appendHistory`（最多 50 条） |
| `LocalGradingEngine.kt` | **文件版批改**（LAN 专用），逻辑与 `GradingEngine` 平行实现 | `run(root: File, instruction, teaching, config, templatePrompt, onProgress)`；无考卷/参考答案/评分规则入参；`ENGINEERING_SYSTEM/TEACHING_SYSTEM` 文案与本地版**不同**（强调电子/机械/土木/设计等非软件工程） |
| `LocalScanner.kt` | 文件版扫描（不依赖 SAF） | `scan(root)`、`readContent`、`readText`、`readSpreadsheet`、`readDocx`、`parseName`；**支持 xlsx/xlsm 作为提交内容** |
| `Multipart.kt` | 手写 multipart 解析（NanoHTTPD 自带解析会覆盖同名字段，网页要一次传多个 files） | `MultipartParser.parse`、`parseStream`、`parseBody`、`safeName`；`MAX_BODY=100MB`、`MAX_FIELD=1MB`；先落临时文件再用 `RandomAccessFile` 扫描边界 |
| `ZipExtractor.kt` | 安全解压 zip | `extract(zip, target)`；限制 300 MB / 2000 文件；挡 `..`、盘符 `:`、控制字符、Windows 保留设备名、`__MACOSX`/`.DS_Store` |

### 2.6 util/

| 文件 | 职责 | 要点 |
|---|---|---|
| `SubmissionGuard.kt` | 提示词注入与作弊信号 | `neutralize`（去零宽字符、替换 `<<<SUBMISSION_START/END>>>` 标记）、`detectFlags`（9 条正则规则 + 零宽 + 超长/可解码 Base64 + 伪造 system/assistant 角色）、`findDuplicates`（SHA-256，≥200 字）、`statusOf`（错误→失败；有标记→需复核：前 3 条；否则正常） |
| `ReportRenderer.kt` | 内置 PNG 报告（Canvas 直绘 1240×1754） | `exportAll`、`render`、`saveBitmap`、`drawWrapped/drawCentered`；Android 10+ 写 MediaStore `Pictures/GradeLab`，更低版本写 `externalFilesDir/Pictures/GradeLab`；文件名单文件 `GradeLab_<姓名>_报告.png` |
| `HtmlReportRenderer.kt` | H5 模板报告 | `exportAll`；`fill` 做 `{{占位符}}`替换（student_id/name/class、total_score、score_color_class、level、comment、各分项…），未提供的占位符**清空**；随后交 `TemplatePreviewRenderer` 截图 → `ReportRenderer.saveBitmap` |
| `CsvExporter.kt` | 成绩 CSV | `share(context, results)`：写 `cacheDir/GradeLab_成绩单_<时间戳>.csv`（带 BOM），走 `FileProvider` + `ACTION_SEND` 系统分享；`formatScore` |

### 2.7 ui/

| 文件 | 职责 |
|---|---|
| `GradeLabApp.kt` | 应用外壳：玻璃背景 + `ModalNavigationDrawer`（4 个目的地：工作台/模板/历史/设置）+ `AppSidebar`（新建任务、API 状态灯、**硬编码版本号 `V1.0.1Beta`**） |
| `home/HomeScreen.kt` | 工作台：模式胶囊、工作区/名单选择、模板选择底部表、规则/考卷/参考答案 chips、批改要求输入、进度/失败对话框、结果底部表（CSV 与 PNG 导出）；`HomeUiState` + `listSaver` 跨页面保留状态 |
| `templates/TemplateScreen.kt` | 模板页：落地页（开始创建 / 高级创建填表 / 管理模板）、`WizardView`（AI 逐问）、`ReviewView`（确认清单）、`FormView`（高级表单）、`PreviewView`（H5 预览）、`ManagerView`（使用/删除/导入/刷新） |
| `history/HistoryScreen.kt` | **空态占位页**：仅文案「还没有批改记录」，无数据源、无列表 |
| `settings/SettingsScreen.kt` | 设置主页 + 5 个内页：`ApiSettingsPage`、`GradingSettingsPage`、`LanSettingsPage`、`ThemeSettingsPage`、`AboutPage`；`AnimatedContent` 做淡入 + 横向微滑动 |
| `theme/`（`Theme.kt`/`Color.kt`/`Type.kt`/`Backdrop.kt`/`ThemeState.kt`） | 动态玻璃背景（`GlassBackground(teaching)`）、深浅色配色、字体、`AppThemeState`（system/light/dark，`SettingsStore.themeMode`） |
| `components/`（`GlassIconButton.kt`/`ModePill.kt`/`SectionCard.kt`/`Interactions.kt`） | 玻璃图标按钮、工程/教学模式胶囊、分组卡片、`pressClickable` 按压反馈 |
| `Previews.kt` | Compose `@Preview` 样板 |

---

## 3. 页面与导航，与桌面端功能对位

### 3.1 页面与导航实现

- **单 Activity、无 Navigation 库**：`GradeLabContent` 持有 `current: Int`（`rememberSaveable`），`when(current)` 切 4 个页面；侧栏 `AppSidebar` 用同一整数高亮。
- **设置内页**：`SettingsScreen` 自带二级路由（`route` 字符串 + `AnimatedContent` + `BackHandler` 返回）。
- **「新建任务」**：`homeState.reset()` 后跳回工作台索引 0，清空工作区/名单/材料/要求。

| 侧栏 | 页面 | 对应桌面端 |
|---|---|---|
| 工作台 | `HomeScreen` | `pages/home_page.py`（模式切换、工作区、名单、底栏材料、批改要求） |
| 模板 | `TemplateScreen` | `pages/template_page.py` + `template_ai.py` + `template_preview.py` |
| 历史 | `HistoryScreen`（空壳） | `pages/history_page.py`（搜索、排序、详情、多选删除） |
| 设置 | `SettingsScreen` | `pages/settings_page.py`（API、主题、背景图、关于） |

### 3.2 桌面端有、安卓端没有或不同

| 能力 | 桌面端 | 安卓端 | 影响 |
|---|---|---|---|
| 成绩单 Excel / 全班总成绩单（排名、统计、分数段） | `excel_service.py`（openpyxl） | **无**，只有 CSV 分享 | 教师拿不到排名与统计表 |
| 名单参与批改 | 读 xlsx/csv、自动发现「学生名单」、无名单时从文件名解析 | **UI 有「名单」入口，但 `roster` 只存在于 `HomeUiState`，从不传给 `GradingService/GradingEngine`**（全仓库 11 处引用均为 UI 显示） | 姓名/学号永远来自文件名解析；名单是**死功能** |
| 作业预览（类型、文件清单、工程识别、OCR、统计卡片） | `preview_dialog.py` + `submission_inspector.py` + `project_analysis.py` + `ocr_service.py` | 无 | 批改前无法自查提交质量 |
| 工程识别摘要（Android/C++/.NET/Python/Web、构建系统、可执行文件静态分析） | `project_analysis.py`、`submission_types.py`（pefile） | 无 | 提示词少了工程上下文，评分依据更薄 |
| 压缩包提交（zip/tar/tar.gz，含密码尝试） | `archive_service.py` | 本机 SAF 路径**不支持**；仅 LAN 网页上传 zip 走 `ZipExtractor` | 本机批改遇 zip 直接读不到 |
| PDF | `pypdf` 取文本层 | 无 | 无法处理 pdf 提交 |
| xlsx 提交内容 | 支持 | SAF 版不支持；LAN 版支持 | 两套扫描器能力不一致 |
| 暂停 / 继续批改 | 支持（当前份完成后生效） | 只有「取消」 | 长任务只能中止重来 |
| 历史项目 | `projects.json` + 工作区 `.smartgrader/result_*.json` | **无任何持久化**（`GradingStateHolder` 只在内存） | 关掉结果页即丢失，历史页永远空 |
| 批改结果详情（报告要点、分项、逐人查看） | `result_dialog.py` | 结果底部表只有姓名/分数/等级/评语/状态 | 明细 `details` 在 UI 上只用于 PNG 绘制 |
| H5 模板占位符 | 30+ 个（project_overview/tech_architecture/…） | 只填 8 个关键占位符，其余**清空** | 用桌面模板出安卓 PNG 会出现空区块 |
| Excel 模板（成绩单模板） | 支持 `.xlsx` 模板填充 | 无 | — |
| 主题细化（字体大小/字体颜色/背景颜色/背景图片/GIF） | 完整 | 只有 system/light/dark | — |
| API 契约查看、表格转写、429/500/503 自动重试 | 支持 | 无（429 直接报错） | — |

---

## 4. 局域网服务在安卓侧的实现

### 4.1 拓扑与端口

- 手机当主机：`LanService`（前台服务）→ `LanHub.start()` → `LanServer`（NanoHTTPD，绑定 `0.0.0.0`，未指定 hostname）。
- 默认端口 **8765**（`SettingsStore.lanPort()`），设置页允许 1024~65535，保存后「保存并重启服务」。
- 访问地址 `http://<本机局域网 IPv4>:<port>/`，由 `LanServer.localIp()` 遍历 `NetworkInterface` 取第一个非回环 IPv4。
- 网页由 `assets/web/` 提供：`/` → `web/index.html`，`/assets/*` → `web/*`（带 MIME 表与 `..` 拦截）。
- 应用启动时若 `lanEnabled()` 为真会尝试自动拉起服务（`MainActivity.onCreate`）。

### 4.2 接口清单（与桌面端一一对应）

| 方法/路径 | 鉴权 | 说明 |
|---|---|---|
| `GET /` `/assets/*` | 无 | 网页与静态资源 |
| `GET /api/me` | 无 | 返回 `user`、`gate_required/gate_ok`、`share_key`、`host_api_ready`、`key_mode`、`has_own_key` |
| `POST /api/gate` | 口令 | 限流 8 次/分钟/IP；成功发 `gl_session` cookie |
| `POST /api/register` `/api/login` `/api/logout` | gate + 限流 10 次/分钟/IP | 账号体系 |
| `POST /api/key` | 登录 | 保存访客自有 API Key（`mode=own/host`） |
| `GET /api/templates` | gate | 模板列表（id/name/mode/summary/has_preview） |
| `GET /api/template-preview/<id>` | **无（且在 gate 检查之前）** | 直接回 PNG 预览图 |
| `GET /api/files`、`POST /api/files/upload|mkdir|delete` | 登录 | 工作区文件管理（面包屑、大小、mtime） |
| `POST /api/grade` | 登录 | multipart：`prompt`、`mode`、`template_id`、`files`（多份）、`archive`（zip）；返回 `job` id |
| `GET /api/job/<id>` | 登录 | 轮询进度：`status/done/total/message/results/error` |
| `GET /api/history` | 登录 | 该用户最近历史（最多 50 条） |

### 4.3 鉴权与口令

- **访问口令**：`HmacSHA256(secret, "<interval>:<window>")` 取摘要前 6 字节映射到 `ABCDEFGHJKLMNPQRSTUVWXYZ23456789`，默认 60 秒一轮；也支持静态口令（留空则回落动态）；校验时接受当前窗口与上一窗口；比较忽略大小写。
- 密钥材料：动态模式用 `LanStore.gateSecret()`（`filesDir/lan/gate_secret.bin`，32 字节随机）。
- **会话**：内存 `ConcurrentHashMap`，cookie 名 `gl_session`，24 字节 `SecureRandom` → Base64URL；属性 `Path=/; HttpOnly; SameSite=Lax`（**无 `Secure`、无 `Max-Age`**，进程重启即失效）。
- **账号**：用户名 `^[\w\u4e00-\u9fa5-]{2,24}$`，密码 ≥6 位；`PBKDF2WithHmacSHA256` 200 000 轮 256 bit，salt/hash 均 Base64；`users.json` 明文 JSON 落 `filesDir/lan/`。
- **API Key**：运行在服务端的 AndroidKeyStore AES/GCM 密钥（别名 `gradelab_lan_key`）加密后存 `users.json` 的 `key_enc`，永不下发浏览器；`apiFor(user)` 决定用访客自有 Key 还是主机 Key（主机侧 `lanShareKey` 关闭且访客未配 Key 时报错）。
- 文档化的 Beta 提示已写在设置页：HTTP 无证书，仅建议可信局域网。

### 4.4 文件管理与会话隔离

- 每用户工作区：`filesDir/lan/users/<username>/workspace/`；`LanStore.resolve()` 用 canonical 路径前缀校验挡目录穿越，`deleteEntry` 禁止删根。
- 上传：`MultipartParser` 先落 `cacheDir/lan_uploads/...`，单请求 ≤100 MB；文件名经 `safeName`（取 basename、挡 `:`、控制字符、Windows 保留名）。
- 批改工作目录：有上传时用 `workspace/.jobs/<jobId>/`（每次独立，避免历史文件重复参与），`.jobs` 只保留最近 20 个；无上传时直接用 `workspace`。
- 压缩包：`ZipExtractor` 解到 `workspace`，限 300 MB / 2000 文件，挡 `..`/盘符/保留名/`__MACOSX`。
- 任务表：内存 `jobs` 每用户保留 ≤30 条非运行中记录；进度靠 `job` 轮询（无 SSE/WebSocket）。

### 4.5 与桌面端 `lan_server.py` 的关系：同协议、不同实现

**相同的部分（协议层一致，可互换客户端）**
- 全部 15 个路由路径、请求/响应字段、`gate`/`register`/`login`/`key`/`files`/`grade`/`job`/`history` 语义完全相同。
- 默认端口 8765；默认开启访问口令；动态口令算法同构（HMAC-SHA256 + 6 位、同一字符集、同一时间窗口公式）；限流阈值相同（gate 8/分、login 10/分）。
- `assets/web/app.js` 与桌面 `app/web/app.js` **SHA-256 完全相同**（23786 字节）。

**不同的部分（数据层与实现层）**
- 服务端：桌面 Flask + werkzeug `make_server("0.0.0.0", port, threaded=True)`；安卓 NanoHTTPD 2.3.1。
- 数据根目录：桌面 `app_dir()/lan`；安卓 `filesDir/lan`。
- 口令密钥文件：桌面 `lan/secret.bin`；安卓 `lan/gate_secret.bin`（各自独立生成，**口令不能跨端复用**）。
- 自有 Key 加密：桌面 XOR 流 + `secret.bin`；安卓 AndroidKeyStore AES-GCM。**`users.json` 不可跨端拷贝**（`key_enc` 解密不通用）。
- 密码哈希编码：桌面 `salt`/`hash` 为 hex；安卓为 Base64。同名同密码在两端的 `users.json` 记录不兼容。
- 批改执行：桌面调 `grading_service.grade_project`（含成绩单/报告等下游）；安卓调 `LocalGradingEngine`，**只回结果 JSON，不生成 PNG/Excel**。
- 网页资源版本：安卓 `index.html` / `app.css` **落后桌面**（桌面有 `login-bg` 动态渐变与 `login.js` 纯 ES5 登录、旧内核 flex 回退；安卓 CSS 缺这 62 行、且没有 `login.js` 文件）→ 桌面已修的「旧内核登录栏错位/按钮无响应」在安卓侧仍可能复现。

---

## 5. 数据与配置存储位置

### 5.1 存储总表

| 内容 | 位置 | 备注 |
|---|---|---|
| API 配置、主题、批改开关、模板选择、LAN 设置 | `SharedPreferences`：`gradelab_secure`（EncryptedSharedPreferences）→ 失败回落 `gradelab_prefs` | 键：`provider`、`deepseek_base/model/key`、`custom_base/model/key`、`theme_mode`、`gen_sheet`、`gen_reports`、`grade_template`、`lan_*` |
| 模板 | `filesDir/templates/<id>.json` + `<id>.png` | 字段与桌面端一致（`name/mode/summary/prompt/preview/kind/html/created_at/fields/sections`） |
| 局域网账号/口令密钥/工作区/历史 | `filesDir/lan/{users.json, gate_secret.bin, users/<u>/workspace/, users/<u>/history.json}` | 明文 JSON；`history.json` 最多 50 条 |
| 上传与批改临时文件 | `cacheDir/lan_uploads/{files_*, job_*}` | 请求结束即删；`.jobs` 留 20 份 |
| CSV 成绩单 | `cacheDir/GradeLab_成绩单_<时间戳>.csv` | 通过 FileProvider 分享出去，不长期保留 |
| PNG 报告 | MediaStore `Pictures/GradeLab/`（Android 10+），否则 `externalFilesDir/Pictures/GradeLab` | 文件名 `GradeLab_<姓名>_报告.png` |
| 批改结果（本机） | **没有落盘** | 只在 `GradingStateHolder` 内存中 |
| 局域网历史（访客） | `filesDir/lan/users/<u>/history.json` | 仅 LAN 路径写 |

### 5.2 模板渲染方式

1. **AI 创建**：`TemplateAi` 逐问 → `fillFields` 拿 11 个字段 → `buildTemplate` 拿 `name/mode/summary/prompt` → `buildPreviewHtml` 让模型产出单文件 H5（要求内联样式、无外链、无 JS）。
2. **预览图**：`TemplatePreviewRenderer.render()` 用离屏 `WebView`（900px 宽、软件层、禁网络/禁文件访问、`MIXED_CONTENT_NEVER_ALLOW`、20s 超时）截图成 PNG，存入 `templates/<id>.png`。
3. **报告输出**：
   - 无模板或非 HTML 模板 → `ReportRenderer`（Canvas 直绘 1240×1754 内置版式：抬头/学生信息/大字分数/等级胶囊/分项最多 8 条/评语/页脚时间）。
   - HTML 模板 → `HtmlReportRenderer.fill`（`{{占位符}}` → 值，缺失清空）→ 再次 `TemplatePreviewRenderer` 截图 → 存相册。
   - 因此**安卓端不存在 PDF 报告，全部是 PNG**；也没有 `成绩报告单.png` 写回学生目录（SAF 无写权限），只能进相册。
4. **成绩单**：仅 CSV（UTF-8 BOM，列：学号,姓名,总分,等级,评语,状态）。

### 5.3 与桌面端的格式兼容点

- 模板 JSON 字段一致 → 桌面导出的模板 JSON 可在安卓「导入模板」里直接用；HTML 模板同样可导入。
- `StudentResult` 与桌面结果结构近似，但安卓不写工作区 `.smartgrader/result_*.json`，两端的「结果可追溯」能力不对等。
- 局域网 `users.json` 不通用（见 §4.5）。

### 5.4 备份行为

`allowBackup="true"` + 空规则 → Auto Backup 默认会备份 `SharedPreferences`（含 `gradelab_secure`）、`filesDir/templates`、`filesDir/lan/**`。
两个后果：
1. 模板与局域网工作区（学生提交）会进云备份，**与「数据仅保存在本机」的产品表述不一致**；
2. `EncryptedSharedPreferences` 的 Keystore 主密钥不随备份走，恢复到新机后旧密文**解密失败**，API Key 实际会变成空（`runCatching` 回落普通偏好，但旧值不在其中）。

---

## 6. 版本同步点与发布签名

### 6.1 版本号出现的位置（升级要一起改）

| 位置 | 当前值 | 类型 |
|---|---|---|
| `androidstudio/app/build.gradle.kts` → `versionName` | `1.0.1Beta` | 唯一影响 APK 的版本 |
| `androidstudio/app/build.gradle.kts` → `versionCode` | `101` | 发布递增 |
| `app/.../data/UpdateChecker.kt` → `CURRENT_VERSION` | `1.0.1Beta` | 关于页与「检查更新」比较基准 |
| `app/.../ui/GradeLabApp.kt` → 侧栏文本 | `"V1.0.1Beta"` | **硬编码字符串**，未读 BuildConfig |
| 桌面 `app/config.py` → `APP_VERSION` | `1.0.1Beta` | 桌面端 |
| `installer.iss` → `#define MyAppVersion` | `1.0.1Beta` | 安装包与产物名 |
| `README.md` → 「当前版本」 | `V1.0.1Beta` | 文档 |
| `CHANGELOG.md` → 最新标题 | `v1.0.1 Beta · 2026-10-28` | 文档 |

> 风险：安卓有 **3 处独立硬编码**（gradle / UpdateChecker / 侧栏），且不会从 `BuildConfig.VERSION_NAME` 派生，极易漂移；建议后续统一为 `BuildConfig.VERSION_NAME`（需开启 `buildFeatures.buildConfig`）。

### 6.2 签名与 `keystore.properties` 的使用方式

- 使用方式（代码层面，未读取任何口令值）：`app/build.gradle.kts` 顶部用 `Properties` 加载根目录 `keystore.properties`，四个键 `storeFile`/`storePassword`/`keyAlias`/`keyPassword` 直接喂给 `signingConfigs.release`；`storeFile` 经 `rootProject.file(...)` 解析。
- 文件存在性即开关：不存在 → 不创建签名配置 → release 构建不签名。
- 入库策略：根 `.gitignore` 已排除 `androidstudio/keystore.properties`、`androidstudio/*.jks`、`androidstudio/*.keystore`；`androidstudio/.gitignore` 自身**没有**这两项（只列了 `.gradle`、`local.properties`、`/build` 等），依赖根规则生效。
- 运维要求：`.jks` 与 `keystore.properties` 必须离线备份；丢失后已安装的 release 包无法覆盖升级（CHANGELOG 0.97 记录）。
- 本次遵守约束：**未打开 `keystore.properties`，未读取 `.jks`，未输出任何口令内容**。

---

## 7. 构建与发布

### 7.1 标准命令

```bat
cd C:\Users\27401\Desktop\开发\poject\androidstudio
gradlew.bat assembleRelease
```

- 产物：`app\build\outputs\apk\release\app-release.apk`
- 附带：`output-metadata.json`（applicationId、variantName、versionCode、versionName、baselineProfiles）、`app\build\outputs\mapping\release\{mapping.txt,usage.txt,resources.txt,seeds.txt}`
- Debug：`gradlew.bat assembleDebug` → `app\build\outputs\apk\debug\app-debug.apk`
- 安装：`adb install -r app\build\outputs\apk\release\app-release.apk`（adb 在 `C:\Users\27401\AppData\Local\Android\Sdk\platform-tools\adb.exe`，**不在 PATH**）

### 7.2 当前环境能否构建（静态评估）

| 前置条件 | 状态 | 说明 |
|---|---|---|
| JDK 17+ | ✅ 有，但**未接入 PATH** | `java` 不在 PATH、`JAVA_HOME` 为空；Android Studio 自带 JBR `C:\Program Files\Android\Android Studio\jbr`（OpenJDK **25.0.2**） |
| Android SDK | ✅ | `local.properties` 的 `sdk.dir=F:\Sdk`，存在 `platforms\android-37.0`、`build-tools\36.1.0` |
| Gradle 发行版 | ✅ 已缓存 | `~\.gradle\wrapper\dists\gradle-9.5.0-bin` |
| 上次构建产物 | ✅ 存在 | `app-release.apk`（1 905 160 B，2026-10-28 23:10）、debug APK 14.5 MB |
| 上次构建日志 | ✅ 成功 | `build-log.txt` 末尾 `BUILD SUCCESSFUL in 33s`（`assembleDebug` + `testDebugUnitTest`） |

构建前必须先补 JDK 环境：

```bat
set JAVA_HOME=C:\Program Files\Android\Android Studio\jbr
set PATH=%JAVA_HOME%\bin;%PATH%
```

⚠️ 两个待验证点（本次受「只读」约束**未实际执行构建**）：
1. `build-log.txt` 里的源码路径是 `C:/Users/27401/Desktop/poject/...`，**缺 `开发` 一层**——工程目录被移动/改过名。Gradle 配置缓存与增量缓存按绝对路径记录，首次构建大概率走全量重建（慢，但通常能过）。
2. JDK 25 + Gradle 9.5 + AGP 9.3 的组合没有在本机重新验证过；如报 JDK 相关错误，优先换 Android Studio 自带 JBR 或本机已装的 JDK 17/21。

### 7.3 发布检查清单（建议纳入流程）

1. 改 `versionCode`（+1）与 `versionName`；
2. 同步 `UpdateChecker.CURRENT_VERSION` 与 `GradeLabApp.kt` 侧栏文本；
3. 与桌面端 `APP_VERSION` / `installer.iss` / `README` / `CHANGELOG` 对齐；
4. `gradlew.bat clean assembleRelease`；
5. 校验 `output-metadata.json` 的 versionCode/versionName；
6. `apksigner verify --print-certs`（可选，需 SDK build-tools）确认签名一致；
7. 保留当版 `mapping.txt` 以便还原线上崩溃栈。

---

## 8. 风险与技术债

### 8.1 功能漂移（高）

| # | 问题 | 证据 | 建议 |
|---|---|---|---|
| 1 | 「名单」是死功能：UI 可导入，但从不参与批改 | 全仓库 `roster` 仅出现在 `HomeScreen.kt` 的 UI 状态与显示 | 要么接进 `GradingEngine`（补 `readSpreadsheet` → 学号/姓名映射），要么暂时移除入口 |
| 2 | 历史页永不显示数据 | `HistoryScreen.kt` 只有空态；`GradingService` 不落盘 | 增 `results.json` / `projects.json` 落盘 + 列表页 |
| 3 | 无 Excel 导出（成绩单/总成绩单） | 只有 `CsvExporter` | 引入轻量 xlsx 写出（或用 CSV 明确替代并在 UI 说明） |
| 4 | 无作业预览/工程识别/OCR/PDF | 缺少对应模块 | 明确「安卓端不做预览」或排期补齐 |
| 5 | 本机批改不支持 zip / xlsx | `SubmissionScanner.isSupported` 仅代码+txt/md/csv+docx | 与桌面端格式承诺不一致 |
| 6 | 双份批改引擎（`GradingEngine` / `LocalGradingEngine`）与双份扫描器 | 两套 system prompt 文案不同、材料入参不同 | 抽公共接口，避免改一处漏一处 |
| 7 | HTML 模板占位符只填 8 个 | `HtmlReportRenderer.fill` | 桌面模板在安卓出图会丢区块 |
| 8 | 局域网网页资源落后桌面一版 | `index.html`/`app.css` 与桌面不同；桌面有 `login.js`，安卓无 | 把 `app/web/**` 作为单一来源，构建时同步到 `assets/web` |

### 8.2 网络与安全（中高）

| # | 问题 | 说明 |
|---|---|---|
| 9 | 明文 HTTP | 无 `networkSecurityConfig`、无 `usesCleartextTraffic`：LAN 服务端本身没问题，但**若教师在「自定义接口」填 `http://` 地址，OkHttp 请求会被系统直接拦截**（异常文案还容易误导成「网络失败」） |
| 10 | LAN 无 TLS | 口令与登录密码经明文 HTTP 传输，同网段可嗅探；仅适合可信局域网（设置页已有 Beta 提示） |
| 11 | `/api/template-preview/<id>` 无鉴权、无用户隔离 | 在 gate 检查之前返回；模板 id 形如 `yyyyMMdd_HHmmss`，可枚举 → 局域网内任何人可拉模板预览图 |
| 12 | 会话弱点 | cookie 无 `Secure`、无 `Max-Age`；会话存内存，进程重启全失效；会话表无上限与淘汰 |
| 13 | `HtmlSanitizer` 是正则清洗 | 不能当安全边界。当前缓解措施到位（WebView 禁网络/禁文件访问/禁混合内容），但只要有人打开 `javaScriptEnabled` 的页面加载就危险 |
| 14 | 备份泄露面 | 见 §5.4：模板与 LAN 学生工作区进云备份；API Key 恢复后静默失效 |
| 15 | 上传/解压资源上限 | 单请求 100 MB、解压 300 MB / 2000 文件；但 `ZipExtractor` 的文件计数在**写入之后**才判断，且无压缩比限制，zip bomb 会先占磁盘再抛错 |
| 16 | 明文 `users.json` | 账号哈希参数合理（PBKDF2 200k），但文件本身明文、无文件级保护（依赖应用沙箱） |

### 8.3 工程与构建（中）

| # | 问题 | 说明 |
|---|---|---|
| 17 | 版本号 3 处硬编码 | 见 §6.1，易漂移 |
| 18 | 目录移动导致缓存失效 | `build-log.txt` 路径与实际路径不一致，首次构建可能全量重建 |
| 19 | `security-crypto` 用 `1.1.0-alpha06` | alpha 依赖，长期应评估升级或替换 |
| 20 | R8 混淆后的可维护性 | 需要长期归档 `mapping.txt`（36 MB/版） |
| 21 | 静默降级多 | `SettingsStore` 回退普通偏好、`LanHub.start` 失败只写通知、`runCatching` 广泛使用（如 `Language`/扫描读取失败返回空）→ 线上问题难定位，建议加日志与用户可见提示 |
| 22 | 测试覆盖极薄 | 仅 `MultipartParserTest`（3 例：多文件中文名、非法名、Zip Slip）+ 模板生成的两个样板测试；`GradingEngine`、`SubmissionGuard`、`LanStore.resolve` 无测试 |
| 23 | 安全默认值不一致 | `lanEnabled` 默认 **false**（需手动开启）但 `lanGate` 默认 **true**、`lanShareKey` 默认 **true**（开启后默认共享主机 Key） |
| 24 | targetSdk 37 的组件策略 | 两个 `dataSync` 前台服务；`MainActivity.onCreate` 内启动 `LanService` 属于前台场景，但需关注后续版本对后台启动限制的变化 |

### 8.4 建议的优先修复顺序

1. **修死功能**：名单接入批改 或 移除入口（1 天）
2. **结果持久化 + 历史页**（2~3 天，同时补齐「关掉应用不丢结果」）
3. **Web 资源单一来源同步**（半天，直接修 §8.1-8 与旧内核登录问题）
4. **`/api/template-preview` 加鉴权 + 会话加固**（半天）
5. **版本号单一来源（BuildConfig）**（半天）
6. **补 `networkSecurityConfig` 现状说明或允许自定义明文接口的显式配置**（半天）
7. 中期：xlsx 导出、zip/xlsx 本机扫描、双引擎合并

---

## 9. 附录

### 9.1 关键常量速查

| 常量 | 值 | 位置 |
|---|---|---|
| 包名 / namespace | `st.agent.gradelab` | `app/build.gradle.kts` |
| minSdk / targetSdk / compileSdk | 26 / 37 / 37 | 同上 |
| versionCode / versionName | 101 / `1.0.1Beta` | 同上 |
| 默认 LAN 端口 | 8765 | `SettingsStore.lanPort()` |
| 口令长度 / 默认轮换 | 6 位 / 60 秒 | `LanServer.codeForWindow`、`lanGateInterval()` |
| 口令字符集 | `ABCDEFGHJKLMNPQRSTUVWXYZ23456789` | `LanServer` |
| 会话 cookie | `gl_session`（HttpOnly; SameSite=Lax） | `LanServer.createSession` |
| PBKDF2 迭代 | 200 000 | `LanStore.hash` |
| 上传上限 / 解压上限 | 100 MB / 300 MB + 2000 文件 | `MultipartParser` / `ZipExtractor` |
| 读入字数上限 | 单文件 20 000、合计 60 000；考卷/答案 8 000；规则 6 000 | `SubmissionScanner` / `GradingEngine` |
| LLM 超时 | 连接 20s / 读 180s / 写 60s | `LlmClient` |
| 报告尺寸 | 1240 × 1754 | `ReportRenderer` |
| GitHub 仓库 | `antent-co/GradeLab` | `UpdateChecker.REPO` |

### 9.2 与本次调研相关的文件清单

只读阅读：`settings.gradle.kts`、`build.gradle.kts`、`gradle.properties`、`gradle/libs.versions.toml`、`gradle/wrapper/gradle-wrapper.properties`、`app/build.gradle.kts`、`app/proguard-rules.pro`、`app/src/main/keepRules/rules.keep`、`AndroidManifest.xml`、`res/values/*`、`res/xml/*`、`assets/web/*`、`java/**/*.kt`（全部 45 个文件）、`src/test/**`、`build-log.txt`、`app/build/outputs/**`（元数据）、桌面端 `README.md`、`CHANGELOG.md`、`app/config.py`、`installer.iss`、`app/lan_server.py`、`app/web/*`、根 `.gitignore`。

**未读取**：`keystore.properties`、`gradelab-release.jks`（遵守安全约束）。
**未执行**：`gradlew` 任何任务（遵守只读约束，构建结论为静态评估）。
