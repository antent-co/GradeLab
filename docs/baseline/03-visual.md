# GradeLab 视觉与报告模板基线

| 项 | 内容 |
|---|---|
| 项目 | GradeLab（智能批改台）Windows 桌面端 + 局域网 Web |
| 根目录 | `C:\Users\27401\Desktop\开发\poject` |
| 版本 | V1.0.1Beta（`app/config.py:15`） |
| 视觉主张 | 深 / 浅双主题 · 液态玻璃（半透明玻璃层 + 边缘高光 + 环境光斑）· 动态渐变背景 |
| 报告体系 | 两套并行：内置 QPainter 手绘 PNG（工程版 / 教学版）、可替换 H5 模板（Qt WebEngine 截图） |
| 调研方式 | **只读**通读源码；离线渲染验证（`QPainter` 版式、占位符集合比对）；**未修改任何源码、图片、配置** |
| 与 `01-desktop.md` 的分工 | 本文只讲"看得见的部分"：配色、控件、版式、尺寸、资源、联动点；线程/契约/安全见 01 |
| 文档性质 | 视觉基线（Baseline），改视觉前的对照基准 |

---

## 0. 一页结论

1. **颜色没有单一真源**。同一套语义色在 6 个地方各存一份字面量：`theme.PALETTES`（QSS）、`widgets.GLASS_LIGHT/GLASS_DARK`、`widgets.BACKDROPS`、`report_renderer` 顶部常量、根目录 H5 模板的 `:root`、`app/web/app.css` 的 `:root`。改一次主色要手动改 5~6 处，漏改不会报错，只会"某一块偏色"。
2. **"显示大小"只缩字号与圆角，不缩控件**。`build_qss()` 只对 `font-size` 和 `border-radius` 乘 `scale`；`min-height`、`padding`、固定宽高全部是写死的像素（侧栏 216、气泡 620、进度条 18……），所以 150% 时文字变大而容器不变，容易挤。
3. **设置页的"背景颜色"实际无效**（已用脚本核对）。`theme.background_color` 覆写的是调色板 `bg`，但 QSS 里**没有任何一处**引用 `$bg`（同样未被引用的还有 `sidebar`、`user_bubble`）。真实背景由 `GlassBackdrop` 的 `BACKDROPS` 光斑决定，自定义背景色看不到效果——改视觉前必须先知道这条，否则会误判"改了没生效"。
4. **报告 PNG 与 H5 是两套独立版式，互不影响**。PNG 的区块顺序、配色、字号全部硬编码在 `report_renderer.py`；H5 版式只来自用户导入的 HTML（AI 模板只产出 `prompt` 文案）。"模板只影响版式"这句界面文案，实际含义是"只影响评语口吻与文字内容"，改不了 PNG 的卡片结构。
5. **根目录 `示例_成绩报告单.png` 是旧版基准**：它是 1240×1701、只有「功能分析 / 实用性 / UI 设计」三块，缺现在的「项目概览 / 技术实现 / 构建测试安全 / 总结与展望」四块。拿它当版式基准会误导。
6. **`.screenshots/` 是空目录**（只有 `.tmp`），仓库里没有可用于回归对比的界面截图；截图对比需要先建立基准图库（见 §9.4）。

---

## 1. 主题系统（`app/theme.py`，611 行）

### 1.1 职责与入口

| 位置 | 作用 |
|---|---|
| `FONT_FAMILY = "Microsoft YaHei UI"`（:16） | 全局字体族常量（QSS 与 `app.setFont` 共用） |
| `PALETTES`（:18–85） | `light` / `dark` 两套调色板，各 31 个键，键名完全一致（已核对） |
| `QSS_TEMPLATE`（:87–543） | `string.Template` 模板，全部样式集中于此，约占文件 75% |
| `system_is_dark()`（:546） | 读注册表 `HKCU\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize\AppsUseLightTheme`，异常/非 Windows 一律返回 `False`（浅色） |
| `resolve_mode()`（:562） | `system → 探测`、`dark → dark`、其它 → `light`（**任何非法值都静默退回浅色**） |
| `build_qss()`（:568–596） | 合并自定义颜色 → 计算尺寸比例 → `Template.substitute` |
| `apply()`（:599–611） | 唯一对外入口：读配置 → 取调色板 → `app.setStyleSheet()` → `app.setFont()` |

### 1.2 调色板主色（节选，完整见源码）

| 语义键 | 浅色 | 深色 | 用途 |
|---|---|---|---|
| `bg` | `#f2f4f9` | `#0f1115` | **QSS 未引用**（见 §0-3） |
| `sidebar` | `#f9fafb` | `#232324` | **QSS 未引用**（侧栏实际用 `sidebar_glass`） |
| `sidebar_glass` | `rgba(255,255,255,178)` | `rgba(28,30,36,200)` | `QWidget#Sidebar` 底色 |
| `surface` | `#ffffff` | `#232324` | 弹窗/QMenu/对话框底 |
| `surface_alt` | `#f9fafb` | `#2c2c2e` | 预览面板 |
| `glass_top` / `glass_bottom` | 白 240 → 白 206 | `rgba(48,50,58,232)` → `rgba(33,35,41,222)` | `#Card` / `#Composer` / `#WizardCard` / `#ProgressCard` 的纵向渐变 |
| `glass_border` | 白 200 | 白 26 | 玻璃描边（发丝线） |
| `border` | `#e6e7ea` | `#3a3a3d` | 常规 1px 描边 |
| `text` / `text_muted` / `text_caption` | `#0f1115` / `#61666b` / `#9aa0a6` | `#f9fafb` / `#a1a1a6` / `#77787d` | 三级文字 |
| `primary` / `primary_hover` / `primary_soft` | `#0f1115` / `#43454a` / `#ebeeF2` | `#f9fafb` / `#e5e7eb` / `#353537` | 主按钮为"墨色"，深色下反相为近白；`primary_soft` = 导航选中底 |
| `accent` / `accent_hover` / `accent_soft` | `#4176e6` / `#3564cc` / 10% | `#7aaaff` / `#93b9ff` / 14% | 业务蓝：焦点描边、发送圆钮、进度、Tag |
| `success` / `danger` | `#22c55e` / `#ec1313` | `#4ade80` / `#f25a5a` | 状态文字（`QLabel#Muted[state=...]`） |
| `scroll` | `#d9dade` | `#4a4a4d` | 滚动条滑块 |
| `user_bubble` / `user_text` | `#f1f3f5` / `#0f1115` | `#2c2c2e` / `#f9fafb` | 用户气泡文字色（底色实际用 `user_glass`） |

取色来源注明为 DSH 设计平台（`theme.py:1–7` 注释），与 `app/web/app.css`、`preview/template-page.html` 是同一套色板。

### 1.3 QSS 结构（按段落）

1. **全局**：`*` 字体族 + `outline:none`；`QWidget` 文字色与 `font-size`；`#Root` 透明（背景交给 GlassBackdrop）。
2. **文字层级对象名**：`Logo`、`VersionChip`、`PageTitle`、`HeroBig`、`PageSub`、`HeroTitle`、`HeroSub`、`SectionTitle`、`ItemTitle`、`FieldLabel`、`Muted`、`Caption`（`Muted` 支持 `[state="success"|"danger"]` 变体）。
3. **容器**：`#Card`、`#Composer`、`#StatCard`、`#Divider`、`#WizardCard`、`#PreviewStat`、`#PreviewPanel`、`#PreviewWarn`、`#ProgressCard`、`#TemplatePopup`、`#PreviewDoc`（后者在 `template_preview.py` 里单独定义）。
4. **按钮族**：`Primary`（墨色实心）、`Ghost`（描边）、`Chip`（28px 胶囊，可 checkable）、`NavButton`、`SendCircle`（34px 圆）、`BubbleAction`（文字链）、`OptionCard` / `OptionRow`（向导选项）、`InlineRefresh`、`MiniGhost`、`TemplateRow`。
5. **输入**：`QLineEdit` / `QPlainTextEdit` / `QComboBox`（`input_glass` 底 + 焦点变 accent）、`#ComposerInput`（透明无边框）、`QCheckBox`、`QRadioButton`（自绘圆点，选中为 5px 环）、`QSlider`（3px 轨道 + 14px 白芯手柄）。
6. **气泡**：`#UserBubble`（玻璃底 + `rl` 圆角）、`#AiBubble`（全透明，无框）、`#BubbleText`、`#InfoText`。
7. **滚动区**：`#ChatScroll` / `#HistoryScroll` / `#SettingsScroll` / `#FormScroll` / `#PreviewScroll` / `#PickerScroll` 统一透明无边框（含 `> QWidget > QWidget` 透传规则；**新增滚动区必须加进这 6 个选择器，否则出现白底方块**）。
8. **表格/树/列表**：`#ResultTable`、`QHeaderView::section`、`#PreviewList`、`#PreviewTree`。
9. **Tab**：`QTabWidget::pane` / `QTabBar::tab`（选中为 2px accent 下划线）。
10. **滚动条**：竖向 10px、滑块 4px 圆角；横向 `height: 0`（**全应用禁用横向滚动条**）。
11. **弹层**：`QMenu`、`QToolTip`（深色固定样式，不随主题）、`QMessageBox`/`QFileDialog`/`QDialog` 底为 `surface`。

### 1.4 尺寸换算（`build_qss` 实际只做这些）

| 占位符 | 公式 | 默认（font_size=14, scale=1.0） |
|---|---|---|
| `fs` | `font_size × scale` | 14 |
| `fs_sm` | `max(10, font_size-2) × scale` | 12 |
| `fs_lg` / `fs_xl` / `fs_xxl` / `fs_hero` | `+2 / +6 / +10 / +16` | 16 / 20 / 24 / 30 |
| `rs` / `r` / `rl` / `rx` | `8 / 12 / 20 / 28 × scale` | 8 / 12 / 20 / 28 |

- 只有上述数量和字号乘 `scale`（`theme.ui_scale`，范围 80–150，`max(0.7, …)` 兜底）。
- `QWidget#Sidebar` 宽 216、`Chip` 高 28、`Primary` 高 36、气泡 620 等**全部固定**，不随缩放变化（§0-2）。
- 字体：`app.setFont(QFont("Microsoft YaHei UI"))` + `setPixelSize(max(10, round(font_size×scale)))`；QSS 里另有一套 `font-family` 兜底链 `Microsoft YaHei UI → Segoe UI → PingFang SC → sans-serif`。

### 1.5 深浅色切换链路

```
SettingsPage._on_theme_changed()      # 单选：深色/浅色/跟随系统 → config["theme.mode"]
        └─ theme_changed 信号
             └─ MainWindow._apply_theme()          # main_window.py:176
                  ├─ theme.apply(app, config)      # 重建整份 QSS（整窗重排）
                  ├─ root.set_mode(mode)           # GlassBackdrop 换 BACKDROPS 配色
                  ├─ root.set_background_image(…)  # 背景图重新加载
                  ├─ home.set_glass_mode(mode)     # 自绘控件换 GLASS_* 配色
                  └─ btn_new_task.set_theme(mode)
```

- 主题变更**不重建控件**，只重建样式表 + 通知自绘控件，因此加载慢的大页面切换主题会有一次明显重排。
- 自绘控件（`ModePill`、`ShimmerBar`、`NewTaskButton`、`GlassBackdrop`）不吃 QSS，必须逐个 `set_mode`/`set_theme`；**新增自绘控件若忘记接这条链，会停留在浅色配色**。

### 1.6 字体 / 显示缩放 / 背景图机制

| 机制 | 配置键 | 范围 | 落地 |
|---|---|---|---|
| 字体大小 | `theme.font_size` | 12–22（默认 14） | QSS `fs*` 全套 + `app.setFont` |
| 显示大小 | `theme.ui_scale` | 80–150（默认 100，步进 5） | 只影响字号与圆角（§1.4） |
| 字体颜色 | `theme.font_color` | 任意 `#RRGGBB` | 覆写 `p["text"]`（**有效**，但列表项/自绘文字不跟随） |
| 背景颜色 | `theme.background_color` | 任意 `#RRGGBB` | 覆写 `p["bg"]`（**无效**，QSS 未引用 `$bg`） |
| 背景图片 | `theme.background_image` | png/jpg/jpeg/webp/bmp/gif（`settings_page.py:856`） | `GlassBackdrop.set_background_image()`，按窗口比例 cover 居中裁切，gif 用 `QMovie` |

### 1.7 主题变量被谁引用（改动面）

`grep` 结果（`PALETTES` / `resolve_mode` / `set_glass_mode` 等）：

| 文件 | 引用方式 |
|---|---|
| `main.py:100` | `theme.apply(app, config)` 启动时套用 |
| `app/main_window.py:41,73,180` | `resolve_mode()` 取模式；`_apply_theme()` 重建 |
| `app/pages/settings_page.py:757,841` | 直接读 `PALETTES[...]` 给色块 swatch 取默认值 |
| `app/widgets.py` | **不 import theme**，颜色是复制的字面量（§0-1） |
| `app/report_renderer.py` | 同样不 import theme，独立一套报告色板 |
| `app/web/app.css` | 独立 CSS 变量副本 |
| `报告模板_软件开发报告.html` | 独立 `:root` 副本 |

> 结论：想"全局换主色"，必须同时改 §8 表 A 的 6 个文件，没有捷径。

---

## 2. 控件体系（`app/widgets.py`，737 行）

Qt 做不到浏览器的实时折射，这里用「环境色光斑 + 半透明玻璃层 + 边缘高光 + 缓动动画」近似液态玻璃（文件头注释已言明）。

### 2.1 六个成员一览

| 类 / 函数 | 行 | 绘制方式 | 复用点 | 备注 |
|---|---|---|---|---|
| `GlassBackdrop` | 108–324 | `paintEvent` 手绘：底色渐变位图 + 光斑位图（带透明边）+ 可选背景图 | `main_window.py:41` 作为**根容器**，整窗唯一实例 | 缓存位图，20fps 定时器 |
| `ModePill` | 501–637 | 全自绘：胶囊底 + 高亮块 + 顶部高光 + 双标签 | `home_page.py:405` 主页 Hero 区 | 工程/教学切换，`changed` 信号 |
| `ShimmerBar` | 452–498 | 全自绘：3px 轨道 + 35% 宽流动光带 | `home_page.py:339` 批改时的不确定进度条 | 16ms 定时器，`start/stop` |
| `NewTaskButton` | 640–718 | 自绘图标（气泡 + 加号）+ 文字 | `main_window.py:106` 侧栏「新建任务」 | hover 才出现圆角底 |
| `GlassSwitch` | 327–449 | 自绘玻璃开关（轨道渐变 + 边缘高光 + 滑块阴影） | **无引用（死代码）** | 需要开关时可直接启用 |
| `fade_in()` | 721–737 | 给控件装 `QGraphicsOpacityEffect` 做 0→1 淡入 | `main_window.py:158` 翻页、`home_page.py:1306` 气泡 | 结束后摘掉 effect，避免叠加 |

### 2.2 `GlassBackdrop` 细节（最影响观感的部分）

- **三层结构**：①`base_top→base_bottom` 纵向渐变（缓存为 `QPixmap`）；②4 个径向渐变光斑（预渲染成一张带 6% padding 的位图）；③可选背景图（`_cover_size()` 等比放大到铺满，居中裁切）。
- **动效**：`QTimer(50ms)` → `_phase += 0.012`，约 **26 秒一个完整循环**；光斑位移 `±1.8%w / ±1.6%h`（sin/cos 双频），透明度 0.92±0.08 呼吸。不可见时 `hideEvent` 停表。
- **有背景图时**：叠一层薄雾保证对比度——浅色 `rgba(255,255,255,46)`、深色 `rgba(8,10,14,96)`，同时光斑透明度 `×0.55`。
- **两维配色**：`BACKDROPS[light|dark][engineering|teaching]`。
  - 工程：冷蓝紫（`#dbe4ff` / `#ffe2ea` / `#d7f5e9` / `#e6e0ff`；暗色 `#2b3a67` / `#4a2340` / `#123c34` / `#2a2550`）
  - 教学：琥珀暖（`#ffe6c7` / `#ffd9e4` / `#cfeee5` / `#e8e1ff`；暗色 `#5c3f1f` / `#552636` / `#0f3d36` / `#2b2550`）
  - 光斑半径 = `max(w,h) × radius × 0.48`，`radius` 0.45–0.62，alpha 42–72。
- **gif 支持**：`QMovie` + `setScaledSize(cover)`，`frameChanged → update`。
- **性能口径**：位图层全量缓存，只有相位变化时重绘合成；背景图按 `(cacheKey, w, h)` 建缓存键。窗口 resize 会作废全部缓存。

### 2.3 `ModePill` 细节

- 固定高 38、最小宽 236；`MODES = (("engineering","工程批改"),("teaching","教学批改"))`。
- 胶囊底：浅色 `rgba(255,255,255,150)` + 描边 `rgba(255,255,255,205)`；深色 `18` / `30`。
- 高亮块：`QLinearGradient(accent.lighter(114) → accent)`，圆角 = 半高；再叠一道自上而下 0.45 处淡出的白色高光（玻璃感关键）。
- 动画：`QPropertyAnimation(offset, 260ms, OutCubic)`；hover 非选中段会画一层 70 alpha 的浅色块。
- 文字：选中白字（深色主题下为墨字），未选 `#61666b / #a1a1a6`，字号 **写死 12px**（不跟主题字号）。

### 2.4 已知一致性风险（改视觉时注意）

| 风险 | 位置 | 说明 |
|---|---|---|
| 字号写死 | `widgets.py:395,405,626,711` | 四个自绘控件用 `QFont("Microsoft YaHei UI").setPixelSize(12/13)`，不受 `theme.font_size` 与 `ui_scale` 影响，字号调大后与 QSS 文字不一致 |
| 颜色写死 | `widgets.py:35–95`、`report_renderer.py:35–53` | 见 §0-1 |
| `GlassSwitch` 未接线 | `widgets.py:327` | 无任何引用；且其 `sizeHint` 内部又 import 一次 `QSize`（冗余但无害） |
| 文字垂直居中偏移 | 自绘控件普遍用 `QRectF(0,0,h-48,…)` 之类手算区域 | 换字体（如非雅黑）时基线会偏 |

---

## 3. 页面视觉结构

### 3.0 主窗口骨架（`app/main_window.py`）

```
QMainWindow 1180×780（最小 980×660）
└─ GlassBackdrop  #Root（根容器，整窗背景+光斑）
   └─ QHBoxLayout spacing 0
      ├─ QWidget #Sidebar 固定宽 216
      │   ├─ 品牌行：QLabel#Logo "GradeLab" + QLabel#VersionChip "V1.0.1Beta"
      │   ├─ NewTaskButton「新建任务」34px
      │   ├─ 导航 4 项 QPushButton#NavButton（可 checkable，互斥）：
      │   │   工作台 / 报告单模板 / 历史项目 / 设置  ← NAV_ITEMS (:27)
      │   ├─ addStretch
      │   └─ 状态行：● + QLabel#Caption「API 已配置 / 未配置」（圆点颜色内联 #22c55e / #9aa0a6）
      └─ QStackedWidget（4 页，切换时 fade_in 160ms）
         0 HomePage / 1 TemplatePage / 2 HistoryPage / 3 SettingsPage
```

- 侧栏背景是 `sidebar_glass` + 右侧 1px `border`，**没有独立的卡片容器**，页面内容直接铺在光斑上。
- 页面切换顺序固定为 `导航索引 == 栈索引`，`navigate()` 里按索引用例刷新数据。

### 3.1 工作台 `home_page.py`（1356 行）

布局层级（`_build_ui` :113）：

```
根 QVBoxLayout（边距 28,18,28,18；间距 10）
├─ header_widget  QHBox：QLabel#PageTitle「工程批改/教学批改」 + stretch + Ghost「打开工作区」
├─ 聊天卡片容器（拉伸系数 1）
│   └─ QVBoxLayout spacing 6
│      ├─ QScrollArea#ChatScroll（透明）→ chat_body
│      │   ├─ hero（初始态）：上下 stretch 夹住居中列
│      │   │   ├─ ModePill（工程/教学）
│      │   │   ├─ QLabel#HeroTitle「开始一次工程批改」
│      │   │   ├─ QLabel#HeroSub 一行说明
│      │   │   └─ preset_holder：3 个 QPushButton#Chip 预设提示词
│      │   └─ addStretch（消息气泡以此位置之前插入，`insertWidget(count-1)`）
│      ├─ progress_card（QFrame#ProgressCard，默认隐藏）
│      │   标题「批改进度」+ Ghost「暂停/继续」+ QLabel#Muted 阶段文案
│      │   + QProgressBar#GradeProgress（高 18，「%v / %m」）+ QLabel#Caption 元信息（已完成/剩余/已用）
│      └─ ShimmerBar（3px 流动光带）
├─ stats_bar（默认隐藏）：4×QFrame#StatCard（参评项目/平均分/最高分/及格率）+ Ghost「查看总成绩单」
├─ options_bar：5 个 QPushButton#Chip
│   报告单模板：系统默认 / 考卷：未选 / 参考答案：未选 / 成绩单模板：默认 / 规则：未选
│   （教学模式下显示考卷与参考答案，隐藏「预览」）
└─ QFrame#Composer（28px 大圆角 + 26px 阴影）
    ├─ QPlainTextEdit#ComposerInput（固定高 64，Ctrl+Enter 发送）
    └─ 工具行：Chip「工作区：未选择」Chip「名单：未导入」 + stretch
        + QLabel#Muted 状态 + Ghost「预览」/「停止」 + QPushButton#SendCircle「→」34px 圆形
```

视觉相关的交互态：

| 状态 | 触发 | 视觉变化 |
|---|---|---|
| 焦点态 | composer 输入框获得焦点 | `QGraphicsDropShadowEffect` blur 26→40、alpha 26→44，180ms OutCubic（:268） |
| 首次发送 | `_enter_chat_mode()`（:486） | 隐藏 `header_widget`、`hero`、`mode_pill`（**不隐藏 composer**），页面从"落地页"变成纯对话流 |
| 忙态 | `_set_busy(True)`（:1231） | 所有 Chip、输入框、ModePill 禁用；「停止」出现；进度卡片 + ShimmerBar 启动；每秒刷新「已用 Ns」 |
| 气泡 | `_append()`（:1258） | 用户：`#UserBubble` 玻璃底、右对齐；AI：`#AiBubble` 无底无框、左对齐；`info` 用 `#InfoText` 小字 |
| 气泡宽度 | 同上 :1298 | `固定宽 = min(620, max(240, 最长行宽 + 44))`——**按最长行估算，不会因窗口变窄而重排** |
| 统计条 | 批改完成（`_show_stats`） | 显示 4 张 StatCard + 「查看总成绩单」可点 |
| 新建任务 | `start_new_task()` | 清空所有气泡（`deleteLater`）、恢复 hero/header/pill、重置统计与进度 |

### 3.2 设置 `settings_page.py`（1016 行）

```
根 QVBox（28,22,28,18；间距 14）
├─ QLabel#PageTitle「设置」+ QLabel#PageSub「配置模型接口与界面外观」
├─ QScrollArea#SettingsScroll → body（4 张 QFrame#Card，间距 14）
│   ├─ API 设置：单选（DeepSeek / 自定义）→ 两个 QGridLayout 表单（Key/地址/模型）
│   │   + QLabel#Caption「实际请求地址」+ Ghost「查看 API 契约」+ Ghost「测试连接」+ 结果 QLabel#Muted[state]
│   ├─ 局域网批改 Beta：标题旁内联徽章（琥珀色胶囊）+ QCheckBox + 端口 QSpinBox
│   │   + 口令模式 QComboBox / 轮换秒数 / 静态口令 QLineEdit / 当前口令 QLabel#Caption
│   │   + 地址行 + Ghost「复制」+ 状态 QLabel#Caption
│   ├─ 主题设置：标题行 + Chip「恢复默认主题」
│   │   ├─ 单选三连：深色 / 浅色 / 跟随系统
│   │   ├─ QFrame#Divider
│   │   ├─ SectionTitle「进阶主题设置」
│   │   ├─ 字体大小 QSlider(12–22) + 数值 QLabel#Muted（宽 56，防抖动）
│   │   ├─ 显示大小 QSlider(80–150 步进 5) + 数值
│   │   ├─ 背景图片：Ghost「选择图片」+ QLabel#Muted 文件名 + Ghost「清除」
│   │   ├─ 字体颜色：48×24 色块按钮（内联 stylesheet 画色）+ 值 + Ghost「重置」
│   │   └─ 背景颜色：同上（**颜色可见、效果不可见**，见 §0-3）
│   └─ 关于：版本行 + Ghost「GitHub 仓库」/「查看 Release」+ Primary「检查更新」+ 结果 QLabel#Caption
└─ 底部栏：Ghost「恢复全部设置」+ QLabel#Muted「修改即时生效并自动保存」+ + Primary「保存设置」
```

- 无自定义绘制；全部依赖 QSS 对象名（`Card` / `Divider` / `SectionTitle` / `FieldLabel` / `Caption` / `Muted`）。
- 所有改动走 `_save_timer`（300~400ms 防抖）自动保存，只有"保存设置"是显式落盘 + 按钮文字变「已保存」1.5s。
- 色块 swatch 用 `setStyleSheet` 内联覆盖（`settings_page.py:773`），**不跟工具条主题联动重绘以外的逻辑**。

### 3.3 历史项目 `history_page.py`（362 行）

```
根 QVBox（28,22,28,22；间距 14）
├─ 标题组：PageTitle「历史项目」+ PageSub
├─ 工具行：QLineEdit（搜索，带清除按钮，拉伸 1）+ Ghost「排序：…」（QMenu 四选一）
├─ multi_bar（默认隐藏）：QLabel#Muted「已选 N 项」 + Ghost「删除选中」/「取消」
└─ QScrollArea#HistoryScroll → 卡片列表（间距 10）
    └─ 每条：QFrame#Card（16,13,16,13）
        ├─ 顶行：可选 QCheckBox + QLabel#ItemTitle 项目名 + QLabel#Muted 时间
        ├─ QLabel#Muted 元信息（份数 · 平均分 · 工作区路径，可换行）
        └─ 按钮行（右对齐）：Ghost「查看批改详情」/「打开工作区」/「删除」
```

- 空态：居中 `QLabel#Muted`，最小高 160。
- 右键菜单：删除 / 多选 / 取消（`QMenu` 走全局 QSS）。
- 没有卡片缩略图、没有状态色——纯文字卡片，与「报告单模板」页的图文卡片风格不一致（潜在统一项）。

### 3.4 报告单模板 `template_page.py`（1542 行，最大的页面）

顶层是 **7 态 `QStackedWidget`**（常量 :46–52）：`LANDING / MODE / WIZARD / REVIEW / FORM / PREVIEW / STEP`。

```
根 QVBox（28,22,28,22；间距 0）
├─ 顶条：Ghost「返回」（非入口页显示） + stretch + Ghost「管理报告单模板」
└─ stack
   ├─ 0 落地页：上下 stretch + HeroBig「不满意现在的模板？从这里开始」
   │            + Primary「开始创建模板」（190×42）+ 居中说明 QLabel#Muted（最大宽 520）
   ├─ 1 方式选择：QFrame#WizardCard（560–720 宽，内边距 30,26,30,24）
   │            StepChip「创建模板」→ HeroTitle「选择创建方式」→ PageSub
   │            → 两个 QPushButton#OptionCard（48px 高，左对齐）+ QLabel#Caption 副说明
   ├─ 2 快速创建一问：StepChip「第 N 问」→ HeroTitle 问题 + Ghost「换一个」
   │            → PageSub 提示 → options_box（OptionRow 行列表）→ 状态 → 上一步/下一步
   ├─ 3 确认页：StepChip「完成」→ 标题 → 280px 高答案清单滚动 → Ghost「高级设置」/ Primary「生成模板」
   ├─ 4 高级表格：760–880 宽卡片 + QScrollArea#FormScroll（11 个字段块，每块 = FieldLabel + Caption + 输入）
   ├─ 5 预览：620–780 宽卡片 + QScrollArea#PreviewScroll 内一个居中 QLabel 装 pixmap
   │            （缩放到宽 700，`_apply_preview` :1185）+ Ghost「重新编辑」/ Primary「保存模板」
   └─ 6 分步创建：620–800 宽卡片，逐步问「主题 / 个人信息 / 分数信息 / 部分评分 / 评语」
```

`OptionRow`（:60）是这里唯一的"半自绘"控件：`QFrame#OptionRow` + 属性 `selected=true/false` 驱动 QSS，行内右侧可嵌 `↻` 刷新按钮，整行可点（`mouseReleaseEvent`）。选中态用 `● / ○` 前缀 + accent 描边 + 加粗。

### 3.5 对话框族

| 对话框 | 文件 | 视觉要点 |
|---|---|---|
| 批改结果 | `result_dialog.py`（524） | 1180×800；顶部 5 张 `#PreviewStat` 统计卡；左 `#Card` 内 `QTableWidget#ResultTable`（分数列按色阶着色、状态列绿/琥珀/红）；右详情面板；底部导出区（勾选成绩单/总成绩单/PNG + 范围下拉 + 进度条） |
| 作业预览 | `preview_dialog.py`（482） | `#PreviewList` 左栏 + 右侧 `#PreviewStat` 三卡 + `#PreviewPanel`（工程识别）+ `#PreviewWarn`（琥珀警示）+ `#PreviewTree` + `#PreviewChip` |
| 模板管理 | `template_manager.py`（226） | `#SectionTitle` 分组 + `#Card` 列表项（名称/徽章/摘要/四个 Ghost 按钮） |
| 模板选择 | `template_picker.py`（127） | `QFrame#TemplatePopup` 340 宽 Popup；262px 高滚动列表 + 固定底部「导入模板」；首行固定「系统默认模板」 |
| 报告预览 | — | 无独立窗口；预览图直接在 template_page 的 QLabel 里显示 |

---

## 4. 报告 PNG（`app/report_renderer.py`，747 行）

### 4.1 画布与色板常量

| 常量 | 值 | 说明 |
|---|---|---|
| `W` / `CANVAS_W` | 1240 | 固定宽度（与 `示例_成绩报告单.png`、H5 `PAGE_WIDTH` 一致） |
| `MARGIN` | 70 | 左右外边距 |
| `CARD_W` | 1100 | 卡片宽 = 1240 − 140 |
| `CANVAS_H` | 3000 | **死常量**，实际高度由 `_estimate_canvas_height()` 决定 |
| `BG` / `PRIMARY` | `#f3f4f6` / `#6366f1` | 页面底 / 主色（**与桌面 QSS 的 accent `#4176e6` 不是同一个值**） |
| `CARD_BG` | `rgba(255,255,255,216)` | 卡片底（半透明，压在下层点阵上） |
| `TEXT` / `SUB` / `LINE` / `SOFT` | `#111827` / `#6b7280` / `#eef0f4` / `#f9fafb` | 正文 / 次要 / 细线 / 浅底 |
| `IMPROVE` | `#f59e0b` | 改进点强调色 |
| `LEVEL_COLORS` | A `#10b981` / B `#4176e6` / C `#f59e0b` / D `#ef4444` | 教学版等级胶囊（缺省 `#2f6bff`） |
| `FONT_FAMILY` | `Microsoft YaHei UI` | 与主题同族，但独立常量 |

绘图工具函数：`metallic()`（七段金属渐变，用于大字号总分）、`small_metallic()`（小元素用，避免被高光洗白）、`_card()`（三层偏移阴影 + 白描边）、`_sheen()`（斜向 110 alpha 高光带，固定相位=动画一帧）、`_dot_grid()`（26px 点阵底纹）、`_measure()`（`QFontMetrics.boundingRect` + `TextWordWrap` 算高）。

### 4.2 工程版结构（`render_report` :415）

顺序（`y` 累加，块间距 16）：

| # | 区块 | 高度来源 | 内容 |
|---|---|---|---|
| 0 | 头部卡（320px） | 固定 | 左：`software_name`（38px/800）+ `software_subtitle`（19px accent）+ 2×2 信息格（姓名/学号/班级/项目主题，每格 62px 行距，带下划线）；右 300px 面板：竖虚线分隔 + 「总 分」标签 + 100px 金属渐变分数（彩色投影两层）+ 白→soft 渐变底 |
| 1 | 项目概览 | `_plain_section` | 项目概述（回退链 `project_overview → main_features → comment → "—"`）、背景与目标 |
| 2 | 软件功能分析（40） | 分数卡 | 分节标题 + 右侧 `38 / 40` 徽章 + 3 项 info_grid（软件类型/技术栈/软件主题）+ 主要功能 + 功能模块 + 「功能评价」两条 eval（✓ 亮点 / ↻ 改进点） |
| 3 | 技术实现 | 分数卡（无分） | 技术架构 / 关键实现 / 代码质量 |
| 4 | 构建、测试与安全 | 分数卡（无分） | 构建与运行 / 测试与稳定性 / 安全与健壮性 / 难点与创新 |
| 5 | 软件实用性（40） | 分数卡 | 标题+徽章 + 2 项 info_grid（适用范围/预计人群）+ 实用性评价两条 eval |
| 6 | 软件UI设计（20） | 分数卡 | 标题+徽章 + 软件外观描述 + UI设计评价 |
| 7 | 总结与展望 | `_plain_section` | 综合评语（`result.comment`）、总结与展望（`summary_outlook`） |
| 8 | 页脚 | 50px | 居中 14px 灰字「智能批改 · 生成于 YYYY-MM-DD HH:MM」 |

区块骨架统一为：`_card()` 画卡片（24/20 圆角 + 三层阴影）→ `_sheen()` 压斜向高光 → `_section_title()`/`_plain_title()` 画 4px 金属竖条 + 24px/700 标题 → 内容块。

### 4.3 教学版结构（`render_teaching_report` :630）

固定坐标版式（不是流式累加，除底部两块）：

| 区域 | 坐标 | 内容 |
|---|---|---|
| 顶部色带 | `0..260` 全宽，`PRIMARY` 实心 | 「作业批改报告」56px 白字（80,66）；`project_title` 24px 白 220（84,156）；右上日期 22px |
| 学生信息卡 | `(60,320,1120,420)` 白底 24 圆角 | 姓名（44px 粗）/ 学号 / 班级；分隔线 y=486；「总分」120px 主色 + 等级胶囊 `(760,556,220,84)` 42 圆角，按 A/B/C/D 取色 |
| 分项得分卡 | `y=780`，高 `96 + n×54`（最多 10 项） | 标题「分项得分」+ 每行：项目名 / 备注 / 右对齐分数，行间虚线 |
| 评语卡 | `分项卡底 + 24` | `SOFT` 底 20 圆角，「评语」+ 正文 24px |
| 页脚 | `canvas_h - 110` 起 | 分隔线 + 「GradeLab · 生成于 …」 |

### 4.4 自适应高度机制（关键，两版完全不同）

**工程版 = 估算画布 + 实测裁切**

1. `_estimate_canvas_height()`（:398）：累加 26 个 `report` 字段 + `result.comment` 的字符数，得 `min(16000, max(3600, 2600 + 字数×1.8))`。
2. 建 `QImage(1240, canvas_h)` 并铺底。
3. 逐块绘制时用 `_measure()` 实测文本高度，`y` 累加。
4. 结尾 `final_height = min(int(y), canvas_h)` → `image.copy(0,0,1240,final_height)`。
   → **底部永远贴住最后一行内容，不留大片空白**（实测：短内容输出 1240×1701~2627 不等）。
   → 1.8px/字 的估算远大于实际排版消耗（正文 17px、行宽 1020px，中文约 0.36px/字），所以估算只会偏大，正常内容不会被裁；只有极端长文本（估算触顶 16000）才可能截断。

**教学版 = 公式拼装，无实测**

- `detail_h = 96 + n×54`；`comment_lines = max(2, ceil((len+39)/40))`；`comment_h = max(190, 96 + lines×38)`；`canvas_h = comment_top + comment_h + 150`。
- 行数按"40 字/行"硬估，字号或内容宽度变化时估算会偏离（评语很长时可能出现卡片内溢出或底部留白）。

### 4.5 评分色阶与等级色

| 分数段 | 颜色 | `report_renderer.score_color()` | `report_html.score_class()` | `result_dialog._score_color()` |
|---|---|---|---|---|
| < 60 | `#ef4444` | 红 | `score-red` | 同值 |
| 60–79 | `#f59e0b` | 琥珀 | `score-yellow` | 同值 |
| 80–89 | `#10b981` | 翠绿 | `score-green` | 同值 |
| 90–99 | `#059669` | 深翠绿 | `score-bright-green` | 同值 |
| = 100 | `#eab308` | 金 | `score-gold` | 同值 |
| 缺失/非数 | `#6b7280` | 灰 | `score-green`（**默认落绿**） | `#9aa0a6` |

三处阈值一致（唯一不一致：H5 在分数缺失时默认给绿、桌面给灰）。

### 4.6 空区块处理（与 H5 相反）

- 工程版：每个字段都有 `or "—"` 兜底，**区块一律绘制**；字段全空时会看到一排「—」，但不会消失。
- 教学版：`details` 为空则整块分项卡不画（`if details:`）；评语永远画（空则「暂无评语」）。
- H5 则相反：`CLEANUP_JS` 会删掉空 `.content-block` 和没有内容的 `.section-card`——**PNG 与 H5 的"空值观感"不一致**，改版式时需明确是否要对齐。

### 4.7 字体与图片资源

- 字体：`QFont("Microsoft YaHei UI")` + `setPixelSize()`（不是 pt），字号体系 14/15/16/17/18/19/22/24/38/100/120。
- 符号兜底：`_eval_item` 里 `✓`/`↻` 若 `fontMetrics().inFont()` 为假则退 `△`。
- 背景图：`render_report(..., background=path)` 把图片拉伸铺满整张画布（`drawImage(QRectF(0,0,W,canvas_h), …)`，**不等比、不裁切**），来源是 `result_dialog` 传入的 `context["report_background"]`（桌面端目前没有设置入口，`app.report_background` 恒为空串）。
- 点阵底纹 `_dot_grid()` 用 `#e5e7eb` 小圆点，26px 网格。

---

## 5. H5 模板（`app/report_html.py`，239 行）

### 5.1 渲染链路

```
用户在底栏/模板页选 .html（home_page._import_html_template / _materialize_template_html 落临时文件）
  └─ GradingResultDialog._export_reports()          # result_dialog.py:378
       ├─ mode != teaching 且 h5 文件存在 → HtmlReportRenderer(h5)   # 构造失败 → renderer=None
       │     ├─ 读文件 → web_safety.sanitize_html()（去 <script>/iframe/meta refresh/on* 属性）
       │     ├─ _inject_compact()：在 </head> 前插 COMPACT_CSS #gradelab-compact
       │     ├─ 新建 QWebEngineView，secure_view()（禁本地/远程加载，全局拦截非内联请求）
       │     └─ WA_DontShowOnScreen + resize(1240, 900) + show()
       └─ 每份：renderer.render(record, out)
             ├─ build_values(record)：36 个占位符 → HTML 转义
             ├─ 替换 {{key}}，剩余 {{...}} 全部清空（避免把占位符印在报告上）
             ├─ setHtml → 等 loadFinished；**600ms 沉降**；20s 超时
             ├─ runJavaScript(CLEANUP_JS)：删空 .content-block / 空 .eval-list li / 空 .section-card
             ├─ runJavaScript(document.documentElement.scrollHeight) → resize(1240, max(600, h)) → 再等 900ms
             └─ view.grab().save(out, "PNG")
```

关键常量：`PAGE_WIDTH=1240`、`MIN_HEIGHT=600`、`LOAD_TIMEOUT_MS=20000`、`SETTLE_MS=600`。

### 5.2 占位符全集（**代码 36 个，程序化核对**）

| 组 | 占位符 |
|---|---|
| 学生信息（7） | `student_id` `student_name` `student_class` `total_score` `score_color_class` `level` `comment` |
| 项目（2） | `project_topic` `software_theme` |
| 概览（6） | `software_name` `software_subtitle` `software_type` `tech_stack` `project_overview` `project_background` |
| 功能（4） | `main_features` `feature_modules` `feature_highlights` `feature_improvements` |
| 技术（3） | `tech_architecture` `core_implementation` `code_quality` |
| 工程（4） | `build_deploy` `testing_quality` `security_quality` `innovation` |
| 实用（4） | `target_scope` `target_audience` `utility_highlights` `utility_improvements` |
| UI（2） | `ui_appearance` `ui_evaluation` |
| 总结（1） | `summary_outlook` |
| 分项分值（3） | `feature_score` `utility_score` `ui_score` |

`score_color_class` 输出值：`score-red / score-yellow / score-green / score-bright-green / score-gold`（阈值见 §4.5）。

### 5.3 与 README、内置模板的对照（已跑脚本核对）

| 来源 | 数量 | 差异 |
|---|---|---|
| `report_html.build_values()` | 36 | 基准 |
| `README.md`「可用占位符」 | 36 | **完全一致**（无缺无多） |
| 根目录 `报告模板_软件开发报告.html` | 35 | **只用 35 个，缺 `level`**（教学等级不展示，工程版本就不显示，属于合理省略但要在文档里注明） |

### 5.4 失败回退逻辑（**两段行为不同，与 README 表述有差距**）

| 失败点 | 实际行为 |
|---|---|
| `HtmlReportRenderer(h5)` 构造抛异常（文件读不了、WebEngine 不可用） | `renderer = None` → 同一批次**全部自动回退**到内置 PNG（`render_report` / `render_teaching_report`）✅ 与 README 一致 |
| `renderer.render()` 返回 `False`（加载超时 20s、`loadFinished` 失败） | `failed += 1`，**该学生不出图，不回退内置版式** ❌ README「H5 模板不可用时会自动回退」只覆盖第一种 |
| 单张 `render` 抛异常 | 同上，计入 `failed`，不回退 |
| 生成结束后 | 结果窗口显示「N 张报告单生成失败」，首页气泡只统计成功张数 |

### 5.5 根目录 `报告模板_软件开发报告.html`（485 行）结构

- **单文件**：内联 `<style>`，无外链字体/图片/JS（与 `sanitize_html` + 远程拦截的设计一致）。
- `:root` 变量：`--primary:#6366f1`、`--primary-light:#e0e7ff`、`--bg-color:#f3f4f6`、`--card-bg:rgba(255,255,255,.85)`、`--text-main:#111827`、`--text-sub:#6b7280`、三级 box-shadow。
- 版式：`body` 点阵底纹（20px 网格）→ `.container` 960px → `.header`（左标题/副标题/2×2 学生信息网格，右 220px 总分区，`backdrop-filter: blur(10px)`）→ 7 张 `.section-card`（项目概览 / 软件功能分析 40 / 技术实现 / 构建测试安全 / 软件实用性 40 / 软件UI设计 20 / 总结与展望）。
- 评价格式：`.eval-list li.highlight`（左侧 accent 边 + ✓）/ `.improve`（琥珀边 + ↻）。
- **打印样式**：`@media print` 去阴影、去点阵、`break-inside: avoid`，并 `display:none` 隐藏 `.score-rules` 分数图例（作者特意要求打印时不出图例）。
- 注意：模板内的 960px 与截图器 1240px 之间由 `COMPACT_CSS` 的 `.container{max-width:1040px}` 与 `body{padding:24px 16px}` 压缩填满，避免两侧大留白。

### 5.6 模板作者必须知道的三个约束（影响"自适应/不留白"）

1. **类名是契约**：`:root`、`.container`、`.header`、`.section-card`、`.section-title`、`.info-grid`、`.content-block`、`.eval-list`、`.score-value` 这些类名是 `COMPACT_CSS` 与 `CLEANUP_JS` 的作用对象。自定义类名的模板**不会被压缩，也不会被清理空块** → 报告会又长又空。
2. **脚本会被删**：`sanitize_html()` 直接剔除 `<script>` 与 `on*` 属性，任何靠 JS 布局/计数的模板会失效。
3. **外部资源被拦**：`_BlockRemote` 只放行 `data:/about:/blob:`，CDN 字体、外链图片全部加载不到（所以内置模板只用内联样式 + 系统字体）。

---

## 6. 局域网 Web 视觉（`app/web/`）

### 6.1 结构（`index.html`，219 行）

```
backdrop（4 个光斑 i）
├─ #loginView .login-wrap
│   ├─ .login-bg（3 个光斑）
│   └─ .login-card（380px，玻璃底 + 22px 圆角）
│       ├─ 标题行：GradeLab + .tag「局域网 · Beta」
│       ├─ #gateBox（口令）：说明 + 口令输入 + 进入
│       └─ #authBox（登录/注册）：.tabs 双段 + 用户名/密码 + 主按钮 + .err
└─ #shell .app
    ├─ aside.sidebar（216px）：brand + .newtask「＋ 新建任务」+ nav 5 项
    │   （工作台/报告单/文件管理/历史项目/设置）+ .api-line 圆点 + 版本
    ├─ header.mobilebar（≤720px 才显示）：brand + 「＋ 新建」
    └─ main.main → 5 个 section.page（work / templates / files / history / settings）
        隐藏 file/zip/roster/upload 四个 <input type=file>
```

### 6.2 CSS 变量（`app.css:2–40`）与深色

| 变量 | 浅色 | 深色（`body.dark`） |
|---|---|---|
| `--bg-top` / `--bg-bottom` | `#f7f9fd` / `#eef2fa` | `#111319` / `#0b0d11` |
| `--text` / `--muted` / `--caption` | `#0f1115` / `#61666b` / `#9aa0a6` | `#f9fafb` / `#a1a1a6` / `#77787d` |
| `--accent` | `#4176e6` | `#7aaaff` |
| `--glass` / `--glass-strong` / `--glass-border` | 白 .72 / .88 / .92 | 深灰 .78 / .90 / 白 .10 |
| `--hairline` | 黑 8% | 白 10% |
| `--shadow` | `0 10px 30px rgba(15,17,21,.06)` | `0 10px 30px rgba(0,0,0,.35)` |

- 背景光斑：`.b1~.b4` 四色 + `blur(60px)` + 26~34s 交替漂移（`drift1/drift2` 两组 keyframes），深色换成深蓝/深紫/深绿/深靛。
- 玻璃质感：`backdrop-filter: blur(16~20px)`；主按钮在浅色下是墨黑、深色下反相近白（与桌面一致）。
- 主题存储：`localStorage.gradelab_theme`（`app.js:676`），**只有 light/dark，没有"跟随系统"**。

### 6.3 响应式三层（`app.css` 尾部）

| 断点 / 条件 | 关键变化 |
|---|---|
| 默认（>1080） | 侧栏 216px 常驻；`.page` padding 24/30；hero 上边距 40 |
| `max-width:1080` | 侧栏 188px；导航高 34→38；`.page` padding 20/22 |
| `hover:none and pointer:coarse` | 输入 `font-size:16px`（防 iOS 聚焦放大）；按钮/标签最小高 38；radio 加大 |
| `max-width:720` | 侧栏变**底部标签栏**（`order:3`，横向 5 tab，46px 高）；顶部出现 `.mobilebar`；`.composer` 取消吸底（`position:static`）；预设横向滚动；统计卡 2 列；模板网格单列、缩略图 168px；登录卡 100% 宽 |

其他移动端细节：`height:100dvh`（避开地址栏）、`env(safe-area-inset-*)`（刘海/home 指示条）、`-webkit-overflow-scrolling:touch`、`-webkit-tap-highlight-color:transparent`、`.presets` 隐藏滚动条。

### 6.4 `app.js`（702 行）里与视觉有关的点

- `MODE_TEXT`（:24）：模式切换同时改 `#modeTitle / #modeSub / #heroTitle / #heroSub / textarea placeholder`；窄屏用 `MOBILE_PLACEHOLDER` 短文案（:43），并监听 `matchMedia` 变化（:690）。
- `PRESETS`（:19）：仅文案数组，渲染成 `.presets button`。
- `loadTemplates()`（:305）：`.tpl` 卡片网格，`<img src="/api/template-preview/{id}">` + 名称/模式 tag/摘要/「查看大图」；无预览时显示「暂无预览」。
- `renderResults()`（:451）：`.stats` 四卡 + `.res` 行（姓名/等级标签/分数 + `<details>` 分项明细）。
- `refreshChips()`（:285）：三个 chip 的「未选 / 已选」文案与 `.on` 高亮态。
- 文件管理 `.frow`（:551）：`<span class="fico dir">` 用纯 CSS 画出文件夹/文件图标（无图片资源）。
- 状态色：`.err` 红、`.api-line i.ok` 绿、`.fdel:hover` 红。

### 6.5 `login.js`（143 行）的兜底

- 纯 ES5 + `XMLHttpRequest`：即使旧内核解析不了 `app.js`（ES2017+），登录/注册/口令仍然可用。
- 通过 `window.boot` 判断：有就用 `app.js` 的 `boot()`，否则走 `gradelabLoginRefresh()` 只做视图显隐（`#gateBox` / `#authBox` / `#loginView` / `#shell` 的 `hidden` 互斥）。
- 视觉上只改 class 与文本，不画任何装饰。

### 6.6 与桌面端的视觉差异（有意或待统一）

| 项 | 桌面端 | Web |
|---|---|---|
| 主题 | 深/浅/跟随系统 | 只有深/浅（localStorage） |
| 字体大小/显示缩放 | 可调（12–22 / 80–150%） | 固定 14px（触屏 16px） |
| 背景图 | 支持 png/jpg/webp/gif | 不支持 |
| 动态背景 | QPainter 光斑 20fps | CSS 光斑 26~34s 漂移（更平滑、功耗更低） |
| 卡片圆角 | 12 / 20 / 28 | 16~22（近似，不完全一致） |
| 报告单模板 | 可创建/管理/AI 生成 | 只读列表 + 预览 |

---

## 7. 图片 / 字体资源清单

| 路径 | 尺寸 / 大小 | 用途 | 是否随包发布 |
|---|---|---|---|
| `icon.ico` | 138 KB | 应用图标（`main.py:90` setWindowIcon）、Inno `SetupIconFile`、PyInstaller `icon=` | ✅ 打进 exe / 安装包 |
| `icon.png` | 1375×1375，1.5 MB | 高分辨率图标（商店/文档/安卓侧引用） | ❌ 不在 `GradeLab.spec` datas 里 |
| `installer/wizard-0..7.bmp` | 164×314 × 8 帧 | Inno Setup 安装向导左侧位图（`WizardImageFile` + `WizardImageStretch=yes`，8 帧轮播） | ✅ 安装包编译期 |
| `installer/ChineseSimplified.isl` | 21 KB | 安装器中文语言文件 | ✅ 编译期 |
| `installer/readme-zh.txt` / `readme-en.txt` | 2 KB | 安装前说明页 | ✅ 编译期 |
| `app/web/index.html` `app.css` `app.js` `login.js` | 9.4 / 20.4 / 23.2 / 4.2 KB | 局域网前端全部静态资源 | ✅ `datas=[('app/web','app/web')]` |
| `报告模板_软件开发报告.html` | 15.7 KB | 内置 H5 报告模板样例（导入参考 + 自检输入） | ❌ **未打包**；`--render-report` 需模板与 exe 同目录 |
| `示例_成绩报告单.png` | 1240×1701 | 旧版工程报告示例（缺 4 个区块，见 §0-5） | ❌ 仓库文档用 |
| `preview/template-page.html` | 586 行 / 31 KB | 「模板」页的**静态 HTML 设计原型**（h1「模板」/ h2「管理模板」），**未被任何代码引用** | ❌ 设计留档 |
| `.screenshots/` | 空（仅 `.tmp`） | 原计划放界面截图 | ❌ |
| 字体 | — | 全项目只用系统字体 `Microsoft YaHei UI`（回退 Segoe UI / PingFang SC / sans-serif），**没有自带字体文件** | — |

> 打包口径提醒：`GradeLab.spec` 的 `datas` 只有 `icon.ico` 与 `app/web`，所以"改图标/改网页样式"要确认确实被 spec 收进去；改 `报告模板_软件开发报告.html` 只影响源码运行与 `--render-report` 手动自检。

---

## 8. 「要改视觉 / 模板，哪些文件必须一起改」

### 表 A：调色板 / 主色

| 想改 | 必须同步（顺序建议） |
|---|---|
| 桌面深浅色主色 | `app/theme.py::PALETTES`（light+dark 两套，键名必须对齐）→ `app/widgets.py::GLASS_LIGHT/GLASS_DARK`（自绘控件）→ `app/widgets.py::BACKDROPS`（光斑底色，要与新主色同温）→ `app/report_renderer.py` 顶部常量（`PRIMARY/BG/TEXT/SUB/LINE/SOFT/IMPROVE/LEVEL_COLORS`）→ `app/web/app.css` `:root` + `body.dark` → `报告模板_软件开发报告.html` `:root` → `app/template_preview.py::DOC_QSS`（模板预览卡片配色） |
| 只改报告配色 | `report_renderer.py` 常量 + `报告模板_软件开发报告.html` `:root`（两套报告都要改，否则 PNG 与 H5 不同色）；`score_color()` 与 `score_class()` 阈值要一起动 |
| 只改网页配色 | `app/web/app.css` `:root` / `body.dark`（含 `.b1~.b4`、`.lb1~.lb3` 光斑与 `body.dark` 覆盖） |

### 表 B：占位符新增 / 改名（最容易漏）

一处增删，必须同步 6 处：

1. `app/report_html.py::build_values()` 的键与来源（`record` 或 `report`）——**唯一渲染真源**；
2. `README.md`「自定义 H5 报告模板 → 可用占位符」；
3. `报告模板_软件开发报告.html` 里对应的 `{{…}}`（否则新字段白算）；
4. `app/template_preview.py::IMPORT_MOCK`（导入 HTML 模板时的示例数据，两套：engineering/teaching）；
5. `main.py::_render_probe()` 的 mock record（`--render-report` 自检数据，缺字段会渲染成空块）；
6. `app/result_dialog.py::REPORT_KEYS`（结果窗口详情面板的分区文案，漏了只是详情里看不到，但视觉上算"字段没落地"）。

> 不必改：`template_ai.py::BUILD_SYSTEM`（只产出 `prompt` 文案）、`PREVIEW_SYSTEM`（自由生成 HTML，不强制占位符）——两者都不感知占位符集合。

### 表 C：新增 / 调整报告区块

| 文件 | 必须成对修改的地方 |
|---|---|
| `app/report_renderer.py`（工程版） | ① `_estimate_canvas_height()` 的 `keys` 元组加字段（否则画布估算偏小）；② 区块的 `blocks = [_section_title_height(), _block_title_height(), _paragraph_height(p, …)]` 测量列表；③ 对应的绘制序列（`_section_title → _info_grid → _block_title → _paragraph/_eval_item`）；④ 若有新测量函数（如 `_table_height`），要保证"测量值 == 绘制累加值" |
| `app/report_renderer.py`（教学版） | `detail_h` / `comment_h` / `canvas_h` 公式与绘制坐标（`detail_top=780`、`comment_top` 是硬编码基准，加区块要整体下移） |
| `报告模板_软件开发报告.html` | 新增 `.section-card` + `.content-block`（类名必须沿用契约，见 §5.6） |
| `README.md` | 占位符清单 + 「功能一览 → 报告」描述 |

### 表 D：QSS 对象名

| 改动 | 同步点 |
|---|---|
| 新增对象名（如 `#MiniCard`） | `theme.py::QSS_TEMPLATE` 加规则 + 页面 `setObjectName("MiniCard")`；漏写 QSS 不报错，只是退回默认外观 |
| 新增滚动区 | 必须加进 QSS 里那 6 个 `QScrollArea#…Scroll` 选择器（含 `> QWidget > QWidget` 透明规则），否则出现白底 |
| 改主题字号联动 | `build_qss()` 的 `fs/fs_sm/fs_lg/fs_xl/fs_xxl/fs_hero` 映射（改比例会影响所有标签） |

### 表 E：字体

`app/theme.py::FONT_FAMILY` ↔ `app/report_renderer.py::FONT_FAMILY` ↔ `theme.py` QSS 的 `font-family` 回退链 ↔ `widgets.py` 里 4 处 `QFont("Microsoft YaHei UI")` 字面量（:394/404/625/710）↔ `template_preview.py` DOC_QSS ↔ `app/web/app.css` body ↔ `报告模板_软件开发报告.html` body。换字体必须 6 处一起，否则站内字体会"半新半旧"。

### 表 F：页面骨架尺寸

`app/main_window.py`（侧栏 216、窗口 1180×780 / 最小 980×660）↔ `app/web/app.css`（`.sidebar` 216/188、`.app` 断点）↔ `app/pages/*` 的四组 `setContentsMargins`（home 28/18、settings 28/22/28/18、history 28/22、template 28/22）——改内边距会让四个页面标题基线错位。

### 表 G：打包 / 发布

`GradeLab.spec`（`datas` 加资源）↔ `installer.iss`（`SetupIconFile` / `WizardImageFile` / `Source` 段）↔ `app/config.py::APP_VERSION` ↔ `README.md`（版本号多处：标题段、版本章节、构建产物名）↔ `build.bat` 末尾提示文案。

---

## 9. 验证方式

### 9.1 内置 PNG 离线自检（已跑通，推荐必做）

在仓库根目录执行（输出到 `%TEMP%`，不写仓库；**不要设 `QT_QPA_PLATFORM=offscreen`**，原因见下方告警）：

```powershell
@'
import os, sys
sys.path.insert(0, ".")
from PySide6.QtWidgets import QApplication
app = QApplication([])
from app.report_renderer import render_report, render_teaching_report

eng = {
    "name": "张同学", "student_id": "2024001", "student_class": "软件工程 2 班",
    "score": 92, "level": "A", "comment": "整体完成度较高，建议补充批量操作。",
    "report": {
        "software_name": "智能待办清单", "software_subtitle": "轻量任务管理",
        "software_type": "桌面应用", "tech_stack": "Python / PySide6",
        "software_theme": "效率工具", "project_overview": "面向学生与教师的轻量待办工具。",
        "main_features": "任务增删改查与提醒。", "feature_score": 38,
        "utility_score": 36, "ui_score": 18,
    },
}
tea = {"name": "李同学", "student_id": "2024036", "student_class": "高一（3）班",
       "score": 88, "level": "B+", "comment": "文言文理解准确。",
       "details": [{"item": "基础知识", "score": 28, "note": "30 分题"}]}

out1 = os.path.join(os.environ["TEMP"], "gl_eng.png")
out2 = os.path.join(os.environ["TEMP"], "gl_tea.png")
render_report(eng, out1, project_title="软件设计作业")
render_teaching_report(tea, out2, project_title="语文期中考试")
print("ok:", out1, out2)
'@ | Set-Content $env:TEMP\gl_check.py -Encoding UTF8
python $env:TEMP\gl_check.py
```

本轮实测（mock 数据，输出到 `%TEMP%`，不写仓库）：

| 用例 | 平台 | 输出 | 观察 |
|---|---|---|---|
| 工程版，常规文本 | windows | `1240 × 2627` | 头部 + 7 张内容卡 + 页脚齐全，底部贴住页脚，无大片空白 |
| 教学版，2 个分项 | offscreen | `1240 × 1348` | 色带 / 信息卡 / 分项卡 / 评语卡齐全（字体缺省，仅看结构） |
| 工程版，长文本（每块重复 3–6 次） | offscreen | `1240 × 2695` | 高度随内容增长，卡片内无截断（字体缺省，仅看结构） |

**断言清单**（肉眼看图即可）：
1. 页面底部到页脚之间没有超过 ~60px 的空白（工程版 `min(y, canvas_h)` 保证）；
2. 每张卡片的最后一个字都在卡片内（圆角内边距 ≥24px）；
3. `✓`/`↻` 正常显示（不是豆腐块）；
4. 总分手写数字颜色与分数段匹配（60/80/90/100 四个边界各测一次）。

⚠️ **必须用默认 `windows` 平台跑**。设 `QT_QPA_PLATFORM=offscreen` 时 Qt 找不到系统字体目录（`QFontDatabase: Cannot find font directory …`），报告会渲染成一排"豆腐块"方框——版式结构仍可看，但**不能用来验收字体和文案**。

### 9.2 H5 自检（`--render-report`）

```bat
python main.py --render-report 报告模板_软件开发报告.html out.png
GradeLab.exe --render-report 报告模板_软件开发报告.html out.png   :: 打包后
```

- 成功：返回码 0，生成图片；`GradeLab.exe` 版本需要模板文件在同目录（§7 未打包）。
- **本轮环境限制**：在当前受限沙箱里 WebEngine 起不来，报
  `[FATAL] Check failed: . : 拒绝访问。 (0x5)`，进程以 `0x80000003` 退出且不出图；
  试过 `QTWEBENGINE_DISABLE_SANDBOX=1` + `--no-sandbox --disable-gpu --disable-dev-shm-usage` 仍失败（Chromium 子进程无法初始化）。
  → 结论：**H5 链路必须在普通桌面会话验证**（直接双击 exe / 正常 `python main.py`），CI 或受限沙箱里不可用。
- 成功后要核对：图片宽 = 1240（若系统缩放 200%，`view.grab()` 可能返回 2480 宽，需实测确认——**这一条尚未验证**）、高度 ≥600、无滚动条残影、无 `{{占位符}}` 漏印。

### 9.3 深浅色检查清单

每个改动过的界面，深浅各走一遍：

1. 侧栏 `#Sidebar` 玻璃底是否与页面光斑融合（深色下容易出现"脏灰块"）；
2. `#Card` / `#Composer` 渐变方向是否统一（都是上亮下暗）；
3. 主按钮（墨色 ↔ 近白）与 `Chip`（玻璃）层级是否清楚；
4. 焦点描边（accent）在深色下是否够亮（`#7aaaff`）；
5. `QToolTip`、`QMenu` 深色下是否与页面同调（`QToolTip` 是硬编码深色，浅色主题下会出现黑提示条）；
6. 自绘控件（ModePill / ShimmerBar / NewTaskButton）是否跟着换色（忘记接 §1.5 链路就会停在浅色）；
7. 背景图片模式下文字对比度（薄雾遮罩 `46` / `96` 是否够）；
8. 分数色阶在深色背景上不发灰（`#ef4444`/`#f59e0b`/`#059669`）。

### 9.4 截图对比（当前无基准图库）

- `.screenshots/` 目前是空目录，**没有可对比的基线**。
- 建议约定（下一轮做视觉回归时建立，本次不创建）：
  - 命名 `<页面>-<light|dark>-<1440x900|1180x780>.png`；
  - 至少覆盖 5 张：工作台（空态 / 对话态）、报告单模板落地页、设置（主题卡）、历史列表、局域网 Web（桌面 + 375px 手机）；
  - 对比顺序固定：先看尺寸与留白，再看颜色，最后看字号行高。

### 9.5 报告单专用验收（PNG 与 H5 分开验）

| 项 | PNG（工程/教学） | H5 |
|---|---|---|
| 宽度 | 恒 1240 | 期望 1240（受 DPI 影响待实测） |
| 底部留白 | ≤60px | 由 `scrollHeight` 决定，注意 `<body>` margin 是否被 `COMPACT_CSS` 吃掉 |
| 空字段 | 显示「—」 | 区块被 `CLEANUP_JS` 删除 |
| 字体 | 系统雅黑 | 模板自定（外链字体被拦） |
| 分页 | 无分页，单张长图 | 同左 |

### 9.6 建议的"改完自查"最小集

```
1. python -m py_compile app/theme.py app/widgets.py app/report_renderer.py app/report_html.py app/pages/*.py
2. 工程版/教学版各渲染一张（§9.1），看 4 条断言
3. 深色 → 浅色 → 跟随系统 各切一次（§9.3 的 8 条）
4. 150% 显示大小 + 22px 字体各切一次，检查是否有文字被容器裁切
5. H5：正常桌面跑一次 --render-report；再导入该模板在结果窗口导出一次
6. 局域网 Web：浏览器 1440 / 768 / 375 三档 + 深色
```

---

## 10. 视觉侧风险与待办（只记录，本次未改）

| # | 风险 | 影响 | 位置 |
|---|---|---|---|
| 1 | 背景颜色设置无效 | 用户以为改了没生效 | `theme.py:604` + QSS（`$bg` 未引用） |
| 2 | 显示缩放只缩放字号+圆角 | 150% 下按钮/输入框不增高，文字挤压 | `build_qss()` |
| 3 | 自绘控件字号写死 12/13px | 主题字号调大后胶囊/开关/新建按钮与新字号不协调 | `widgets.py:395,405,626,711` |
| 4 | H5 单页渲染失败不回退 | 少数学生缺图，与 README 承诺不符 | `result_dialog.py:411–425` |
| 5 | `COMPACT_CSS` / `CLEANUP_JS` 依赖固定类名 | 自定义类名的模板不压缩、空块不清，报告又长又空 | `report_html.py:23–76` |
| 6 | `view.grab()` 未处理 DPR | 高缩放屏上 H5 报告可能是 2480 宽（待实测） | `report_html.py:238` |
| 7 | 教学版排版全靠固定坐标 + 40 字/行估算 | 长评语/大字号时卡片内可能溢出 | `report_renderer.py:640–645` |
| 8 | `示例_成绩报告单.png` 是旧版 | 误当基准会"改回去" | 根目录 |
| 9 | `preview/template-page.html` 未被引用 | 易被误认为真实页面实现 | `preview/` |
| 10 | 气泡宽度按最长行固定 | 窗口变窄时不出横向滚动条，文字可能显示不全 | `home_page.py:1298–1302` |
| 11 | `QToolTip` 硬编码深色 | 浅色主题下悬浮提示是黑底 | `theme.py:533` |
| 12 | 颜色/字体字面量分散 6 处 | 换色换字体必然漏改 | §0-1 |

---

## 附录：改视觉前建议的阅读顺序

1. `app/theme.py`（先看 `PALETTES` 与 `QSS_TEMPLATE` 的对象名，建立"对象名=样式钩子"的概念）
2. `app/widgets.py`（自绘控件的几何与动画）
3. `app/pages/home_page.py` 的 `_build_ui`（页面骨架的范式，其余三页同构）
4. `app/report_renderer.py`（版式与测量成对出现的规律）
5. `app/report_html.py` + `报告模板_软件开发报告.html`（占位符 + 类名契约）
6. `app/web/app.css` 尾部三段媒体查询（响应式改动集中区）

---

*本文只读调研，未修改任何源码、图片或配置；所有数值均取自当前 V1.0.1Beta 代码与离线渲染实测。*
