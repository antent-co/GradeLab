package st.agent.gradelab.ui.theme

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color

private val LightColorScheme = lightColorScheme(
    primary = BluePrimary,
    onPrimary = Color.White,
    primaryContainer = BluePrimaryContainer,
    onPrimaryContainer = BlueOnPrimaryContainer,
    secondary = Color(0xFF5B6472),
    onSecondary = Color.White,
    secondaryContainer = Color(0xFFE7EAF1),
    onSecondaryContainer = Color(0xFF1A1E24),
    tertiary = AmberAccent,
    onTertiary = Color.White,
    tertiaryContainer = AmberContainer,
    onTertiaryContainer = Color(0xFF452B00),
    background = NeutralBackgroundLight,
    onBackground = Color(0xFF12151B),
    surface = NeutralSurfaceLight,
    onSurface = Color(0xFF12151B),
    surfaceVariant = NeutralVariantLight,
    onSurfaceVariant = Color(0xFF5B6472),
    outline = Color(0xFF8B94A3),
    outlineVariant = OutlineLight,
    error = Color(0xFFB3261E),
    onError = Color.White,
    errorContainer = Color(0xFFF9DEDC),
    onErrorContainer = Color(0xFF410E0B),
)

private val DarkColorScheme = darkColorScheme(
    primary = BluePrimaryDark,
    onPrimary = Color(0xFF0A2A63),
    primaryContainer = BluePrimaryContainerDark,
    onPrimaryContainer = BlueOnPrimaryContainerDark,
    secondary = Color(0xFFBFC6D4),
    onSecondary = Color(0xFF29303B),
    secondaryContainer = Color(0xFF2B313C),
    onSecondaryContainer = Color(0xFFDDE2EC),
    tertiary = AmberAccentDark,
    onTertiary = Color(0xFF442B00),
    tertiaryContainer = AmberContainerDark,
    onTertiaryContainer = Color(0xFFFFDCA8),
    background = NeutralBackgroundDark,
    onBackground = Color(0xFFE7EAF0),
    surface = NeutralSurfaceDark,
    onSurface = Color(0xFFE7EAF0),
    surfaceVariant = NeutralVariantDark,
    onSurfaceVariant = Color(0xFFAAB2C0),
    outline = Color(0xFF6E7887),
    outlineVariant = OutlineDark,
    error = Color(0xFFFFB4AB),
    onError = Color(0xFF690005),
    errorContainer = Color(0xFF93000A),
    onErrorContainer = Color(0xFFFFDAD6),
)

@Composable
fun GradeLabTheme(
    darkTheme: Boolean = isSystemInDarkTheme(),
    content: @Composable () -> Unit,
) {
    MaterialTheme(
        colorScheme = if (darkTheme) DarkColorScheme else LightColorScheme,
        typography = Typography,
        content = content,
    )
}
