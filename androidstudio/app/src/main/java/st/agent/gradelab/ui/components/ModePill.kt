package st.agent.gradelab.ui.components

import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.animateDpAsState
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.tween
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsPressedAsState
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import st.agent.gradelab.ui.theme.AmberAccent
import st.agent.gradelab.ui.theme.AmberAccentDark
import st.agent.gradelab.ui.theme.BluePrimary
import st.agent.gradelab.ui.theme.BluePrimaryDark
import st.agent.gradelab.ui.theme.appIsDark

/** 与桌面端同款的椭圆胶囊模式切换，滑块带缓动。 */
@Composable
fun ModePill(
    teaching: Boolean,
    onModeChange: (Boolean) -> Unit,
    modifier: Modifier = Modifier,
) {
    val dark = appIsDark()
    val accent = if (teaching) {
        if (dark) AmberAccentDark else AmberAccent
    } else {
        if (dark) BluePrimaryDark else BluePrimary
    }
    val activeText = if (dark) Color(0xFF10131A) else Color.White
    val idleText = MaterialTheme.colorScheme.onSurfaceVariant
    val track = Color.White.copy(alpha = if (dark) 0.08f else 0.55f)
    val border = Color.White.copy(alpha = if (dark) 0.10f else 0.65f)

    val interaction = remember { MutableInteractionSource() }
    val pressed by interaction.collectIsPressedAsState()
    val scale by animateFloatAsState(
        targetValue = if (pressed) 0.97f else 1f,
        animationSpec = spring(dampingRatio = 0.62f, stiffness = 900f),
        label = "pillScale",
    )

    BoxWithConstraints(
        modifier = modifier
            .fillMaxWidth()
            .height(48.dp)
            .graphicsLayer {
                scaleX = scale
                scaleY = scale
            }
            .background(track, CircleShape)
            .border(1.dp, border, CircleShape)
            .padding(4.dp),
    ) {
        val segment = (maxWidth - 8.dp) / 2
        val offset by animateDpAsState(
            targetValue = if (teaching) segment else 0.dp,
            animationSpec = tween(durationMillis = 260, easing = FastOutSlowInEasing),
            label = "pill",
        )

        Box(
            modifier = Modifier
                .offset(x = offset)
                .width(segment)
                .fillMaxHeight()
                .background(
                    brush = Brush.verticalGradient(
                        listOf(accent.copy(alpha = 0.88f), accent),
                    ),
                    shape = CircleShape,
                ),
        )

        Row(Modifier.fillMaxSize()) {
            ModeTab(
                text = "工程批改",
                active = !teaching,
                activeText = activeText,
                idleText = idleText,
                interaction = interaction,
                modifier = Modifier.weight(1f),
                onClick = { onModeChange(false) },
            )
            ModeTab(
                text = "教学批改",
                active = teaching,
                activeText = activeText,
                idleText = idleText,
                interaction = interaction,
                modifier = Modifier.weight(1f),
                onClick = { onModeChange(true) },
            )
        }
    }
}

@Composable
private fun ModeTab(
    text: String,
    active: Boolean,
    activeText: Color,
    idleText: Color,
    interaction: MutableInteractionSource,
    modifier: Modifier = Modifier,
    onClick: () -> Unit,
) {
    Box(
        modifier = modifier
            .fillMaxHeight()
            .clickable(
                interactionSource = interaction,
                indication = null,
                onClick = onClick,
            ),
        contentAlignment = Alignment.Center,
    ) {
        Text(
            text = text,
            style = MaterialTheme.typography.labelLarge,
            fontWeight = if (active) FontWeight.SemiBold else FontWeight.Medium,
            color = if (active) activeText else idleText,
        )
    }
}
