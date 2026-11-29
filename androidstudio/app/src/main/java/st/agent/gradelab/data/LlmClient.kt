package st.agent.gradelab.data

import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONArray
import org.json.JSONObject
import java.io.IOException
import java.util.concurrent.TimeUnit

/** OpenAI 兼容接口客户端：自动兼容带 / 不带 /v1 的路径。 */
object LlmClient {
    private val client = OkHttpClient.Builder()
        .connectTimeout(20, TimeUnit.SECONDS)
        .readTimeout(180, TimeUnit.SECONDS)
        .writeTimeout(60, TimeUnit.SECONDS)
        .build()

    private val JSON = "application/json; charset=utf-8".toMediaType()

    fun complete(
        config: ApiConfig,
        system: String,
        user: String,
        jsonMode: Boolean = true,
    ): String {
        if (config.apiKey.isBlank()) {
            throw IllegalStateException("尚未填写 API Key，请先到「设置」中配置")
        }

        val base = config.baseUrl.trim().trimEnd('/')
            .ifBlank { ApiConfig.DEFAULT_DEEPSEEK_BASE }
        val urls = buildList {
            add("$base/chat/completions")
            if (base.endsWith("/v1")) {
                add(base.removeSuffix("/v1") + "/chat/completions")
            } else {
                add("$base/v1/chat/completions")
            }
        }.distinct()

        val payload = JSONObject().apply {
            put("model", config.model.ifBlank { ApiConfig.DEFAULT_DEEPSEEK_MODEL })
            put("temperature", 0.2)
            put("stream", false)
            put(
                "messages",
                JSONArray().apply {
                    put(JSONObject().put("role", "system").put("content", system))
                    put(JSONObject().put("role", "user").put("content", user))
                },
            )
            if (jsonMode) put("response_format", JSONObject().put("type", "json_object"))
        }

        var lastError = "接口请求失败"
        for (url in urls) {
            var response = post(url, config.apiKey, payload.toString())
            if (response.code == 400 && payload.has("response_format")) {
                // 部分自定义接口不支持 response_format，去掉后重试一次
                payload.remove("response_format")
                response = post(url, config.apiKey, payload.toString())
            }
            when {
                response.code in 200..299 -> return extractContent(response.body)
                response.code == 404 -> {
                    lastError = "接口路径不存在（404），请检查接口地址"
                }

                else -> throw IllegalStateException(messageFor(response.code, response.body))
            }
        }
        throw IllegalStateException(lastError)
    }

    private data class HttpResult(val code: Int, val body: String)

    private fun post(url: String, apiKey: String, body: String): HttpResult {
        val request = Request.Builder()
            .url(url)
            .addHeader("Authorization", "Bearer $apiKey")
            .post(body.toRequestBody(JSON))
            .build()
        return try {
            client.newCall(request).execute().use { response ->
                HttpResult(response.code, response.body?.string().orEmpty())
            }
        } catch (e: IOException) {
            throw IllegalStateException("网络请求失败：${e.message ?: "请检查网络"}")
        }
    }

    private fun extractContent(body: String): String {
        return runCatching {
            JSONObject(body).getJSONArray("choices").getJSONObject(0)
                .getJSONObject("message").getString("content")
        }.getOrElse {
            throw IllegalStateException("无法解析接口响应：${body.take(120)}")
        }
    }

    private fun messageFor(code: Int, body: String): String = when (code) {
        401 -> "API Key 无效或已过期（401）"
        402 -> "账户余额不足（402）"
        429 -> "请求过于频繁（429），请稍后重试"
        else -> "接口请求失败（HTTP $code）：${body.take(160)}"
    }
}
