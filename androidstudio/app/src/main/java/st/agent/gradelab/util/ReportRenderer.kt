package st.agent.gradelab.util

import android.content.ContentValues
import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.RectF
import android.graphics.Typeface
import android.os.Build
import android.os.Environment
import android.provider.MediaStore
import st.agent.gradelab.domain.StudentResult
import java.io.File
import java.io.FileOutputStream
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/** 用 Canvas 画一张与桌面端同风格的报告，保存到相册（Android 10+）。 */
object ReportRenderer {
    private const val W = 1240
    private const val H = 1754

    fun exportAll(context: Context, results: List<StudentResult>, title: String): Int {
        var count = 0
        for (result in results) {
            if (result.score == null && result.comment.isBlank()) continue
            val bitmap = runCatching { render(result, title) }.getOrNull() ?: continue
            if (save(context, bitmap, result)) count++
            bitmap.recycle()
        }
        return count
    }

    private fun render(result: StudentResult, title: String): Bitmap {
        val bitmap = Bitmap.createBitmap(W, H, Bitmap.Config.ARGB_8888)
        val canvas = Canvas(bitmap)
        canvas.drawColor(Color.parseColor("#F4F6FB"))

        val fill = Paint(Paint.ANTI_ALIAS_FLAG)
        val text = Paint(Paint.ANTI_ALIAS_FLAG).apply { typeface = Typeface.DEFAULT }

        fill.color = Color.parseColor("#3D6FE0")
        canvas.drawRect(0f, 0f, W.toFloat(), 220f, fill)

        text.color = Color.WHITE
        text.typeface = Typeface.DEFAULT_BOLD
        text.textSize = 56f
        canvas.drawText("批改报告", 72f, 118f, text)

        text.typeface = Typeface.DEFAULT
        text.textSize = 26f
        canvas.drawText(title.take(30), 74f, 168f, text)

        text.textSize = 22f
        text.color = Color.argb(200, 255, 255, 255)
        val today = SimpleDateFormat("yyyy-MM-dd", Locale.getDefault()).format(Date())
        canvas.drawText(today, 74f, 200f, text)

        fill.color = Color.WHITE
        canvas.drawRoundRect(RectF(56f, 270f, W - 56f, 620f), 28f, 28f, fill)

        text.color = Color.parseColor("#6B7280")
        text.textSize = 24f
        canvas.drawText("学生姓名", 100f, 340f, text)

        text.color = Color.parseColor("#111827")
        text.typeface = Typeface.DEFAULT_BOLD
        text.textSize = 52f
        canvas.drawText(result.name.ifBlank { "—" }, 100f, 410f, text)

        text.typeface = Typeface.DEFAULT
        text.textSize = 24f
        text.color = Color.parseColor("#6B7280")
        canvas.drawText("学号", 100f, 470f, text)

        text.color = Color.parseColor("#111827")
        text.textSize = 30f
        canvas.drawText(result.studentId.ifBlank { "—" }, 100f, 512f, text)

        text.color = Color.parseColor("#3D6FE0")
        text.typeface = Typeface.DEFAULT_BOLD
        text.textSize = 120f
        canvas.drawText(result.score?.let { CsvExporter.formatScore(it) } ?: "—", 780f, 470f, text)

        if (result.level.isNotBlank()) {
            fill.color = Color.parseColor("#E1EAFF")
            canvas.drawRoundRect(RectF(820f, 500f, 1080f, 580f), 40f, 40f, fill)
            text.color = Color.parseColor("#0B2A66")
            text.textSize = 34f
            text.typeface = Typeface.DEFAULT_BOLD
            drawCentered(canvas, result.level, RectF(820f, 500f, 1080f, 580f), text)
        }

        var y = 670f
        val details = result.details.take(8)
        if (details.isNotEmpty()) {
            val height = 110f + details.size * 64f
            fill.color = Color.WHITE
            canvas.drawRoundRect(RectF(56f, y, W - 56f, y + height), 28f, 28f, fill)

            text.color = Color.parseColor("#111827")
            text.typeface = Typeface.DEFAULT_BOLD
            text.textSize = 30f
            canvas.drawText("分项得分", 100f, y + 56f, text)

            text.typeface = Typeface.DEFAULT
            var rowY = y + 110f
            for (item in details) {
                text.color = Color.parseColor("#111827")
                text.textSize = 26f
                canvas.drawText(item.item.take(16), 100f, rowY, text)

                text.color = Color.parseColor("#6B7280")
                text.textSize = 22f
                canvas.drawText(item.note.take(20), 520f, rowY, text)

                text.color = Color.parseColor("#3D6FE0")
                text.typeface = Typeface.DEFAULT_BOLD
                text.textSize = 26f
                canvas.drawText(
                    item.score?.let { CsvExporter.formatScore(it) } ?: "—",
                    W - 160f,
                    rowY,
                    text,
                )
                text.typeface = Typeface.DEFAULT
                rowY += 64f
            }
            y += height + 28f
        }

        val commentHeight = (H - 150f - y).coerceAtLeast(260f)
        fill.color = Color.WHITE
        canvas.drawRoundRect(RectF(56f, y, W - 56f, y + commentHeight), 28f, 28f, fill)

        text.color = Color.parseColor("#111827")
        text.typeface = Typeface.DEFAULT_BOLD
        text.textSize = 30f
        canvas.drawText("评语", 100f, y + 56f, text)

        text.typeface = Typeface.DEFAULT
        text.textSize = 26f
        text.color = Color.parseColor("#111827")
        drawWrapped(
            canvas,
            result.comment.ifBlank { "暂无评语" },
            100f,
            y + 110f,
            (W - 200).toFloat(),
            42f,
            ((commentHeight - 130f) / 42f).toInt().coerceAtLeast(1),
            text,
        )

        text.textSize = 22f
        text.color = Color.parseColor("#9AA0A6")
        val stamp = SimpleDateFormat("yyyy-MM-dd HH:mm", Locale.getDefault()).format(Date())
        drawCentered(
            canvas,
            "GradeLab · 生成于 $stamp",
            RectF(0f, H - 110f, W.toFloat(), H - 50f),
            text,
        )

        return bitmap
    }

    private fun drawWrapped(
        canvas: Canvas,
        value: String,
        x: Float,
        startY: Float,
        maxWidth: Float,
        lineHeight: Float,
        maxLines: Int,
        paint: Paint,
    ) {
        val line = StringBuilder()
        var y = startY
        var lines = 0
        for (ch in value) {
            if (ch == '\n') {
                canvas.drawText(line.toString(), x, y, paint)
                line.clear()
                y += lineHeight
                lines += 1
                if (lines >= maxLines) return
                continue
            }
            val next = line.toString() + ch
            if (paint.measureText(next) > maxWidth) {
                canvas.drawText(line.toString(), x, y, paint)
                line.clear()
                line.append(ch)
                y += lineHeight
                lines += 1
                if (lines >= maxLines) return
            } else {
                line.append(ch)
            }
        }
        if (line.isNotEmpty() && lines < maxLines) {
            canvas.drawText(line.toString(), x, y, paint)
        }
    }

    private fun drawCentered(canvas: Canvas, value: String, rect: RectF, paint: Paint) {
        val x = rect.centerX() - paint.measureText(value) / 2f
        val y = rect.centerY() - (paint.descent() + paint.ascent()) / 2f
        canvas.drawText(value, x, y, paint)
    }

    internal fun saveBitmap(context: Context, bitmap: Bitmap, result: StudentResult): Boolean =
        save(context, bitmap, result)

    private fun save(context: Context, bitmap: Bitmap, result: StudentResult): Boolean {
        val safeName = result.name.ifBlank { result.key }
            .replace(Regex("[\\\\/:*?\"<>|\\r\\n]"), "_")
        val fileName = "GradeLab_${safeName}_报告.png"

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            val resolver = context.contentResolver
            val values = ContentValues().apply {
                put(MediaStore.Images.Media.DISPLAY_NAME, fileName)
                put(MediaStore.Images.Media.MIME_TYPE, "image/png")
                put(MediaStore.Images.Media.RELATIVE_PATH, "Pictures/GradeLab")
                put(MediaStore.Images.Media.IS_PENDING, 1)
            }
            val uri = resolver.insert(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, values)
                ?: return false
            val ok = runCatching {
                resolver.openOutputStream(uri)?.use {
                    bitmap.compress(Bitmap.CompressFormat.PNG, 100, it)
                } ?: false
            }.getOrDefault(false)
            if (ok) {
                values.clear()
                values.put(MediaStore.Images.Media.IS_PENDING, 0)
                resolver.update(uri, values, null, null)
            } else {
                runCatching { resolver.delete(uri, null, null) }
            }
            return ok
        }

        val dir = File(context.getExternalFilesDir(Environment.DIRECTORY_PICTURES), "GradeLab")
        dir.mkdirs()
        return runCatching {
            FileOutputStream(File(dir, fileName)).use {
                bitmap.compress(Bitmap.CompressFormat.PNG, 100, it)
            }
        }.isSuccess
    }
}
