package st.agent.gradelab.data

import android.content.Context
import android.content.SharedPreferences
import androidx.security.crypto.EncryptedSharedPreferences
import androidx.security.crypto.MasterKey

/** 当前生效的接口配置。 */
data class ApiConfig(
    val baseUrl: String,
    val model: String,
    val apiKey: String,
) {
    companion object {
        const val DEFAULT_DEEPSEEK_BASE = "https://api.deepseek.com"
        const val DEFAULT_DEEPSEEK_MODEL = "deepseek-flash"
        val DeepSeekDefault = ApiConfig(DEFAULT_DEEPSEEK_BASE, DEFAULT_DEEPSEEK_MODEL, "")
    }
}

/**
 * API 配置存储：优先使用 EncryptedSharedPreferences，初始化失败时回退到普通偏好，
 * 避免在个别机型上因 Keystore 异常导致启动崩溃。
 */
class SettingsStore(context: Context) {
    private val prefs: SharedPreferences = runCatching {
        val masterKey = MasterKey.Builder(context)
            .setKeyScheme(MasterKey.KeyScheme.AES256_GCM)
            .build()
        EncryptedSharedPreferences.create(
            context,
            "gradelab_secure",
            masterKey,
            EncryptedSharedPreferences.PrefKeyEncryptionScheme.AES256_SIV,
            EncryptedSharedPreferences.PrefValueEncryptionScheme.AES256_GCM,
        )
    }.getOrElse {
        context.getSharedPreferences("gradelab_prefs", Context.MODE_PRIVATE)
    }

    fun provider(): String = prefs.getString(KEY_PROVIDER, PROVIDER_DEEPSEEK) ?: PROVIDER_DEEPSEEK

    fun setProvider(provider: String) {
        prefs.edit().putString(KEY_PROVIDER, provider).apply()
    }

    fun config(provider: String): ApiConfig {
        val prefix = prefixOf(provider)
        val default = if (provider == PROVIDER_CUSTOM) {
            ApiConfig("", "", "")
        } else {
            ApiConfig.DeepSeekDefault
        }
        return ApiConfig(
            baseUrl = prefs.getString("${prefix}_base", default.baseUrl) ?: default.baseUrl,
            model = prefs.getString("${prefix}_model", default.model) ?: default.model,
            apiKey = prefs.getString("${prefix}_key", "") ?: "",
        )
    }

    fun saveConfig(provider: String, config: ApiConfig) {
        val prefix = prefixOf(provider)
        prefs.edit()
            .putString("${prefix}_base", config.baseUrl.trim())
            .putString("${prefix}_model", config.model.trim())
            .putString("${prefix}_key", config.apiKey.trim())
            .apply()
    }

    fun activeConfig(): ApiConfig = config(provider())

    fun themeMode(): String = prefs.getString(KEY_THEME, "system") ?: "system"

    fun setThemeMode(mode: String) {
        prefs.edit().putString(KEY_THEME, mode).apply()
    }

    fun generateSheet(): Boolean = prefs.getBoolean(KEY_SHEET, true)

    fun setGenerateSheet(enabled: Boolean) {
        prefs.edit().putBoolean(KEY_SHEET, enabled).apply()
    }

    fun generateReports(): Boolean = prefs.getBoolean(KEY_REPORTS, true)

    fun setGenerateReports(enabled: Boolean) {
        prefs.edit().putBoolean(KEY_REPORTS, enabled).apply()
    }

    fun gradeTemplateId(): String = prefs.getString(KEY_GRADE_TEMPLATE, "") ?: ""

    fun setGradeTemplateId(id: String) {
        prefs.edit().putString(KEY_GRADE_TEMPLATE, id).apply()
    }

    // ---------------------------------------------------------------- 局域网批改
    fun lanEnabled(): Boolean = prefs.getBoolean(KEY_LAN_ENABLED, false)

    fun setLanEnabled(enabled: Boolean) {
        prefs.edit().putBoolean(KEY_LAN_ENABLED, enabled).apply()
    }

    fun lanPort(): Int = prefs.getInt(KEY_LAN_PORT, 8765)

    fun setLanPort(port: Int) {
        prefs.edit().putInt(KEY_LAN_PORT, port).apply()
    }

    fun lanShareKey(): Boolean = prefs.getBoolean(KEY_LAN_SHARE, true)

    fun setLanShareKey(enabled: Boolean) {
        prefs.edit().putBoolean(KEY_LAN_SHARE, enabled).apply()
    }

    fun lanGate(): Boolean = prefs.getBoolean(KEY_LAN_GATE, true)

    fun setLanGate(enabled: Boolean) {
        prefs.edit().putBoolean(KEY_LAN_GATE, enabled).apply()
    }

    fun lanGateMode(): String = prefs.getString(KEY_LAN_GATE_MODE, "dynamic") ?: "dynamic"

    fun setLanGateMode(mode: String) {
        prefs.edit().putString(KEY_LAN_GATE_MODE, mode).apply()
    }

    fun lanGateCode(): String = prefs.getString(KEY_LAN_GATE_CODE, "") ?: ""

    fun setLanGateCode(code: String) {
        prefs.edit().putString(KEY_LAN_GATE_CODE, code).apply()
    }

    fun lanGateInterval(): Int = prefs.getInt(KEY_LAN_GATE_INTERVAL, 60)

    fun setLanGateInterval(seconds: Int) {
        prefs.edit().putInt(KEY_LAN_GATE_INTERVAL, seconds.coerceIn(10, 9999)).apply()
    }

    private fun prefixOf(provider: String): String =
        if (provider == PROVIDER_CUSTOM) "custom" else "deepseek"

    companion object {
        const val PROVIDER_DEEPSEEK = "deepseek"
        const val PROVIDER_CUSTOM = "custom"
        private const val KEY_PROVIDER = "provider"
        private const val KEY_THEME = "theme_mode"
        private const val KEY_SHEET = "gen_sheet"
        private const val KEY_REPORTS = "gen_reports"
        private const val KEY_GRADE_TEMPLATE = "grade_template"
        private const val KEY_LAN_ENABLED = "lan_enabled"
        private const val KEY_LAN_PORT = "lan_port"
        private const val KEY_LAN_SHARE = "lan_share_key"
        private const val KEY_LAN_GATE = "lan_gate"
        private const val KEY_LAN_GATE_MODE = "lan_gate_mode"
        private const val KEY_LAN_GATE_CODE = "lan_gate_code"
        private const val KEY_LAN_GATE_INTERVAL = "lan_gate_interval"
    }
}
