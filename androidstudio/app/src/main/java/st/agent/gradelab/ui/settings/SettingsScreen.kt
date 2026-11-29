package st.agent.gradelab.ui.settings

import android.content.Context
import android.content.Intent
import android.net.Uri
import android.widget.Toast
import androidx.activity.compose.BackHandler
import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.slideInHorizontally
import androidx.compose.animation.slideOutHorizontally
import androidx.compose.animation.togetherWith
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Image
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.systemBars
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.automirrored.filled.KeyboardArrowRight
import androidx.compose.material.icons.filled.Check
import androidx.compose.material.icons.filled.CheckCircle
import androidx.compose.material.icons.filled.Info
import androidx.compose.material.icons.filled.Lock
import androidx.compose.material.icons.filled.Menu
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material.icons.filled.Share
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.SegmentedButton
import androidx.compose.material3.SegmentedButtonDefaults
import androidx.compose.material3.SingleChoiceSegmentedButtonRow
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import st.agent.gradelab.AppGraph
import st.agent.gradelab.R
import st.agent.gradelab.data.ApiConfig
import st.agent.gradelab.data.LlmClient
import st.agent.gradelab.data.SettingsStore
import st.agent.gradelab.data.UpdateChecker
import st.agent.gradelab.lan.LanHub
import st.agent.gradelab.service.LanService
import st.agent.gradelab.ui.components.GlassIconButton
import st.agent.gradelab.ui.components.LabelValueRow
import st.agent.gradelab.ui.components.SwitchRow
import st.agent.gradelab.ui.components.pressClickable
import st.agent.gradelab.ui.theme.AppThemeState
import st.agent.gradelab.ui.theme.appIsDark

private const val ROUTE_MAIN = "main"
private const val ROUTE_API = "api"
private const val ROUTE_GRADING = "grading"
private const val ROUTE_LAN = "lan"
private const val ROUTE_THEME = "theme"
private const val ROUTE_ABOUT = "about"

@Composable
fun SettingsScreen(onOpenMenu: () -> Unit, modifier: Modifier = Modifier) {
    var route by rememberSaveable { mutableStateOf(ROUTE_MAIN) }

    BackHandler(enabled = route != ROUTE_MAIN) { route = ROUTE_MAIN }

    AnimatedContent(
        targetState = route,
        transitionSpec = {
            val entering = targetState != ROUTE_MAIN
            val direction = if (entering) 1 else -1
            (
                slideInHorizontally(tween(260)) { width -> direction * width / 8 } +
                    fadeIn(tween(220))
                ).togetherWith(
                slideOutHorizontally(tween(260)) { width -> -direction * width / 8 } +
                    fadeOut(tween(160)),
            )
        },
        label = "settings-route",
    ) { current ->
        when (current) {
            ROUTE_API -> ApiSettingsPage(onBack = { route = ROUTE_MAIN })
            ROUTE_GRADING -> GradingSettingsPage(onBack = { route = ROUTE_MAIN })
            ROUTE_LAN -> LanSettingsPage(onBack = { route = ROUTE_MAIN })
            ROUTE_THEME -> ThemeSettingsPage(onBack = { route = ROUTE_MAIN })
            ROUTE_ABOUT -> AboutPage(onBack = { route = ROUTE_MAIN })
            else -> SettingsHome(
                onOpenMenu = onOpenMenu,
                onNavigate = { route = it },
                modifier = modifier,
            )
        }
    }
}

/* ------------------------------------------------------------------ 主列表 */

@Composable
private fun SettingsHome(
    onOpenMenu: () -> Unit,
    onNavigate: (String) -> Unit,
    modifier: Modifier = Modifier,
) {
    val store = AppGraph.settings
    val providerLabel = if (store.provider() == SettingsStore.PROVIDER_CUSTOM) {
        "自定义接口"
    } else {
        "DeepSeek"
    }
    val model = store.activeConfig().model.ifBlank { "deepseek-flash" }
    val sheetOn = store.generateSheet()
    val reportOn = store.generateReports()

    Column(
        modifier = modifier
            .fillMaxSize()
            .windowInsetsPadding(WindowInsets.systemBars)
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 20.dp, vertical = 16.dp),
    ) {
        GlassIconButton(
            icon = Icons.Filled.Menu,
            contentDescription = "打开菜单",
            onClick = onOpenMenu,
        )
        Spacer(Modifier.height(14.dp))
        Text("设置", style = MaterialTheme.typography.headlineSmall)
        Text(
            "接口、批改、主题与关于",
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )

        Spacer(Modifier.height(20.dp))

        SettingsGroup {
            SettingsRow(
                icon = Icons.Filled.Lock,
                title = "API 配置",
                subtitle = "$providerLabel · $model",
                onClick = { onNavigate(ROUTE_API) },
            )
        }

        Spacer(Modifier.height(14.dp))

        SettingsGroup {
            SettingsRow(
                icon = Icons.Filled.CheckCircle,
                title = "批改设置",
                subtitle = "成绩单${if (sheetOn) "开" else "关"} · 个人报告${if (reportOn) "开" else "关"}",
                onClick = { onNavigate(ROUTE_GRADING) },
            )
        }

        Spacer(Modifier.height(14.dp))

        SettingsGroup {
            SettingsRow(
                icon = Icons.Filled.Share,
                title = "局域网批改（Beta）",
                subtitle = if (LanHub.isRunning()) {
                    "运行中 · ${LanHub.address()}"
                } else {
                    "未启用 · 手机当主机发布网页"
                },
                onClick = { onNavigate(ROUTE_LAN) },
            )
        }

        Spacer(Modifier.height(14.dp))

        SettingsGroup {
            SettingsRow(
                icon = Icons.Filled.Settings,
                title = "主题",
                subtitle = AppThemeState.label(),
                onClick = { onNavigate(ROUTE_THEME) },
            )
        }

        Spacer(Modifier.height(14.dp))

        SettingsGroup {
            SettingsRow(
                icon = Icons.Filled.Info,
                title = "关于 GradeLab",
                subtitle = "版本 ${UpdateChecker.CURRENT_VERSION}",
                onClick = { onNavigate(ROUTE_ABOUT) },
            )
        }

        Spacer(Modifier.height(28.dp))
        Text(
            "API Key 使用系统 Keystore 加密保存在本机",
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant.copy(alpha = 0.8f),
        )
    }
}

@Composable
private fun SettingsGroup(content: @Composable ColumnScope.() -> Unit) {
    val dark = appIsDark()
    Surface(
        shape = RoundedCornerShape(18.dp),
        color = MaterialTheme.colorScheme.surface.copy(alpha = if (dark) 0.62f else 0.80f),
        border = BorderStroke(
            1.dp,
            MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.55f),
        ),
        contentColor = MaterialTheme.colorScheme.onSurface,
        modifier = Modifier.fillMaxWidth(),
    ) {
        Column(content = content)
    }
}

@Composable
private fun SettingsRow(
    icon: ImageVector,
    title: String,
    subtitle: String?,
    onClick: () -> Unit,
) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .height(62.dp)
            .pressClickable(RoundedCornerShape(18.dp), onClick = onClick)
            .padding(horizontal = 16.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Icon(
            imageVector = icon,
            contentDescription = null,
            modifier = Modifier.size(22.dp),
            tint = MaterialTheme.colorScheme.primary,
        )
        Spacer(Modifier.width(14.dp))
        Column(Modifier.weight(1f)) {
            Text(title, style = MaterialTheme.typography.bodyLarge)
            if (subtitle != null) {
                Text(
                    text = subtitle,
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
            }
        }
        Icon(
            Icons.AutoMirrored.Filled.KeyboardArrowRight,
            contentDescription = null,
            tint = MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.size(20.dp),
        )
    }
}

@Composable
private fun RowDivider() {
    HorizontalDivider(
        color = MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.45f),
        modifier = Modifier.padding(start = 52.dp),
    )
}

/* ------------------------------------------------------------------ 子页面 */

@Composable
private fun DetailScaffold(
    title: String,
    onBack: () -> Unit,
    content: @Composable ColumnScope.() -> Unit,
) {
    Column(
        modifier = Modifier
            .fillMaxSize()
            .windowInsetsPadding(WindowInsets.systemBars)
            .padding(horizontal = 20.dp, vertical = 16.dp),
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            GlassIconButton(
                icon = Icons.AutoMirrored.Filled.ArrowBack,
                contentDescription = "返回",
                onClick = onBack,
            )
            Spacer(Modifier.width(14.dp))
            Text(title, style = MaterialTheme.typography.headlineSmall)
        }
        Spacer(Modifier.height(18.dp))
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .weight(1f)
                .verticalScroll(rememberScrollState()),
            verticalArrangement = Arrangement.spacedBy(14.dp),
            content = content,
        )
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun ApiSettingsPage(onBack: () -> Unit) {
    val store = AppGraph.settings
    val context = LocalContext.current
    val scope = rememberCoroutineScope()

    var provider by remember { mutableStateOf(store.provider()) }
    var baseUrl by remember { mutableStateOf("") }
    var model by remember { mutableStateOf("") }
    var apiKey by remember { mutableStateOf("") }
    var testing by remember { mutableStateOf(false) }
    var status by remember { mutableStateOf<String?>(null) }
    var statusIsError by remember { mutableStateOf(false) }

    LaunchedEffect(provider) {
        val config = store.config(provider)
        baseUrl = config.baseUrl
        model = config.model
        apiKey = config.apiKey
    }

    fun persist() {
        store.saveConfig(provider, ApiConfig(baseUrl, model, apiKey))
        store.setProvider(provider)
    }

    fun testConnection() {
        testing = true
        status = null
        scope.launch {
            val config = ApiConfig(baseUrl.trim(), model.trim(), apiKey.trim())
            val result = withContext(Dispatchers.IO) {
                runCatching {
                    LlmClient.complete(
                        config = config,
                        system = "你是连通性测试助手。",
                        user = "只回复两个字：正常",
                        jsonMode = false,
                    )
                }
            }
            testing = false
            result.onSuccess {
                status = "连接成功：${it.trim().take(40)}"
                statusIsError = false
            }.onFailure {
                status = it.message ?: "连接失败"
                statusIsError = true
            }
        }
    }

    DetailScaffold(title = "API 配置", onBack = onBack) {
        SettingsGroup {
            Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                SingleChoiceSegmentedButtonRow(modifier = Modifier.fillMaxWidth()) {
                    SegmentedButton(
                        selected = provider == SettingsStore.PROVIDER_DEEPSEEK,
                        onClick = {
                            if (provider != SettingsStore.PROVIDER_DEEPSEEK) {
                                persist()
                                provider = SettingsStore.PROVIDER_DEEPSEEK
                                store.setProvider(provider)
                                status = null
                            }
                        },
                        shape = SegmentedButtonDefaults.itemShape(index = 0, count = 2),
                    ) {
                        Text("DeepSeek")
                    }
                    SegmentedButton(
                        selected = provider == SettingsStore.PROVIDER_CUSTOM,
                        onClick = {
                            if (provider != SettingsStore.PROVIDER_CUSTOM) {
                                persist()
                                provider = SettingsStore.PROVIDER_CUSTOM
                                store.setProvider(provider)
                                status = null
                            }
                        },
                        shape = SegmentedButtonDefaults.itemShape(index = 1, count = 2),
                    ) {
                        Text("自定义接口")
                    }
                }

                OutlinedTextField(
                    value = baseUrl,
                    onValueChange = { baseUrl = it },
                    modifier = Modifier.fillMaxWidth(),
                    label = { Text("接口地址") },
                    singleLine = true,
                    shape = RoundedCornerShape(14.dp),
                    placeholder = { Text("https://api.deepseek.com") },
                )
                OutlinedTextField(
                    value = model,
                    onValueChange = { model = it },
                    modifier = Modifier.fillMaxWidth(),
                    label = { Text("模型名称") },
                    singleLine = true,
                    shape = RoundedCornerShape(14.dp),
                    placeholder = { Text("deepseek-flash") },
                )
                OutlinedTextField(
                    value = apiKey,
                    onValueChange = { apiKey = it },
                    modifier = Modifier.fillMaxWidth(),
                    label = { Text("API Key") },
                    singleLine = true,
                    shape = RoundedCornerShape(14.dp),
                    visualTransformation = PasswordVisualTransformation(),
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password),
                    placeholder = { Text("sk-...") },
                )

                Row(verticalAlignment = Alignment.CenterVertically) {
                    Button(
                        onClick = {
                            persist()
                            status = "已保存"
                            statusIsError = false
                            Toast.makeText(context, "已保存", Toast.LENGTH_SHORT).show()
                        },
                        shape = RoundedCornerShape(14.dp),
                        modifier = Modifier.height(46.dp),
                    ) {
                        Text("保存")
                    }
                    Spacer(Modifier.width(10.dp))
                    OutlinedButton(
                        onClick = { testConnection() },
                        enabled = !testing,
                        shape = RoundedCornerShape(14.dp),
                        modifier = Modifier.height(46.dp),
                    ) {
                        if (testing) {
                            CircularProgressIndicator(
                                modifier = Modifier.size(16.dp),
                                strokeWidth = 2.dp,
                            )
                            Spacer(Modifier.width(8.dp))
                        }
                        Text("测试连接")
                    }
                }

                if (status != null) {
                    Text(
                        text = status.orEmpty(),
                        style = MaterialTheme.typography.bodySmall,
                        color = if (statusIsError) {
                            MaterialTheme.colorScheme.error
                        } else {
                            MaterialTheme.colorScheme.primary
                        },
                    )
                }
            }
        }

        Text(
            "DeepSeek 默认地址 https://api.deepseek.com，程序会自动兼容带 / 不带 /v1 的路径。",
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
    }
}

@Composable
private fun GradingSettingsPage(onBack: () -> Unit) {
    val store = AppGraph.settings
    var sheetOn by remember { mutableStateOf(store.generateSheet()) }
    var reportOn by remember { mutableStateOf(store.generateReports()) }

    DetailScaffold(title = "批改设置", onBack = onBack) {
        SettingsGroup {
            Column(Modifier.padding(horizontal = 16.dp, vertical = 12.dp)) {
                SwitchRow(
                    title = "生成成绩单",
                    description = "批改完成后可导出全班成绩 CSV",
                    checked = sheetOn,
                    onCheckedChange = {
                        sheetOn = it
                        store.setGenerateSheet(it)
                    },
                )
                RowDivider()
                SwitchRow(
                    title = "生成个人批改报告",
                    description = "为每位学生导出一张 PNG 批改报告",
                    checked = reportOn,
                    onCheckedChange = {
                        reportOn = it
                        store.setGenerateReports(it)
                    },
                )
            }
        }

        Text(
            "关闭后，批改完成弹窗里对应的导出按钮会隐藏。",
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun LanSettingsPage(onBack: () -> Unit) {
    val store = AppGraph.settings
    val context = LocalContext.current

    var tick by remember { mutableStateOf(0) }
    LaunchedEffect(Unit) {
        while (true) {
            kotlinx.coroutines.delay(1200)
            tick += 1
        }
    }

    var enabled by remember { mutableStateOf(store.lanEnabled()) }
    var portText by remember { mutableStateOf(store.lanPort().toString()) }
    var shareKey by remember { mutableStateOf(store.lanShareKey()) }
    var gateOn by remember { mutableStateOf(store.lanGate()) }
    var gateMode by remember { mutableStateOf(store.lanGateMode()) }
    var gateCode by remember { mutableStateOf(store.lanGateCode()) }
    var gateInterval by remember { mutableStateOf(store.lanGateInterval().toString()) }
    var status by remember { mutableStateOf<String?>(null) }

    val running = remember(tick) { LanHub.isRunning() }
    val address = remember(tick) { LanHub.address() }
    val currentCode = remember(tick) { LanHub.gateCode() }

    fun copyText(text: String, label: String) {
        if (text.isBlank()) return
        val clipboard = context.getSystemService(android.content.ClipboardManager::class.java)
        clipboard?.setPrimaryClip(android.content.ClipData.newPlainText(label, text))
        status = "已复制$label"
    }

    fun saveAndRestart() {
        val port = portText.toIntOrNull()
        if (port == null || port !in 1024..65535) {
            status = "端口需在 1024~65535 之间"
            return
        }
        val interval = gateInterval.toIntOrNull()
        if (interval == null || interval !in 10..9999) {
            status = "轮换间隔需在 10~9999 秒之间"
            return
        }
        store.setLanPort(port)
        store.setLanShareKey(shareKey)
        store.setLanGate(gateOn)
        store.setLanGateMode(gateMode)
        store.setLanGateCode(gateCode.trim())
        store.setLanGateInterval(interval)
        if (enabled) {
            LanService.stop(context)
            LanService.start(context)
            status = "已保存并重启服务"
        } else {
            status = "已保存"
        }
    }

    fun toggleEnabled(value: Boolean) {
        enabled = value
        store.setLanEnabled(value)
        if (value) {
            LanService.start(context)
            status = "正在启动…"
        } else {
            LanService.stop(context)
            status = "已关闭"
        }
    }

    DetailScaffold(title = "局域网批改", onBack = onBack) {
        SettingsGroup {
            Column(Modifier.padding(horizontal = 16.dp, vertical = 8.dp)) {
                SwitchRow(
                    title = "启用局域网批改（Beta）",
                    description = "手机当主机发布网页，同一 Wi-Fi 下用浏览器访问",
                    checked = enabled,
                    onCheckedChange = { toggleEnabled(it) },
                )
                RowDivider()
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(vertical = 10.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Column(Modifier.weight(1f)) {
                        Text("端口", style = MaterialTheme.typography.bodyLarge)
                        Text(
                            "默认 8765，被占用时换一个",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                    OutlinedTextField(
                        value = portText,
                        onValueChange = { value ->
                            portText = value.filter { it.isDigit() }.take(5)
                        },
                        singleLine = true,
                        modifier = Modifier.width(110.dp),
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                    )
                }
                RowDivider()
                SwitchRow(
                    title = "允许访客复用本机 API Key",
                    description = "只在服务端使用，不下发浏览器",
                    checked = shareKey,
                    onCheckedChange = { shareKey = it },
                )
            }
        }

        SettingsGroup {
            Column(Modifier.padding(horizontal = 16.dp, vertical = 8.dp)) {
                SwitchRow(
                    title = "启用访问口令",
                    description = "通过后才能登录 / 注册",
                    checked = gateOn,
                    onCheckedChange = { gateOn = it },
                )
                RowDivider()
                Column(Modifier.padding(vertical = 12.dp)) {
                    Text("口令方式", style = MaterialTheme.typography.bodyLarge)
                    Spacer(Modifier.height(8.dp))
                    SingleChoiceSegmentedButtonRow(modifier = Modifier.fillMaxWidth()) {
                        SegmentedButton(
                            selected = gateMode == "dynamic",
                            onClick = { gateMode = "dynamic" },
                            shape = SegmentedButtonDefaults.itemShape(index = 0, count = 2),
                        ) { Text("动态") }
                        SegmentedButton(
                            selected = gateMode == "static",
                            onClick = { gateMode = "static" },
                            shape = SegmentedButtonDefaults.itemShape(index = 1, count = 2),
                        ) { Text("静态") }
                    }
                    Text(
                        if (gateMode == "dynamic") {
                            "按下方间隔自动变化，每次 6 位口令"
                        } else {
                            "固定口令，留空时会临时改用动态口令"
                        },
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier.padding(top = 6.dp),
                    )
                    if (gateOn && gateMode == "static") {
                        Spacer(Modifier.height(10.dp))
                        OutlinedTextField(
                            value = gateCode,
                            onValueChange = { gateCode = it.take(32) },
                            label = { Text("静态口令") },
                            singleLine = true,
                            modifier = Modifier.fillMaxWidth(),
                            placeholder = { Text("例如 gradelab2026") },
                        )
                    }
                    Spacer(Modifier.height(10.dp))
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Column(Modifier.weight(1f)) {
                            Text("轮换间隔", style = MaterialTheme.typography.bodyLarge)
                            Text(
                                "动态口令每隔多少秒变化（10~9999）",
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                        }
                        OutlinedTextField(
                            value = gateInterval,
                            onValueChange = { value ->
                                gateInterval = value.filter { it.isDigit() }.take(4)
                            },
                            singleLine = true,
                            modifier = Modifier.width(108.dp),
                            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                        )
                    }
                }
            }
        }

        SettingsGroup {
            Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                LabelValueRow(
                    "访问地址",
                    address.ifBlank { if (enabled) "正在启动…" else "未启用" },
                )
                RowDivider()
                LabelValueRow(
                    "当前口令",
                    when {
                        !gateOn -> "未启用"
                        currentCode.isNotBlank() && gateMode == "dynamic" -> {
                            val interval = store.lanGateInterval().coerceIn(10, 9999)
                            val remaining = interval -
                                ((System.currentTimeMillis() / 1000) % interval).toInt()
                            "$currentCode（${remaining}s 后变化）"
                        }

                        currentCode.isNotBlank() -> currentCode
                        else -> "开启后生成"
                    },
                )
                Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    OutlinedButton(
                        onClick = { copyText(address, "访问地址") },
                        enabled = address.isNotBlank(),
                        shape = RoundedCornerShape(12.dp),
                    ) { Text("复制地址") }
                    OutlinedButton(
                        onClick = { copyText(currentCode, "口令") },
                        enabled = currentCode.isNotBlank(),
                        shape = RoundedCornerShape(12.dp),
                    ) { Text("复制口令") }
                }
                Text(
                    if (running) "运行中 · 关闭应用或手机休眠过久后服务会停止"
                    else "未运行",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }

        Button(
            onClick = { saveAndRestart() },
            shape = RoundedCornerShape(14.dp),
            modifier = Modifier
                .fillMaxWidth()
                .height(48.dp),
        ) { Text("保存并重启服务") }

        if (status != null) {
            Text(
                status.orEmpty(),
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.primary,
            )
        }

        Text(
            "Beta 功能：网页是 HTTP 且没有证书，仅建议在可信局域网内开启；账号与批改数据按用户隔离保存在本机。",
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
    }
}

@Composable
private fun ThemeSettingsPage(onBack: () -> Unit) {
    val store = AppGraph.settings
    val current = AppThemeState.mode
    val options = listOf(
        "system" to ("跟随系统" to "跟随手机的深色模式设置"),
        "light" to ("浅色" to "始终使用浅色界面"),
        "dark" to ("深色" to "始终使用深色界面"),
    )

    DetailScaffold(title = "主题", onBack = onBack) {
        SettingsGroup {
            options.forEachIndexed { index, (value, labels) ->
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .height(62.dp)
                        .pressClickable(RoundedCornerShape(12.dp)) {
                            AppThemeState.set(store, value)
                        }
                        .padding(horizontal = 16.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Column(Modifier.weight(1f)) {
                        Text(labels.first, style = MaterialTheme.typography.bodyLarge)
                        Text(
                            labels.second,
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                    if (current == value) {
                        Icon(
                            Icons.Filled.Check,
                            contentDescription = null,
                            tint = MaterialTheme.colorScheme.primary,
                        )
                    }
                }
                if (index != options.lastIndex) RowDivider()
            }
        }

        Text(
            "切换后立即生效，背景与卡片会一起切换。",
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
    }
}

@Composable
private fun AboutPage(onBack: () -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var checking by remember { mutableStateOf(false) }
    var resultTitle by remember { mutableStateOf("") }
    var resultMessage by remember { mutableStateOf("") }
    var resultUrl by remember { mutableStateOf(UpdateChecker.RELEASES_URL) }
    var showResult by remember { mutableStateOf(false) }

    DetailScaffold(title = "关于", onBack = onBack) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .padding(top = 8.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            Image(
                painter = painterResource(R.drawable.ic_gradelab),
                contentDescription = "GradeLab 图标",
                modifier = Modifier
                    .size(96.dp)
                    .clip(CircleShape)
                    .border(
                        1.dp,
                        MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.6f),
                        CircleShape,
                    ),
                contentScale = ContentScale.Crop,
            )
            Spacer(Modifier.height(12.dp))
            Text("GradeLab", style = MaterialTheme.typography.titleMedium)
            Text(
                "批量批改",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }

        Spacer(Modifier.height(4.dp))

        SettingsGroup {
            Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                LabelValueRow("应用", "GradeLab")
                RowDivider()
                LabelValueRow("版本", UpdateChecker.CURRENT_VERSION)
                RowDivider()
                LabelValueRow("包名", "st.agent.gradelab")
                RowDivider()
                LabelValueRow("批改模式", "工程 / 教学")
                RowDivider()
                LabelValueRow("数据", "仅保存在本机")
            }
        }

        Spacer(Modifier.height(14.dp))

        SettingsGroup {
            LinkRow("GitHub 仓库", UpdateChecker.REPO_URL) {
                openInBrowser(context, UpdateChecker.REPO_URL)
            }
            RowDivider()
            LinkRow("查看 Release", "最新版本与更新日志") {
                openInBrowser(context, UpdateChecker.RELEASES_URL)
            }
            RowDivider()
            LinkRow(
                title = if (checking) "正在检查更新…" else "检查更新",
                subtitle = "当前版本 ${UpdateChecker.CURRENT_VERSION}",
            ) {
                if (checking) return@LinkRow
                checking = true
                scope.launch {
                    val outcome = withContext(Dispatchers.IO) {
                        runCatching { UpdateChecker.fetchLatest() }
                    }
                    checking = false
                    outcome.fold(
                        onSuccess = { info ->
                            val newer = UpdateChecker.isNewer(
                                info.tagName,
                                UpdateChecker.CURRENT_VERSION,
                            )
                            resultTitle = if (newer) {
                                "发现新版本 ${info.tagName}"
                            } else {
                                "已是最新版本"
                            }
                            resultMessage = if (newer) {
                                "当前版本 ${UpdateChecker.CURRENT_VERSION}，GitHub 已发布 ${info.tagName}。"
                            } else {
                                "当前版本 ${UpdateChecker.CURRENT_VERSION}，GitHub 最新 Release " +
                                    info.tagName.ifBlank { "未知" } + "。"
                            }
                            resultUrl = info.htmlUrl.ifBlank { UpdateChecker.RELEASES_URL }
                            showResult = true
                        },
                        onFailure = { exc ->
                            resultTitle = "检查更新失败"
                            resultMessage = exc.message ?: "网络请求失败"
                            resultUrl = UpdateChecker.RELEASES_URL
                            showResult = true
                        },
                    )
                }
            }
        }

        Text(
            "GradeLab 用大模型批量批改学生提交，生成个人报告、成绩单与全班总成绩。",
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )

        if (showResult) {
            AlertDialog(
                onDismissRequest = { showResult = false },
                title = { Text(resultTitle) },
                text = { Text(resultMessage) },
                confirmButton = {
                    TextButton(onClick = {
                        showResult = false
                        openInBrowser(context, resultUrl)
                    }) {
                        Text("打开 Release")
                    }
                },
                dismissButton = {
                    TextButton(onClick = { showResult = false }) {
                        Text("关闭")
                    }
                },
            )
        }
    }
}

@Composable
private fun LinkRow(title: String, subtitle: String?, onClick: () -> Unit) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .height(58.dp)
            .pressClickable(RoundedCornerShape(18.dp), onClick = onClick)
            .padding(horizontal = 16.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(Modifier.weight(1f)) {
            Text(title, style = MaterialTheme.typography.bodyLarge)
            if (subtitle != null) {
                Text(
                    text = subtitle,
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
            }
        }
        Icon(
            imageVector = Icons.AutoMirrored.Filled.KeyboardArrowRight,
            contentDescription = null,
            tint = MaterialTheme.colorScheme.onSurfaceVariant,
        )
    }
}

private fun openInBrowser(context: Context, url: String) {
    runCatching {
        context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)))
    }.onFailure {
        Toast.makeText(context, "无法打开链接", Toast.LENGTH_SHORT).show()
    }
}
