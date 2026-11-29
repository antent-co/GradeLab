package st.agent.gradelab.lan

import java.io.File
import java.util.zip.ZipInputStream

/** 安全解压 zip：挡路径穿越、盘符、设备名，并限制体积与数量。 */
object ZipExtractor {
    private const val MAX_BYTES = 300L * 1024 * 1024
    private const val MAX_FILES = 2000
    private val RESERVED = setOf(
        "CON", "PRN", "AUX", "NUL",
        "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8", "COM9",
        "LPT1", "LPT2", "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8", "LPT9",
    )

    fun extract(zip: File, target: File): Int {
        val root = target.canonicalFile
        root.mkdirs()
        var count = 0
        var total = 0L
        ZipInputStream(zip.inputStream().buffered()).use { input ->
            while (true) {
                val entry = input.nextEntry ?: break
                if (entry.isDirectory) continue
                val parts = entry.name.replace('\\', '/')
                    .split('/')
                    .filter { it.isNotEmpty() && it != "." }
                if (parts.isEmpty()) continue
                if (parts.first() == "__MACOSX" || parts.last() == ".DS_Store") continue
                if (parts.any { it == ".." || badSegment(it) }) continue

                val destination = File(root, parts.joinToString(File.separator)).canonicalFile
                if (!destination.path.startsWith(root.path + File.separator)) continue
                destination.parentFile?.mkdirs()

                var written = 0L
                destination.outputStream().use { output ->
                    val buffer = ByteArray(64 * 1024)
                    while (true) {
                        val read = input.read(buffer)
                        if (read <= 0) break
                        written += read
                        total += read
                        if (total > MAX_BYTES) {
                            throw IllegalArgumentException("压缩包解压后体积过大，请拆分后再传。")
                        }
                        output.write(buffer, 0, read)
                    }
                }
                count += 1
                if (count > MAX_FILES) {
                    throw IllegalArgumentException("压缩包内文件过多，请拆分后再传。")
                }
            }
        }
        if (count == 0) throw IllegalArgumentException("压缩包里没有可用文件。")
        return count
    }

    private fun badSegment(name: String): Boolean {
        if (name.isEmpty()) return true
        if (name.contains(':')) return true
        if (name.any { it.code < 32 }) return true
        return name.substringBefore('.').uppercase() in RESERVED
    }
}
