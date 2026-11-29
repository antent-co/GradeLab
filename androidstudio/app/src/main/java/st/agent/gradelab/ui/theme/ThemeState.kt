package st.agent.gradelab.ui.theme

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.compositionLocalOf
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import st.agent.gradelab.data.SettingsStore

/** 全局深色标记：支持「跟随系统 / 浅色 / 深色」三种选择。 */
val LocalAppDark = compositionLocalOf { false }

@Composable
fun appIsDark(): Boolean = LocalAppDark.current

object AppThemeState {
    var mode by mutableStateOf("system")
        private set

    fun load(store: SettingsStore) {
        mode = store.themeMode()
    }

    fun set(store: SettingsStore, value: String) {
        mode = value
        store.setThemeMode(value)
    }

    @Composable
    fun isDarkNow(): Boolean = when (mode) {
        "dark" -> true
        "light" -> false
        else -> isSystemInDarkTheme()
    }

    fun label(value: String = mode): String = when (value) {
        "dark" -> "深色"
        "light" -> "浅色"
        else -> "跟随系统"
    }
}
