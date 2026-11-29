package st.agent.gradelab.ui.templates

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.net.Uri
import android.widget.Toast
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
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
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.systemBars
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.Check
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material.icons.filled.Menu
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.launch
import org.json.JSONArray
import org.json.JSONObject
import st.agent.gradelab.AppGraph
import st.agent.gradelab.data.GradeTemplate
import st.agent.gradelab.data.TemplateAi
import st.agent.gradelab.data.TemplateAnswer
import st.agent.gradelab.data.TemplateCatalog
import st.agent.gradelab.data.TemplatePreviewRenderer
import st.agent.gradelab.data.TemplateQuestion
import st.agent.gradelab.data.TemplateSteps
import st.agent.gradelab.ui.components.GlassIconButton
import st.agent.gradelab.ui.components.pressClickable
import st.agent.gradelab.ui.theme.appIsDark

private enum class Stage { LANDING, WIZARD, REVIEW, FORM, PREVIEW, MANAGER }

/**
 * 模板页：AI 提问创建、高级表格创建、模板管理、H5 预览。
 * 交互与 PC 端 0.97 对齐，界面沿用安卓的玻璃卡风格。
 */
@Composable
fun TemplateScreen(onOpenMenu: () -> Unit, modifier: Modifier = Modifier) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val store = AppGraph.templates
    val settings = AppGraph.settings

    var stage by remember { mutableStateOf(Stage.LANDING) }
    var templates by remember { mutableStateOf(store.list()) }
    var busy by remember { mutableStateOf(false) }
    var status by remember { mutableStateOf("") }
    var error by remember { mutableStateOf<String?>(null) }

    // 问答
    var answers by remember { mutableStateOf<List<TemplateAnswer>>(emptyList()) }
    var question by remember { mutableStateOf<TemplateQuestion?>(null) }
    var questions by remember { mutableStateOf<List<TemplateQuestion>>(emptyList()) }
    var isNoteStep by remember { mutableStateOf(false) }
    var selectedOption by remember { mutableStateOf<String?>(null) }
    var noteText by remember { mutableStateOf("") }
    var customDialog by remember { mutableStateOf(false) }
    var customText by remember { mutableStateOf("") }

    // 表格
    var fields by remember { mutableStateOf(TemplateCatalog.emptyFields()) }
    var formFromWizard by remember { mutableStateOf(false) }

    // 预览
    var previewJson by remember { mutableStateOf<JSONObject?>(null) }
    var previewBitmap by remember { mutableStateOf<Bitmap?>(null) }
    var previewSaved by remember { mutableStateOf(false) }
    var previewNote by remember { mutableStateOf("") }

    // 导入命名
    var pendingHtml by remember { mutableStateOf<String?>(null) }
    var nameDialog by remember { mutableStateOf(false) }
    var nameText by remember { mutableStateOf("") }
    var deleteTarget by remember { mutableStateOf<GradeTemplate?>(null) }

    fun fail(message: String) {
        error = message
        busy = false
    }

    fun run(block: suspend () -> Unit) {
        scope.launch {
            busy = true
            error = null
            try {
                block()
            } catch (e: Exception) {
                fail(e.message ?: "操作失败")
            } finally {
                busy = false
            }
        }
    }

    fun reloadTemplates() {
        templates = store.list()
    }

    // ---------------------------------------------------------------- 问答流程
    fun subjectQuestion(typeAnswer: String): TemplateQuestion {
        val teaching = TemplateCatalog.modeLabel(typeAnswer) == "教学批改"
        val mode = if (teaching) "teaching" else "engineering"
        return TemplateQuestion(
            done = false,
            title = if (teaching) "这门科目是什么？" else "这个专业是什么？",
            hint = "之后的问题会围绕它展开，也可以选「自定义」",
            options = TemplateCatalog.SUBJECT_OPTIONS[mode].orEmpty(),
        )
    }

    fun noteQuestion(): TemplateQuestion = TemplateQuestion(
        done = false,
        title = "还需要补充说明吗？",
        hint = "可以写偏好的版式、必须出现的栏目；不填可直接跳过",
        options = emptyList(),
    )

    fun loadQuestion(index: Int) {
        error = null
        selectedOption = null
        noteText = ""
        isNoteStep = false
        when (index) {
            0 -> question = TemplateQuestion(
                done = false,
                title = "先选择模板类型",
                hint = "工程批改面向代码与项目，教学批改面向试卷与作业",
                options = listOf("工程批改", "教学批改"),
            )

            1 -> question = answers.firstOrNull()?.let { subjectQuestion(it.answer) } ?: question

            else -> {
                val config = AppGraph.settings.activeConfig()
                if (config.apiKey.isBlank()) {
                    fail("请先在「设置 → API 配置」里填写 API Key")
                    return
                }
                question = null
                run {
                    val next = TemplateAi.nextQuestion(config, answers)
                    if (next.done) {
                        isNoteStep = true
                        question = noteQuestion()
                    } else {
                        question = next
                    }
                }
            }
        }
    }

    fun startWizard() {
        answers = emptyList()
        questions = emptyList()
        stage = Stage.WIZARD
        loadQuestion(0)
    }

    fun advance(answerText: String) {
        val current = question ?: return
        answers = answers + TemplateAnswer(current.title, answerText.trim())
        questions = questions + current
        if (isNoteStep) {
            stage = Stage.REVIEW
            error = null
            return
        }
        if (answers.size >= TemplateAi.MAX_STEPS) {
            isNoteStep = true
            selectedOption = null
            noteText = ""
            question = noteQuestion()
            return
        }
        loadQuestion(answers.size)
    }

    fun goBack() {
        if (isNoteStep) {
            isNoteStep = false
            question = questions.lastOrNull()
            questions = questions.dropLast(1)
            answers = answers.dropLast(1)
            return
        }
        if (question != null && questions.isNotEmpty()) {
            val last = questions.last()
            questions = questions.dropLast(1)
            answers = answers.dropLast(1)
            question = last
            selectedOption = null
            error = null
            return
        }
        val previous = questions.lastOrNull()
        if (previous != null) {
            questions = questions.dropLast(1)
            answers = answers.dropLast(1)
            question = previous
        } else {
            stage = Stage.LANDING
        }
    }

    fun refreshGroup() {
        val current = question ?: return
        val config = AppGraph.settings.activeConfig()
        run {
            val options = TemplateAi.refreshOptions(config, current, answers)
            question = current.copy(options = options)
            selectedOption = null
        }
    }

    fun refreshOne(index: Int) {
        val current = question ?: return
        val config = AppGraph.settings.activeConfig()
        run {
            val option = TemplateAi.refreshSingleOption(config, current, answers, index)
            val options = current.options.toMutableList()
            options[index] = option
            question = current.copy(options = options)
        }
    }

    // ---------------------------------------------------------------- 生成
    fun openFormFromWizard() {
        formFromWizard = true
        val config = AppGraph.settings.activeConfig()
        run {
            status = "正在整理问答…"
            fields = TemplateAi.fillFields(config, answers)
            status = ""
            stage = Stage.FORM
        }
    }

    fun openFormEmpty() {
        formFromWizard = false
        fields = TemplateCatalog.emptyFields()
        fields["mode"] = "工程批改"
        stage = Stage.FORM
    }

    fun generateFromFields() {
        val config = AppGraph.settings.activeConfig()
        run {
            status = "正在生成模板…"
            val built = TemplateAi.buildTemplate(config, fields)
            previewJson = built
            previewBitmap = null
            previewSaved = false
            previewNote = "API 正在按模板写一份示例报告单…"
            stage = Stage.PREVIEW
            status = ""
            val html = runCatching { TemplateAi.buildPreviewHtml(config, built) }
                .getOrElse { throwable ->
                    previewNote = "H5 生成失败（${throwable.message}），可以先保存模板"
                    ""
                }
            if (html.isNotBlank()) {
                built.put("preview_html", html)
                previewBitmap = TemplatePreviewRenderer.render(context, html)
                if (previewBitmap == null) {
                    previewNote = "H5 渲染失败，可以先保存模板"
                } else {
                    previewNote = ""
                }
            }
        }
    }

    fun generateFromWizard() {
        val config = AppGraph.settings.activeConfig()
        run {
            status = "正在整理问答并生成模板…"
            fields = TemplateAi.fillFields(config, answers)
            val built = TemplateAi.buildTemplate(config, fields)
            previewJson = built
            previewBitmap = null
            previewSaved = false
            previewNote = "API 正在按模板写一份示例报告单…"
            stage = Stage.PREVIEW
            status = ""
            val html = runCatching { TemplateAi.buildPreviewHtml(config, built) }
                .getOrElse { throwable ->
                    previewNote = "H5 生成失败（${throwable.message}），可以先保存模板"
                    ""
                }
            if (html.isNotBlank()) {
                built.put("preview_html", html)
                previewBitmap = TemplatePreviewRenderer.render(context, html)
                if (previewBitmap == null) {
                    previewNote = "H5 渲染失败，可以先保存模板"
                } else {
                    previewNote = ""
                }
            }
        }
    }

    fun savePreview(applyAsReport: Boolean) {
        val json = previewJson ?: return
        run {
            if (formFromWizard || stage == Stage.PREVIEW) {
                if (!json.has("answers") && answers.isNotEmpty()) {
                    val array = JSONArray()
                    answers.forEach {
                        array.put(JSONObject().put("question", it.question).put("answer", it.answer))
                    }
                    json.put("answers", array)
                }
                if (formFromWizard && isNoteStep) {
                    json.put("step_values", JSONObject())
                }
            }
            val saved = store.save(json, previewBitmap)
            if (applyAsReport) settings.setGradeTemplateId(saved.id)
            reloadTemplates()
            previewSaved = true
            previewJson = saved.json
            previewNote = "已保存到「管理模板」"
            stage = Stage.MANAGER
            Toast.makeText(context, "已保存：${saved.name}", Toast.LENGTH_SHORT).show()
        }
    }

    fun openSaved(template: GradeTemplate) {
        previewJson = template.json
        previewBitmap = store.previewFile(template)?.let { BitmapFactory.decodeFile(it.path) }
        previewSaved = true
        previewNote = if (previewBitmap == null) "这个模板没有预览图" else ""
        stage = Stage.PREVIEW
    }

    fun importTemplate(uri: Uri) {
        run {
            val name = context.contentResolver
                .queryDisplayName(uri) ?: "模板"
            val text = context.contentResolver.openInputStream(uri)
                ?.bufferedReader()?.use { it.readText() }
                ?: throw IllegalStateException("无法读取文件")
            if (text.isBlank()) throw IllegalStateException("文件是空的")
            if (name.lowercase().endsWith(".html") || name.lowercase().endsWith(".htm")) {
                pendingHtml = text
                nameText = store.uniqueName("未命名")
                nameDialog = true
                return@run
            }
            val saved = store.importJson(text)
            reloadTemplates()
            Toast.makeText(context, "已导入：${saved.name}", Toast.LENGTH_SHORT).show()
        }
    }

    val importer = rememberLauncherForActivityResult(
        ActivityResultContracts.OpenDocument(),
    ) { uri ->
        if (uri != null) importTemplate(uri)
    }

    // ---------------------------------------------------------------- 界面
    Box(modifier.fillMaxSize()) {
        when (stage) {
            Stage.LANDING -> TemplateLanding(
                onOpenMenu = onOpenMenu,
                onManage = { stage = Stage.MANAGER },
                onQuick = { startWizard() },
                onAdvanced = { openFormEmpty() },
                busy = busy,
                status = status,
            )

            Stage.WIZARD -> WizardView(
                question = question,
                stepIndex = answers.size + if (isNoteStep) 1 else 0,
                isNote = isNoteStep,
                selected = selectedOption,
                noteText = noteText,
                busy = busy,
                canBack = answers.isNotEmpty() || questions.isNotEmpty(),
                onBack = { goBack() },
                onSelect = { selectedOption = it },
                onNoteChange = { noteText = it },
                onCustom = {
                    customText = ""
                    customDialog = true
                },
                onRefreshGroup = { refreshGroup() },
                onRefreshOne = { refreshOne(it) },
                onNext = {
                    val current = question ?: return@WizardView
                    val answer = if (isNoteStep) noteText else selectedOption.orEmpty()
                    if (!isNoteStep && answer.isBlank()) return@WizardView
                    advance(answer)
                },
                onClose = { stage = Stage.LANDING },
            )

            Stage.REVIEW -> ReviewView(
                answers = answers,
                busy = busy,
                status = status,
                onBack = { stage = Stage.WIZARD },
                onAdvanced = { openFormFromWizard() },
                onGenerate = { generateFromWizard() },
            )

            Stage.FORM -> FormView(
                fields = fields,
                busy = busy,
                status = status,
                onBack = { stage = if (formFromWizard) Stage.REVIEW else Stage.LANDING },
                onChange = { key, value -> fields = fields.toMutableMap().apply { put(key, value) } },
                onGenerate = { generateFromFields() },
            )

            Stage.PREVIEW -> PreviewView(
                template = previewJson,
                bitmap = previewBitmap,
                saved = previewSaved,
                note = previewNote,
                busy = busy,
                onBack = {
                    stage = if (previewSaved) Stage.MANAGER else Stage.LANDING
                    previewJson = null
                    previewBitmap = null
                },
                onSave = { savePreview(false) },
                onSaveAndUse = { savePreview(true) },
                onUse = previewJson?.let { json ->
                    {
                        settings.setGradeTemplateId(json.optString("id"))
                        Toast.makeText(context, "已设为报告单模板", Toast.LENGTH_SHORT).show()
                    }
                },
            )

            Stage.MANAGER -> ManagerView(
                templates = templates,
                onBack = { stage = Stage.LANDING },
                onImport = { importer.launch(arrayOf("application/json", "text/html", "text/plain")) },
                onOpen = { openSaved(it) },
                onDelete = { deleteTarget = it },
                onApply = { template ->
                    settings.setGradeTemplateId(template.id)
                    Toast.makeText(context, "已设为报告单模板：${template.name}", Toast.LENGTH_SHORT).show()
                },
                onRefresh = { reloadTemplates() },
            )
        }

        if (busy) {
            LinearProgressIndicator(
                modifier = Modifier
                    .fillMaxWidth()
                    .align(Alignment.TopCenter),
            )
        }
    }

    if (customDialog) {
        AlertDialog(
            onDismissRequest = { customDialog = false },
            title = { Text("自定义选项") },
            text = {
                OutlinedTextField(
                    value = customText,
                    onValueChange = { customText = it },
                    label = { Text("你的答案") },
                    modifier = Modifier.fillMaxWidth(),
                )
            },
            confirmButton = {
                TextButton(
                    onClick = {
                        val text = customText.trim()
                        if (text.isNotEmpty()) selectedOption = text
                        customDialog = false
                    },
                ) { Text("确定") }
            },
            dismissButton = {
                TextButton(onClick = { customDialog = false }) { Text("取消") }
            },
        )
    }

    if (nameDialog) {
        AlertDialog(
            onDismissRequest = { nameDialog = false },
            title = { Text("命名模板") },
            text = {
                Column {
                    Text("给这个 HTML 模板起个名字（留空用默认名）")
                    Spacer(Modifier.height(10.dp))
                    OutlinedTextField(
                        value = nameText,
                        onValueChange = { nameText = it },
                        singleLine = true,
                        modifier = Modifier.fillMaxWidth(),
                    )
                }
            },
            confirmButton = {
                TextButton(
                    onClick = {
                        val html = pendingHtml
                        nameDialog = false
                        pendingHtml = null
                        if (!html.isNullOrBlank()) {
                            run {
                                val template = store.importHtml(nameText, html)
                                val bitmap = TemplatePreviewRenderer.render(context, html)
                                if (bitmap != null) {
                                    store.save(template.json, bitmap)
                                }
                                reloadTemplates()
                                Toast.makeText(context, "已导入：${template.name}", Toast.LENGTH_SHORT).show()
                            }
                        }
                    },
                ) { Text("导入") }
            },
            dismissButton = {
                TextButton(onClick = { nameDialog = false; pendingHtml = null }) { Text("取消") }
            },
        )
    }

    deleteTarget?.let { target ->
        AlertDialog(
            onDismissRequest = { deleteTarget = null },
            title = { Text("删除模板") },
            text = { Text("确定删除「${target.name}」吗？") },
            confirmButton = {
                TextButton(
                    onClick = {
                        store.delete(target)
                        deleteTarget = null
                        reloadTemplates()
                    },
                ) { Text("删除") }
            },
            dismissButton = {
                TextButton(onClick = { deleteTarget = null }) { Text("取消") }
            },
        )
    }

    error?.let { message ->
        AlertDialog(
            onDismissRequest = { error = null },
            title = { Text("出错了") },
            text = { Text(message) },
            confirmButton = {
                TextButton(onClick = { error = null }) { Text("知道了") }
            },
        )
    }
}

/* ------------------------------------------------------------------ 入口 */

@Composable
private fun TemplateLanding(
    onOpenMenu: () -> Unit,
    onManage: () -> Unit,
    onQuick: () -> Unit,
    onAdvanced: () -> Unit,
    busy: Boolean,
    status: String,
) {
    Column(
        modifier = Modifier
            .fillMaxSize()
            .windowInsetsPadding(WindowInsets.systemBars)
            .padding(horizontal = 22.dp, vertical = 14.dp),
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            GlassIconButton(Icons.Filled.Menu, "打开菜单", onClick = onOpenMenu)
            Spacer(Modifier.weight(1f))
            TextButton(onClick = onManage) { Text("管理模板") }
        }

        Spacer(Modifier.weight(1f))

        Text(
            text = "不满意现在的模板？",
            style = MaterialTheme.typography.headlineMedium,
            fontWeight = FontWeight.SemiBold,
        )
        Spacer(Modifier.height(8.dp))
        Text(
            text = "从这里开始",
            style = MaterialTheme.typography.displaySmall,
            fontWeight = FontWeight.Bold,
        )
        Spacer(Modifier.height(12.dp))
        Text(
            text = "让 API 提几个问题，生成专属于你的成绩报告单模板",
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
        if (status.isNotBlank()) {
            Spacer(Modifier.height(12.dp))
            Text(status, style = MaterialTheme.typography.bodySmall)
        }
        Spacer(Modifier.height(26.dp))
        Button(
            onClick = onQuick,
            enabled = !busy,
            shape = RoundedCornerShape(16.dp),
            modifier = Modifier
                .fillMaxWidth()
                .height(52.dp),
        ) { Text("开始创建模板") }
        Spacer(Modifier.height(10.dp))
        OutlinedButton(
            onClick = onAdvanced,
            enabled = !busy,
            shape = RoundedCornerShape(16.dp),
            modifier = Modifier
                .fillMaxWidth()
                .height(48.dp),
        ) { Text("高级创建（填表）") }

        Spacer(Modifier.weight(1f))
    }
}

/* ------------------------------------------------------------------ 问答 */

@Composable
private fun WizardView(
    question: TemplateQuestion?,
    stepIndex: Int,
    isNote: Boolean,
    selected: String?,
    noteText: String,
    busy: Boolean,
    canBack: Boolean,
    onBack: () -> Unit,
    onSelect: (String) -> Unit,
    onNoteChange: (String) -> Unit,
    onCustom: () -> Unit,
    onRefreshGroup: () -> Unit,
    onRefreshOne: (Int) -> Unit,
    onNext: () -> Unit,
    onClose: () -> Unit,
) {
    Column(
        modifier = Modifier
            .fillMaxSize()
            .windowInsetsPadding(WindowInsets.systemBars)
            .padding(horizontal = 20.dp, vertical = 14.dp),
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            GlassIconButton(Icons.AutoMirrored.Filled.ArrowBack, "返回", onClick = onBack)
            Spacer(Modifier.width(12.dp))
            Column(Modifier.weight(1f)) {
                Text("创建模板", style = MaterialTheme.typography.titleMedium)
                Text(
                    "第 ${stepIndex + 1} 步",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            TextButton(onClick = onClose) { Text("取消") }
        }

        Spacer(Modifier.height(18.dp))

        val current = question
        if (current == null) {
            Box(Modifier.fillMaxWidth().height(180.dp), contentAlignment = Alignment.Center) {
                CircularProgressIndicator()
            }
            return@Column
        }

        Column(
            modifier = Modifier
                .fillMaxWidth()
                .weight(1f)
                .verticalScroll(rememberScrollState()),
        ) {
            Surface(
                shape = RoundedCornerShape(20.dp),
                color = MaterialTheme.colorScheme.primaryContainer.copy(alpha = 0.55f),
                contentColor = MaterialTheme.colorScheme.onPrimaryContainer,
                modifier = Modifier.fillMaxWidth(),
            ) {
                Column(Modifier.padding(18.dp)) {
                    Text(
                        current.title,
                        style = MaterialTheme.typography.titleLarge,
                        fontWeight = FontWeight.SemiBold,
                    )
                    if (current.hint.isNotBlank()) {
                        Spacer(Modifier.height(6.dp))
                        Text(current.hint, style = MaterialTheme.typography.bodySmall)
                    }
                }
            }

            Spacer(Modifier.height(14.dp))

            if (isNote) {
                OutlinedTextField(
                    value = noteText,
                    onValueChange = onNoteChange,
                    modifier = Modifier
                        .fillMaxWidth()
                        .heightIn(min = 120.dp),
                    label = { Text("补充说明（可跳过）") },
                    minLines = 3,
                )
            } else {
                if (current.options.isNotEmpty() && stepIndex >= 2) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.End,
                    ) {
                        TextButton(onClick = onRefreshGroup, enabled = !busy) {
                            Text("换一组")
                        }
                    }
                }
                current.options.forEachIndexed { index, option ->
                    OptionCard(
                        text = option,
                        selected = selected == option,
                        canRefresh = stepIndex >= 2 && !busy,
                        onRefresh = { onRefreshOne(index) },
                        onClick = { onSelect(option) },
                    )
                    Spacer(Modifier.height(8.dp))
                }
                if (stepIndex >= 1) {
                    OptionCard(
                        text = "自定义…",
                        selected = selected != null && selected !in current.options,
                        canRefresh = false,
                        onRefresh = {},
                        onClick = onCustom,
                    )
                }
                if (selected != null && selected !in current.options) {
                    Spacer(Modifier.height(6.dp))
                    Text(
                        "已填写：$selected",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.primary,
                    )
                }
            }
        }

        Spacer(Modifier.height(12.dp))
        Row(verticalAlignment = Alignment.CenterVertically) {
            if (canBack) {
                OutlinedButton(
                    onClick = onBack,
                    shape = RoundedCornerShape(14.dp),
                    modifier = Modifier.height(48.dp),
                ) { Text("上一步") }
                Spacer(Modifier.width(10.dp))
            }
            Button(
                onClick = onNext,
                enabled = !busy && (isNote || selected != null),
                shape = RoundedCornerShape(14.dp),
                modifier = Modifier
                    .weight(1f)
                    .height(48.dp),
            ) { Text(if (isNote) "完成" else "下一步") }
        }
    }
}

@Composable
private fun OptionCard(
    text: String,
    selected: Boolean,
    canRefresh: Boolean,
    onRefresh: () -> Unit,
    onClick: () -> Unit,
) {
    val dark = appIsDark()
    Surface(
        shape = RoundedCornerShape(14.dp),
        color = if (selected) {
            MaterialTheme.colorScheme.primaryContainer.copy(alpha = 0.8f)
        } else {
            MaterialTheme.colorScheme.surface.copy(alpha = if (dark) 0.55f else 0.72f)
        },
        border = BorderStroke(
            1.dp,
            if (selected) {
                MaterialTheme.colorScheme.primary.copy(alpha = 0.4f)
            } else {
                MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.55f)
            },
        ),
        modifier = Modifier
            .fillMaxWidth()
            .pressClickable(RoundedCornerShape(14.dp), onClick = onClick),
    ) {
        Row(
            modifier = Modifier.padding(horizontal = 14.dp, vertical = 13.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(
                text,
                style = MaterialTheme.typography.bodyLarge,
                modifier = Modifier.weight(1f),
            )
            if (canRefresh) {
                TextButton(onClick = onRefresh) { Text("换") }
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
}

/* ------------------------------------------------------------------ 清单 */

@Composable
private fun ReviewView(
    answers: List<TemplateAnswer>,
    busy: Boolean,
    status: String,
    onBack: () -> Unit,
    onAdvanced: () -> Unit,
    onGenerate: () -> Unit,
) {
    Column(
        modifier = Modifier
            .fillMaxSize()
            .windowInsetsPadding(WindowInsets.systemBars)
            .padding(horizontal = 20.dp, vertical = 14.dp),
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            GlassIconButton(Icons.AutoMirrored.Filled.ArrowBack, "返回", onClick = onBack)
            Spacer(Modifier.width(12.dp))
            Text("确认清单", style = MaterialTheme.typography.titleMedium)
        }
        Spacer(Modifier.height(16.dp))
        LazyColumn(Modifier.weight(1f)) {
            items(answers) { answer ->
                Column(Modifier.padding(vertical = 10.dp)) {
                    Text(
                        answer.question,
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                    Text(
                        answer.answer.ifBlank { "（跳过）" },
                        style = MaterialTheme.typography.bodyLarge,
                    )
                }
                HorizontalDivider(
                    color = MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.5f),
                )
            }
        }
        if (status.isNotBlank()) {
            Text(status, style = MaterialTheme.typography.bodySmall)
            Spacer(Modifier.height(8.dp))
        }
        Row(verticalAlignment = Alignment.CenterVertically) {
            OutlinedButton(
                onClick = onAdvanced,
                enabled = !busy,
                shape = RoundedCornerShape(14.dp),
                modifier = Modifier.height(48.dp),
            ) { Text("高级设置") }
            Spacer(Modifier.width(10.dp))
            Button(
                onClick = onGenerate,
                enabled = !busy,
                shape = RoundedCornerShape(14.dp),
                modifier = Modifier
                    .weight(1f)
                    .height(48.dp),
            ) { Text("生成模板") }
        }
    }
}

/* ------------------------------------------------------------------ 表格 */

@Composable
private fun FormView(
    fields: Map<String, String>,
    busy: Boolean,
    status: String,
    onBack: () -> Unit,
    onChange: (String, String) -> Unit,
    onGenerate: () -> Unit,
) {
    Column(
        modifier = Modifier
            .fillMaxSize()
            .windowInsetsPadding(WindowInsets.systemBars)
            .padding(horizontal = 20.dp, vertical = 14.dp),
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            GlassIconButton(Icons.AutoMirrored.Filled.ArrowBack, "返回", onClick = onBack)
            Spacer(Modifier.width(12.dp))
            Text("高级设置", style = MaterialTheme.typography.titleMedium)
        }
        Spacer(Modifier.height(12.dp))
        LazyColumn(Modifier.weight(1f)) {
            items(TemplateCatalog.FIELDS) { field ->
                OutlinedTextField(
                    value = fields[field.key].orEmpty(),
                    onValueChange = { onChange(field.key, it) },
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(bottom = 10.dp),
                    label = { Text(field.label) },
                    placeholder = { Text(field.hint) },
                    minLines = if (field.multiline) 2 else 1,
                    maxLines = if (field.multiline) 5 else 1,
                    shape = RoundedCornerShape(14.dp),
                )
            }
        }
        if (status.isNotBlank()) {
            Text(status, style = MaterialTheme.typography.bodySmall)
            Spacer(Modifier.height(8.dp))
        }
        Button(
            onClick = onGenerate,
            enabled = !busy,
            shape = RoundedCornerShape(14.dp),
            modifier = Modifier
                .fillMaxWidth()
                .height(50.dp),
        ) { Text("生成模板") }
    }
}

/* ------------------------------------------------------------------ 预览 */

@Composable
private fun PreviewView(
    template: JSONObject?,
    bitmap: Bitmap?,
    saved: Boolean,
    note: String,
    busy: Boolean,
    onBack: () -> Unit,
    onSave: () -> Unit,
    onSaveAndUse: () -> Unit,
    onUse: (() -> Unit)?,
) {
    Column(
        modifier = Modifier
            .fillMaxSize()
            .windowInsetsPadding(WindowInsets.systemBars)
            .padding(horizontal = 20.dp, vertical = 14.dp),
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            GlassIconButton(Icons.AutoMirrored.Filled.ArrowBack, "返回", onClick = onBack)
            Spacer(Modifier.width(12.dp))
            Column(Modifier.weight(1f)) {
                Text(
                    template?.optString("name").orEmpty().ifBlank { "模板预览" },
                    style = MaterialTheme.typography.titleMedium,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
                Text(
                    TemplateCatalog.modeLabel(template?.optString("mode").orEmpty()),
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
        Spacer(Modifier.height(12.dp))
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .weight(1f)
                .verticalScroll(rememberScrollState()),
        ) {
            Surface(
                shape = RoundedCornerShape(18.dp),
                color = Color.White,
                border = BorderStroke(1.dp, Color.Black.copy(alpha = 0.08f)),
                modifier = Modifier.fillMaxWidth(),
            ) {
                if (bitmap != null) {
                    Image(
                        bitmap = bitmap.asImageBitmap(),
                        contentDescription = "模板预览",
                        modifier = Modifier.fillMaxWidth(),
                        contentScale = ContentScale.FillWidth,
                    )
                } else {
                    Box(
                        Modifier
                            .fillMaxWidth()
                            .height(180.dp),
                        contentAlignment = Alignment.Center,
                    ) {
                        Text(
                            if (busy) "正在生成预览…" else "暂无预览图",
                            color = Color(0xFF61666B),
                        )
                    }
                }
            }
            if (note.isNotBlank()) {
                Spacer(Modifier.height(10.dp))
                Text(
                    note,
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            val summary = template?.optString("summary").orEmpty()
            if (summary.isNotBlank()) {
                Spacer(Modifier.height(12.dp))
                Text(summary, style = MaterialTheme.typography.bodyMedium)
            }
        }
        Spacer(Modifier.height(10.dp))
        if (!saved) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                OutlinedButton(
                    onClick = onSave,
                    enabled = !busy,
                    shape = RoundedCornerShape(14.dp),
                    modifier = Modifier
                        .weight(1f)
                        .height(48.dp),
                ) { Text("仅保存") }
                Spacer(Modifier.width(10.dp))
                Button(
                    onClick = onSaveAndUse,
                    enabled = !busy,
                    shape = RoundedCornerShape(14.dp),
                    modifier = Modifier
                        .weight(1f)
                        .height(48.dp),
                ) { Text("保存并使用") }
            }
        } else if (onUse != null) {
            Button(
                onClick = onUse,
                shape = RoundedCornerShape(14.dp),
                modifier = Modifier
                    .fillMaxWidth()
                    .height(48.dp),
            ) { Text("设为报告单模板") }
        }
    }
}

/* ------------------------------------------------------------------ 管理 */

@Composable
private fun ManagerView(
    templates: List<GradeTemplate>,
    onBack: () -> Unit,
    onImport: () -> Unit,
    onOpen: (GradeTemplate) -> Unit,
    onDelete: (GradeTemplate) -> Unit,
    onApply: (GradeTemplate) -> Unit,
    onRefresh: () -> Unit,
) {
    val teaching = templates.filter { it.mode == "teaching" }
    val engineering = templates.filter { it.mode != "teaching" }
    Column(
        modifier = Modifier
            .fillMaxSize()
            .windowInsetsPadding(WindowInsets.systemBars)
            .padding(horizontal = 20.dp, vertical = 14.dp),
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            GlassIconButton(Icons.AutoMirrored.Filled.ArrowBack, "返回", onClick = onBack)
            Spacer(Modifier.width(12.dp))
            Text("管理模板", style = MaterialTheme.typography.titleMedium)
            Spacer(Modifier.weight(1f))
            TextButton(onClick = onImport) { Text("导入") }
            TextButton(onClick = onRefresh) { Text("刷新") }
        }
        Spacer(Modifier.height(10.dp))
        if (templates.isEmpty()) {
            Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                Text(
                    "还没有模板，先创建一个吧",
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            return@Column
        }
        LazyColumn(Modifier.weight(1f)) {
            if (teaching.isNotEmpty()) {
                item { GroupTitle("教学模板") }
                items(teaching) { template ->
                    TemplateRow(
                        template = template,
                        onOpen = { onOpen(template) },
                        onApply = { onApply(template) },
                        onDelete = { onDelete(template) },
                    )
                }
            }
            if (engineering.isNotEmpty()) {
                item { GroupTitle("工程模板") }
                items(engineering) { template ->
                    TemplateRow(
                        template = template,
                        onOpen = { onOpen(template) },
                        onApply = { onApply(template) },
                        onDelete = { onDelete(template) },
                    )
                }
            }
        }
    }
}

@Composable
private fun GroupTitle(text: String) {
    Text(
        text,
        style = MaterialTheme.typography.bodySmall,
        color = MaterialTheme.colorScheme.onSurfaceVariant,
        modifier = Modifier.padding(top = 14.dp, bottom = 8.dp),
    )
}

@Composable
private fun TemplateRow(
    template: GradeTemplate,
    onOpen: () -> Unit,
    onApply: () -> Unit,
    onDelete: () -> Unit,
) {
    val file = AppGraph.templates.previewFile(template)
    val bitmap = remember(file?.path, file?.lastModified()) {
        file?.let { BitmapFactory.decodeFile(it.path) }
    }
    Surface(
        shape = RoundedCornerShape(16.dp),
        color = MaterialTheme.colorScheme.surface.copy(alpha = 0.72f),
        border = BorderStroke(
            1.dp,
            MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.55f),
        ),
        modifier = Modifier
            .fillMaxWidth()
            .padding(bottom = 10.dp)
            .pressClickable(RoundedCornerShape(16.dp), onClick = onOpen),
    ) {
        Row(
            modifier = Modifier.padding(10.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Box(
                modifier = Modifier
                    .size(width = 64.dp, height = 82.dp)
                    .clip(RoundedCornerShape(10.dp))
                    .background(Color(0xFFF2F4F8)),
                contentAlignment = Alignment.Center,
            ) {
                if (bitmap != null) {
                    Image(
                        bitmap = bitmap.asImageBitmap(),
                        contentDescription = null,
                        modifier = Modifier.fillMaxSize(),
                        contentScale = ContentScale.Crop,
                    )
                } else {
                    Text(
                        if (template.isHtml) "HTML" else "—",
                        style = MaterialTheme.typography.labelSmall,
                        color = Color(0xFF9AA0A6),
                    )
                }
            }
            Spacer(Modifier.width(12.dp))
            Column(Modifier.weight(1f)) {
                Text(
                    template.name,
                    style = MaterialTheme.typography.bodyLarge,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
                Text(
                    template.modeLabel + if (template.isHtml) " · HTML" else "",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.primary,
                )
                if (template.summary.isNotBlank()) {
                    Text(
                        template.summary,
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        maxLines = 2,
                        overflow = TextOverflow.Ellipsis,
                    )
                }
            }
            Column(horizontalAlignment = Alignment.End) {
                TextButton(onClick = onApply) { Text("使用") }
                TextButton(onClick = onDelete) {
                    Icon(
                        Icons.Filled.Delete,
                        contentDescription = "删除",
                        tint = MaterialTheme.colorScheme.error,
                        modifier = Modifier.size(18.dp),
                    )
                }
            }
        }
    }
}

private fun android.content.ContentResolver.queryDisplayName(uri: Uri): String? = runCatching {
    query(uri, arrayOf(android.provider.OpenableColumns.DISPLAY_NAME), null, null, null)
        ?.use { cursor ->
            if (cursor.moveToFirst()) cursor.getString(0) else null
        }
}.getOrNull()
