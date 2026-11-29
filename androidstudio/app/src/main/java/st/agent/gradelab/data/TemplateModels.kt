package st.agent.gradelab.data

import org.json.JSONArray
import org.json.JSONObject

/** 高级创建表格字段。 */
data class TemplateField(
    val key: String,
    val label: String,
    val hint: String,
    val multiline: Boolean,
)

object TemplateCatalog {
    val FIELDS = listOf(
        TemplateField("name", "模板名称", "例如：深色科技风 · 工程报告", false),
        TemplateField("mode", "模板类型", "工程批改 或 教学批改", false),
        TemplateField("subject", "科目 / 专业", "例如：语文、数学、物理，或计算机、机械、设计", false),
        TemplateField("theme", "报告主题", "整体风格，例如：深色科技风、校园清新风", true),
        TemplateField("palette", "配色与字体", "主色、辅助色、标题与正文字体", true),
        TemplateField("profile", "个人信息区", "学号 / 姓名 / 班级怎么摆，字号与位置", true),
        TemplateField("score", "分数与等级区", "总分、等级、及格线的展示方式", true),
        TemplateField("parts", "分项评分展示", "分项名称、分值、进度条或列表样式", true),
        TemplateField("comment", "评语区", "位置、语气、字数与结构", true),
        TemplateField("layout", "版面结构", "从上到下的区块顺序", true),
        TemplateField("extra", "其他要求", "自由补充", true),
    )
    val FIELD_KEYS = FIELDS.map { it.key }

    fun emptyFields(): MutableMap<String, String> =
        FIELDS.associate { it.key to "" }.toMutableMap()

    fun modeLabel(value: String): String {
        val text = value.trim().lowercase()
        return when (text) {
            "teaching", "教学", "教学批改" -> "教学批改"
            "engineering", "工程", "工程批改" -> "工程批改"
            else -> value.trim().ifBlank { "工程批改" }
        }
    }

    fun modeKey(value: String): String =
        if (modeLabel(value) == "教学批改") "teaching" else "engineering"

    val SUBJECT_OPTIONS = mapOf(
        "teaching" to listOf("语文", "数学", "英语"),
        "engineering" to listOf("计算机与软件", "电子电气", "机械与制造"),
    )
}

/** 分步创建里的额外字段（高级设置用）。 */
data class TemplateStepField(val key: String, val label: String, val hint: String, val multiline: Boolean)
data class TemplateStep(val key: String, val title: String, val hint: String, val fields: List<TemplateStepField>)

object TemplateSteps {
    val STEPS = listOf(
        TemplateStep(
            "theme", "主题", "先定报告的整体主题与外观",
            listOf(
                TemplateStepField("theme_name", "主题", "例如：深色科技风、校园清新风", false),
                TemplateStepField("subject", "科目 / 专业", "例如：语文、数学、物理，或计算机、机械、设计", false),
                TemplateStepField("theme_look", "外观", "配色、字体、卡片与图表风格", true),
            ),
        ),
        TemplateStep(
            "profile", "个人信息", "姓名、学号、班级这些信息怎么放",
            listOf(
                TemplateStepField("profile_look", "外观", "字号、颜色、是否加图标", true),
                TemplateStepField("profile_pos", "位置", "例如：页面顶部左侧", false),
                TemplateStepField("profile_extra", "还要描述什么吗？", "例如：加班级人数与批改日期", true),
            ),
        ),
        TemplateStep(
            "score", "分数信息", "总分、等级、及格线怎么展示",
            listOf(
                TemplateStepField("score_look", "外观", "字号、颜色、进度条或环形图", true),
                TemplateStepField("score_pos", "位置", "例如：页面右上角", false),
                TemplateStepField("score_extra", "还要描述什么吗？", "例如：同时显示班级平均分", true),
            ),
        ),
    )

    val COMMENT_STEP = TemplateStep(
        "comment", "评语设置", "报告里的评语放在哪、长什么样",
        listOf(
            TemplateStepField("comment_look", "外观（可留空）", "字号、颜色、是否加边框", true),
            TemplateStepField("comment_pos", "位置（可留空）", "例如：页面底部整块", false),
            TemplateStepField("comment_extra", "还要描述什么吗？", "例如：最多 120 字", true),
        ),
    )

    val PART_FIELDS = listOf(
        TemplateStepField("name", "评分项", "例如：功能完整性", false),
        TemplateStepField("score", "分值", "例如：40 分", false),
        TemplateStepField("desc", "评分要求", "这一项看什么、怎么扣分", true),
    )

    fun emptyValues(): MutableMap<String, String> {
        val values = mutableMapOf<String, String>()
        (STEPS + COMMENT_STEP).forEach { step ->
            step.fields.forEach { values[it.key] = "" }
        }
        return values
    }

    fun sectionText(
        values: Map<String, String>,
        parts: List<Map<String, String>>,
        modeText: String,
    ): String {
        val lines = mutableListOf("模板类型：$modeText")
        STEPS.forEach { step ->
            val items = step.fields.mapNotNull { field ->
                values[field.key]?.trim()?.takeIf { it.isNotEmpty() }?.let { field.label to it }
            }
            if (items.isNotEmpty()) {
                lines += "《${step.title}》"
                lines += items.map { "- ${it.first}：${it.second}" }
            }
        }
        val validParts = parts.filter { part -> part.values.any { it.isNotBlank() } }
        if (validParts.isNotEmpty()) {
            lines += "《部分评分》"
            validParts.forEachIndexed { index, part ->
                val name = part["name"].orEmpty().trim()
                val score = part["score"].orEmpty().trim()
                val desc = part["desc"].orEmpty().trim()
                lines += "- 第 ${index + 1} 部分：$name（$score）$desc"
            }
        }
        val commentItems = COMMENT_STEP.fields.mapNotNull { field ->
            values[field.key]?.trim()?.takeIf { it.isNotEmpty() }?.let { field.label to it }
        }
        if (commentItems.isNotEmpty()) {
            lines += "《${COMMENT_STEP.title}》"
            lines += commentItems.map { "- ${it.first}：${it.second}" }
        }
        return lines.joinToString("\n")
    }

    fun buildSections(
        values: Map<String, String>,
        parts: List<Map<String, String>>,
        modeText: String,
    ): JSONArray {
        val sections = JSONArray()
        sections.put(section("模板类型", listOf("类型" to modeText)))
        STEPS.forEach { step ->
            val items = step.fields.mapNotNull { field ->
                values[field.key]?.trim()?.takeIf { it.isNotEmpty() }?.let { field.label to it }
            }
            if (items.isNotEmpty()) sections.put(section(step.title, items))
        }
        val partItems = parts.mapIndexedNotNull { index, part ->
            val name = part["name"].orEmpty().trim()
            val score = part["score"].orEmpty().trim()
            val desc = part["desc"].orEmpty().trim()
            if (name.isEmpty() && score.isEmpty() && desc.isEmpty()) {
                null
            } else {
                "第 ${index + 1} 部分" to listOf(name, score, desc)
                    .filter { it.isNotEmpty() }.joinToString("　")
            }
        }
        if (partItems.isNotEmpty()) sections.put(section("部分评分", partItems))
        val commentItems = COMMENT_STEP.fields.mapNotNull { field ->
            values[field.key]?.trim()?.takeIf { it.isNotEmpty() }?.let { field.label to it }
        }
        if (commentItems.isNotEmpty()) sections.put(section(COMMENT_STEP.title, commentItems))
        return sections
    }

    private fun section(title: String, items: List<Pair<String, String>>): JSONObject {
        val array = JSONArray()
        items.forEach { (label, value) ->
            array.put(JSONObject().put("label", label).put("value", value))
        }
        return JSONObject().put("title", title).put("items", array)
    }
}

/** 模板对象：直接包一层 JSON，字段与 PC 端保持一致。 */
class GradeTemplate(val json: JSONObject) {
    val id: String get() = json.optString("id")
    val name: String get() = json.optString("name").ifBlank { "未命名" }
    val mode: String get() = json.optString("mode").ifBlank { "engineering" }
    val summary: String get() = json.optString("summary")
    val prompt: String get() = json.optString("prompt")
    val preview: String get() = json.optString("preview")
    val previewHtml: String get() = json.optString("preview_html")
    val html: String get() = json.optString("html")
    val kind: String get() = json.optString("kind")
    val createdAt: String get() = json.optString("created_at")
    val isHtml: Boolean get() = kind == "html" || html.isNotBlank()
    val modeLabel: String get() = TemplateCatalog.modeLabel(mode)
}

object TemplateJson {
    fun stripCodeFence(text: String): String {
        var cleaned = text.trim()
        cleaned = cleaned.removePrefix("```json").removePrefix("```")
            .removeSuffix("```").trim()
        return cleaned
    }

    fun extractObject(text: String): JSONObject? {
        val cleaned = stripCodeFence(text)
        val start = cleaned.indexOf('{')
        val end = cleaned.lastIndexOf('}')
        if (start < 0 || end <= start) return null
        return runCatching { JSONObject(cleaned.substring(start, end + 1)) }.getOrNull()
    }

    fun cleanHtml(text: String): String {
        var cleaned = text.trim()
            .replace(Regex("^```(?:html)?\\s*", RegexOption.IGNORE_CASE), "")
            .replace(Regex("```\\s*$"), "")
            .trim()
        val match = Regex("<!doctype\\s+html|<html", RegexOption.IGNORE_CASE).find(cleaned)
        if (match != null) cleaned = cleaned.substring(match.range.first)
        return cleaned.trim()
    }
}
