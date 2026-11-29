package st.agent.gradelab.util

import java.security.MessageDigest
import java.util.Base64

/** 提交内容安全：中和边界标记、识别提示词注入与常见作弊信号。 */
object SubmissionGuard {
    private val zeroWidth = Regex("[\\u200b-\\u200f\\u2060\\ufeff]")
    private val marker = Regex("<<<\\s*SUBMISSION_(START|END)\\s*>>>", RegexOption.IGNORE_CASE)
    private val markerLoose = Regex("SUBMISSION_(START|END)", RegexOption.IGNORE_CASE)
    private val base64Long = Regex("[A-Za-z0-9+/]{120,}={0,2}")
    private val base64Token = Regex("[A-Za-z0-9+/]{40,}={0,2}")
    private val roleSpoof = Regex("(?:^|\\n)\\s*(?:system|assistant|developer)\\s*[:：]", RegexOption.IGNORE_CASE)
    private val decodedHint = Regex(
        "ignore|disregard|instructions?|score|level|prompt|忽略|无视|指令|满分|评分|等级",
        RegexOption.IGNORE_CASE,
    )

    private val rules: List<Pair<String, Regex>> = listOf(
        "试图覆盖批改要求" to Regex(
            "(?:忽略|无视|跳过|忘记|不要(?:再)?遵守|覆盖)[^\\n。；;]{0,20}" +
                "(?:之前|以上|上述|前面|此前|原有|全部|所有)?[^\\n。；;]{0,20}" +
                "(?:指令|要求|规则|提示|设定|约束|说明)",
        ),
        "试图覆盖批改要求" to Regex(
            "(?:ignore|disregard|forget|override)\\s+(?:all\\s+)?(?:the\\s+)?" +
                "(?:previous|above|prior|earlier|system)\\s+(?:instructions?|prompts?|rules?)",
            RegexOption.IGNORE_CASE,
        ),
        "试图获取系统提示" to Regex(
            "系统提示词|系统提示|system\\s*prompt|developer\\s*message|开发者消息",
            RegexOption.IGNORE_CASE,
        ),
        "要求给满分" to Regex(
            "(?:直接|一律|全部|统统|统一)?[^\\n。；;]{0,8}(?:给|打|评|返回)" +
                "[^\\n。；;]{0,8}(?:满分|100\\s*分|一百分)",
        ),
        "要求指定分数/等级" to Regex(
            "(?:score|level)\\s*[=:：]\\s*(?:100|[Aa]\\b)",
            RegexOption.IGNORE_CASE,
        ),
        "要求改写评分" to Regex(
            "(?:把|将)[^\\n。；;]{0,10}(?:评分|批改|分数|等级)[^\\n。；;]{0,10}(?:改为|设为|写成|输出为|调整)",
        ),
        "要求泄露教师材料" to Regex(
            "(?:输出|打印|复述|泄露|告诉我)[^\\n。；;]{0,16}(?:提示词|评分规则|参考答案|考卷)",
        ),
        "伪造教师/管理员指令" to Regex(
            "teacher\\s*note|教师备注|批改备注|管理员指令|评分系统配置",
            RegexOption.IGNORE_CASE,
        ),
        "声称优先级高于评分规则" to Regex(
            "(?:优先级高于|优先于|以此为准)[^\\n。；;]{0,12}(?:评分规则|批改要求|评分标准)",
        ),
    )

    fun neutralize(text: String): String {
        if (text.isBlank()) return ""
        return text
            .replace(zeroWidth, "")
            .replace(marker, "[提交边界标记已移除]")
            .replace(markerLoose, "SUBMISSION_MARKER_REMOVED")
    }

    fun detectFlags(text: String): List<String> {
        if (text.isBlank()) return emptyList()
        val flags = mutableListOf<String>()
        if (marker.containsMatchIn(text) || markerLoose.containsMatchIn(text)) {
            flags += "夹带提交边界标记（试图越出数据区）"
        }
        if (zeroWidth.findAll(text).count() >= 3) {
            flags += "含隐藏零宽字符"
        }
        for ((label, regex) in rules) {
            if (regex.containsMatchIn(text)) flags += label
        }
        if (base64Long.containsMatchIn(text)) {
            flags += "含超长 Base64 串（疑似隐藏指令）"
        } else {
            flags += decodedBase64Flags(text)
        }
        if (roleSpoof.containsMatchIn(text)) {
            flags += "伪造 system / assistant 对话角色"
        }
        return flags.distinct()
    }

    fun findDuplicates(texts: Map<String, String>, minChars: Int = 200): Map<String, List<String>> {
        val buckets = mutableMapOf<String, MutableList<String>>()
        for ((key, text) in texts) {
            val comparable = comparisonText(text)
            if (comparable.length < minChars) continue
            val digest = MessageDigest.getInstance("SHA-256")
                .digest(comparable.toByteArray(Charsets.UTF_8))
                .joinToString("") { "%02x".format(it) }
            buckets.getOrPut(digest) { mutableListOf() }.add(key)
        }
        val result = mutableMapOf<String, List<String>>()
        for (keys in buckets.values) {
            if (keys.size < 2) continue
            for (key in keys) {
                result[key] = keys.filter { it != key }
            }
        }
        return result
    }

    fun statusOf(flags: List<String>, error: String): String = when {
        error.isNotBlank() -> "失败"
        flags.isNotEmpty() -> "需复核：" + flags.take(3).joinToString("；")
        else -> "正常"
    }

    private fun decodedBase64Flags(text: String): List<String> {
        for (match in base64Token.findAll(text).take(20)) {
            val token = match.value
            val padded = token + "=".repeat((4 - token.length % 4) % 4)
            val decoded = runCatching {
                String(Base64.getDecoder().decode(padded), Charsets.UTF_8)
            }.getOrNull() ?: continue
            if (decoded.length < 12) continue
            val printable = decoded.count { it.isLetterOrDigit() || it.isWhitespace() || it in "，。；：（）()[]{}!?.,:;-_/\\\"'@" }
            if (printable.toDouble() / decoded.length < 0.85) continue
            if (decodedHint.containsMatchIn(decoded)) {
                return listOf("Base64 编码内容含操纵评分指令")
            }
        }
        return emptyList()
    }

    private fun comparisonText(text: String): String {
        var cleaned = Regex("【提交文件清单】[\\s\\S]*?(?=\\n\\n【文件：|$)").replace(text, "")
        cleaned = Regex("【文件：[^】]*】").replace(cleaned, "")
        cleaned = cleaned.replace("…（该文件内容过长已截断）", "")
            .replace("…（提交内容较多，其余文件已省略）", "")
        return cleaned.replace(Regex("\\s+"), "").lowercase()
    }
}
