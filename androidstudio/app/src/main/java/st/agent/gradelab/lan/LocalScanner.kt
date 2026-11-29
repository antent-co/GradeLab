package st.agent.gradelab.lan

import java.io.File
import java.util.zip.ZipInputStream

data class LocalSubmission(val key: String, val files: List<File>)

/** 局域网工作区的文件扫描与文本读取（File 版，不依赖 SAF）。 */
object LocalScanner {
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

    fun parseName(key: String): Pair<String, String> {
        val match = NAME_PATTERN.find(key) ?: return "" to key
        return match.groupValues[1] to match.groupValues[2]
    }

    fun scan(root: File): List<LocalSubmission> {
        if (!root.isDirectory) return emptyList()
        return scanDirectory(root, 0)
    }

    private fun scanDirectory(root: File, depth: Int): List<LocalSubmission> {
        val children = root.listFiles()?.toList().orEmpty()
        val dirs = children.filter { it.isDirectory && usable(it.name) }
        val files = children.filter { it.isFile && supported(it.name) }

        val flat = files.filter { FLAT_PATTERN.containsMatchIn(it.name) }
        if (flat.size >= 2) {
            return flat.map { LocalSubmission(it.name, listOf(it)) }
        }

        val perDir = dirs.mapNotNull { dir ->
            val inside = collectFiles(dir)
            if (inside.isEmpty()) null else dir to inside
        }

        if (perDir.size >= 2) {
            return perDir.map { (dir, inside) -> LocalSubmission(dir.name, inside) }
        }

        if (perDir.size == 1 && depth < 2) {
            val (dir, _) = perDir.first()
            if (files.isEmpty() || hasFlat(dir)) {
                return scanDirectory(dir, depth + 1)
            }
        }

        if (perDir.size == 1) {
            val (dir, inside) = perDir.first()
            return listOf(LocalSubmission(dir.name, inside))
        }

        if (files.isNotEmpty()) {
            return listOf(LocalSubmission(root.name, files))
        }
        return emptyList()
    }

    private fun hasFlat(dir: File): Boolean {
        val count = dir.listFiles()?.count {
            it.isFile && supported(it.name) && FLAT_PATTERN.containsMatchIn(it.name)
        } ?: 0
        return count >= 2
    }

    private fun collectFiles(dir: File, depth: Int = 0): List<File> {
        if (depth > 4) return emptyList()
        val out = mutableListOf<File>()
        dir.listFiles()?.forEach { child ->
            if (child.isDirectory) {
                if (usable(child.name)) out += collectFiles(child, depth + 1)
            } else if (supported(child.name)) {
                out += child
            }
        }
        return out
    }

    fun readContent(submission: LocalSubmission): String {
        val blocks = mutableListOf<String>()
        var total = 0
        for (file in submission.files) {
            if (total >= MAX_TOTAL_CHARS) break
            val text = runCatching { readText(file) }.getOrElse { "读取失败：${it.message}" }
            if (text.isBlank()) continue
            val limited = text.take(minOf(MAX_FILE_CHARS, MAX_TOTAL_CHARS - total))
            total += limited.length
            blocks += "【文件：${file.name}】\n$limited"
        }
        return blocks.joinToString("\n\n")
    }

    fun readText(file: File): String {
        return when (file.extension.lowercase()) {
            "docx" -> readDocx(file)
            "xlsx", "xlsm" -> readSpreadsheet(file)
            else -> file.readText(Charsets.UTF_8)
        }
    }

    fun readSpreadsheet(file: File): String {
        return runCatching {
            ZipInputStream(file.inputStream().buffered()).use { zip ->
                var shared = ""
                var sheet = ""
                while (true) {
                    val entry = zip.nextEntry ?: break
                    val name = entry.name ?: continue
                    when {
                        name == "xl/sharedStrings.xml" ->
                            shared = zip.readBytes().toString(Charsets.UTF_8)

                        name.startsWith("xl/worksheets/sheet") && sheet.isEmpty() ->
                            sheet = zip.readBytes().toString(Charsets.UTF_8)
                    }
                }
                val pattern = Regex("<t[^>]*>(.*?)</t>", RegexOption.DOT_MATCHES_ALL)
                val sharedValues = pattern.findAll(shared)
                    .map { it.groupValues[1].trim() }
                    .filter { it.isNotEmpty() }
                    .toList()
                if (sharedValues.isNotEmpty()) sharedValues.joinToString(" | ")
                else pattern.findAll(sheet)
                    .map { it.groupValues[1].trim() }
                    .filter { it.isNotEmpty() }
                    .joinToString(" | ")
            }
        }.getOrElse { "" }
    }

    private fun readDocx(file: File): String {
        ZipInputStream(file.inputStream().buffered()).use { zip ->
            while (true) {
                val entry = zip.nextEntry ?: break
                if (entry.name == "word/document.xml") {
                    return zip.readBytes().toString(Charsets.UTF_8)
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
        return ""
    }

    private fun usable(name: String): Boolean =
        !name.startsWith(".") && name !in SKIP_DIRS

    private fun supported(name: String): Boolean {
        if (name.startsWith(".")) return false
        val ext = name.substringAfterLast('.', "").lowercase()
        return ext in TEXT_EXT || ext == "docx" || ext == "xlsx" || ext == "xlsm"
    }
}
