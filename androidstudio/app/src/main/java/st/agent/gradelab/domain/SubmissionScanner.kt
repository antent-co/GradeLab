package st.agent.gradelab.domain

import android.content.Context
import android.net.Uri
import androidx.documentfile.provider.DocumentFile
import java.io.BufferedInputStream
import java.util.zip.ZipInputStream

/**
 * 通过 SAF 扫描工作区：
 * - 一人一目录：每个子目录一份提交
 * - 平铺：目录里直接放「学号_姓名_题名.ext」，每个文件一份提交
 * - 外层只套了一层目录（如 学生/作业）时自动下钻
 */
object SubmissionScanner {
    private val CODE_EXT = setOf(
        "py", "pyw", "java", "kt", "kts", "c", "h", "cpp", "cc", "hpp", "cs",
        "js", "jsx", "ts", "tsx", "vue", "html", "htm", "css", "scss", "less",
        "php", "go", "rs", "rb", "swift", "m", "sql", "sh", "bat", "ps1",
        "gradle", "cmake", "lua", "dart", "json", "xml", "yml", "yaml",
        "toml", "ini", "cfg",
    )
    private val TEXT_EXT = CODE_EXT + setOf("txt", "md", "csv")
    private val SKIP_DIRS = setOf(
        ".smartgrader", "__pycache__", ".git", ".idea", ".gradle",
        "node_modules", "venv", ".venv", "build", "dist", "out", "bin", "obj", "target",
    )
    private val FLAT_PATTERN = Regex("^\\d{6,}[_\\-]")
    private val NAME_PATTERN = Regex("^(\\d{6,})[_\\-\\s]+([^_\\-\\s]+)")

    private const val MAX_FILE_CHARS = 20_000
    private const val MAX_TOTAL_CHARS = 60_000

    /** 从「学号_姓名_题名」中解析学号与姓名；解析不到时返回空学号 + 原串。 */
    fun parseName(key: String): Pair<String, String> {
        val match = NAME_PATTERN.find(key) ?: return "" to key
        return match.groupValues[1] to match.groupValues[2]
    }

    fun scan(context: Context, tree: Uri): List<Submission> {
        val root = DocumentFile.fromTreeUri(context, tree) ?: return emptyList()
        return scanDirectory(root, depth = 0)
    }

    private fun scanDirectory(root: DocumentFile, depth: Int): List<Submission> {
        val children = runCatching { root.listFiles().toList() }.getOrDefault(emptyList())
        val dirs = children.filter { it.isDirectory && isUsableDir(it.name) }
        val files = children.filter { it.isFile && isSupported(it.name) }

        val flat = files.filter { FLAT_PATTERN.containsMatchIn(it.name.orEmpty()) }
        if (flat.size >= 2) {
            return flat.map {
                Submission(it.name.orEmpty(), listOf(it.uri), root.uri)
            }
        }

        val perDir = mutableListOf<Pair<DocumentFile, List<Uri>>>()
        for (dir in dirs) {
            val inside = collectFiles(dir)
            if (inside.isNotEmpty()) perDir += dir to inside
        }

        if (perDir.size >= 2) {
            return perDir.map { (dir, inside) ->
                Submission(dir.name.orEmpty(), inside, dir.uri)
            }
        }

        if (perDir.size == 1 && depth < 2) {
            val (dir, _) = perDir.first()
            if (files.isEmpty() || hasFlatSubmissions(dir)) {
                return scanDirectory(dir, depth + 1)
            }
        }

        if (perDir.size == 1) {
            val (dir, inside) = perDir.first()
            return listOf(Submission(dir.name.orEmpty(), inside, dir.uri))
        }

        if (files.isNotEmpty()) {
            return listOf(
                Submission(root.name ?: "提交", files.map { it.uri }, root.uri),
            )
        }
        return emptyList()
    }

    private fun hasFlatSubmissions(dir: DocumentFile): Boolean {
        val children = runCatching { dir.listFiles().toList() }.getOrDefault(emptyList())
        return children.count {
            it.isFile && isSupported(it.name) &&
                FLAT_PATTERN.containsMatchIn(it.name.orEmpty())
        } >= 2
    }

    private fun collectFiles(dir: DocumentFile, depth: Int = 0): List<Uri> {
        if (depth > 4) return emptyList()
        val out = mutableListOf<Uri>()
        val children = runCatching { dir.listFiles().toList() }.getOrDefault(emptyList())
        for (child in children) {
            val name = child.name ?: continue
            if (child.isDirectory) {
                if (!isUsableDir(name)) continue
                out += collectFiles(child, depth + 1)
            } else if (isSupported(name)) {
                out += child.uri
            }
        }
        return out
    }

    /** 读取单个文档（考卷 / 参考答案 / 规则）的文本。 */
    fun readDocument(context: Context, uri: Uri): String {
        val name = DocumentFile.fromSingleUri(context, uri)?.name
            ?: uri.lastPathSegment.orEmpty()
        return runCatching { extractText(context, uri, name) }.getOrElse { "" }
    }

    /** 读取表格模板：xlsx 取共享字符串，csv 直接当文本。 */
    fun readSpreadsheet(context: Context, uri: Uri): String {
        val name = DocumentFile.fromSingleUri(context, uri)?.name
            ?: uri.lastPathSegment.orEmpty()
        val ext = extension(name)
        return runCatching {
            if (ext == "xlsx" || ext == "xlsm") readXlsx(context, uri)
            else extractText(context, uri, name)
        }.getOrElse { "" }
    }

    private fun readXlsx(context: Context, uri: Uri): String {
        context.contentResolver.openInputStream(uri)?.use { input ->
            ZipInputStream(BufferedInputStream(input)).use { zip ->
                var shared = ""
                var sheet = ""
                while (true) {
                    val entry = zip.nextEntry ?: break
                    val entryName = entry.name ?: continue
                    when {
                        entryName == "xl/sharedStrings.xml" ->
                            shared = zip.readBytes().toString(Charsets.UTF_8)

                        entryName.startsWith("xl/worksheets/sheet") && sheet.isEmpty() ->
                            sheet = zip.readBytes().toString(Charsets.UTF_8)
                    }
                }
                val pattern = Regex("<t[^>]*>(.*?)</t>", RegexOption.DOT_MATCHES_ALL)
                val sharedValues = pattern.findAll(shared)
                    .map { it.groupValues[1].trim() }
                    .filter { it.isNotEmpty() }
                    .toList()
                if (sharedValues.isNotEmpty()) return sharedValues.joinToString(" | ")

                return pattern.findAll(sheet)
                    .map { it.groupValues[1].trim() }
                    .filter { it.isNotEmpty() }
                    .joinToString(" | ")
            }
        }
        return ""
    }

    /** 把一份提交里的文件拼成文本，超长截断。 */
    fun readContent(context: Context, submission: Submission): String {
        val blocks = mutableListOf<String>()
        var total = 0
        for (uri in submission.files) {
            if (total >= MAX_TOTAL_CHARS) break
            val name = DocumentFile.fromSingleUri(context, uri)?.name
                ?: uri.lastPathSegment.orEmpty()
            val text = runCatching { extractText(context, uri, name) }
                .getOrElse { "读取失败：${it.message}" }
            if (text.isBlank()) continue
            val limited = text.take(minOf(MAX_FILE_CHARS, MAX_TOTAL_CHARS - total))
            total += limited.length
            blocks += "【文件：$name】\n$limited"
        }
        return blocks.joinToString("\n\n")
    }

    private fun extractText(context: Context, uri: Uri, name: String): String {
        if (extension(name) == "docx") return readDocx(context, uri)
        return context.contentResolver.openInputStream(uri)
            ?.bufferedReader()
            ?.use { it.readText() }
            .orEmpty()
    }

    /** docx 本质是 zip，直接读 word/document.xml，免去引入重型解析库。 */
    private fun readDocx(context: Context, uri: Uri): String {
        context.contentResolver.openInputStream(uri)?.use { input ->
            ZipInputStream(BufferedInputStream(input)).use { zip ->
                while (true) {
                    val entry = zip.nextEntry ?: break
                    if (entry.name == "word/document.xml") {
                        val xml = zip.readBytes().toString(Charsets.UTF_8)
                        return xml
                            .replace("</w:p>", "\n")
                            .replace("<w:br/>", "\n")
                            .replace(Regex("<[^>]+>"), "")
                            .replace("&amp;", "&")
                            .replace("&lt;", "<")
                            .replace("&gt;", ">")
                            .trim()
                    }
                }
            }
        }
        return ""
    }

    private fun isUsableDir(name: String?): Boolean {
        val value = name ?: return false
        return !value.startsWith(".") && value !in SKIP_DIRS
    }

    private fun isSupported(name: String?): Boolean {
        if (name == null) return false
        val ext = extension(name)
        return ext in TEXT_EXT || ext == "docx"
    }

    private fun extension(name: String): String =
        name.substringAfterLast('.', "").lowercase()
}
