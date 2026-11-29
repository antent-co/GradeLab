package st.agent.gradelab.lan

import android.content.Context
import android.util.Base64
import fi.iki.elonen.NanoHTTPD
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.launch
import org.json.JSONArray
import org.json.JSONObject
import st.agent.gradelab.data.ApiConfig
import st.agent.gradelab.data.SettingsStore
import st.agent.gradelab.data.TemplateStore
import st.agent.gradelab.domain.StudentResult
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.FileInputStream
import java.net.NetworkInterface
import java.security.SecureRandom
import java.text.SimpleDateFormat
import java.util.Collections
import java.util.Date
import java.util.Locale
import java.util.concurrent.ConcurrentHashMap

/** 局域网批改（Beta）：把网页与接口发布到局域网。 */
class LanServer(
    private val context: Context,
    private val settings: SettingsStore,
    private val templates: TemplateStore,
    port: Int,
) : NanoHTTPD(port) {
    val store = LanStore(context)
    private val random = SecureRandom()
    private val sessions = ConcurrentHashMap<String, Session>()
    private val jobs = ConcurrentHashMap<String, LanJob>()
    private val gateTries = ConcurrentHashMap<String, MutableList<Long>>()
    private val loginTries = ConcurrentHashMap<String, MutableList<Long>>()
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private val tempRoot = File(context.cacheDir, "lan_uploads")

    private val gateInterval = settings.lanGateInterval().coerceIn(10, 9999)
    private val gateStatic = if (
        settings.lanGate() && settings.lanGateMode() == "static"
    ) {
        settings.lanGateCode().trim()
    } else {
        ""
    }
    private val gateSecret = if (settings.lanGate() && gateStatic.isEmpty()) {
        store.gateSecret()
    } else {
        ByteArray(0)
    }

    /** 动态口令按时间窗口轮换；静态模式返回固定口令。 */
    val gateCode: String get() = currentGateCode()

    fun currentGateCode(offsetWindows: Int = 0): String {
        if (!settings.lanGate()) return ""
        if (gateStatic.isNotEmpty()) return gateStatic
        if (gateSecret.isEmpty()) return ""
        val window = System.currentTimeMillis() / 1000 / gateInterval + offsetWindows
        return codeForWindow(window)
    }

    private fun codeForWindow(window: Long): String {
        val mac = javax.crypto.Mac.getInstance("HmacSHA256")
        mac.init(javax.crypto.spec.SecretKeySpec(gateSecret, "HmacSHA256"))
        val digest = mac.doFinal("$gateInterval:$window".toByteArray(Charsets.UTF_8))
        val alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
        return (0 until 6).joinToString("") {
            alphabet[(digest[it].toInt() and 0xFF) % alphabet.length].toString()
        }
    }

    private fun verifyGate(code: String): Boolean {
        if (!settings.lanGate()) return true
        val text = code.trim()
        if (gateStatic.isNotEmpty()) return text.equals(gateStatic, ignoreCase = true)
        if (gateSecret.isEmpty()) return false
        return text.equals(currentGateCode(0), ignoreCase = true) ||
            text.equals(currentGateCode(-1), ignoreCase = true)
    }

    private data class Session(val user: String, val gate: Boolean)

    private class LanJob(
        val id: String,
        val user: String,
        val prompt: String,
        val mode: String,
        val createdAt: String,
    ) {
        @Volatile var status = "running"
        @Volatile var done = 0
        @Volatile var total = 0
        @Volatile var message = "正在准备…"
        @Volatile var error = ""
        @Volatile var results: JSONArray = JSONArray()
    }

    override fun serve(session: IHTTPSession): Response {
        val path = session.uri
        return try {
            when {
                path == "/" -> asset("web/index.html", "text/html; charset=utf-8")
                path.startsWith("/assets/") -> {
                    val name = path.removePrefix("/assets/")
                    asset("web/$name", mimeOf(name))
                }

                path == "/api/me" -> json(200, meJson(session))
                path == "/api/gate" -> handleGate(session)
                path.startsWith("/api/template-preview/") -> templatePreview(session)
                else -> {
                    val current = currentSession(session)
                    if (settings.lanGate() && current?.gate != true) {
                        return json(401, JSONObject().put("error", "请先输入访问口令").put("gate", true))
                    }
                    when (path) {
                        "/api/register" -> register(session)
                        "/api/login" -> login(session)
                        "/api/logout" -> logout(session)
                        "/api/key" -> saveKey(session, current)
                        "/api/templates" -> listTemplates()
                        "/api/grade" -> grade(session, current)
                        "/api/history" -> history(current)
                        "/api/files" -> listFiles(session, current)
                        "/api/files/upload" -> uploadFiles(session, current)
                        "/api/files/mkdir" -> makeDir(session, current)
                        "/api/files/delete" -> deleteEntry(session, current)
                        else -> {
                            if (path.startsWith("/api/job/")) {
                                jobState(path.removePrefix("/api/job/"), current)
                            } else {
                                json(404, JSONObject().put("error", "接口不存在"))
                            }
                        }
                    }
                }
            }
        } catch (e: IllegalArgumentException) {
            json(400, JSONObject().put("error", e.message ?: "请求不合法"))
        } catch (e: Exception) {
            json(500, JSONObject().put("error", e.message ?: "服务器内部错误"))
        }
    }

    override fun stop() {
        runCatching { scope.cancel() }
        super.stop()
    }

    // ---------------------------------------------------------------- 会话与口令
    private fun sessionCookie(session: IHTTPSession): String? =
        session.headers["cookie"]
            ?.split(';')
            ?.map { it.trim() }
            ?.firstOrNull { it.startsWith("gl_session=") }
            ?.substringAfter('=')

    private fun currentSession(session: IHTTPSession): Session? =
        sessionCookie(session)?.let { sessions[it] }

    private fun createSession(user: String, gate: Boolean): String {
        val token = ByteArray(24).also { random.nextBytes(it) }
            .let { Base64.encodeToString(it, Base64.URL_SAFE or Base64.NO_WRAP or Base64.NO_PADDING) }
        sessions[token] = Session(user, gate)
        return "gl_session=$token; Path=/; HttpOnly; SameSite=Lax"
    }

    private fun meJson(session: IHTTPSession): JSONObject {
        val data = JSONObject()
        val current = currentSession(session)
        val gateOk = !settings.lanGate() || current?.gate == true
        data.put("user", current?.user.orEmpty())
        data.put("gate_required", settings.lanGate())
        data.put("gate_ok", gateOk)
        data.put("share_key", settings.lanShareKey())
        data.put("host_api_ready", settings.activeConfig().apiKey.isNotBlank())
        if (current != null && current.user.isNotBlank()) {
            val (mode, hasKey) = store.keySettings(current.user)
            data.put("key_mode", mode)
            data.put("has_own_key", hasKey)
        } else {
            data.put("key_mode", "host")
            data.put("has_own_key", false)
        }
        return data
    }

    private fun handleGate(session: IHTTPSession): Response {
        if (!settings.lanGate()) {
            val cookie = createSession("", gate = true)
            return json(200, JSONObject().put("ok", true), cookie)
        }
        val ip = session.remoteIpAddress ?: "-"
        val now = System.currentTimeMillis()
        val tries = gateTries.getOrPut(ip) { Collections.synchronizedList(mutableListOf()) }
        synchronized(tries) {
            tries.removeAll { now - it > 60_000 }
            if (tries.size >= 8) {
                return json(429, JSONObject().put("error", "尝试次数过多，请一分钟后再试"))
            }
            tries.add(now)
        }
        val body = readJson(session)
        val code = body.optString("code").trim()
        if (!verifyGate(code)) {
            return json(400, JSONObject().put("error", "访问口令不正确"))
        }
        val existing = currentSession(session)
        val cookie = createSession(existing?.user.orEmpty(), gate = true)
        return json(200, JSONObject().put("ok", true), cookie)
    }

    private fun loginAttemptAllowed(ip: String): Boolean {
        val now = System.currentTimeMillis()
        val hits = loginTries.getOrPut(ip) { Collections.synchronizedList(mutableListOf()) }
        synchronized(hits) {
            hits.removeAll { now - it > 60_000 }
            if (hits.size >= 10) return false
            hits.add(now)
            return true
        }
    }

    // ---------------------------------------------------------------- 账号
    private fun register(session: IHTTPSession): Response {
        val ip = session.remoteIpAddress ?: "-"
        if (!loginAttemptAllowed(ip)) {
            return json(429, JSONObject().put("error", "尝试次数过多，请一分钟后再试"))
        }
        val body = readJson(session)
        val username = body.optString("username").trim()
        val password = body.optString("password")
        store.register(username, password)
        val cookie = createSession(username, gate = true)
        return json(200, JSONObject().put("ok", true).put("user", username), cookie)
    }

    private fun login(session: IHTTPSession): Response {
        val ip = session.remoteIpAddress ?: "-"
        if (!loginAttemptAllowed(ip)) {
            return json(429, JSONObject().put("error", "尝试次数过多，请一分钟后再试"))
        }
        val body = readJson(session)
        val username = body.optString("username").trim()
        val password = body.optString("password")
        if (!store.verify(username, password)) {
            return json(400, JSONObject().put("error", "用户名或密码不正确。"))
        }
        val cookie = createSession(username, gate = true)
        return json(200, JSONObject().put("ok", true).put("user", username), cookie)
    }

    private fun logout(session: IHTTPSession): Response {
        sessionCookie(session)?.let { sessions.remove(it) }
        return json(
            200,
            JSONObject().put("ok", true),
            "gl_session=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax",
        )
    }

    private fun saveKey(session: IHTTPSession, current: Session?): Response {
        val user = current?.user.orEmpty()
        if (user.isBlank()) return unauthorized()
        val body = readJson(session)
        store.saveKey(user, body.optString("mode", "host"), body.optString("key"))
        return json(200, JSONObject().put("ok", true))
    }

    // ---------------------------------------------------------------- 模板
    private fun listTemplates(): Response {
        val items = JSONArray()
        templates.list().forEach { template ->
            items.put(
                JSONObject()
                    .put("id", template.id)
                    .put("name", template.name)
                    .put("mode", template.mode)
                    .put("summary", template.summary)
                    .put("has_preview", templates.previewFile(template) != null),
            )
        }
        return json(200, JSONObject().put("items", items))
    }

    private fun templatePreview(session: IHTTPSession): Response {
        val id = session.uri.removePrefix("/api/template-preview/")
        val template = templates.load(id)
            ?: return json(404, JSONObject().put("error", "没有预览图"))
        val file = templates.previewFile(template)
            ?: return json(404, JSONObject().put("error", "没有预览图"))
        return stream(file, "image/png")
    }

    // ---------------------------------------------------------------- 文件管理
    private fun listFiles(session: IHTTPSession, current: Session?): Response {
        val user = current?.user.orEmpty()
        if (user.isBlank()) return unauthorized()
        val rel = session.parameters["path"]?.firstOrNull().orEmpty()
        val target = store.resolve(user, rel)
        if (!target.isDirectory) throw IllegalArgumentException("目录不存在。")
        val base = store.workspaceDir(user).canonicalFile
        val items = JSONArray()
        target.listFiles()
            ?.filter { !it.name.startsWith(".") }
            ?.sortedWith(compareBy({ !it.isDirectory }, { it.name.lowercase() }))
            ?.forEach { child ->
                items.put(
                    JSONObject()
                        .put("name", child.name)
                        .put("path", child.relativeTo(base).invariantSeparatorsPath)
                        .put("dir", child.isDirectory)
                        .put("size", if (child.isDirectory) 0 else child.length())
                        .put("mtime", formatTime(child.lastModified())),
                )
            }
        val relText = if (target == base) "" else target.relativeTo(base).invariantSeparatorsPath
        val crumbs = JSONArray().put(JSONObject().put("name", "工作区").put("path", ""))
        val acc = mutableListOf<String>()
        relText.split('/').filter { it.isNotBlank() }.forEach { part ->
            acc += part
            crumbs.put(JSONObject().put("name", part).put("path", acc.joinToString("/")))
        }
        return json(
            200,
            JSONObject()
                .put("path", relText)
                .put("crumbs", crumbs)
                .put("items", items),
        )
    }

    private fun uploadFiles(session: IHTTPSession, current: Session?): Response {
        val user = current?.user.orEmpty()
        if (user.isBlank()) return unauthorized()
        val tempDir = File(tempRoot, "files_${System.nanoTime()}").apply { mkdirs() }
        try {
            val form = MultipartParser.parse(session, tempDir)
            val target = store.resolve(user, form.fields["path"].orEmpty())
            if (target.exists() && !target.isDirectory) throw IllegalArgumentException("目标不是文件夹。")
            target.mkdirs()
            var saved = 0
            form.files.forEach { part ->
                val name = MultipartParser.safeName(part.name)
                if (name.isNotBlank()) {
                    part.file.copyTo(File(target, name), overwrite = true)
                    saved += 1
                }
            }
            if (saved == 0) throw IllegalArgumentException("没有收到文件")
            return json(200, JSONObject().put("ok", true).put("count", saved))
        } finally {
            tempDir.deleteRecursively()
        }
    }

    private fun makeDir(session: IHTTPSession, current: Session?): Response {
        val user = current?.user.orEmpty()
        if (user.isBlank()) return unauthorized()
        val body = readJson(session)
        val name = body.optString("name").trim()
        if (MultipartParser.safeName(name) != name || name.contains('/')) {
            throw IllegalArgumentException("文件夹名称不合法。")
        }
        val target = File(store.resolve(user, body.optString("path")), name)
        if (target.exists()) throw IllegalArgumentException("同名文件或文件夹已存在。")
        target.mkdirs()
        return json(200, JSONObject().put("ok", true).put("name", name))
    }

    private fun deleteEntry(session: IHTTPSession, current: Session?): Response {
        val user = current?.user.orEmpty()
        if (user.isBlank()) return unauthorized()
        val body = readJson(session)
        val rel = body.optString("path").trim()
        if (rel.isBlank()) throw IllegalArgumentException("不能删除工作区根目录。")
        val target = store.resolve(user, rel)
        if (target == store.workspaceDir(user).canonicalFile) {
            throw IllegalArgumentException("不能删除工作区根目录。")
        }
        if (!target.exists()) throw IllegalArgumentException("文件不存在。")
        if (target.isDirectory) target.deleteRecursively() else target.delete()
        return json(200, JSONObject().put("ok", true))
    }

    // ---------------------------------------------------------------- 批改
    private fun grade(session: IHTTPSession, current: Session?): Response {
        val user = current?.user.orEmpty()
        if (user.isBlank()) return unauthorized()
        val tempDir = File(tempRoot, "job_${System.nanoTime()}").apply { mkdirs() }
        try {
            val form = MultipartParser.parse(session, tempDir)
            val prompt = form.fields["prompt"].orEmpty().trim()
            if (prompt.isBlank()) throw IllegalArgumentException("请填写批改要求")

            val jobId = randomHex()
            val rootWorkspace = store.workspaceDir(user)
            val uploads = form.files.filter { it.field == "files" }
            val archive = form.files.firstOrNull { it.field == "archive" }
            val hasUpload = uploads.isNotEmpty() || archive != null
            // 每次批改独立目录，避免历史文件重复参与；未上传时沿用文件管理目录
            val workspace = if (hasUpload) {
                File(rootWorkspace, ".jobs/$jobId").apply { mkdirs() }
            } else {
                rootWorkspace
            }
            var extracted = 0
            archive?.let { part ->
                extracted = ZipExtractor.extract(part.file, workspace)
            }
            uploads.forEach { part ->
                val name = MultipartParser.safeName(part.name)
                if (name.isBlank()) return@forEach
                val stem = name.substringBeforeLast('.', name).ifBlank { "提交" }
                val folder = File(workspace, MultipartParser.safeName(stem).ifBlank { "提交" })
                    .apply { mkdirs() }
                part.file.copyTo(File(folder, name), overwrite = true)
            }
            if (!hasUpload) {
                val hasFile = rootWorkspace.walkTopDown().any {
                    it.isFile && !it.name.startsWith(".")
                }
                if (!hasFile) {
                    throw IllegalArgumentException("文件管理里还没有可批改的文件，请先上传提交或压缩包。")
                }
            }

            val mode = if (form.fields["mode"] == "teaching") "teaching" else "engineering"
            val templateId = form.fields["template_id"].orEmpty()
            val templatePrompt = templates.load(templateId)?.prompt.orEmpty()

            val job = LanJob(
                id = jobId,
                user = user,
                prompt = prompt,
                mode = mode,
                createdAt = now(),
            )
            job.total = uploads.size.coerceAtLeast(extracted)
            job.message = if (extracted > 0) "已解压 $extracted 个文件，正在准备…" else "正在准备…"
            jobs[jobId] = job
            jobs.entries
                .filter { it.value.user == user && it.value.status != "running" }
                .sortedByDescending { it.value.createdAt }
                .drop(30)
                .forEach { jobs.remove(it.key) }
            if (hasUpload) {
                File(rootWorkspace, ".jobs").listFiles()
                    ?.filter { it.isDirectory }
                    ?.sortedByDescending { it.lastModified() }
                    ?.drop(20)
                    ?.forEach { it.deleteRecursively() }
            }

            scope.launch {
                try {
                    val api = apiFor(user)
                    val results = LocalGradingEngine().run(
                        root = workspace,
                        instruction = prompt,
                        teaching = mode == "teaching",
                        config = api,
                        templatePrompt = templatePrompt,
                    ) { done, total, message ->
                        job.done = done
                        job.total = maxOf(total, job.total)
                        job.message = message
                    }
                    job.results = resultsToJson(results)
                    job.status = "done"
                    job.message = "批改完成"
                    store.appendHistory(user, historyEntry(job, results))
                } catch (e: Exception) {
                    job.status = "failed"
                    job.error = e.message ?: "批改失败"
                }
            }
            return json(200, JSONObject().put("ok", true).put("job", jobId))
        } finally {
            tempDir.deleteRecursively()
        }
    }

    private fun apiFor(user: String): ApiConfig {
        val host = settings.activeConfig()
        val (mode, hasKey) = store.keySettings(user)
        if (mode == "own") {
            if (!hasKey) throw IllegalStateException("请先在设置里填写你自己的 API Key 并保存。")
            val key = store.ownKey(user)
            if (key.isBlank()) throw IllegalStateException("保存的 API Key 无法解密，请重新填写。")
            return host.copy(apiKey = key)
        }
        if (!settings.lanShareKey()) {
            throw IllegalStateException("主机未共享 API Key，请在设置里改用你自己的 Key。")
        }
        if (host.apiKey.isBlank()) {
            throw IllegalStateException("主机尚未配置 API Key。")
        }
        return host
    }

    private fun resultsToJson(results: List<StudentResult>): JSONArray {
        val array = JSONArray()
        results.forEach { item ->
            val details = JSONArray()
            item.details.forEach { detail ->
                details.put(
                    JSONObject()
                        .put("item", detail.item)
                        .put("score", detail.score ?: JSONObject.NULL)
                        .put("note", detail.note),
                )
            }
            val flags = JSONArray()
            item.flags.forEach { flags.put(it) }
            array.put(
                JSONObject()
                    .put("name", item.name)
                    .put("score", item.score ?: JSONObject.NULL)
                    .put("level", item.level)
                    .put("comment", item.comment)
                    .put("error", item.error)
                    .put("status", item.status)
                    .put("flags", flags)
                    .put("details", details),
            )
        }
        return array
    }

    private fun historyEntry(job: LanJob, results: List<StudentResult>): JSONObject {
        val scores = results.mapNotNull { it.score }
        val entry = JSONObject()
            .put("time", job.createdAt)
            .put("prompt", job.prompt)
            .put("mode", job.mode)
            .put("count", results.size)
            .put("results", resultsToJson(results))
        if (scores.isNotEmpty()) entry.put("average", scores.average())
        return entry
    }

    private fun jobState(jobId: String, current: Session?): Response {
        val user = current?.user.orEmpty()
        if (user.isBlank()) return unauthorized()
        val job = jobs[jobId]
        if (job == null || job.user != user) {
            return json(404, JSONObject().put("error", "任务不存在"))
        }
        return json(
            200,
            JSONObject()
                .put("status", job.status)
                .put("done", job.done)
                .put("total", job.total)
                .put("message", job.message)
                .put("results", job.results)
                .put("error", job.error),
        )
    }

    private fun history(current: Session?): Response {
        val user = current?.user.orEmpty()
        if (user.isBlank()) return unauthorized()
        return json(200, JSONObject().put("items", store.history(user)))
    }

    // ---------------------------------------------------------------- 工具
    private fun readJson(session: IHTTPSession): JSONObject {
        val text = readText(session, 512 * 1024)
        if (text.isBlank()) return JSONObject()
        return runCatching { JSONObject(text) }
            .getOrElse { throw IllegalArgumentException("请求体不是合法 JSON") }
    }

    private fun readText(session: IHTTPSession, limit: Int): String {
        val length = session.headers["content-length"]?.trim()?.toLongOrNull() ?: -1L
        if (length > limit) throw IllegalArgumentException("请求体过大")
        val output = ByteArrayOutputStream()
        val buffer = ByteArray(16 * 1024)
        var total = 0
        var remaining = if (length > 0) length else Long.MAX_VALUE
        while (remaining > 0) {
            val want = minOf(buffer.size.toLong(), remaining).toInt()
            val read = session.inputStream.read(buffer, 0, want)
            if (read <= 0) break
            total += read
            remaining -= read
            if (total > limit) throw IllegalArgumentException("请求体过大")
            output.write(buffer, 0, read)
        }
        return output.toString(Charsets.UTF_8.name())
    }

    private fun unauthorized(): Response =
        json(401, JSONObject().put("error", "请先登录"))

    private fun json(code: Int, body: JSONObject, cookie: String? = null): Response {
        val status = Response.Status.lookup(code) ?: object : Response.IStatus {
            override fun getRequestStatus(): Int = code
            override fun getDescription(): String = "Status $code"
        }
        val response = newFixedLengthResponse(
            status,
            "application/json; charset=utf-8",
            body.toString(),
        )
        response.addHeader("Cache-Control", "no-store")
        if (cookie != null) response.addHeader("Set-Cookie", cookie)
        return response
    }

    private fun asset(path: String, mime: String): Response = runCatching {
        if (path.contains("..")) throw IllegalArgumentException("资源不存在")
        val bytes = context.assets.open(path).use { it.readBytes() }
        newFixedLengthResponse(
            Response.Status.OK,
            mime,
            bytes.inputStream(),
            bytes.size.toLong(),
        )
    }.getOrElse {
        json(404, JSONObject().put("error", "资源不存在"))
    }

    private fun stream(file: File, mime: String): Response =
        newFixedLengthResponse(
            Response.Status.OK,
            mime,
            FileInputStream(file),
            file.length(),
        )

    private fun mimeOf(name: String): String = when (name.substringAfterLast('.', "").lowercase()) {
        "css" -> "text/css; charset=utf-8"
        "js" -> "application/javascript; charset=utf-8"
        "html" -> "text/html; charset=utf-8"
        "json" -> "application/json; charset=utf-8"
        "png" -> "image/png"
        "jpg", "jpeg" -> "image/jpeg"
        "svg" -> "image/svg+xml"
        "ico" -> "image/x-icon"
        "woff2" -> "font/woff2"
        else -> "application/octet-stream"
    }

    private fun randomHex(): String {
        val bytes = ByteArray(8).also { random.nextBytes(it) }
        return bytes.joinToString("") { "%02x".format(it) }
    }

    private fun randomGate(): String {
        val alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
        return (1..6).map { alphabet[random.nextInt(alphabet.length)] }.joinToString("")
    }

    private fun now(): String =
        SimpleDateFormat("yyyy-MM-dd HH:mm", Locale.CHINA).format(Date())

    private fun formatTime(millis: Long): String =
        SimpleDateFormat("yyyy-MM-dd HH:mm", Locale.CHINA).format(Date(millis))

    companion object {
        /** 取本机在局域网中的 IPv4 地址。 */
        fun localIp(): String {
            return runCatching {
                val interfaces = Collections.list(NetworkInterface.getNetworkInterfaces())
                for (network in interfaces) {
                    if (!network.isUp || network.isLoopback) continue
                    for (address in Collections.list(network.inetAddresses)) {
                        if (!address.isLoopbackAddress && address is java.net.Inet4Address) {
                            return address.hostAddress.orEmpty()
                        }
                    }
                }
                "127.0.0.1"
            }.getOrElse { "127.0.0.1" }
        }
    }
}
