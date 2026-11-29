package st.agent.gradelab.data

import android.content.Context
import android.graphics.Bitmap
import org.json.JSONObject
import java.io.File
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/**
 * 模板存储：filesDir/templates
 * 一个模板 = 一份 JSON + 一张可选预览 PNG，字段与 PC 端保持一致。
 */
class TemplateStore(private val context: Context) {
    val root: File = File(context.filesDir, "templates").apply { mkdirs() }

    private val TEMPLATE_ID = Regex("^[A-Za-z0-9_-]{1,64}$")

    fun list(): List<GradeTemplate> =
        root.listFiles { file -> file.isFile && file.extension == "json" }
            .orEmpty()
            .mapNotNull { readFile(it) }
            .sortedByDescending { it.createdAt }

    fun load(id: String): GradeTemplate? {
        if (!TEMPLATE_ID.matches(id)) return null
        val file = File(root, "$id.json")
        return if (file.isFile) readFile(file) else null
    }

    fun previewFile(template: GradeTemplate): File? {
        val name = File(template.preview).name
        if (name.isBlank()) return null
        val file = File(root, name).canonicalFile
        val base = root.canonicalFile
        if (!file.path.startsWith(base.path + File.separator)) return null
        return file.takeIf { it.isFile }
    }

    fun save(json: JSONObject, preview: Bitmap? = null): GradeTemplate {
        val data = JSONObject(json.toString())
        if (data.optString("id").isBlank()) data.put("id", uniqueId())
        if (data.optString("created_at").isBlank()) {
            data.put("created_at", now())
        }
        if (preview != null) {
            val name = "${data.getString("id")}.png"
            File(root, name).outputStream().use { output ->
                preview.compress(Bitmap.CompressFormat.PNG, 100, output)
            }
            data.put("preview", name)
        }
        File(root, "${data.getString("id")}.json")
            .writeText(data.toString(2), Charsets.UTF_8)
        return GradeTemplate(data)
    }

    fun delete(template: GradeTemplate) {
        if (!TEMPLATE_ID.matches(template.id)) return
        File(root, "${template.id}.json").delete()
        previewFile(template)?.delete()
    }

    fun importJson(text: String): GradeTemplate {
        val data = JSONObject(text)
        data.remove("id")
        data.put("id", uniqueId())
        data.put("created_at", now())
        data.put("imported_from", "外部 JSON")
        File(root, "${data.getString("id")}.json")
            .writeText(data.toString(2), Charsets.UTF_8)
        return GradeTemplate(data)
    }

    fun importHtml(name: String, html: String): GradeTemplate {
        val data = JSONObject()
            .put("name", uniqueName(name.ifBlank { "未命名" }))
            .put("mode", "engineering")
            .put("kind", "html")
            .put("html", html)
            .put("summary", "导入的 HTML 模板")
            .put("prompt", "")
            .put("fields", JSONObject().put("mode", "工程批改"))
        return save(data)
    }

    /** 名称去重：未命名 → 未命名1 → 未命名2 … */
    fun uniqueName(base: String): String {
        val wanted = base.trim().ifBlank { "未命名" }
        val names = list().map { it.name }.toSet()
        if (wanted !in names) return wanted
        var index = 1
        while ("$wanted$index" in names) index += 1
        return "$wanted$index"
    }

    private fun readFile(file: File): GradeTemplate? = runCatching {
        val data = JSONObject(file.readText(Charsets.UTF_8))
        if (data.optString("id").isBlank()) {
            data.put("id", file.nameWithoutExtension)
        }
        GradeTemplate(data)
    }.getOrNull()

    private fun uniqueId(): String {
        val base = SimpleDateFormat("yyyyMMdd_HHmmss", Locale.CHINA).format(Date())
        var candidate = base
        var index = 2
        while (File(root, "$candidate.json").exists()) {
            candidate = "${base}_$index"
            index += 1
        }
        return candidate
    }

    private fun now(): String =
        SimpleDateFormat("yyyy-MM-dd HH:mm", Locale.CHINA).format(Date())
}
