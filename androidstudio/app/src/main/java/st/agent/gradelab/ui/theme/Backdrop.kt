package st.agent.gradelab.ui.theme

import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import kotlin.math.cos
import kotlin.math.max
import kotlin.math.sin

private data class Blob(
    val x: Float,
    val y: Float,
    val radius: Float,
    val color: Color,
    val alpha: Float,
)

private data class BackdropPalette(
    val top: Color,
    val bottom: Color,
    val blobs: List<Blob>,
)

private fun palette(dark: Boolean, teaching: Boolean): BackdropPalette {
    return if (dark) {
        if (teaching) {
            BackdropPalette(
                top = Color(0xFF141210),
                bottom = Color(0xFF0C1112),
                blobs = listOf(
                    Blob(0.12f, 0.08f, 0.28f, Color(0xFF5C3F1F), 0.30f),
                    Blob(0.90f, 0.14f, 0.24f, Color(0xFF552636), 0.24f),
                    Blob(0.78f, 0.92f, 0.27f, Color(0xFF0F3D36), 0.23f),
                    Blob(0.20f, 0.86f, 0.24f, Color(0xFF2B2550), 0.21f),
                ),
            )
        } else {
            BackdropPalette(
                top = Color(0xFF111319),
                bottom = Color(0xFF0B0D11),
                blobs = listOf(
                    Blob(0.14f, 0.08f, 0.30f, Color(0xFF2B3A67), 0.32f),
                    Blob(0.90f, 0.16f, 0.25f, Color(0xFF4A2340), 0.24f),
                    Blob(0.76f, 0.90f, 0.29f, Color(0xFF123C34), 0.24f),
                    Blob(0.20f, 0.86f, 0.24f, Color(0xFF2A2550), 0.22f),
                ),
            )
        }
    } else {
        if (teaching) {
            BackdropPalette(
                top = Color(0xFFFDF9F4),
                bottom = Color(0xFFF1F5F3),
                blobs = listOf(
                    Blob(0.12f, 0.06f, 0.26f, Color(0xFFFFE6C7), 0.55f),
                    Blob(0.92f, 0.12f, 0.24f, Color(0xFFFFD9E4), 0.45f),
                    Blob(0.80f, 0.94f, 0.26f, Color(0xFFCFEEE5), 0.45f),
                    Blob(0.18f, 0.90f, 0.22f, Color(0xFFE8E1FF), 0.38f),
                ),
            )
        } else {
            BackdropPalette(
                top = Color(0xFFF7F9FD),
                bottom = Color(0xFFEEF2FA),
                blobs = listOf(
                    Blob(0.10f, 0.04f, 0.26f, Color(0xFFDBE4FF), 0.60f),
                    Blob(0.93f, 0.10f, 0.23f, Color(0xFFFFE2EA), 0.45f),
                    Blob(0.80f, 0.96f, 0.26f, Color(0xFFD7F5E9), 0.45f),
                    Blob(0.16f, 0.92f, 0.22f, Color(0xFFE6E0FF), 0.40f),
                ),
            )
        }
    }
}

/** 与桌面端一致的动态背景：渐变 + 缓慢漂移的环境光斑，随批改模式换色。 */
@Composable
fun GlassBackground(teaching: Boolean, modifier: Modifier = Modifier) {
    val dark = appIsDark()
    val colors = palette(dark, teaching)
    val transition = rememberInfiniteTransition(label = "backdrop")
    val phase by transition.animateFloat(
        initialValue = 0f,
        targetValue = (Math.PI * 2).toFloat(),
        animationSpec = infiniteRepeatable(
            animation = tween(durationMillis = 24000, easing = LinearEasing),
            repeatMode = RepeatMode.Restart,
        ),
        label = "phase",
    )

    Canvas(modifier.fillMaxSize()) {
        drawRect(Brush.verticalGradient(listOf(colors.top, colors.bottom)))
        val base = max(size.width, size.height)
        colors.blobs.forEachIndexed { index, blob ->
            val dx = sin(phase + index * 1.4f) * size.width * 0.02f
            val dy = cos(phase * 0.77f + index * 1.1f) * size.height * 0.018f
            val center = Offset(size.width * blob.x + dx, size.height * blob.y + dy)
            val radius = base * blob.radius
            drawCircle(
                brush = Brush.radialGradient(
                    colors = listOf(
                        blob.color.copy(alpha = blob.alpha),
                        blob.color.copy(alpha = 0f),
                    ),
                    center = center,
                    radius = radius,
                ),
                radius = radius,
                center = center,
            )
        }
    }
}
