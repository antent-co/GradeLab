package st.agent.gradelab.data

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject

data class TemplateAnswer(val question: String, val answer: String)
data class TemplateQuestion(
    val done: Boolean,
    val title: String = "",
    val hint: String = "",
    val options: List<String> = emptyList(),
)

/** 模板创建助手：一次只问一个问题，选项可整组刷新或单个刷新。 */
object TemplateAi {
    const val MAX_STEPS = 6

    private const val SYSTEM_PROMPT = """你在帮一位老师设计 GradeLab 的「学生作业 / 成绩报告单模板」。
每次只问一个具体问题，并给出 3 个简短、互斥、可执行的选项。

规则：
1. 先看清模板类型与科目：
   - 教学批改面向语数英、理化生、史地政等学科作业与试卷，常见板块有基础知识、阅读理解、计算与证明、实验分析、作文或论述、错题与知识点；
   - 工程批改不限于计算机，也包含电子、机械、土木、设计、调研与实验报告等。
2. 只围绕报告单的排版与写法提问：主题与配色、个人信息区、分数与等级区、分项评分展示、评语区的语气与篇幅、版面顺序。
3. 不要问评分细则、扣分规则、及格线这类判分内容。
4. 选项要具体，例如「个人信息放在顶部左侧」而不是「合适的位置」；每条不超过 16 个汉字，彼此不重复，并贴合当前科目或专业。
5. 不要重复已经问过的问题。
6. 只输出 JSON，不要解释，不要 Markdown 代码块。

继续提问时输出：
{"done": false, "title": "问题", "hint": "一句补充说明", "options": ["选项1", "选项2", "选项3"]}

信息已经足够（一般 4 到 6 问）时输出：
{"done": true}
"""

    private const val FILL_SYSTEM = """你在把一轮问答整理成一张「学生作业 / 成绩报告单模板」的表格。
只输出 JSON，键固定为：name、mode、subject、theme、palette、profile、score、parts、comment、layout、extra。

要求：
1. mode 只能是「工程批改」或「教学批改」；
2. subject 写科目或专业，例如「语文」「数学」「物理」「计算机」「机械设计」；
3. 每个字段用 1~3 句具体、可执行的中文，不要留空；信息不足时给出合理默认值；
4. 内容聚焦报告单的排版与写法，不要写评分细则、扣分规则或及格线判定；
5. name 不超过 18 个字，能体现模板特点；
6. 不要输出 JSON 以外的任何内容。
"""

    private const val BUILD_SYSTEM = """你是 GradeLab 的「学生作业 / 成绩报告单模板」生成器，根据一张表格生成模板。
只输出 JSON：{"name": "模板名（不超过 18 字）", "mode": "engineering 或 teaching",
"summary": "一句话概述（不超过 40 字）", "prompt": "报告单写法要求"}

prompt 是生成学生报告单时给模型的写作要求：120~300 字，分条描述
报告主题与配色、个人信息区（姓名/学号/班级的位置与样式）、分数与等级区、
分项评分如何呈现、评语区的语气与篇幅、版面从上到下的顺序。

教学模板要贴合具体学科（语文的阅读与作文、数学的计算与证明、英语的听说读写、
理化生的实验与计算、史地政的材料分析等）；工程模板不限于计算机，
也要覆盖电子、机械、土木、设计、调研与实验报告。
不要写评分细则、扣分规则或及格线判定，不要输出 Markdown 代码块。
"""

    private const val PREVIEW_SYSTEM = """你是前端工程师，为 GradeLab 生成一份「成绩报告单」的 H5 预览页。
根据用户给出的模板要求与虚构数据，输出一个完整、单文件、可直接渲染的 HTML。

要求：
1. 只用内联样式或 <style>，不要外部图片、外链字体、CDN、JavaScript；
2. 页面按 900px 宽度设计，留白、层级与可读性要好；
3. 版式严格遵循模板要求：区块顺序、个人信息位置、分数展示方式、分项样式、评语位置与语气；
4. 必须展示给定的虚构数据，不要改成别的学生；
5. 只输出 HTML 源码，不要 Markdown 代码块，不要任何解释。
"""

    private fun contextText(answers: List<TemplateAnswer>): String {
        if (answers.isEmpty()) return "模板类型：尚未选择"
        val lines = mutableListOf("模板类型：${answers.first().answer}")
        val rest = answers.drop(1)
        if (rest.isNotEmpty()) {
            lines += "已经确定："
            lines += rest.map { "- ${it.question}：${it.answer}" }
        }
        return lines.joinToString("\n")
    }

    private fun cleanOptions(raw: JSONArray?, expect: Int = 3): List<String> {
        val options = mutableListOf<String>()
        if (raw != null) {
            for (index in 0 until raw.length()) {
                val text = raw.optString(index).trim()
                if (text.isNotEmpty() && text !in options) options += text
            }
        }
        if (options.size < 2) {
            throw IllegalStateException("模型没有给出可用的选项，请点「换一个」重试。")
        }
        return options.take(expect.coerceAtLeast(2))
    }

    private suspend fun call(
        config: ApiConfig,
        system: String,
        user: String,
    ): JSONObject = withContext(Dispatchers.IO) {
        val reply = LlmClient.complete(config, system, user, jsonMode = true)
        TemplateJson.extractObject(reply)
            ?: throw IllegalStateException("模型返回格式不是 JSON，请点「换一个」重试。")
    }

    suspend fun nextQuestion(
        config: ApiConfig,
        answers: List<TemplateAnswer>,
    ): TemplateQuestion {
        if (answers.size >= MAX_STEPS) return TemplateQuestion(done = true)
        val asked = answers.mapNotNull { it.question.takeIf { q -> q.isNotBlank() } }
        val user = buildString {
            appendLine("【当前进度】")
            appendLine(contextText(answers))
            appendLine()
            appendLine("【已经问过的问题】")
            if (asked.isEmpty()) appendLine("- 无") else asked.forEach { appendLine("- $it") }
            appendLine()
            append("请给出下一个问题。")
        }
        val data = call(config, SYSTEM_PROMPT, user)
        if (data.optBoolean("done")) return TemplateQuestion(done = true)
        val title = data.optString("title").trim()
        if (title.isBlank()) {
            throw IllegalStateException("模型没有返回问题，请点「换一个」重试。")
        }
        return TemplateQuestion(
            done = false,
            title = title,
            hint = data.optString("hint").trim(),
            options = cleanOptions(data.optJSONArray("options")),
        )
    }

    suspend fun refreshOptions(
        config: ApiConfig,
        question: TemplateQuestion,
        answers: List<TemplateAnswer>,
    ): List<String> {
        val user = buildString {
            appendLine("【模板类型】${answers.firstOrNull()?.answer.orEmpty()}")
            appendLine("【当前问题】${question.title}")
            appendLine("【原有选项】${question.options.joinToString("、").ifBlank { "无" }}")
            appendLine()
            append("请为这个问题换一组完全不同的选项，数量保持 3 个，")
            append("只输出 JSON：{\"options\": [\"选项1\", \"选项2\", \"选项3\"]}")
        }
        val data = call(config, SYSTEM_PROMPT, user)
        return cleanOptions(data.optJSONArray("options"))
    }

    suspend fun refreshSingleOption(
        config: ApiConfig,
        question: TemplateQuestion,
        answers: List<TemplateAnswer>,
        index: Int,
    ): String {
        val options = question.options
        val current = options.getOrNull(index).orEmpty()
        val user = buildString {
            appendLine("【模板类型】${answers.firstOrNull()?.answer.orEmpty()}")
            appendLine("【当前问题】${question.title}")
            appendLine("【已有选项】" + options.filterIndexed { i, _ -> i != index }.joinToString("、"))
            appendLine("【要替换的选项】$current")
            appendLine()
            append("请给一个全新的选项，含义不要和已有选项重复，不超过 16 个汉字，")
            append("只输出 JSON：{\"option\": \"新选项\"}")
        }
        val data = call(config, SYSTEM_PROMPT, user)
        val option = data.optString("option").trim()
        if (option.isBlank() || option in options) {
            throw IllegalStateException("没有拿到新的选项，请再试一次。")
        }
        return option
    }

    private fun qaText(answers: List<TemplateAnswer>): String =
        if (answers.isEmpty()) "（没有问答记录）"
        else answers.mapIndexed { index, item ->
            "${index + 1}. 问：${item.question}\n   答：${item.answer}"
        }.joinToString("\n")

    suspend fun fillFields(
        config: ApiConfig,
        answers: List<TemplateAnswer>,
    ): MutableMap<String, String> {
        val data = call(
            config,
            FILL_SYSTEM,
            "【问答结果】\n${qaText(answers)}\n\n请整理成模板表格 JSON。",
        )
        val fields = TemplateCatalog.emptyFields()
        fields.keys.forEach { key -> fields[key] = data.optString(key).trim() }
        if (fields["name"].isNullOrBlank()) fields["name"] = "我的批改模板"
        if (fields["mode"].isNullOrBlank()) fields["mode"] = "工程批改"
        return fields
    }

    suspend fun buildTemplate(
        config: ApiConfig,
        fields: Map<String, String>,
        sectionsText: String = "",
    ): JSONObject {
        val lines = TemplateCatalog.FIELDS.mapNotNull { field ->
            fields[field.key]?.trim()?.takeIf { it.isNotEmpty() }?.let { "- ${field.label}：$it" }
        }.toMutableList()
        if (sectionsText.isNotBlank()) lines += sectionsText.trim()
        if (lines.isEmpty()) throw IllegalStateException("还没有填写任何内容。")

        val data = call(
            config,
            BUILD_SYSTEM,
            "【模板内容】\n${lines.joinToString("\n")}\n\n请生成模板 JSON。",
        )
        val prompt = data.optString("prompt").trim()
        if (prompt.isBlank()) throw IllegalStateException("模型没有给出批改要求，请重试。")

        val name = data.optString("name").trim()
            .ifBlank { fields["name"].orEmpty().trim() }
            .ifBlank { "未命名模板" }
        val fieldsJson = JSONObject()
        fields.forEach { (key, value) -> fieldsJson.put(key, value) }
        return JSONObject()
            .put("name", name)
            .put("mode", TemplateCatalog.modeKey(fields["mode"].orEmpty()))
            .put("summary", data.optString("summary").trim())
            .put("prompt", prompt)
            .put("fields", fieldsJson)
    }

    private data class Mock(
        val name: String,
        val studentId: String,
        val studentClass: String,
        val subject: String,
        val score: String,
        val level: String,
        val parts: List<Pair<String, String>>,
        val comment: String,
    )

    private val ENGINEERING_MOCK = Mock(
        "张同学", "2024001", "软件工程 2 班", "计算机", "88", "B+",
        listOf("功能完整性" to "36 / 40", "实用性" to "34 / 40", "界面设计" to "18 / 20"),
        "功能实现完整，异常处理到位，界面层次清晰；建议补充数据校验，并为关键函数补上注释。",
    )

    private val TEACHING_MOCK = Mock(
        "李同学", "2024036", "高一（3）班", "语文", "92", "A-",
        listOf("基础知识" to "28 / 30", "阅读理解" to "32 / 35", "作文" to "32 / 35"),
        "文言文理解准确，答题条理清晰；作文立意不错，建议补充论据支撑，并注意书写规范。",
    )

    private fun fieldLines(fields: JSONObject): String =
        TemplateCatalog.FIELDS
            .filter { it.key != "name" && it.key != "mode" }
            .mapNotNull { field ->
                fields.optString(field.key).trim().takeIf { it.isNotEmpty() }
                    ?.let { "- ${field.label}：$it" }
            }
            .joinToString("\n")

    private fun sectionLines(sections: JSONArray): String {
        val lines = mutableListOf<String>()
        for (index in 0 until sections.length()) {
            val section = sections.optJSONObject(index) ?: continue
            val title = section.optString("title").trim()
            val items = section.optJSONArray("items") ?: continue
            for (itemIndex in 0 until items.length()) {
                val item = items.optJSONObject(itemIndex) ?: continue
                val value = item.optString("value").trim()
                if (value.isNotEmpty()) lines += "- $title｜${item.optString("label")}：$value"
            }
        }
        return lines.joinToString("\n")
    }

    private fun partLines(template: JSONObject, mock: Mock): String {
        val parts = mutableListOf<Pair<String, String>>()
        template.optJSONArray("parts")?.let { array ->
            for (index in 0 until array.length()) {
                val part = array.optJSONObject(index) ?: continue
                val label = part.optString("name").trim()
                if (label.isNotEmpty()) parts += label to part.optString("score").trim()
            }
        }
        val finalParts = parts.ifEmpty { mock.parts }
        return finalParts.joinToString("\n") { "- ${it.first}：${it.second}" }
    }

    suspend fun buildPreviewHtml(config: ApiConfig, template: JSONObject): String =
        withContext(Dispatchers.IO) {
            val prompt = template.optString("prompt").trim()
            val fields = template.optJSONObject("fields") ?: JSONObject()
            val sections = template.optJSONArray("sections") ?: JSONArray()
            val teaching = template.optString("mode") == "teaching"
            val mock = if (teaching) TEACHING_MOCK else ENGINEERING_MOCK
            val subject = fields.optString("subject").trim().ifBlank { mock.subject }

            val blocks = mutableListOf("【模板要求】")
            blocks += prompt.ifBlank { "（无，按学生报告单常规排版）" }
            val extra = listOf(fieldLines(fields), sectionLines(sections))
                .filter { it.isNotBlank() }.joinToString("\n")
            if (extra.isNotBlank()) {
                blocks += "\n【模板设置】"
                blocks += extra
            }
            blocks += "\n【虚构数据（必须原样使用）】"
            blocks += "姓名：${mock.name}"
            blocks += "学号：${mock.studentId}"
            blocks += "班级：${mock.studentClass}"
            blocks += "科目 / 专业：$subject"
            blocks += "总分：${mock.score} / 100　等级：${mock.level}"
            blocks += "分项得分："
            blocks += partLines(template, mock)
            blocks += "评语：${mock.comment}"
            blocks += "\n请直接输出 HTML 源码。"

            val reply = LlmClient.complete(
                config,
                PREVIEW_SYSTEM,
                blocks.joinToString("\n"),
                jsonMode = false,
            )
            val html = TemplateJson.cleanHtml(reply)
            if (!html.contains("<") || !html.contains(">")) {
                throw IllegalStateException("模型没有给出可用的 HTML，请重试。")
            }
            html
        }
}
