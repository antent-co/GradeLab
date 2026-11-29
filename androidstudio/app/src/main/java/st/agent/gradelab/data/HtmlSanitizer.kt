package st.agent.gradelab.data

/** 渲染外部或模型生成的 HTML 前，去掉脚本与可外联的元素。 */
object HtmlSanitizer {
    private val SCRIPT = Regex(
        "<script\\b[^>]*>.*?</script\\s*>",
        setOf(RegexOption.IGNORE_CASE, RegexOption.DOT_MATCHES_ALL),
    )
    private val EMBED = Regex(
        "<(iframe|object|embed|frame|frameset)\\b[^>]*>.*?</\\1\\s*>",
        setOf(RegexOption.IGNORE_CASE, RegexOption.DOT_MATCHES_ALL),
    )
    private val META_REFRESH = Regex(
        "<meta\\b[^>]*http-equiv\\s*=\\s*[\"']?refresh[\"']?[^>]*>",
        RegexOption.IGNORE_CASE,
    )
    private val EVENT_ATTR = Regex(
        "\\son[a-z]+\\s*=\\s*(?:\"[^\"]*\"|'[^']*'|[^\\s>]+)",
        RegexOption.IGNORE_CASE,
    )
    private val JS_URL = Regex(
        "(href|src)\\s*=\\s*([\"'])\\s*javascript:[^\"']*\\2",
        RegexOption.IGNORE_CASE,
    )

    fun sanitize(html: String): String {
        var text = SCRIPT.replace(html, "")
        text = EMBED.replace(text, "")
        text = META_REFRESH.replace(text, "")
        text = EVENT_ATTR.replace(text, "")
        text = JS_URL.replace(text, "$1=\"#\"")
        return text
    }
}
