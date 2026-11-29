package st.agent.gradelab.ui.home

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.widget.Toast
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.ime
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.systemBars
import androidx.compose.foundation.layout.union
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Check
import androidx.compose.material.icons.filled.Menu
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.Stable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.Saver
import androidx.compose.runtime.saveable.listSaver
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.ContextCompat
import androidx.core.net.toUri
import androidx.documentfile.provider.DocumentFile
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import st.agent.gradelab.AppGraph
import st.agent.gradelab.data.GradeTemplate
import st.agent.gradelab.data.TemplatePreviewRenderer
import st.agent.gradelab.domain.StudentResult
import st.agent.gradelab.service.GradingService
import st.agent.gradelab.service.GradingState
import st.agent.gradelab.service.GradingStateHolder
import st.agent.gradelab.ui.components.GlassIconButton
import st.agent.gradelab.ui.components.ModePill
import st.agent.gradelab.ui.components.pressClickable
import st.agent.gradelab.ui.theme.appIsDark
import st.agent.gradelab.util.CsvExporter
import st.agent.gradelab.util.HtmlReportRenderer
import st.agent.gradelab.util.ReportRenderer

private val MATERIAL_MIME = arrayOf(
    "text/plain",
    "text/markdown",
    "text/csv",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
)

private val TEMPLATE_MIME = arrayOf(
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/vnd.ms-excel",
    "text/csv",
    "text/comma-separated-values",
)

private val RULE_MIME = MATERIAL_MIME

/** 跨页面保留的工作台状态（切到设置再回来不会丢）。 */
@Stable
class HomeUiState {
    var workspaceName by mutableStateOf<String?>(null)
    var workspaceUri by mutableStateOf<String?>(null)
    var rosterName by mutableStateOf<String?>(null)
    var examName by mutableStateOf<String?>(null)
    var examUri by mutableStateOf<String?>(null)
    var answerName by mutableStateOf<String?>(null)
    var answerUri by mutableStateOf<String?>(null)
    var templateName by mutableStateOf<String?>(null)
    var templateUri by mutableStateOf<String?>(null)
    var ruleName by mutableStateOf<String?>(null)
    var ruleUri by mutableStateOf<String?>(null)
    var prompt by mutableStateOf("")

    fun reset() {
        workspaceName = null
        workspaceUri = null
        rosterName = null
        examName = null
        examUri = null
        answerName = null
        answerUri = null
        templateName = null
        templateUri = null
        ruleName = null
        ruleUri = null
        prompt = ""
    }

    companion object {
        val Saver: Saver<HomeUiState, Any> = listSaver<HomeUiState, String>(
            save = {
                listOf(
                    it.workspaceName.orEmpty(),
                    it.workspaceUri.orEmpty(),
                    it.rosterName.orEmpty(),
                    it.examName.orEmpty(),
                    it.examUri.orEmpty(),
                    it.answerName.orEmpty(),
                    it.answerUri.orEmpty(),
                    it.templateName.orEmpty(),
                    it.templateUri.orEmpty(),
                    it.ruleName.orEmpty(),
                    it.ruleUri.orEmpty(),
                    it.prompt,
                )
            },
            restore = { values ->
                HomeUiState().apply {
                    workspaceName = values[0].ifBlank { null }
                    workspaceUri = values[1].ifBlank { null }
                    rosterName = values[2].ifBlank { null }
                    examName = values[3].ifBlank { null }
                    examUri = values[4].ifBlank { null }
                    answerName = values[5].ifBlank { null }
                    answerUri = values[6].ifBlank { null }
                    templateName = values[7].ifBlank { null }
                    templateUri = values[8].ifBlank { null }
                    ruleName = values[9].ifBlank { null }
                    ruleUri = values[10].ifBlank { null }
                    prompt = values[11]
                }
            },
        )
    }
}

/**
 * 工作台：参考聊天式首页。
 * 顶部左上角菜单 → PC 样式侧栏；底部输入面板内嵌工作区 / 名单选择。
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun HomeScreen(
    teaching: Boolean,
    state: HomeUiState,
    onTeachingChange: (Boolean) -> Unit,
    onOpenMenu: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var showResult by remember { mutableStateOf(false) }
    var pendingStart by remember { mutableStateOf<(() -> Unit)?>(null) }

    val workspacePicker = rememberLauncherForActivityResult(
        ActivityResultContracts.OpenDocumentTree(),
    ) { uri: Uri? ->
        if (uri != null) {
            runCatching {
                context.contentResolver.takePersistableUriPermission(
                    uri,
                    Intent.FLAG_GRANT_READ_URI_PERMISSION or
                        Intent.FLAG_GRANT_WRITE_URI_PERMISSION,
                )
            }
            state.workspaceName = DocumentFile.fromTreeUri(context, uri)?.name ?: "已选择目录"
            state.workspaceUri = uri.toString()
        }
    }

    val rosterPicker = rememberLauncherForActivityResult(
        ActivityResultContracts.OpenDocument(),
    ) { uri: Uri? ->
        if (uri != null) {
            runCatching {
                context.contentResolver.takePersistableUriPermission(
                    uri,
                    Intent.FLAG_GRANT_READ_URI_PERMISSION,
                )
            }
            state.rosterName = DocumentFile.fromSingleUri(context, uri)?.name ?: "已导入名单"
        }
    }

    val examPicker = rememberLauncherForActivityResult(
        ActivityResultContracts.OpenDocument(),
    ) { uri: Uri? ->
        if (uri != null) {
            runCatching {
                context.contentResolver.takePersistableUriPermission(
                    uri,
                    Intent.FLAG_GRANT_READ_URI_PERMISSION,
                )
            }
            state.examName = DocumentFile.fromSingleUri(context, uri)?.name ?: "已选择考卷"
            state.examUri = uri.toString()
        }
    }

    val answerPicker = rememberLauncherForActivityResult(
        ActivityResultContracts.OpenDocument(),
    ) { uri: Uri? ->
        if (uri != null) {
            runCatching {
                context.contentResolver.takePersistableUriPermission(
                    uri,
                    Intent.FLAG_GRANT_READ_URI_PERMISSION,
                )
            }
            state.answerName = DocumentFile.fromSingleUri(context, uri)?.name ?: "已选择参考答案"
            state.answerUri = uri.toString()
        }
    }

    val rulePicker = rememberLauncherForActivityResult(
        ActivityResultContracts.OpenDocument(),
    ) { uri: Uri? ->
        if (uri != null) {
            runCatching {
                context.contentResolver.takePersistableUriPermission(
                    uri,
                    Intent.FLAG_GRANT_READ_URI_PERMISSION,
                )
            }
            state.ruleName = DocumentFile.fromSingleUri(context, uri)?.name ?: "已选择规则"
            state.ruleUri = uri.toString()
        }
    }

    val notificationPermission = rememberLauncherForActivityResult(
        ActivityResultContracts.RequestPermission(),
    ) {
        pendingStart?.invoke()
        pendingStart = null
    }

    val templateStore = AppGraph.templates
    var templates by remember { mutableStateOf(templateStore.list()) }
    var showTemplates by remember { mutableStateOf(false) }
    var selectedTemplateId by remember { mutableStateOf(AppGraph.settings.gradeTemplateId()) }
    val selectedTemplate = remember(selectedTemplateId, templates) {
        templates.firstOrNull { it.id == selectedTemplateId }
            ?: templateStore.load(selectedTemplateId)
    }
    var pendingHtml by remember { mutableStateOf<String?>(null) }
    var htmlNameDialog by remember { mutableStateOf(false) }
    var htmlName by remember { mutableStateOf("") }

    fun selectTemplate(id: String) {
        selectedTemplateId = id
        AppGraph.settings.setGradeTemplateId(id)
    }

    val templateImporter = rememberLauncherForActivityResult(
        ActivityResultContracts.OpenDocument(),
    ) { uri: Uri? ->
        if (uri != null) {
            runCatching {
                val name = context.contentResolver
                    .query(uri, arrayOf(android.provider.OpenableColumns.DISPLAY_NAME), null, null, null)
                    ?.use { cursor -> if (cursor.moveToFirst()) cursor.getString(0) else null }
                    ?: "模板"
                val text = context.contentResolver.openInputStream(uri)
                    ?.bufferedReader()?.use { it.readText() }.orEmpty()
                if (text.isBlank()) {
                    Toast.makeText(context, "文件是空的", Toast.LENGTH_SHORT).show()
                } else if (name.lowercase().endsWith(".html") || name.lowercase().endsWith(".htm")) {
                    pendingHtml = text
                    htmlName = templateStore.uniqueName("未命名")
                    htmlNameDialog = true
                } else {
                    val saved = templateStore.importJson(text)
                    templates = templateStore.list()
                    selectTemplate(saved.id)
                    Toast.makeText(context, "已导入：${saved.name}", Toast.LENGTH_SHORT).show()
                }
            }.onFailure {
                Toast.makeText(context, it.message ?: "导入失败", Toast.LENGTH_SHORT).show()
            }
        }
    }

    val gradState by GradingStateHolder.state.collectAsState()

    LaunchedEffect(gradState) {
        if (gradState is GradingState.Finished) showResult = true
    }

    val startGrading: () -> Unit = {
        val uri = state.workspaceUri?.toUri()
        when {
            uri == null -> {
                Toast.makeText(context, "请先选择工作区", Toast.LENGTH_SHORT).show()
            }

            state.prompt.isBlank() -> {
                Toast.makeText(context, "请输入批改要求", Toast.LENGTH_SHORT).show()
            }

            else -> {
                val begin: () -> Unit = {
                    GradingService.start(
                        context = context,
                        tree = uri,
                        prompt = state.prompt,
                        teaching = teaching,
                        exam = state.examUri?.toUri(),
                        answer = state.answerUri?.toUri(),
                        rule = state.ruleUri?.toUri(),
                        templatePrompt = if (AppGraph.settings.generateReports()) {
                            selectedTemplate?.prompt.orEmpty()
                        } else {
                            ""
                        },
                    )
                }
                val needsPermission =
                    Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU &&
                        ContextCompat.checkSelfPermission(
                            context,
                            Manifest.permission.POST_NOTIFICATIONS,
                        ) != PackageManager.PERMISSION_GRANTED
                if (needsPermission) {
                    pendingStart = begin
                    notificationPermission.launch(Manifest.permission.POST_NOTIFICATIONS)
                } else {
                    begin()
                }
            }
        }
    }

    Column(
        modifier = modifier
            .fillMaxSize()
            .windowInsetsPadding(WindowInsets.systemBars.union(WindowInsets.ime)),
    ) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(start = 16.dp, end = 16.dp, top = 10.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            GlassIconButton(
                icon = Icons.Filled.Menu,
                contentDescription = "打开菜单",
                onClick = onOpenMenu,
            )
        }

        Column(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 24.dp)
                .padding(top = 20.dp),
        ) {
            Text(
                text = "Hey，老师",
                style = MaterialTheme.typography.displaySmall,
                color = MaterialTheme.colorScheme.onBackground,
            )
            Spacer(Modifier.height(6.dp))
            Text(
                text = "批量批改，\n从这里开始",
                style = MaterialTheme.typography.displaySmall.copy(
                    fontSize = 34.sp,
                    lineHeight = 44.sp,
                ),
                color = MaterialTheme.colorScheme.onBackground,
            )
            Spacer(Modifier.height(12.dp))
            Text(
                text = "选好工作区与名单，写下要求，剩下的交给模型",
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            Spacer(Modifier.height(22.dp))
            ModePill(
                teaching = teaching,
                onModeChange = onTeachingChange,
                modifier = Modifier
                    .width(240.dp)
                    .align(Alignment.CenterHorizontally),
            )
        }

        Spacer(Modifier.weight(1f))

        ComposerPanel(
            prompt = state.prompt,
            onPromptChange = { state.prompt = it },
            workspaceName = state.workspaceName,
            rosterName = state.rosterName,
            templateName = selectedTemplate?.name,
            ruleName = state.ruleName,
            examName = state.examName,
            answerName = state.answerName,
            onPickWorkspace = { workspacePicker.launch(null) },
            onPickRoster = {
                rosterPicker.launch(
                    arrayOf(
                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        "application/vnd.ms-excel",
                        "text/csv",
                        "text/comma-separated-values",
                    ),
                )
            },
            onPickTemplate = {
                templates = templateStore.list()
                showTemplates = true
            },
            onPickRule = { rulePicker.launch(RULE_MIME) },
            onPickExam = { examPicker.launch(MATERIAL_MIME) },
            onPickAnswer = { answerPicker.launch(MATERIAL_MIME) },
            teaching = teaching,
            onSend = startGrading,
        )
    }

    (gradState as? GradingState.Running)?.let { running ->
        AlertDialog(
            onDismissRequest = {},
            title = { Text("正在批改") },
            text = {
                Column {
                    LinearProgressIndicator(
                        progress = {
                            if (running.total > 0) {
                                running.done.toFloat() / running.total
                            } else {
                                0f
                            }
                        },
                        modifier = Modifier.fillMaxWidth(),
                    )
                    Spacer(Modifier.height(10.dp))
                    Text(
                        text = "${running.done}/${running.total} · ${running.current}",
                        style = MaterialTheme.typography.bodySmall,
                        maxLines = 2,
                        overflow = TextOverflow.Ellipsis,
                    )
                }
            },
            confirmButton = {
                TextButton(onClick = { GradingService.cancel(context) }) {
                    Text("取消")
                }
            },
        )
    }

    (gradState as? GradingState.Failed)?.let { failed ->
        AlertDialog(
            onDismissRequest = { GradingStateHolder.state.value = GradingState.Idle },
            title = { Text("批改失败") },
            text = { Text(failed.message) },
            confirmButton = {
                TextButton(
                    onClick = { GradingStateHolder.state.value = GradingState.Idle },
                ) {
                    Text("知道了")
                }
            },
        )
    }

    if (showResult) {
        (gradState as? GradingState.Finished)?.let { finished ->
            ResultSheet(
                results = finished.results,
                template = selectedTemplate,
                onDismiss = {
                    showResult = false
                    GradingStateHolder.state.value = GradingState.Idle
                },
                onExportCsv = { CsvExporter.share(context, finished.results) },
            )
        }
    }

    if (showTemplates) {
        ModalBottomSheet(
            onDismissRequest = { showTemplates = false },
            sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true),
        ) {
            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(horizontal = 20.dp)
                    .padding(bottom = 26.dp),
            ) {
                Text("报告单模板", style = MaterialTheme.typography.titleLarge)
                Text(
                    "只影响 PNG 报告单的版式与评语，不改变成绩单与评分标准",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                Spacer(Modifier.height(12.dp))
                LazyColumn(
                    modifier = Modifier
                        .fillMaxWidth()
                        .heightIn(max = 380.dp),
                ) {
                    item {
                        TemplateChoiceRow(
                            title = "系统默认模板",
                            subtitle = "使用内置报告单版式与通用评语",
                            selected = selectedTemplateId.isBlank(),
                            onClick = {
                                selectTemplate("")
                                showTemplates = false
                            },
                        )
                    }
                    items(templates) { template ->
                        TemplateChoiceRow(
                            title = template.name,
                            subtitle = template.modeLabel + if (template.isHtml) " · HTML" else "",
                            selected = template.id == selectedTemplateId,
                            onClick = {
                                selectTemplate(template.id)
                                showTemplates = false
                            },
                        )
                    }
                }
                Spacer(Modifier.height(12.dp))
                OutlinedButton(
                    onClick = {
                        templateImporter.launch(
                            arrayOf("application/json", "text/html", "text/plain"),
                        )
                    },
                    shape = RoundedCornerShape(14.dp),
                    modifier = Modifier
                        .fillMaxWidth()
                        .height(48.dp),
                ) { Text("导入模板") }
            }
        }
    }

    if (htmlNameDialog) {
        AlertDialog(
            onDismissRequest = { htmlNameDialog = false; pendingHtml = null },
            title = { Text("命名模板") },
            text = {
                Column {
                    Text("给这个 HTML 模板起个名字（留空用默认名）")
                    Spacer(Modifier.height(10.dp))
                    OutlinedTextField(
                        value = htmlName,
                        onValueChange = { htmlName = it },
                        singleLine = true,
                        modifier = Modifier.fillMaxWidth(),
                    )
                }
            },
            confirmButton = {
                TextButton(
                    onClick = {
                        val html = pendingHtml
                        htmlNameDialog = false
                        pendingHtml = null
                        if (!html.isNullOrBlank()) {
                            val saved = templateStore.importHtml(htmlName, html)
                            templates = templateStore.list()
                            selectTemplate(saved.id)
                            Toast.makeText(context, "已导入：${saved.name}", Toast.LENGTH_SHORT).show()
                            scope.launch {
                                val bitmap = TemplatePreviewRenderer.render(context, html)
                                if (bitmap != null) {
                                    templateStore.save(saved.json, bitmap)
                                    templates = templateStore.list()
                                }
                            }
                        }
                    },
                ) { Text("导入") }
            },
            dismissButton = {
                TextButton(onClick = { htmlNameDialog = false; pendingHtml = null }) {
                    Text("取消")
                }
            },
        )
    }
}

@Composable
private fun TemplateChoiceRow(
    title: String,
    subtitle: String,
    selected: Boolean,
    onClick: () -> Unit,
) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(12.dp))
            .pressClickable(RoundedCornerShape(12.dp), onClick = onClick)
            .padding(horizontal = 10.dp, vertical = 12.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(Modifier.weight(1f)) {
            Text(title, style = MaterialTheme.typography.bodyLarge, maxLines = 1, overflow = TextOverflow.Ellipsis)
            Text(
                subtitle,
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
        if (selected) {
            Icon(
                Icons.Filled.Check,
                contentDescription = null,
                tint = MaterialTheme.colorScheme.primary,
            )
        }
    }
}

@Composable
private fun ComposerPanel(
    prompt: String,
    onPromptChange: (String) -> Unit,
    workspaceName: String?,
    rosterName: String?,
    templateName: String?,
    ruleName: String?,
    examName: String?,
    answerName: String?,
    onPickWorkspace: () -> Unit,
    onPickRoster: () -> Unit,
    onPickTemplate: () -> Unit,
    onPickRule: () -> Unit,
    onPickExam: () -> Unit,
    onPickAnswer: () -> Unit,
    teaching: Boolean,
    onSend: () -> Unit,
) {
    val dark = appIsDark()
    // 直接用透明玻璃白，避免 Material Surface 的色调叠加把卡片染成米色
    val glassColor = if (dark) Color(0xFF1D2128).copy(alpha = 0.55f) else Color.White.copy(alpha = 0.62f)
    val glassBorder = if (dark) {
        Color.White.copy(alpha = 0.10f)
    } else {
        Color.White.copy(alpha = 0.85f)
    }
    val cardShape = RoundedCornerShape(26.dp)

    Column(
        modifier = Modifier
            .fillMaxWidth()
            .padding(start = 14.dp, end = 14.dp, top = 8.dp, bottom = 10.dp),
    ) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .horizontalScroll(rememberScrollState())
                .padding(horizontal = 4.dp),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            OptionChip(
                text = "报告单模板：${templateName ?: "系统默认"}",
                active = templateName != null,
                onClick = onPickTemplate,
            )
            OptionChip(
                text = "规则：${ruleName ?: "未选"}",
                active = ruleName != null,
                onClick = onPickRule,
            )
            if (teaching) {
                OptionChip(
                    text = "考卷：${examName ?: "未选"}",
                    active = examName != null,
                    onClick = onPickExam,
                )
                OptionChip(
                    text = "参考答案：${answerName ?: "未选"}",
                    active = answerName != null,
                    onClick = onPickAnswer,
                )
            }
        }

        Spacer(Modifier.height(10.dp))

        Column(
            modifier = Modifier
                .fillMaxWidth()
                .clip(cardShape)
                .background(glassColor)
                .border(1.dp, glassBorder, cardShape)
                .padding(horizontal = 16.dp, vertical = 14.dp),
        ) {
            BasicTextField(
                value = prompt,
                onValueChange = onPromptChange,
                modifier = Modifier
                    .fillMaxWidth()
                    .heightIn(min = 46.dp),
                textStyle = MaterialTheme.typography.bodyLarge.copy(
                    color = MaterialTheme.colorScheme.onSurface,
                ),
                cursorBrush = SolidColor(MaterialTheme.colorScheme.primary),
                minLines = 2,
                maxLines = 5,
                decorationBox = { innerTextField ->
                    Box(modifier = Modifier.fillMaxWidth()) {
                        if (prompt.isEmpty()) {
                            Text(
                                text = "发消息或输入批改要求…",
                                style = MaterialTheme.typography.bodyLarge,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                        }
                        innerTextField()
                    }
                },
            )

            Spacer(Modifier.height(6.dp))

            Row(verticalAlignment = Alignment.CenterVertically) {
                InfoChip(
                    text = "工作区：${workspaceName ?: "未选择"}",
                    active = workspaceName != null,
                    modifier = Modifier.weight(1f),
                    onClick = onPickWorkspace,
                )
                Spacer(Modifier.width(8.dp))
                InfoChip(
                    text = "名单：${rosterName ?: "未导入"}",
                    active = rosterName != null,
                    modifier = Modifier.weight(1f),
                    onClick = onPickRoster,
                )
                Spacer(Modifier.width(10.dp))
                Surface(
                    shape = CircleShape,
                    color = MaterialTheme.colorScheme.primary,
                    modifier = Modifier
                        .size(40.dp)
                        .pressClickable(CircleShape, onClick = onSend),
                ) {
                    Box(contentAlignment = Alignment.Center) {
                        Text(
                            text = "→",
                            style = MaterialTheme.typography.titleMedium,
                            color = MaterialTheme.colorScheme.onPrimary,
                        )
                    }
                }
            }
        }
    }
}

@Composable
private fun OptionChip(
    text: String,
    active: Boolean = false,
    onClick: () -> Unit,
) {
    val dark = appIsDark()
    Surface(
        shape = RoundedCornerShape(9.dp),
        color = if (active) {
            MaterialTheme.colorScheme.primaryContainer.copy(alpha = 0.85f)
        } else {
            MaterialTheme.colorScheme.surface.copy(alpha = if (dark) 0.55f else 0.68f)
        },
        border = BorderStroke(
            1.dp,
            if (active) {
                MaterialTheme.colorScheme.primary.copy(alpha = 0.30f)
            } else {
                Color.White.copy(alpha = if (dark) 0.10f else 0.60f)
            },
        ),
        modifier = Modifier.pressClickable(RoundedCornerShape(9.dp), onClick = onClick),
    ) {
        Text(
            text = text,
            modifier = Modifier.padding(horizontal = 10.dp, vertical = 7.dp),
            style = MaterialTheme.typography.bodySmall,
            color = if (active) {
                MaterialTheme.colorScheme.primary
            } else {
                MaterialTheme.colorScheme.onSurfaceVariant
            },
            maxLines = 1,
        )
    }
}

@Composable
private fun InfoChip(
    text: String,
    active: Boolean,
    modifier: Modifier = Modifier,
    onClick: () -> Unit,
) {
    Surface(
        shape = CircleShape,
        color = if (active) {
            MaterialTheme.colorScheme.primaryContainer.copy(alpha = 0.80f)
        } else {
            MaterialTheme.colorScheme.surfaceVariant.copy(alpha = 0.70f)
        },
        border = BorderStroke(
            1.dp,
            if (active) {
                MaterialTheme.colorScheme.primary.copy(alpha = 0.30f)
            } else {
                MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.60f)
            },
        ),
        modifier = modifier.pressClickable(CircleShape, onClick = onClick),
    ) {
        Text(
            text = text,
            modifier = Modifier.padding(horizontal = 10.dp, vertical = 8.dp),
            style = MaterialTheme.typography.bodySmall,
            color = if (active) {
                MaterialTheme.colorScheme.primary
            } else {
                MaterialTheme.colorScheme.onSurfaceVariant
            },
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
        )
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun ResultSheet(
    results: List<StudentResult>,
    template: GradeTemplate?,
    onDismiss: () -> Unit,
    onExportCsv: () -> Unit,
) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var exporting by remember { mutableStateOf(false) }
    val sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)
    val scored = results.mapNotNull { it.score }
    val average = if (scored.isEmpty()) "—" else CsvExporter.formatScore(scored.average())
    val settings = AppGraph.settings
    val showSheet = settings.generateSheet()
    val showReports = settings.generateReports()

    ModalBottomSheet(onDismissRequest = onDismiss, sheetState = sheetState) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 20.dp)
                .padding(bottom = 28.dp),
        ) {
            Text("批改完成", style = MaterialTheme.typography.titleLarge)
            Text(
                "${results.size} 份 · 平均 $average",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            Spacer(Modifier.height(14.dp))
            if (showSheet || showReports) {
                Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    if (showSheet) {
                        OutlinedButton(
                            onClick = onExportCsv,
                            shape = RoundedCornerShape(14.dp),
                            modifier = Modifier
                                .weight(1f)
                                .height(46.dp),
                        ) {
                            Text("导出 CSV")
                        }
                    }
                    if (showReports) {
                        Button(
                            onClick = {
                                scope.launch {
                                    exporting = true
                                    val htmlTemplate = template?.takeIf {
                                        it.isHtml && it.html.isNotBlank()
                                    }
                                    val count = withContext(Dispatchers.IO) {
                                        if (htmlTemplate != null) {
                                            HtmlReportRenderer.exportAll(
                                                context,
                                                htmlTemplate.html,
                                                results,
                                                "批改报告",
                                            )
                                        } else {
                                            ReportRenderer.exportAll(context, results, "批改报告")
                                        }
                                    }
                                    exporting = false
                                    Toast.makeText(
                                        context,
                                        "已导出 $count 张报告到相册 Pictures/GradeLab",
                                        Toast.LENGTH_LONG,
                                    ).show()
                                }
                            },
                            enabled = !exporting,
                            shape = RoundedCornerShape(14.dp),
                            modifier = Modifier
                                .weight(1f)
                                .height(46.dp),
                        ) {
                            Text(if (exporting) "导出中…" else "导出报告")
                        }
                    }
                }
                Spacer(Modifier.height(12.dp))
            }
            LazyColumn(
                modifier = Modifier
                    .fillMaxWidth()
                    .heightIn(max = 420.dp),
            ) {
                items(results, key = { it.key }) { result ->
                    ResultRow(result)
                    HorizontalDivider(
                        color = MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.5f),
                    )
                }
            }
        }
    }
}

@Composable
private fun ResultRow(result: StudentResult) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 10.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(Modifier.weight(1f)) {
            Text(
                text = result.name,
                style = MaterialTheme.typography.bodyLarge,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
            Text(
                text = if (result.error.isBlank()) {
                    val flag = if (result.status.isNotBlank() && result.status != "正常") {
                        "【${result.status}】 "
                    } else {
                        ""
                    }
                    flag + result.comment.ifBlank { "无评语" }
                } else {
                    result.error
                },
                style = MaterialTheme.typography.bodySmall,
                color = if (result.error.isBlank()) {
                    MaterialTheme.colorScheme.onSurfaceVariant
                } else {
                    MaterialTheme.colorScheme.error
                },
                maxLines = 2,
                overflow = TextOverflow.Ellipsis,
            )
        }
        Spacer(Modifier.width(12.dp))
        Column(horizontalAlignment = Alignment.End) {
            Text(
                text = result.score?.let { CsvExporter.formatScore(it) } ?: "—",
                style = MaterialTheme.typography.titleMedium,
                color = MaterialTheme.colorScheme.primary,
            )
            if (result.level.isNotBlank()) {
                Text(
                    text = result.level,
                    style = MaterialTheme.typography.labelMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
    }
}
