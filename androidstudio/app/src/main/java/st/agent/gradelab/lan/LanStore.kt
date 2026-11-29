package st.agent.gradelab.lan

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.security.KeyStore
import java.security.SecureRandom
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.SecretKeyFactory
import javax.crypto.spec.GCMParameterSpec
import javax.crypto.spec.PBEKeySpec

/** 局域网账号、工作区、历史记录与 API Key 加密。 */
class LanStore(context: Context) {
    val root: File = File(context.filesDir, "lan").apply { mkdirs() }
    private val usersFile = File(root, "users.json")
    private val random = SecureRandom()

    // ---------------------------------------------------------------- 账号
    fun users(): JSONObject = runCatching {
        if (usersFile.isFile) JSONObject(usersFile.readText(Charsets.UTF_8)) else JSONObject()
    }.getOrElse { JSONObject() }

    private fun saveUsers(data: JSONObject) {
        usersFile.writeText(data.toString(2), Charsets.UTF_8)
    }

    fun register(username: String, password: String) {
        if (!USERNAME.matches(username)) {
            throw IllegalArgumentException("用户名需 2~24 位，支持中英文、数字、下划线和短横线。")
        }
        if (password.length < 6) throw IllegalArgumentException("密码至少 6 位。")
        val data = users()
        val users = data.optJSONObject("users") ?: JSONObject().also { data.put("users", it) }
        if (users.has(username)) throw IllegalArgumentException("这个用户名已被注册。")
        val salt = ByteArray(16).also { random.nextBytes(it) }
        users.put(
            username,
            JSONObject()
                .put("salt", Base64.encodeToString(salt, Base64.NO_WRAP))
                .put("hash", Base64.encodeToString(hash(password, salt), Base64.NO_WRAP))
                .put("created_at", now())
                .put("key_mode", "host")
                .put("key_enc", ""),
        )
        saveUsers(data)
        workspaceDir(username)
    }

    fun verify(username: String, password: String): Boolean {
        val record = users().optJSONObject("users")?.optJSONObject(username) ?: return false
        val salt = runCatching {
            Base64.decode(record.optString("salt"), Base64.NO_WRAP)
        }.getOrNull() ?: return false
        val expected = record.optString("hash")
        val actual = Base64.encodeToString(hash(password, salt), Base64.NO_WRAP)
        return expected.isNotEmpty() && expected == actual
    }

    fun keySettings(username: String): Pair<String, Boolean> {
        val record = users().optJSONObject("users")?.optJSONObject(username)
            ?: return "host" to false
        return (record.optString("key_mode").ifBlank { "host" }) to record.optString("key_enc").isNotEmpty()
    }

    fun saveKey(username: String, mode: String, key: String) {
        val data = users()
        val record = data.optJSONObject("users")?.optJSONObject(username)
            ?: throw IllegalArgumentException("用户不存在。")
        record.put("key_mode", if (mode == "own") "own" else "host")
        if (mode == "own") {
            if (key.isBlank()) throw IllegalArgumentException("请填写自己的 API Key。")
            record.put("key_enc", encrypt(key.trim()))
        }
        saveUsers(data)
    }

    fun ownKey(username: String): String {
        val record = users().optJSONObject("users")?.optJSONObject(username) ?: return ""
        return decrypt(record.optString("key_enc"))
    }

    // ---------------------------------------------------------------- 工作区
    fun userDir(username: String): File =
        File(root, "users/$username").apply { mkdirs() }

    fun workspaceDir(username: String): File =
        File(userDir(username), "workspace").apply { mkdirs() }

    /** 动态口令的派生密钥，首次使用时生成并持久化。 */
    fun gateSecret(): ByteArray {
        val file = File(root, "gate_secret.bin")
        if (!file.isFile) {
            file.writeBytes(ByteArray(32).also { random.nextBytes(it) })
        }
        return runCatching { file.readBytes() }.getOrElse { ByteArray(0) }
    }

    fun resolve(username: String, rel: String): File {
        val base = workspaceDir(username).canonicalFile
        val text = rel.replace('\\', '/').trim('/')
        val target = if (text.isEmpty()) base else File(base, text).canonicalFile
        if (target != base && !target.path.startsWith(base.path + File.separator)) {
            throw IllegalArgumentException("路径不合法。")
        }
        return target
    }

    // ---------------------------------------------------------------- 历史
    private fun historyFile(username: String) = File(userDir(username), "history.json")

    fun history(username: String): JSONArray = runCatching {
        val file = historyFile(username)
        if (file.isFile) JSONArray(file.readText(Charsets.UTF_8)) else JSONArray()
    }.getOrElse { JSONArray() }

    fun appendHistory(username: String, entry: JSONObject) {
        val data = history(username)
        val result = JSONArray()
        result.put(entry)
        for (index in 0 until minOf(data.length(), 49)) result.put(data.opt(index))
        historyFile(username).writeText(result.toString(2), Charsets.UTF_8)
    }

    // ---------------------------------------------------------------- 加密
    fun encrypt(text: String): String {
        if (text.isEmpty()) return ""
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.ENCRYPT_MODE, secretKey())
        val encrypted = cipher.doFinal(text.toByteArray(Charsets.UTF_8))
        val raw = cipher.iv + encrypted
        return Base64.encodeToString(raw, Base64.NO_WRAP)
    }

    fun decrypt(token: String): String {
        if (token.isEmpty()) return ""
        return runCatching {
            val raw = Base64.decode(token, Base64.NO_WRAP)
            if (raw.size < 13) return ""
            val cipher = Cipher.getInstance("AES/GCM/NoPadding")
            cipher.init(
                Cipher.DECRYPT_MODE,
                secretKey(),
                GCMParameterSpec(128, raw.copyOfRange(0, 12)),
            )
            String(cipher.doFinal(raw.copyOfRange(12, raw.size)), Charsets.UTF_8)
        }.getOrElse { "" }
    }

    private fun secretKey(): SecretKey {
        val keyStore = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (keyStore.getKey(KEY_ALIAS, null) as? SecretKey)?.let { return it }
        val generator = KeyGenerator.getInstance(
            KeyProperties.KEY_ALGORITHM_AES,
            "AndroidKeyStore",
        )
        generator.init(
            KeyGenParameterSpec.Builder(
                KEY_ALIAS,
                KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT,
            )
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .build(),
        )
        return generator.generateKey()
    }

    private fun hash(password: String, salt: ByteArray): ByteArray {
        val spec = PBEKeySpec(password.toCharArray(), salt, 200_000, 256)
        return SecretKeyFactory.getInstance("PBKDF2WithHmacSHA256")
            .generateSecret(spec).encoded
    }

    private fun now(): String =
        SimpleDateFormat("yyyy-MM-dd HH:mm", Locale.CHINA).format(Date())

    companion object {
        private val USERNAME = Regex("^[\\w\\u4e00-\\u9fa5-]{2,24}$")
        private const val KEY_ALIAS = "gradelab_lan_key"
    }
}
