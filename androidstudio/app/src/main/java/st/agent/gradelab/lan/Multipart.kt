package st.agent.gradelab.lan

import fi.iki.elonen.NanoHTTPD
import java.io.File
import java.io.RandomAccessFile

class MultipartFile(val field: String, val name: String, val file: File)

class MultipartForm(
    val fields: MutableMap<String, String> = mutableMapOf(),
    val files: MutableList<MultipartFile> = mutableListOf(),
)

/**
 * 手写 multipart 解析：NanoHTTPD 自带的 parseBody 同名字段会互相覆盖，
 * 而网页端需要一次传多个 files。
 */
object MultipartParser {
    private const val MAX_BODY = 100L * 1024 * 1024
    private const val MAX_FIELD = 1L * 1024 * 1024

    fun parse(session: NanoHTTPD.IHTTPSession, tempDir: File): MultipartForm {
        val contentType = session.headers["content-type"].orEmpty()
        val length = session.headers["content-length"]?.trim()?.toLongOrNull() ?: -1L
        return parseStream(contentType, session.inputStream, tempDir, length)
    }

    internal fun parseStream(
        contentType: String,
        input: java.io.InputStream,
        tempDir: File,
        contentLength: Long = -1L,
    ): MultipartForm {
        val boundary = Regex("boundary=\"?([^\";]+)\"?").find(contentType)
            ?.groupValues?.get(1)
            ?: throw IllegalArgumentException("缺少 multipart 边界")
        if (contentLength > MAX_BODY) throw IllegalArgumentException("上传内容过大，请分批提交。")
        tempDir.mkdirs()
        val body = File.createTempFile("upload_", ".bin", tempDir)
        try {
            var total = 0L
            var remaining = if (contentLength > 0) contentLength else Long.MAX_VALUE
            body.outputStream().use { output ->
                val buffer = ByteArray(64 * 1024)
                while (remaining > 0) {
                    val want = minOf(buffer.size.toLong(), remaining).toInt()
                    val read = input.read(buffer, 0, want)
                    if (read <= 0) break
                    total += read
                    remaining -= read
                    if (total > MAX_BODY) throw IllegalArgumentException("上传内容过大，请分批提交。")
                    output.write(buffer, 0, read)
                }
            }
            return parseBody(body, boundary, tempDir)
        } finally {
            body.delete()
        }
    }

    private fun parseBody(body: File, boundary: String, tempDir: File): MultipartForm {
        val form = MultipartForm()
        RandomAccessFile(body, "r").use { raf ->
            val delimiter = "--$boundary".toByteArray(Charsets.UTF_8)
            var pos = indexOf(raf, delimiter, 0)
            if (pos < 0) throw IllegalArgumentException("multipart 数据不完整")
            pos += delimiter.size

            while (pos < raf.length()) {
                // 跳过边界后的 CRLF；遇到 "--" 表示结束
                val tail = ByteArray(2)
                raf.seek(pos)
                if (raf.read(tail) == 2 && tail[0] == '-'.code.toByte() && tail[1] == '-'.code.toByte()) {
                    break
                }
                if (tail[0] == '\r'.code.toByte() && tail[1] == '\n'.code.toByte()) pos += 2

                var headerEnd = -1L
                var cursor = pos
                var window = 0
                val headerBytes = java.io.ByteArrayOutputStream()
                while (cursor < raf.length()) {
                    raf.seek(cursor)
                    val value = raf.read()
                    if (value < 0) break
                    cursor += 1
                    headerBytes.write(value)
                    window = ((window shl 8) or (value and 0xFF)) and 0xFFFFFFFF.toInt()
                    if (window == 0x0D0A0D0A) {
                        headerEnd = cursor
                        break
                    }
                }
                if (headerEnd < 0) break

                val headers = String(headerBytes.toByteArray(), Charsets.UTF_8)
                    .split("\r\n")
                    .filter { it.isNotBlank() }
                val disposition = headers.firstOrNull {
                    it.startsWith("content-disposition", ignoreCase = true)
                }.orEmpty()
                val field = Regex("name=\"([^\"]*)\"").find(disposition)?.groupValues?.get(1).orEmpty()
                val fileName = Regex("filename=\"([^\"]*)\"").find(disposition)
                    ?.groupValues?.get(1)
                    .orEmpty()
                    .ifBlank {
                        Regex("filename\\*=UTF-8''([^;]+)").find(disposition)
                            ?.groupValues?.get(1)
                            .orEmpty()
                    }

                val contentStart = headerEnd
                val next = indexOf(raf, byteArrayOf('\r'.code.toByte(), '\n'.code.toByte()) + delimiter, contentStart)
                val contentEnd = if (next < 0) raf.length().toLong() else next
                if (contentEnd < contentStart) break

                if (fileName.isNotBlank()) {
                    val safe = safeName(fileName)
                    if (safe.isNotBlank()) {
                        val target = File(tempDir, "${System.nanoTime()}_$safe")
                        copyRange(raf, contentStart, contentEnd, target)
                        form.files += MultipartFile(field, safe, target)
                    }
                } else if (field.isNotBlank()) {
                    if (contentEnd - contentStart <= MAX_FIELD) {
                        form.fields[field] = readRange(raf, contentStart, contentEnd)
                    }
                }

                if (next < 0) break
                pos = next + 2 + delimiter.size
            }
        }
        return form
    }

    /** 只取文件名，挡掉路径与 Windows 盘符 / 设备名。 */
    fun safeName(raw: String): String {
        val base = raw.replace('\\', '/').substringAfterLast('/').trim()
        if (base.isEmpty() || base == "." || base == "..") return ""
        if (base.contains(':') || base.any { it.code < 32 }) return ""
        val reserved = setOf(
            "CON", "PRN", "AUX", "NUL",
            "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8", "COM9",
            "LPT1", "LPT2", "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8", "LPT9",
        )
        if (base.substringBefore('.').uppercase() in reserved) return ""
        return base
    }

    private fun indexOf(file: RandomAccessFile, needle: ByteArray, start: Long): Long {
        if (needle.isEmpty()) return -1
        val size = file.length()
        if (start >= size) return -1
        val chunk = 64 * 1024
        val overlap = needle.size - 1
        var pos = start
        var carry = ByteArray(0)
        val buffer = ByteArray(chunk)
        while (pos < size) {
            file.seek(pos)
            val read = file.read(buffer)
            if (read <= 0) break
            val data = carry + buffer.copyOf(read)
            val index = indexOfBytes(data, needle)
            if (index >= 0) return pos - carry.size + index
            carry = if (data.size >= overlap) {
                data.copyOfRange(data.size - overlap, data.size)
            } else {
                data
            }
            pos += read
        }
        return -1
    }

    private fun indexOfBytes(data: ByteArray, needle: ByteArray): Int {
        if (needle.size > data.size) return -1
        outer@ for (index in 0..data.size - needle.size) {
            for (offset in needle.indices) {
                if (data[index + offset] != needle[offset]) continue@outer
            }
            return index
        }
        return -1
    }

    private fun copyRange(file: RandomAccessFile, start: Long, end: Long, target: File) {
        file.seek(start)
        target.outputStream().use { output ->
            var remaining = end - start
            val buffer = ByteArray(64 * 1024)
            while (remaining > 0) {
                val read = file.read(buffer, 0, minOf(buffer.size.toLong(), remaining).toInt())
                if (read <= 0) break
                output.write(buffer, 0, read)
                remaining -= read
            }
        }
    }

    private fun readRange(file: RandomAccessFile, start: Long, end: Long): String {
        file.seek(start)
        val length = (end - start).toInt()
        val data = ByteArray(length)
        file.readFully(data)
        return String(data, Charsets.UTF_8)
    }
}
