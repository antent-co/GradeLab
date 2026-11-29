package st.agent.gradelab.util

import android.content.Context
import st.agent.gradelab.data.TemplatePreviewRenderer
import st.agent.gradelab.domain.StudentResult

/** 用导入的 HTML 模板渲染每位学生的报告，并与 PC 端占位符保持一致。 */
object HtmlReportRenderer {
    suspend fun exportAll(
        context: Context,
        html: String,
        results: List<StudentResult>,
        title: String,
    ): Int {
        if (html.isBlank()) return 0
        var count = 0
        for (result in results) {
            if (result.score == null && result.comment.isBlank()) continue
            val filled = fill(html, result)
            val bitmap = TemplatePreviewRenderer.render(context, filled) ?: continue
            if (ReportRenderer.saveBitmap(context, bitmap, result)) count += 1
            bitmap.recycle()
        }
        return count
    }

    private fun fill(html: String, result: StudentResult): String {
        val score = result.score ?: 0.0
        val values = linkedMapOf(
            "student_id" to result.studentId,
            "student_name" to result.name,
            "student_class" to "",
            "total_score" to formatScore(result.score),
            "score_color_class" to scoreClass(score),
            "level" to result.level,
            "comment" to result.comment,
            "project_topic" to "",
            "software_name" to "",
            "software_subtitle" to "",
            "software_type" to "",
            "tech_stack" to "",
            "software_theme" to "",
            "main_features" to "",
            "feature_highlights" to "",
            "feature_improvements" to "",
            "target_scope" to "",
            "target_audience" to "",
            "utility_highlights" to "",
            "utility_improvements" to "",
            "ui_appearance" to "",
            "ui_evaluation" to "",
            "feature_score" to "",
            "utility_score" to "",
            "ui_score" to "",
        )
        var text = html
        values.forEach { (key, value) ->
            text = text.replace("{{$key}}", escape(value))
        }
        return text.replace(Regex("\\{\\{[^{}]*\\}\\}"), "")
    }

    private fun formatScore(value: Double?): String {
        if (value == null) return ""
        return if (value == value.toInt().toDouble()) value.toInt().toString() else "%.1f".format(value)
    }

    private fun scoreClass(score: Double): String = when {
        score < 60 -> "score-red"
        score < 80 -> "score-yellow"
        score < 90 -> "score-green"
        score < 100 -> "score-bright-green"
        else -> "score-gold"
    }

    private fun escape(text: String): String = text
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace("\"", "&quot;")
}
