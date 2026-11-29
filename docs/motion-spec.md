# GradeLab 桌面端动效规范（Motion Spec）

| 项 | 内容 |
|---|---|
| 项目 | GradeLab（智能批改台）Windows 桌面端 |
| 版本 | V1.0.1Beta |
| 范围 | Qt Widgets 过渡动效层：页面、侧栏、卡片/列表、弹窗、主题、轻反馈 |
| 不在范围 | 评分逻辑、模型/API 调用、LAN、报告渲染与导出、安卓端 |
| 关联基线 | [项目基线.md](项目基线.md)、[baseline/01-desktop.md](baseline/01-desktop.md)、[baseline/03-visual.md](baseline/03-visual.md) |
| 实现落点 | `app/transitions.py`（常量与工具）、`app/widgets.py`（自绘控件/Toast）、`app/main_window.py`（接入） |
| 文档性质 | 视觉规范（v1）。实现以本文参数为准；参数只改 `transitions.py`，页面里不写魔法数字 |
| 行号口径 | 基于 2026-11-29 当前工作区；重构后以符号名为准 |

---

## 0. 一页结论

1. **动效只加"时间维度"**：不改布局几何、不改配色、不改业务状态；动效结束后界面的静态样子必须与没有动效时逐像素一致。
2. **三条硬约束**：① 单个过渡 ≤ 240ms（背景调色板 320ms 是唯一例外）；② 大块玻璃（整页、整窗、WebEngine 区域）**禁止**实时透明度/模糊动画；③ 系统关闭动画时必须**彻底退化**，不是"缩短"。
3. **只有两种过渡必须走截图交叉淡化**：页面切换、深浅主题切换。背景"工程/教学"换色走**位图交叉淡化**，不是 QSS 动画。
4. **页面过渡的做法**：抓旧页截图做浮层，新页立刻切换并由旧页浮层淡出 + 上移 8px 揭示。位移由旧页承担（视觉上内容整体上翻 8px），新页保持静止；不做新页实时淡入。
5. **现状有一个 P0 问题**：`switch_page()` 里浮层创建后 `setCurrentIndex()` 会把新页抬到浮层之上，**过渡实际看不见**（已用离屏像素测试复现，见 §10-1）。修法是在切换后 `ghost.raise_()`。
6. **参数全部集中在 `app/transitions.py`**：页面 200ms、指示器 240ms、弹窗进 180ms/退 120ms、错峰步进 32ms、Toast 进 160ms/退 140ms。页面与弹窗只调用工具函数。

---

## 1. 设计原则

### 1.1 目标

- 消除"点一下突然换一页"的僵硬感，让状态变化可被眼睛追踪。
- 动效服务于"我从哪来、到哪去、什么刚发生"，不做装饰。
- 与液态玻璃风格一致：轻、薄、短，跟随内容而不是盖住内容。

### 1.2 五条原则

| 原则 | 具体要求 |
|---|---|
| 短 | 进场 120–240ms；退场 100–140ms；用户连续操作时后一次动画立即接管 |
| 轻 | 每帧只做位图合成或小块几何变化；不做全窗重排、不做实时模糊 |
| 只做过渡 | 不为静态元素加循环动画（现有 `GlassBackdrop` 光斑、`ShimmerBar` 属既有背景/进度，不改） |
| 可中断 | 新动画顶掉旧动画时，旧动画**立即收尾**到终态再开始新的，不允许两个浮层抢同一块区域 |
| 可退化 | `motion_enabled()==False` 时：不建浮层、不建 effect、不注册定时器，直接设终态 |

### 1.3 明确不做

- 回弹 / 弹性 / 过冲曲线（No `OutBack`、`OutElastic`、`OutBounce`）。
- 用 QSS `transition` 伪装（Qt Widgets 不支持，写了也不生效，只会造成"到底动没动"的误判）。
- 列表高度/间距动画（会引发每帧重排，长列表必掉帧）。
- 全页/全窗 `QGraphicsOpacityEffect`、`QGraphicsBlurEffect`。
- 对可见 `QWebEngineView` 做任何透明度/缩放动画（会黑屏或空白）。
- 动效期间改变焦点、滚动位置、选中态。

### 1.4 与视觉基线的关系

本规范不新增配色，全部取 [03-visual.md](baseline/03-visual.md) 的现有语义色：

- 侧栏指示器：`primary_soft` + `border`（与 `QPushButton#NavButton:checked` 原有选中底同色）。
- Toast：复用 `QFrame#Card` 的玻璃底与 `rl` 圆角。
- 弹窗 body：沿用 `QDialog { background: $surface; }`，不额外加卡片描边。
- hover 阴影：浅色 `rgba(15,17,21,·)`，深色 `rgba(0,0,0,·)`，透明度按主题给两档（见 §6.4）。

---

## 2. 参数总表（唯一真源）

### 2.1 场景表

| # | 场景 | 触发点 | 时长 | 曲线 | 位移 / 缩放 / 透明度 | 结束状态 | 技术手段 |
|---|---|---|---|---|---|---|---|
| 1 | 页面切换 | `MainWindow.navigate(i)`，`i != current` | 200ms | OutCubic | 旧页浮层 `1→0`、`dy 0→-8px`；新页静止 | 浮层删除，新页可交互，无 effect 残留 | 旧页截图浮层淡出（§4） |
| 2 | 侧栏指示器滑动 | 页面 index 变化 | 240ms | OutCubic | 几何从当前 rect → 目标 rect | 精确落在 `button.geometry()` | `QPropertyAnimation(geometry)`（§5） |
| 3 | 卡片/列表错峰（每项） | 内容重建且页面可见 | 每项 160ms，延迟 `min(192, i×32)`ms | OutCubic | 透明度 `0→1`，绘制偏移 `dy +6→0` | 摘 effect，卡片位置不动 | `SlideFadeEffect` + 定时器（§6） |
| 4 | 卡片 hover 抬升 | `enterEvent` / `leaveEvent` | 160ms | OutCubic | 阴影：offset `(0,2)→(0,6)`，blur `10→22`，alpha `→34/60` | 离开后阴影回到静息并移除 effect | 临时 `QGraphicsDropShadowEffect`（§6.4） |
| 5 | 弹窗进场（小） | `showEvent` | 180ms（窗口透明度 160ms 同步） | OutCubic | body `0.96→1`、`0→1`；窗口 `0→1` | 摘 effect，`windowOpacity=1`，焦点落到首控件 | body 缩放+淡入 + 系统合成透明度（§7） |
| 6 | 弹窗进场（大） | `showEvent` | 160ms | OutCubic | 仅窗口 `0→1`，不缩放 | `windowOpacity=1` | `windowOpacity` 动画（§7） |
| 7 | 弹窗退场 | `done()` / ESC / 关闭按钮 | 120ms | InCubic | body `1→0.98`、`1→0`；窗口 `1→0` | 动画结束才真正 `done(r)`，返回码不变 | 同上（§7） |
| 8 | 深浅主题切换 | 设置页主题单选 → `theme_changed` | 240ms | OutCubic | 整窗截图 `1→0`，无位移 | 浮层删除，新主题完全可交互 | 整窗截图交叉淡化（§8） |
| 9 | 工程/教学背景换色 | `home.mode_changed` | 320ms | OutCubic | 背景位图交叉淡化 `0→1`（30fps） | 丢弃旧位图缓存，只留新配色 | `GlassBackdrop` 双位图混合（§8.4） |
| 10 | Toast 进场 | `show_toast(text)` | 160ms | OutCubic | `0→1`，`dy +8→0` | 停在底部居中位置，开始计时 | 小控件 effect/几何（§9） |
| 11 | Toast 退场 | 到时 / 手动关闭 / 被新 Toast 顶掉 | 140ms | InCubic | `1→0`，`dy 0→+4` | 隐藏并删除，焦点不变 | 小控件 effect（§9） |
| 12 | 删除/关闭类反馈 | 删除卡片、关闭提示条、清空气泡 | 120ms | InCubic | `1→0`，`scale 1→0.98`（卡片） | 动画结束再从布局移除；布局只重排一次 | 小控件 effect（§9.3） |
| 13 | 聊天气泡进场（既有） | 新消息 | 180ms | OutCubic | 仅透明度 `0→1` | 摘 effect | `transitions.fade_in()`，不改 |
| 14 | 输入框聚焦（既有） | 聚焦/失焦 | 180ms | OutCubic | 阴影 blur `26→40` | 停在新值 | `home_page._animate_composer()`，不改 |
| 15 | 进度 shimmer（既有） | 批改中 | 16ms 定时 | 线性 | 光带平移 | `stop()` 后清空 | `ShimmerBar`，不改 |

### 2.2 常量与曲线

| 常量 | 值 | 用途 | 备注 |
|---|---|---|---|
| `PAGE_DURATION` | 200ms | 页面切换 | 与导航点击节奏匹配，超过 240ms 会"拖" |
| `PAGE_OFFSET` | 8px | 页面浮层上移 | 再大会露出下方新页边缘 |
| `INDICATOR_DURATION` | 240ms | 侧栏指示器 | 行程最长约 3 行（114px），比翻页稍长才不显急 |
| `THEME_DURATION` | 240ms | 深浅主题交叉淡化 | 新增常量 |
| `MODE_DURATION` | 320ms | 背景工程/教学换色 | 新增常量；背景变化慢一点更自然 |
| `DIALOG_DURATION` | 180ms | 弹窗 body 缩放+淡入 | 已有 |
| `DIALOG_OUT_DURATION` | 120ms | 弹窗退场 | 新增 |
| `DIALOG_SCALE_IN` / `_OUT` | 0.96 / 0.98 | 弹窗缩放 | 只用于小弹窗 |
| `FADE_DURATION` | 180ms | 小控件淡入 | 已有；聊天气泡沿用 |
| `STAGGER_STEP` | 32ms | 错峰步进 | 现有 40ms 偏慢，改为 32ms |
| `STAGGER_ITEM` | 160ms | 单项进场 | 低于 120ms 会像"闪一下" |
| `STAGGER_MAX` | 192ms | 错峰总延迟上限 | 6 项后不再等待 |
| `STAGGER_OFFSET` | 6px | 错峰上移 | 仅绘制偏移，不动布局 |
| `TOAST_IN` / `TOAST_OUT` | 160 / 140ms | Toast 进出 | 新增 |
| `TOAST_HOLD` | 2000ms | Toast 停留 | 带操作按钮时 2600ms |
| `TOAST_OFFSET` | 8px 进 / 4px 退 | Toast 位移 | 新增 |
| `CLOSE_DURATION` | 120ms | 删除/关闭反馈 | 新增 |
| `HOVER_DURATION` | 160ms | hover 抬升 | 新增 |

**缓动**：进场统一 `QEasingCurve.Type.OutCubic`（`ease_out()`）；退场统一 `InCubic`（新增 `ease_in()`）。不使用 Linear，只有既有 `ShimmerBar` 保留线性。

---

## 3. 截图交叉淡化 vs 实时效果（判定表）

这是本规范的核心约束：**玻璃层面积越大，越不能用逐帧透明度**。Qt 的 `QGraphicsOpacityEffect` 会让控件每帧离屏重绘，整页/整窗必然掉帧；`QGraphicsBlurEffect` 更贵。

| 区域 | 允许的手段 | 说明 |
|---|---|---|
| 整页（`QStackedWidget` 页） | **只允许截图浮层** | 旧页 `grab()` 成位图，浮层 `setOpacity` 淡出，每帧只合成一张位图 |
| 整窗（深浅主题） | **只允许整窗截图交叉淡化** | 先抓 `root.grab()`，应用新主题后浮层淡出 |
| `GlassBackdrop` 背景换色 | **位图交叉淡化** | 两套已缓存的 base/blobs 位图按 `blend` 混合，不逐帧重建光斑 |
| 可见 `QWebEngineView` | **不动 / 只截图** | 目前页面内没有常驻可见 WebEngine（预览走离屏截图），规则保留 |
| 原生 `QDialog` 顶层窗口 | 允许 `windowOpacity` | 走 Windows 合成器，不触发 Qt 重绘；标题栏一起淡入属预期 |
| 小弹窗 body（`max(w,h) ≤ 1000`，如 620×660、760×560） | 允许 `ScaleFadeEffect` 180ms | 面积 ≤ 0.5MP，单帧预算内；大弹窗（1180×800）不做 |
| Toast / 提示条（≤ 420×60） | 允许实时淡入淡出 | 面积很小 |
| 卡片错峰（≤ 6 张，单张 ≤ 640×180） | 允许 `SlideFadeEffect`，但**同时最多 6 个** | 动画结束立刻摘 effect，不常驻 |
| 卡片 hover | 只动阴影，不动几何 | 同一时刻最多 1 个卡片带 effect；离开后 200ms 移除 |
| 按钮/文字颜色 hover | 直接用 QSS 状态色 | 不做颜色插值（QSS 不支持） |

**硬性禁止**

1. 给 `QStackedWidget` 的页、`GlassBackdrop`、`QScrollArea` 整体装 `QGraphicsOpacityEffect`。
2. 给任何 > 1000×740 的控件装透明度/缩放 effect。
3. 每帧重建 QSS 或调色板来"插值颜色"（一次 `theme.apply` 就是整窗重排）。
4. 用 `QGraphicsBlurEffect` 做任何过渡。
5. 动画改变 `min-height` / 布局 spacing（长列表必掉帧）。
6. 动画期间 `grab()` 一个正在被 effect 渲染的控件（会抓到半透明帧）。

---

## 4. 页面切换（QStackedWidget 四页）

### 4.1 触发点

| 触发 | 代码位置 | 是否动画 |
|---|---|---|
| 侧栏四个导航按钮 | `main_window.navigate(i)`，`main_window.py:167` | 是（`i` 变化时） |
| 历史项目"打开" | `_open_project()` → `navigate(0)` | 是 |
| 新建任务 | `_new_task()` → `navigate(0)` | 是 |
| 点击当前页 / 重复导航 | `stack.currentIndex() == i` | 否，只做刷新逻辑 |

### 4.2 时序

```
t=0ms    grab 旧页（透明底，仅内容）→ QPixmap
t=0ms    crossfade 创建浮层（几何 = 旧页 rect，盖在 stack 上），raise
t=0ms    stack.setCurrentIndex(new)；新页立即就位并由下方实时绘制
t=0ms    ghost.raise_()            ← P0：修复被新页盖住（见 §10-1）
0–200ms  浮层 opacity 1→0，dy 0→-8px，OutCubic
t=200ms  浮层 hide + deleteLater；动画引用清空
```

- **新页不淡入、不位移**：位移由旧页浮层承担。视觉上等价于"内容整体上翻 8px + 交叉淡化"，但只需要抓一张图，也不会出现新页被抓拍时的滚动/焦点闪烁。
- 若验收坚持"新页也要 8px 上移淡入"，走 §4.5 的双截图变体，作为 P2 可选增强，不进第一版。

### 4.3 实现细节

1. `grab()` 抓**页面**而不是窗口：页面背景透明，浮层只盖住内容，底层 `GlassBackdrop` 的光斑继续实时流动，不会"冻住背景"。
2. 浮层属性：`WA_TransparentForMouseEvents`（不挡输入）、`WA_NoSystemBackground`、`WA_TranslucentBackground`；几何用页面坐标，父级为 `stack`。
3. 不用 `QGraphicsOpacityEffect` 画浮层，直接在 `paintEvent` 里 `painter.setOpacity()` + `drawPixmap()`（现有 `_CrossfadeGhost` 已如此，正确）。
4. 高 DPI：`grab()` 得到的 pixmap 自带 `devicePixelRatio`，绘制到逻辑 rect 即可，**不要手动除 DPR**。
5. 页面内的 `QGraphicsDropShadowEffect`（输入框）在抓页面时会被父级绘制管线带上；不要单独抓卡片。

### 4.4 结束状态与边界

| 情况 | 行为 |
|---|---|
| 结束 | 浮层删除；`stack.currentIndex()` 为目标页；无 effect、无定时器；焦点与滚动位置保持 |
| 连续快速点击 | 先立即收尾上一个浮层（`hide + deleteLater`），再从当前状态启动新浮层 |
| 过渡中窗口 resize | 立即结束过渡（删浮层），避免浮层尺寸与页面错位 |
| 窗口最小化 / 不可见 / 启动首帧 | 不抓图，直接 `setCurrentIndex` |
| `grab()` 返回空图或抛异常 | 直接切页，不显示过渡（不能让动效影响可用性） |
| 系统关闭动画 / `theme.reduce_motion` | 直接切页，浮层都不创建 |

### 4.5 可选增强（P2，不在第一版）

双截图交叉淡化：切换后立刻抓新页 `B`，浮层同时画 `A`（`1→0`）与 `B`（`0→1`，`dy 8→0`），200ms 后移除浮层、露出实时新页。代价：每次切页多一次 `grab()`（约 5–15ms），且必须保证浮层在最上层、结束后新页与快照逐像素一致。先不做。

### 4.6 验收

1. 切换四页，中间帧能同时看到旧页残影与新页内容（不是瞬间跳变）。
2. 离屏像素探针：`switch_page()` 后立即 `stack.grab()` 中心像素应等于**旧页**颜色（证明浮层在最上层）；当前实现该断言失败，`raise_()` 后通过（§10-1 已实测）。
3. 切换后侧栏指示器与新页同步到位，输入框/滚动位置不丢。
4. 200ms 后 `stack._motion_ghost` 不再可见（可加调试断言）。

---

## 5. 侧栏选中指示器

### 5.1 定义

- 组件：`widgets.SlidingIndicator`（自绘圆角玻璃块，不处理鼠标）。
- 位置：侧栏导航按钮的**下层**（`stackUnder`），按钮 `:checked` 背景透明，文字不被盖。
- 颜色：`theme.PALETTES[mode]["primary_soft"]` 填充 + `border` 1px 描边；圆角 `12 × ui_scale`。
- 矩形：直接取 `button.geometry()`（父级同为 sidebar，坐标系一致），不做额外内缩。

### 5.2 触发与时序

| 触发 | 时长 | 行为 |
|---|---|---|
| 导航切换（index 变化） | 240ms OutCubic | 从当前几何滑到目标几何；行程 38/76/114px |
| 启动首次显示 | 0ms | `showEvent` 后 `singleShot(0)` 直接 `setGeometry`，不播放入场 |
| 侧栏 resize | 0ms | 立即吸附到当前页按钮，不滑动（避免与 resize 抖动叠加） |
| 主题 / 字号 / 显示大小变化 | 0ms | 只换调色板与圆角，不滑动 |
| 目标按钮不可见 / 未布局 | — | 隐藏指示器，不报错 |

### 5.3 实现细节

- 动画用 `transitions.slide_geometry()`，内部 `QPropertyAnimation(widget, b"geometry")`；再次调用从当前几何继续，不跳变。
- 指示器不参与布局，`WA_TransparentForMouseEvents`，不抢按钮点击。
- 主题切换时 `main_window._apply_nav_indicator_theme()` 重设颜色；字号/缩放变化也必须走这条（`_apply_theme` 已统一调用）。
- `QPushButton#NavButton:checked` 只保留文字色与加粗，背景透明（`theme.py:224`，现状正确）；`checked + hover` 不应出现底色盖住指示器。
- 系统关闭动画：`slide_geometry` 直接 `setGeometry`。

### 5.4 验收

- 四页来回切换，指示器滑动顺滑、落点无 1px 偏差。
- 150% 显示大小下圆角与按钮一致，文字不被遮挡。
- 连续快速点击不出现"两个选中底"或跳变。
- 系统关闭动画时瞬间吸附。

---

## 6. 卡片 / 列表进场错峰与 hover 抬升

### 6.1 适用范围

| 页面 / 区域 | 对象 | 数量 | 说明 |
|---|---|---|---|
| 历史项目 | 首个可见列表卡片 `QFrame#Card` | 最多 6 张 | 仅在"进入页面后重建列表"时错峰；搜索/筛选刷新不错峰 |
| 工作台 | 顶部 4 个 `QFrame#StatCard` | 4 个 | 首次出分/切换项目时 |
| 报告单模板 | 入口 `QPushButton#OptionCard` / `OptionRow` | 2–6 个 | 首次进入模板页时 |
| 批改结果弹窗 | 顶部统计卡 | 4 个 | 随弹窗进场一起，可选 P2 |
| 设置页 | — | — | 分区卡片是容器，不错峰、不 hover 抬升 |
| 聊天气泡 | 单条 | 1 | 沿用 `fade_in()` 仅淡入，不改 |

**错峰规则**：延迟 `min(192, i×32)`ms，单项 160ms，上移 6px；只对**首屏可见**的项播放，超出 6 项的直接以终态出现。总时长 ≤ 352ms。

### 6.2 触发条件

- 内容**重建**且页面已可见（页面切换的浮层消失之后）。
- 不在页面交叉淡化期间播放（否则被浮层盖住，白做）。
- 搜索框输入、排序切换、筛选导致的刷新：**不播放**（高频重建，错峰会变成"抖动"）。
- 窗口不可见 / 页面隐藏 / `motion_enabled()==False`：直接终态。

### 6.3 实现方式

- 用 `SlideFadeEffect`（自定义 `QGraphicsEffect`）：把卡片渲染成源图，按 `dy*(1-t)` 上移绘制，同时 `setOpacity(t)`。**不改 widget 几何**，因此不触发布局重排。
- `SlideFadeEffect` 的 `boundingRectFor()` 必须向上扩 `dy` 像素，否则卡片顶部会被裁掉一条；源图坐标也要相应偏移。
- 动画结束立即 `setGraphicsEffect(None)`；同一时刻最多 6 个 effect。
- 延迟定时器归属该页面；页面隐藏/重新刷新时取消尚未触发的项（避免"旧列表的卡片在隐藏后还闪"）。
- 不要用 `QPropertyAnimation(widget, b"pos")`：卡片在布局里，拖动 pos 会被布局下一帧拽回，出现"回弹"。

### 6.4 hover 抬升

| 项 | 静息 | hover | 说明 |
|---|---|---|---|
| 阴影偏移 | `(0, 2)` | `(0, 6)` | 向下加深，读作"抬起" |
| 阴影模糊 | 10 | 22 | 只对单卡，成本可控 |
| 阴影透明度（浅色） | 16 | 34 | `rgba(15,17,21,α)` |
| 阴影透明度（深色） | 30 | 60 | `rgba(0,0,0,α)` |
| 时长/曲线 | — | 160ms OutCubic | |

- 适用对象：**可点击的入口卡片**——历史项目卡片、模板入口 `OptionCard`、`OptionRow`。
- 不适用：设置页分区卡、预览面板、聊天气泡、表格行（表格用选中态，不加阴影）。
- 同一时刻最多 1 张卡带阴影 effect；离开后先动画回静息，再延迟 200ms 移除 effect。
- 已有常驻阴影的控件（`home_page` 输入框）跳过，避免叠加。
- 不做 1px 几何位移：布局内移动必然回弹；阴影变化已足够表达抬升。
- 系统关闭动画：不装阴影 effect，保留 QSS `:hover` 底色反馈。

### 6.5 验收

- 历史项目首次进入：前 6 张依次出现，第 7 张起不再延迟；总时长 < 400ms。
- 搜索框连续输入：列表直接刷新，不出现错峰闪烁。
- hover 卡片：阴影加深，布局不动，相邻卡片不位移；移开后阴影消失且 effect 被移除（可查 `graphicsEffect() is None`）。
- 深色主题下阴影可见但不发灰。

---

### 6.6 触发判定规则（翻页 vs 局部刷新，给实现对照）

错峰只回答一个问题：**这次是"第一次看见这一页的内容"，还是"用户正在这一页上操作导致的局部刷新"？** 只有前者允许播放。

| 场景 | 是否错峰 | 判定 |
|---|---|---|
| 页面切换完成（`switch_page(on_finished=...)`） | 条件允许 | 首次进入，或离开期间内容签名变化 |
| 返回已看过、内容未变的页 | 否 | 签名相同，直接终态 |
| 搜索 / 排序 / 筛选刷新 | 否 | 高频重建，错峰会抖成"闪屏" |
| 删除 / 恢复后的局部 refresh | 否 | 退场动画已表达变化，重建直接到位 |
| 导出回填、`project_saved` 等后台刷新 | 否 | 不打断用户当前阅读 |
| 弹窗打开（结果 / 预览 / 模板管理） | 仅顶部 ≤4 张统计卡 | 表格行不错峰 |
| 启动时页面预构建 | 否 | 等首次进入，由翻页回调触发 |
| 离开期间后台新增了记录 | 是（下次进入一次） | 内容签名变化 |

**状态约定**

- 页面维护 `_content_sig`（显示中的记录 id 列表 + 是否带筛选 + 结果计数）和 `_staggered_sig`。
- `on_page_entered()`：页面可见、允许动画、无筛选关键字、且 `sig != _staggered_sig` 时，对前 6 项错峰，然后 `_staggered_sig = sig`；否则直接终态。
- `refresh()` 只更新 `_content_sig`，**不播放**错峰；翻页路径通过 `switch_page(on_finished=...)` 调 `on_page_entered()`。
- 延迟定时器由页面持有；`hideEvent`、再次 refresh、搜索输入时取消尚未触发的项。
- 错峰必须在浮层 `on_finished` 之后开始，否则会被旧页截图盖住。
- 减少动画：`on_page_entered()` 直接终态，不建 effect、不注册定时器。
- 参数仍按 §6.1：`延迟 = min(192, i×32)ms`、每项 160ms、`dy 6px`、最多 6 项、其余一次性显示。

**接线示意**

```python
def navigate(self, index: int) -> None:
    changed = self.stack.currentIndex() != index
    transitions.switch_page(
        self.stack, index,
        on_finished=lambda: self._after_page(index) if changed else None,
    )
    ...

def _after_page(self, index: int) -> None:
    page = self.stack.widget(index)
    hook = getattr(page, "on_page_entered", None)
    if hook is not None:
        hook()
```

> 禁止在 `refresh()` 里无条件 `QTimer.singleShot(0, stagger)`：那会把搜索、删除、导出后的重建也抖一遍。

---

## 7. 弹窗进场与退场

### 7.1 分级

| 级别 | 判定 | 现有对象 | 进场 | 退场 |
|---|---|---|---|---|
| 小 | `max(w,h) ≤ 1000` | 模板管理 620×660（`template_manager.py:30`）、API 契约 760×560（`settings_page.py:899`） | 窗口透明度 0→1（160ms）+ body 0.96→1 淡入（180ms） | body 1→0.98 + 淡出，窗口 1→0，共 120ms |
| 大 | `max(w,h) > 1000` | 批改结果 1180×800（`result_dialog.py:62`）、作业预览 1180×800（`preview_dialog.py:52`） | **只做窗口透明度 0→1（160ms）**，不缩放 | 窗口 1→0（120ms） |
| 系统 | 非本仓库创建 | `QMessageBox` / `QFileDialog` / `QColorDialog` | 不动 | 不动 |

### 7.2 进场

- 在 `__init__` 里先 `setWindowOpacity(0.0)`，避免"先全亮一帧再淡入"的闪烁；`showEvent` 后 `singleShot(0)` 启动动画（等窗口真正映射）。
- 窗口透明度动画：`QPropertyAnimation(self, b"windowOpacity")`，0→1，160ms OutCubic；结束强制 `setWindowOpacity(1.0)`。
- 小弹窗再加 body effect：`ScaleFadeEffect` 锚点 `(0.5, 0.45)`，0.96→1 + 0→1，180ms OutCubic；结束摘 effect。
- body 必须是一个**单独的子控件**（下面 `_body`），不能直接对 `QDialog` 顶层装 effect——Qt 不保证顶层窗口的 `QGraphicsEffect` 生效。

### 7.3 body 容器改造（机械改动）

现有弹窗都是 `root = QVBoxLayout(self)`。改为：

```python
class AnimatedDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._body = QWidget(self)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self._body)
        # 原 self.resize(...)、setMinimumSize(...) 保持不变
        # 各弹窗内部：root = QVBoxLayout(self._body)
```

- 只搬 `root` 的父级，所有控件、间距、边距原样保留；静态外观必须与改造前一致。
- 大弹窗也建议有 `_body`（便于以后统一），但**不加缩放 effect**。

### 7.4 退场

- 重写 `done(result)` 与 `closeEvent()`，统一走 `_begin_close(result)`：
  1. 已在该动画中 → 忽略重复调用；不可见 → 直接 `super().done(result)`。
  2. 播放 120ms：窗口 `1→0`；小弹窗 body `1→0.98 + 1→0`。
  3. `finished` 后真正 `super().done(result)`，返回码保持不变；`exec()` 会晚 120ms 返回，属预期。
- ESC、标题栏关闭、按钮关闭都必须经过同一条路径（`QDialog` 的关闭最终走 `done()`）。
- 系统关闭动画：直接 `done()`，不延迟。
- 应用退出/父窗口关闭中：直接关闭，不播放。

### 7.5 禁止

- 对 `QDialog` 顶层直接 `setGraphicsEffect`（不可靠）。
- 对含可见 `QWebEngineView` 的弹窗做实时缩放/透明度（当前没有，规则保留）。
- 动画系统标题栏几何（会闪、会与 DWM 打架）。
- 弹窗退场时等动画结束才 `accept/reject` 之外的副作用（例如导出、删除文件）：业务动作应在关闭前完成，动画只是视觉收尾。

### 7.6 验收

- 小弹窗：出现时"轻推一下 + 淡入"，无先亮后暗；关闭时收一下再消失。
- 大弹窗：只淡入淡出，无缩放、无掉帧。
- 进场动画中途按 ESC：不卡死、只关闭一次、返回码正确。
- 快速开关 5 次：无残留窗口、无重复 `finished`。
- 缩放帧内不出现黑边（body 背景透明，露出的对话框底色为 `$surface`）。

---

## 8. 主题切换与调色板插值

### 8.1 触发

- 设置页主题单选（深色/浅色/跟随系统）→ `SettingsPage._on_theme_changed()` → `theme_changed` → `MainWindow._apply_theme()`（`main_window.py:226`）。
- `_apply_theme` 同时被字号、显示大小、字体色、背景图、背景色、重置等改动复用——**只有"解析后的深浅模式真的变化"时才播放主题过渡**。

### 8.2 深浅切换：整窗截图交叉淡化

```
t=0      before = self.root.grab()          # 旧主题整窗（含侧栏）
t=0      theme.apply(app, config)           # 重建 QSS + 字体（同步，一次）
t=0      root.set_mode / set_background_image / home.set_glass_mode / btn.set_theme
t=0      nav indicator 换色（instant）
t=0      crossfade(root, before, root.rect(), 240ms, offset=0)
0–240ms  旧图浮层透明度 1→0（OutCubic），新界面在下方实时可交互
t=240ms  浮层删除
```

- 这是唯一允许的整窗过渡方式。**不要**逐帧重建 QSS 做颜色插值：一次 `theme.apply` 就是整窗重排，60fps 不可能。
- 浮层 `WA_TransparentForMouseEvents`，过渡期间允许点击；点击触发的翻页等动画可与其叠加，但浮层永远在最上层。
- 过渡中窗口 resize：立即删除浮层（避免整窗截图与实时窗口错位），主题已应用，不重播。
- 窗口不可见 / 最小化 / 关闭中：不抓图，直接应用。
- `theme.reduce_motion` / 系统关闭动画：直接应用，不抓图。

### 8.3 同模式内的设置变化

字号、显示大小、字体颜色、背景图、背景色都会 emit `theme_changed` 但模式不变：

- **不播放任何过渡**，直接应用（避免拖字号滑块时每格闪一次）。
- 仍需重新计算指示器圆角（`ui_scale` 变化）与自绘控件配色（`set_glass_mode`）。

### 8.4 工程 / 教学背景换色（真正的"调色板插值"）

`home.mode_changed` → `root.set_mode_theme(mode)`，只换 `BACKDROPS` 配色，不重建 QSS：

- `GlassBackdrop` 在切换前 `copy()` 一份当前 `_static` 与 `_blobs` 作为旧位图，再 `_invalidate()` 重建新配色位图。
- 用一个 `blend 0→1` 的 `QVariantAnimation`（320ms OutCubic，**30fps** 即可）驱动重绘：
  - 底层：先画旧 base，再以 `opacity=t` 画新 base；
  - 光斑：旧 blobs 以 `opacity×(1-t)`、新 blobs 以 `opacity×t` 叠画，沿用当前相位偏移与呼吸透明度。
- 结束：`blend=1`，丢弃旧位图，恢复 20fps 背景定时器；再次切换时从当前状态重启。
- 背景图存在时：图片与薄雾层不参与混合（本身没变色），只混 base/blobs。
- 关闭动画：直接换色，不建旧位图。
- `ModePill` 高亮块已有 260ms 过渡，保持不动。

### 8.5 验收

- 深浅切换中间帧能看到"旧主题残影覆盖新主题"的混合，而不是先黑一帧/闪白。
- 拖字号滑块：只有一次即时重排，**没有**交叉淡化（可用调试日志确认 `crossfade` 未调用）。
- 工程→教学：背景色 320ms 平滑过渡，卡片/文字颜色不参与（本来就不变）。
- 深色→浅色、浅色→深色两个方向都无闪烁；150% 缩放下浮层与窗口等大（抓图用逻辑尺寸）。

---

## 9. Toast 与关闭类反馈

### 9.1 Toast

| 项 | 规范 |
|---|---|
| 位置 | 内容区（`stack`）底部居中，距底 24px；父级为 `root`，随窗口 resize 重新定位 |
| 尺寸 | 单行，最大宽 420px，高 40–44px；文案过长省略，不换行 |
| 样式 | 复用 `QFrame#Card` 玻璃底 + `rl` 圆角 + `Caption` 字色；不新增配色 |
| 进场 | 160ms OutCubic：`opacity 0→1`，`dy +8→0` |
| 停留 | 2000ms；带操作按钮（如"撤销"）2600ms |
| 退场 | 140ms InCubic：`opacity 1→0`，`dy 0→+4` |
| 并存 | 同时最多 1 条；新 Toast 顶掉旧的：旧的 100ms 快速退场，新的随后进场 |
| 交互 | 除"关闭/撤销"按钮外不挡鼠标；不抢焦点；不改变布局 |
| 关闭动画 | 不播放（Toast 本身是轻反馈），到点直接删除 |
| 减少动画 | 直接显示/隐藏，停留时间不变 |

> 本轮实现只做自动退场；§9.1 的“手动关闭 / 撤销按钮（2600ms）”为 P2，尚未实现（当前 `Toast` 整体对鼠标透明）。见 §15 第二轮记录。

采用顺序（不一次性全改）：

1. 设置页"保存设置 / 已复制 / 已复制到剪贴板"等按钮文字回退提示。
2. 模板页"已保存/已更新"。
3. 历史项目的删除/恢复、批量操作完成。
4. 导出完成（PNG/Excel/总成绩单）。

原则：Toast 只补充"做完了"的瞬时反馈，**不替代**按钮文案变化；按钮上的"已保存"仍保留 1.5s 回退（现状）。

### 9.2 关闭类反馈（dismiss）

| 对象 | 时长 | 效果 | 结束 |
|---|---|---|---|
| 删除历史卡片 / 模板行 | 120ms InCubic | `1→0`，`scale 1→0.98` | 动画后从布局移除并 `deleteLater`，列表只重排一次 |
| 关闭提示条 / 警告条 | 120ms InCubic | 仅 `1→0` | `hide()`，不删对象 |
| 清空聊天气泡 | 120ms InCubic | 仅 `1→0` | 淡出后清空，滚动位置不跳 |
| 批改进度卡完成 | 200ms OutCubic | `1→0`，`dy 0→-4` | `hide()`；不做缩放 |
| 大列表（> 20 项）删除 | 0ms | 直接移除 | 不为性能牺牲响应 |

- 删除动画期间禁止再次删除同一项（按钮置灰/加锁），避免重复 `deleteLater`。
- 不做列表高度动画；空列表占位在删除完成后一次性出现。

### 9.3 验收

- Toast 进出干净，不遮挡输入框焦点；连续触发只留一条。
- 删除卡片：卡片淡出后再消失，列表不出现"抽搐"式逐帧重排。
- 关闭提示条：不残留空白高度。
- 系统关闭动画：Toast 无动画但仍自动消失。

---

## 10. 现状对照与必修项

> 以下为规范落地前的代码现状核查（2026-11-29）。P0 必须在验收前修掉。

| # | 位置 | 现状 | 规范要求 | 优先级 |
|---|---|---|---|---|
| 1 | `app/transitions.py:300-338`（`switch_page`） | **已修复**：`setCurrentIndex()` 之后补 `ghost.raise_()`（:333）。修复前离屏探针输出 `#ffdde6`（新页，过渡不可见），修复后 `#dde6ff`（旧页）；本次独立复核通过 | 保持；页面/整窗共用 `dismiss_crossfade()` 收尾 | 已关闭 |
| 2 | `app/main_window.py:227-264` | **已接入**：`_theme_mode` 记录解析模式；仅“模式真变化 + 可见 + 非最小化 + 允许动画”抓整窗图，应用后 `crossfade(root, …, 240, offset=0)`；字号/缩放/隐藏窗口不建浮层 | 保持；`_theme_mode` 在 `_build_ui` 初始化（:83） | 已关闭 |
| 3 | `app/transitions.py:68-71` | 常量已落地：`STAGGER_STEP=32`、`STAGGER_ITEM=160`、`STAGGER_MAX=192`、`STAGGER_OFFSET=6`；`stagger_delay()` 默认值已切换 | 接“页面进入错峰”时补 `stagger_in` / `fade_slide_in`（当前未见） | P1（下一轮） |
| 4 | `app/transitions.py:300-305` | `switch_page` 仍无 `on_finished`（`crossfade` 已有） | 增加 `on_finished` 并透传，供浮层结束后启动错峰 | P1（下一轮） |
| 5 | `app/transitions.py:125-150` | 动画偏好启动时解析；`_apply_theme` 已每次刷新（`main_window.py:228`），但窗口重新激活时不会刷新 | 在 `showEvent` / 窗口激活时也刷新 | P2 |
| 6 | 全仓库 | 本轮报告时只有 3 个文件；当前工作区已额外出现弹窗/Toast 改动（`transitions.py` 681 行、`widgets.py` 34KB，探针扩到 30 项） | 本次验收只覆盖 P0/主题/探针；P1/P2 需另报、另验，不计入本轮结论 | 范围提示 |
| 7 | `app/widgets.py:640-669` | 指示器实现符合规范；主题换色已接 | 保持；补 150% 缩放与快速连点验证 | P2 |
| 8 | `app/widgets.py:753-757` | `widgets.fade_in` 已委托给 `transitions.fade_in`（去重正确） | 保持；新代码直接 import `transitions` | — |
| 9 | `app/theme.py:224-229` | `NavButton:checked` 背景透明，由指示器接管 | 保持；不要恢复选中底 | — |

**P0-1 修复示意**

```python
ghost = crossfade(stack, pixmap, old_page.geometry(), duration=duration, offset=offset)
stack._motion_ghost = ghost
stack.setCurrentIndex(index)
if ghost is not None:
    ghost.raise_()  # 新页显示时会被抬到浮层之上
```

**P0-2 主题过渡示意**

```python
def _apply_theme(self):
    app = QApplication.instance()
    before = None
    mode = theme.resolve_mode(str(self.config.get("theme.mode", "system")))
    prev = getattr(self, "_theme_mode", None)
    if (
        prev is not None
        and prev != mode
        and self.isVisible()
        and not self.isMinimized()
        and transitions.motion_enabled()
    ):
        before = self.root.grab()
    if app is not None:
        theme.apply(app, self.config)
    self.root.set_mode(mode)
    # ... 现有 set_background_image / set_glass_mode / btn_new_task / indicator ...
    self._theme_mode = mode
    if before is not None and not before.isNull():
        transitions.crossfade(
            self.root, before, self.root.rect(),
            duration=transitions.THEME_DURATION, offset=0,
        )
```

> 注：`_theme_mode` 需在 `_build_ui` 末尾初始化，否则第一次进入设置页就会误触发整窗抓图。

---

## 11. 接入点清单（给实现）

| 文件 | 改动 | 说明 |
|---|---|---|
| `app/transitions.py` | 常量补 `THEME_DURATION` / `MODE_DURATION` / `DIALOG_OUT_DURATION` / `STAGGER_*` / `TOAST_*` / `CLOSE_DURATION` / `HOVER_DURATION`；`ease_in()`；`switch_page` 修 raise + `on_finished`；`fade_slide_in` / `stagger_in`；`SlideFadeEffect` / `ScaleFadeEffect`；`crossfade` 复用（offset=0 即主题） | 只动这个文件的数值与工具，不在页面里写死毫秒 |
| `app/main_window.py` | `navigate()`：切换后按需触发目标页错峰；`_apply_theme()`：主题抓图 + 交叉淡化 + `refresh_motion_preference`；`showEvent`/`eventFilter` 已有指示器同步 | 不碰业务分支（刷新、LAN 状态） |
| `app/widgets.py` | `GlassBackdrop.set_mode_theme()` 双位图 320ms 混合；`SlidingIndicator` 保持；新增 `Toast`、`HoverLift`（或放 transitions） | 自绘控件必须继续跟 `set_glass_mode`/`set_theme` 链 |
| `app/pages/history_page.py` | `refresh(stagger=False)`：仅进入页面后的重建错峰前 6 张 | 搜索/排序刷新不传 `stagger` |
| `app/pages/home_page.py` | 4 个 `StatCard` 首次出分错峰；气泡沿用 `fade_in` | 不改变消息流 |
| `app/pages/template_page.py` | 入口 `OptionCard` / 首屏 `OptionRow` 错峰 | 只做首屏 |
| `app/result_dialog.py` / `preview_dialog.py` / `template_manager.py` | 继承 `AnimatedDialog` 或接 `attach_dialog_motion()`；body 容器机械改造 | 结果/预览大弹窗只做透明度 |
| `app/pages/settings_page.py` | API 契约弹窗接小弹窗动效；保存/复制反馈改 Toast（逐步） | 不改设置读写 |
| `app/theme.py` | 预期不改（颜色真源） | 若需 `#NavIndicator` QSS 化，另行评审 |

**明确不碰**：`grading_service.py`、`llm_client.py`、`lan_server.py`、`workers.py`、`report_renderer.py`、`report_html.py`、`excel_service.py`、`androidstudio/`、版本号/CHANGELOG/签名。

---

## 12. 性能预算与验证

### 12.1 帧预算（60fps 目标：单帧 ≤ 8ms，峰值 ≤ 12ms）

| 场景 | 每帧开销来源 | 预算 | 超标时 |
|---|---|---|---|
| 页面切换 | 1 张整页位图合成 + 8px 位移 | ≤ 3ms | 降为纯淡出（offset=0） |
| 侧栏指示器 | 两块圆角矩形重绘 | ≤ 1ms | — |
| 卡片错峰 | ≤ 6 个 `SlideFadeEffect`，单个 ≤ 640×180 | ≤ 4ms | 减到 4 个 / 取消位移 |
| 主题切换 | 1 张整窗位图合成 | ≤ 4ms | 降到 30fps |

> 主题切换另有一次性 QSS 重排（本机实测 112–310ms，冷启动更高），发生在浮层首帧之前，不计入动画帧预算；见 §15。
| 背景换色 | 2 张 base + 2 张 blobs 合成，30fps | ≤ 6ms/帧（33ms 周期） | 只混 base，blobs 直接切 |
| 小弹窗 body | 1 个 ≤ 0.5MP effect | ≤ 4ms | 只做透明度 |
| 大弹窗 | 系统合成 windowOpacity | ≈ 0 | — |
| Toast | 1 个 ≤ 420×60 effect | ≤ 1ms | — |

**一次性开销**（允许）：

- 页面 `grab()`：1180×780 约 5–15ms，每页一次。
- 主题 `root.grab()`：约 8–20ms，每次主题切换一次。
- QSS 重建：现有开销，不在动画中重复。

### 12.2 验证命令

```powershell
# 1) 语法/导入
python -m compileall -q main.py app

# 2) 动效调试日志（打印 grab 耗时、切换参数、浮层帧间隔 max_gap）
$env:GRADELAB_MOTION_DEBUG="1"; python main.py

# 3) 强制关闭动画（验证退化路径：不建浮层/effect，不报错）
$env:GRADELAB_REDUCE_MOTION="1"; python main.py

# 4) 报告链路未被影响（本规范不碰报告）
python main.py --render-report 报告模板_软件开发报告.html out.png
```

### 12.3 离屏像素探针（验证浮层在最上层）

```python
# QT_QPA_PLATFORM=offscreen
s = QStackedWidget(); s.resize(300, 200)
a.setStyleSheet("background:#dde6ff"); b.setStyleSheet("background:#ffdde6")
s.addWidget(a); s.addWidget(b); s.show(); app.processEvents()
transitions.switch_page(s, 1)
app.processEvents()
print(s.grab().toImage().pixelColor(150, 100).name())  # 期望 #dde6ff（旧页），不是 #ffdde6
```

当前实现输出 `#ffdde6`（浮层被盖）；补 `ghost.raise_()` 后输出 `#dde6ff`——这条可以直接作为回归断言。

### 12.4 截图序列验收

把关键帧存到 `.screenshots/motion/`（目录目前为空，正好建立基准）：

1. 页面切换：t=0 / 60 / 120 / 200ms 各截一张，确认旧页残影逐帧变淡、背景光斑仍在流动。
2. 主题切换：t=0 / 80 / 160 / 240ms，确认没有黑帧、没有整块闪白。
3. 小弹窗：t=0 / 90 / 180ms，确认 `0.96→1` 的"轻推"可见且不抖。
4. 错峰：历史页首次进入连拍，确认前 6 张依次出现、第 7 张静止。
5. 录屏对比：关闭动效前后各录一次翻页，主观"僵硬感"应明显下降；帧耗时以 `GRADELAB_MOTION_DEBUG` 日志与录屏逐帧检查为准。

### 12.5 手工回归清单

- 四页来回切换 20 次，无残影、无卡顿、无焦点丢失。
- 切换中立刻 resize 窗口 / 最小化，不崩溃、不残留浮层。
- 深/浅主题各切 5 次，指示器、卡片、Toast 颜色正确。
- 打开结果弹窗（大）与模板管理（小），ESC 连按、X 连点，只关一次。
- 批改一份样例，进度卡完成退场正常；导出按钮反馈不变。
- 系统"动画效果"关闭后重开应用，所有过渡瞬时完成。

---

## 13. 验收清单（给测试发布）

- [ ] 页面切换有可见交叉淡化 + 8px 上移，不是瞬间跳页（P0-1 已修）。
- [ ] 四页指示器滑动落点准确，文字无遮挡，快速连点不跳变。
- [ ] 深浅主题切换有 240ms 交叉淡化，无黑帧/闪白；字号滑块拖动不触发过渡。
- [ ] 工程/教学切换背景 320ms 平滑换色。
- [ ] 小弹窗 0.96→1 + 淡入，大弹窗仅淡入；ESC/X/按钮都只关闭一次且返回码正确。
- [ ] 历史页首次进入前 6 张错峰，搜索刷新不错峰；hover 有阴影抬升、无布局位移。
- [ ] Toast 进出干净、单条、自动消失；删除卡片先淡出再移除。
- [ ] 系统关闭动画 / `GRADELAB_REDUCE_MOTION=1`：全部瞬时，无浮层、无 effect、无定时器残留。
- [ ] `python -m compileall -q main.py app` 通过；`--render-report` 输出与改动前一致。
- [ ] 1180×780 与 150% 显示缩放下均无掉帧观感；动效不改变任何评分/导出/LAN 行为。

---

## 14. 后续（P2，另行排期）

1. 页面双截图变体（新页也做 8px 上移淡入）——先解决两次 grab 的开销与闪烁。
2. 设置页新增"减少动画"开关（`theme.reduce_motion`），当前只跟随系统 + 环境变量。
3. 跟随系统深浅色在运行中变化时自动重应用（现在是用户手动切换才生效）。
4. Toast 全量替换零散的状态文字；统一"撤销删除"交互。
5. 弹窗动效统一到 `AnimatedDialog` 基类，覆盖后续新增弹窗。

---

## 15. 验收记录

### 2026-11-29 · 第一轮（P0 + 主题过渡）

环境：Windows 11 / Python 3.11.6 / PySide6 6.12.0，源码版，1180×780；离屏探针 + 真实窗口各跑一遍。

| 项 | 结果 |
|---|---|
| `python tests/motion_probe.py` | 30 项 PASS，exit 0（初版 7 项均在其中；报告后脚本又扩了 23 项，属提前落地的 P1） |
| 独立探针（本文作者自写，不引用仓库脚本） | 17/17 PASS：起点旧页 `#dde6ff`、60ms 混合色 `#f0e1f1`（既非旧也非新）、结束 `#ffdde6`、200ms 后浮层清空；减少动画无浮层 |
| P0 复现/修复 | 修复前 `#ffdde6`（新页），修复后 `#dde6ff`（旧页）；`ghost.raise_()` 在 `setCurrentIndex()` 之后 |
| 主题触发条件 | 真模式变化建浮层；字号/显示大小/隐藏窗口不建；`theme.reduce_motion=True` 不建但主题生效；恢复后动画恢复（状态未残留） |
| 真实窗口首帧 | 页面首帧 `progress=0.0`（7.8–24.1ms）；主题首帧 `progress=0.0`（冷 309ms / 热 151–160ms）。淡入没有"第一帧就跳到 40%"的丢帧 |
| 实测帧间隔 | 页面 paint max 17.1–21.6ms；主题 paint max 19.7–22.1ms（本机）。工程师报告的 47.7ms 未复现，但属同量级的一次性重排 |
| 一次性成本 | `_apply_theme` 112–150ms（热），冷首次 309ms，主要是 QSS 重排；`root.grab()` 4.6ms |
| `compileall` | `python -m compileall -q main.py app tests` exit 0 |

**判决**

- 页面切换：**可接受**。旧页浮层 `1→0` + `dy 0→-8`、新页静止，与 §4 时序一致；首帧 `progress=0`，最差帧 21.6ms 是切页首帧排版的一次性开销，不是浮层合成（`paint_max` 亚毫秒级）。
- 主题切换：**可接受（附条件）**。47.7ms / 本机 112–310ms 都发生在浮层首帧之前（首帧 `progress=0`），期间屏幕是旧主题静态帧，无裸闪、无中间态；240ms 淡入本身帧间隔 ≤22.1ms。该一次性 QSS 重排不要求本轮改代码。
- 若后续在 `progress>0` 之后出现 ≥33ms 的掉帧，最小改法：**浮层首帧绘制完成后再启动动画**（`paintEvent` 首次绘制后 `start`，或 `show` 后 0ms 定时启动 + 100ms 兜底），把重排留在淡入之前；不动 QSS、不改时长。
- 若产品要求"点击到首帧 < 100ms"：冷切换 309ms 偏长，属既有 QSS/样式重建成本，需单独立项优化，不在动效层解决。

**遗留（不阻塞本轮）**

1. `switch_page` 的 `on_finished`（接页面进入错峰用）——第二轮已补。
2. 动效偏好窗口激活时刷新（系统"动画效果"运行中变更）。
3. 探针固定等 280ms——第二轮已改成"浮层清空或 1500ms 超时"。
4. 报告后新增的弹窗/Toast 代码——第二轮已单独报验，见下。

### 2026-11-29 · 第二轮（弹窗 / Toast / 关闭反馈）

| 项 | 结果 |
|---|---|
| `python tests/motion_probe.py` | 36 项 PASS，exit 0 |
| `compileall` | `python -m compileall -q main.py app tests` exit 0 |
| 独立离屏探针（作者自写） | 30/30 PASS：小弹窗 body `0.96→1`、结束摘 effect、`windowOpacity=1`；大弹窗全程无 body effect；减少动画无 effect 且 `done()` 立即；连发 Toast 仅 1 条可见、旧条退场；`dismiss_widget` 回调一次且摘 effect |
| 真实 Windows 崩溃回归 | 3 轮（小/大弹窗 close→delete、Toast 连发→到期、`dismiss_widget` + 列表重建）exit 0，未出现 0xC0000409 |
| 四弹窗 body 接线 | 结果 / 预览 / 模板管理 / API 契约均 `QVBoxLayout(self._body)`，无残留 `QVBoxLayout(self)` |
| Toast 对比度 | 深色 12.8:1、浅色 18.7:1（文字 `$text` vs Card 顶部玻璃与背景合成），够用 |
| 帧数据 | 结果弹窗（1180×800）首显最差 39.4ms（表格/布局首帧），之后 14–20ms；大弹窗无 body effect，仅窗口透明度 160ms |

**判决**

- 小弹窗进场：**通过**。`0.96→1` + 淡入 180ms，结束无残留 effect；大弹窗仅窗口透明度 160ms，无 body effect；四弹窗布局均挂在 `_body`，内容随缩放。
- 连发 Toast：**通过**。旧条 100ms 快速退场后新条进场，最终只剩 1 条可见，到期清理。
- 关闭反馈：**通过**。单条删除 120ms 淡出+0.98 后再 `refresh`；卡片 `setEnabled(False)` 阻止重复点击；真实平台重建路径未崩。
- 39.4ms：**可接受**。一次性首显表格/布局开销，发生在窗口透明度≈0 的首帧，之后稳定 14–20ms，不属于 body effect 合成；不改代码。若以后出现在 `opacity>0.3` 之后，最小改法：`show()` 前对 `_body` 做 `ensurePolished()` + `layout().activate()` 预热，把布局留在可见之前。

**偏差 / 待改（不阻塞本轮结论）**

1. **Toast 锚点不符合 §9.1**：`app/widgets.py:808-818` 按 parent 整窗居中；调用方 `show_toast(self.window(), …)` 使 parent=root。实测 1180 窗口 Toast 中心 x=589，内容区中心 x=697，偏左 108px。建议保留 parent=root，但给 `Toast` 传 `host.stack` 作为 anchor，`_place()` 用 anchor 在 parent 中的矩形算 x/y（不要直接把 Toast 挂到 `QStackedWidget`，避免被当页管理）。
2. **Toast 手动关闭 / 撤销按钮未实现**：§9.1 的“手动关闭、带操作按钮 2600ms”当前没有；`Toast` 整体 `WA_TransparentForMouseEvents`。列为 P2，或把规范改为“本轮仅自动退场”。
3. **Toast 的 `_finish` 在自身动画组 `finished` 里 `deleteLater()`**（`widgets.py:915-928`），与刚修的弹窗崩溃同类风险；本机真实平台 3 轮未复现，但建议按同一规则延后（`QTimer.singleShot(0, self.deleteLater)` 或由 owner 回收）。
4. **`dismiss_widget` 的 `on_finished` 在动画组 `finished` 内触发列表重建/删除卡片**（`transitions.py:691-696`）；真实平台重建探针通过，但同属“finished 内销毁对象”风险，建议回调延后 0ms 再 `refresh()`。
5. `show_toast()` 在被顶替时返回旧 Toast 而不是新 Toast（`widgets.py:948-952`），测试/调用方需读 `parent._toast`；API 语义可在下一轮统一。

---

## 变更记录

| 日期 | 版本 | 内容 |
|---|---|---|
| 2026-11-29 | v1 | 首版：六类过渡参数、截图交叉淡化判定、现状 P0 问题与接入点 |
