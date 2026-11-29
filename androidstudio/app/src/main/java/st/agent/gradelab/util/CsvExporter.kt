package st.agent.gradelab.util

import android.content.Context
import android.content.Intent
import androidx.core.content.FileProvider
import st.agent.gradelab.domain.StudentResult
import java.io.File
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

object CsvExporter {
    /** 生成 CSV 并调起系统分享。 */
    fun share(context: Context, results: List<StudentResult>) {
        val stamp = SimpleDateFormat("yyyyMMdd_HHmmss", Locale.getDefault()).format(Date())
        val file = File(context.cacheDir, "GradeLab_成绩单_$stamp.csv")
        val builder = StringBuilder()
        builder.append('\uFEFF')
        builder.append("学号,姓名,总分,等级,评语,状态\n")
        for (result in results) {
            builder.append(csv(result.studentId)).append(',')
                .append(csv(result.name)).append(',')
                .append(result.score?.let { formatScore(it) } ?: "").append(',')
                .append(csv(result.level)).append(',')
                .append(csv(result.comment)).append(',')
                .append(
                    csv(
                        result.status.ifBlank {
                            if (result.error.isBlank()) "正常" else "失败"
                        },
                    ),
                )
                .append('\n')
        }
        file.writeText(builder.toString())

        val uri = FileProvider.getUriForFile(
            context,
            "${context.packageName}.fileprovider",
            file,
        )
        val send = Intent(Intent.ACTION_SEND).apply {
            type = "text/csv"
            putExtra(Intent.EXTRA_STREAM, uri)
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        }
        context.startActivity(
            Intent.createChooser(send, "导出成绩单").addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
        )
    }

    fun formatScore(value: Double): String =
        if (value == value.toLong().toDouble()) value.toLong().toString() else "%.1f".format(value)

    private fun csv(value: String): String = "\"" + value.replace("\"", "\"\"") + "\""
}
