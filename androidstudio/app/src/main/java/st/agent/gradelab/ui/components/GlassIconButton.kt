package st.agent.gradelab.ui.components

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.unit.dp
import st.agent.gradelab.ui.theme.appIsDark

/** 圆形玻璃图标按钮，用于左上角菜单等悬浮操作。 */
@Composable
fun GlassIconButton(
    icon: ImageVector,
    contentDescription: String?,
    modifier: Modifier = Modifier,
    onClick: () -> Unit,
) {
    val dark = appIsDark()
    Surface(
        modifier = modifier
            .size(46.dp)
            .pressClickable(CircleShape, onClick = onClick),
        shape = CircleShape,
        color = Color.White.copy(alpha = if (dark) 0.10f else 0.72f),
        border = BorderStroke(1.dp, Color.White.copy(alpha = if (dark) 0.12f else 0.85f)),
        shadowElevation = if (dark) 0.dp else 3.dp,
    ) {
        Box(contentAlignment = Alignment.Center) {
            Icon(
                imageVector = icon,
                contentDescription = contentDescription,
                tint = MaterialTheme.colorScheme.onSurface,
                modifier = Modifier.size(22.dp),
            )
        }
    }
}
