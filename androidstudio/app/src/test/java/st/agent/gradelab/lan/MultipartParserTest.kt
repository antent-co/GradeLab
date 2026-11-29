package st.agent.gradelab.lan

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.ByteArrayInputStream
import java.io.ByteArrayOutputStream
import java.io.File
import java.nio.file.Files
import java.util.zip.ZipEntry
import java.util.zip.ZipOutputStream

class MultipartParserTest {
    private val boundary = "----GradeLabBoundary123"

    private fun body(): ByteArray {
        val out = ByteArrayOutputStream()
        fun begin() = out.write("--$boundary\r\n".toByteArray())
        fun field(name: String, value: String) {
            begin()
            out.write("Content-Disposition: form-data; name=\"$name\"\r\n\r\n".toByteArray())
            out.write(value.toByteArray(Charsets.UTF_8))
            out.write("\r\n".toByteArray())
        }
        fun file(name: String, filename: String, content: ByteArray) {
            begin()
            out.write(
                ("Content-Disposition: form-data; name=\"$name\"; filename=\"$filename\"\r\n" +
                    "Content-Type: application/octet-stream\r\n\r\n").toByteArray(Charsets.UTF_8),
            )
            out.write(content)
            out.write("\r\n".toByteArray())
        }
        field("prompt", "按 40 / 40 / 20 评分")
        file("files", "张伟.py", "print('hi')\n".toByteArray())
        file("files", "李四.py", "print(2)".toByteArray())
        out.write("--$boundary--\r\n".toByteArray())
        return out.toByteArray()
    }

    @Test
    fun parsesMultipleFilesAndChineseNames() {
        val dir = Files.createTempDirectory("mp").toFile()
        try {
            val form = MultipartParser.parseStream(
                "multipart/form-data; boundary=$boundary",
                ByteArrayInputStream(body()),
                dir,
            )
            assertEquals("按 40 / 40 / 20 评分", form.fields["prompt"])
            assertEquals(2, form.files.size)
            assertEquals("张伟.py", form.files[0].name)
            assertEquals("李四.py", form.files[1].name)
            assertEquals("print('hi')\n", form.files[0].file.readText())
            assertEquals("print(2)", form.files[1].file.readText())
        } finally {
            dir.deleteRecursively()
        }
    }

    @Test
    fun rejectsUnsafeNames() {
        assertEquals("evil.py", MultipartParser.safeName("../../evil.py"))
        assertEquals("", MultipartParser.safeName(".."))
        assertEquals("", MultipartParser.safeName("CON"))
        assertEquals("", MultipartParser.safeName("D:evil.py"))
        assertEquals("a.txt", MultipartParser.safeName("a.txt"))
        assertEquals("", MultipartParser.safeName("bad\u0000.py"))
    }

    @Test
    fun zipSlipIsBlocked() {
        val root = Files.createTempDirectory("zip").toFile()
        val zip = File(root, "test.zip")
        ZipOutputStream(zip.outputStream()).use { output ->
            fun entry(name: String, text: String) {
                output.putNextEntry(ZipEntry(name))
                output.write(text.toByteArray())
                output.closeEntry()
            }
            entry("学生/2024001_张伟/main.py", "print(1)")
            entry("../escape.py", "bad")
            entry("D:/escape2.py", "bad")
            entry("CON", "bad")
            entry("__MACOSX/x.py", "bad")
        }
        val target = File(root, "target").apply { mkdirs() }
        try {
            val count = ZipExtractor.extract(zip, target)
            assertEquals(1, count)
            val files = target.walkTopDown().filter { it.isFile }.toList()
            assertEquals(1, files.size)
            assertTrue(files[0].path.endsWith("学生/2024001_张伟/main.py".replace('/', File.separatorChar)))
            assertEquals(1, target.walkTopDown().count { it.isFile })
            assertFalse(File(root, "escape.py").exists())
        } finally {
            root.deleteRecursively()
        }
    }
}
