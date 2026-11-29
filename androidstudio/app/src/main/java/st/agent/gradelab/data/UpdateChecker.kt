package st.agent.gradelab.data

import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONObject
import java.io.IOException
import java.util.concurrent.TimeUnit

/** GitHub 仓库链接与版本检查，版本号 0.9.7 与 0.97 视为同一版本。 */
object UpdateChecker {
    const val CURRENT_VERSION = "1.0.1Beta"
    const val REPO = "antent-co/GradeLab"
    const val REPO_URL = "https://github.com/$REPO"
    const val RELEASES_URL = "$REPO_URL/releases"
    const val LATEST_API = "https://api.github.com/repos/$REPO/releases/latest"

    data class ReleaseInfo(
        val tagName: String,
        val name: String,
        val htmlUrl: String,
        val publishedAt: String,
        val body: String,
    )

    private val client = OkHttpClient.Builder()
        .connectTimeout(10, TimeUnit.SECONDS)
        .readTimeout(15, TimeUnit.SECONDS)
        .build()

    /** 第二段起的数字直接拼接，使 0.9.7 == 0.97。 */
    fun versionKey(text: String): Pair<Int, Int> {
        val numbers = Regex("\\d+").findAll(text).map { it.value.toIntOrNull() ?: 0 }.toList()
        if (numbers.isEmpty()) return 0 to 0
        val rest = numbers.drop(1).joinToString("").ifBlank { "0" }.toIntOrNull() ?: 0
        return numbers.first() to rest
    }

    fun isNewer(latest: String, current: String): Boolean {
        val left = versionKey(latest)
        val right = versionKey(current)
        return if (left.first != right.first) left.first > right.first else left.second > right.second
    }

    @Throws(IOException::class)
    fun fetchLatest(): ReleaseInfo {
        val request = Request.Builder()
            .url(LATEST_API)
            .header("Accept", "application/vnd.github+json")
            .header("User-Agent", "GradeLab")
            .build()

        try {
            client.newCall(request).execute().use { response ->
                when (response.code) {
                    404 -> throw IOException("仓库还没有发布 Release")
                    403 -> throw IOException("GitHub 接口访问受限，请稍后再试")
                }
                if (!response.isSuccessful) {
                    throw IOException("GitHub 返回 HTTP ${response.code}")
                }
                val raw = response.body?.string().orEmpty()
                val json = runCatching { JSONObject(raw) }.getOrNull()
                    ?: throw IOException("GitHub 返回内容不是有效 JSON")
                return ReleaseInfo(
                    tagName = json.optString("tag_name"),
                    name = json.optString("name"),
                    htmlUrl = json.optString("html_url", RELEASES_URL),
                    publishedAt = json.optString("published_at"),
                    body = json.optString("body"),
                )
            }
        } catch (exc: IOException) {
            throw exc
        } catch (exc: Exception) {
            throw IOException("检查更新失败：${exc.message ?: exc.javaClass.simpleName}")
        }
    }
}
