package st.agent.gradelab.ui

import android.app.Activity
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.List
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.Home
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material.icons.filled.Star
import androidx.compose.material3.DrawerValue
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalDrawerSheet
import androidx.compose.material3.ModalNavigationDrawer
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.rememberDrawerState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.SideEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.core.view.WindowCompat
import kotlinx.coroutines.launch
import st.agent.gradelab.AppGraph
import st.agent.gradelab.ui.history.HistoryScreen
import st.agent.gradelab.ui.home.HomeScreen
import st.agent.gradelab.ui.home.HomeUiState
import st.agent.gradelab.ui.components.pressClickable
import st.agent.gradelab.ui.settings.SettingsScreen
import st.agent.gradelab.ui.templates.TemplateScreen
import st.agent.gradelab.ui.theme.AppThemeState
import st.agent.gradelab.ui.theme.GlassBackground
import st.agent.gradelab.ui.theme.GradeLabTheme
import st.agent.gradelab.ui.theme.LocalAppDark
import st.agent.gradelab.ui.theme.appIsDark

private data class Destination(
    val label: String,
    val icon: ImageVector,
)

private val destinations = listOf(
    Destination("工作台", Icons.Filled.Home),
    Destination("模板", Icons.Filled.Star),
    Destination("历史", Icons.AutoMirrored.Filled.List),
    Destination("设置", Icons.Filled.Settings),
)

/**
 * 移动端外壳：动态玻璃背景 + 左上角菜单拉出 PC 样式侧栏。
 * 页面全宽，不再使用底部导航。
 */
@Composable
fun GradeLabApp() {
    val dark = AppThemeState.isDarkNow()
    val view = LocalView.current
    val context = LocalContext.current

    // 让状态栏 / 导航栏图标跟随应用主题，深色下用浅色图标
    SideEffect {
        val activity = context as? Activity ?: return@SideEffect
        val controller = WindowCompat.getInsetsController(activity.window, view)
        controller.isAppearanceLightStatusBars = !dark
        controller.isAppearanceLightNavigationBars = !dark
    }

    CompositionLocalProvider(LocalAppDark provides dark) {
        GradeLabTheme(darkTheme = dark) {
            // 给所有页面提供默认文字色，避免深色下回退成黑色
            Surface(
                modifier = Modifier.fillMaxSize(),
                color = Color.Transparent,
                contentColor = MaterialTheme.colorScheme.onBackground,
            ) {
                GradeLabContent()
            }
        }
    }
}

@Composable
private fun GradeLabContent() {
    var current by rememberSaveable { mutableIntStateOf(0) }
    var teaching by rememberSaveable { mutableStateOf(false) }
    val homeState = rememberSaveable(saver = HomeUiState.Saver) { HomeUiState() }

    val drawerState = rememberDrawerState(DrawerValue.Closed)
    val scope = rememberCoroutineScope()
    val openMenu: () -> Unit = { scope.launch { drawerState.open() } }

    Box(Modifier.fillMaxSize()) {
        GlassBackground(teaching = teaching)

        ModalNavigationDrawer(
            drawerState = drawerState,
            scrimColor = Color.Black.copy(alpha = 0.32f),
            drawerContent = {
                AppSidebar(
                    current = current,
                    onSelect = { index ->
                        current = index
                        scope.launch { drawerState.close() }
                    },
                    onNewTask = {
                        homeState.reset()
                        current = 0
                        scope.launch { drawerState.close() }
                    },
                )
            },
        ) {
            when (current) {
                0 -> HomeScreen(
                    teaching = teaching,
                    state = homeState,
                    onTeachingChange = { teaching = it },
                    onOpenMenu = openMenu,
                    modifier = Modifier.fillMaxSize(),
                )

                1 -> TemplateScreen(
                    onOpenMenu = openMenu,
                    modifier = Modifier.fillMaxSize(),
                )

                2 -> HistoryScreen(
                    onOpenMenu = openMenu,
                    modifier = Modifier.fillMaxSize(),
                )

                else -> SettingsScreen(
                    onOpenMenu = openMenu,
                    modifier = Modifier.fillMaxSize(),
                )
            }
        }
    }
}

@Composable
private fun AppSidebar(
    current: Int,
    onSelect: (Int) -> Unit,
    onNewTask: () -> Unit,
) {
    val dark = appIsDark()
    val configured = AppGraph.settings.activeConfig().apiKey.isNotBlank()

    ModalDrawerSheet(
        modifier = Modifier.width(300.dp),
        drawerShape = RoundedCornerShape(topEnd = 26.dp, bottomEnd = 26.dp),
        drawerContainerColor = MaterialTheme.colorScheme.surface.copy(
            alpha = if (dark) 0.94f else 0.92f,
        ),
        drawerContentColor = MaterialTheme.colorScheme.onSurface,
    ) {
        Column(
            modifier = Modifier
                .fillMaxHeight()
                .padding(horizontal = 16.dp, vertical = 24.dp),
        ) {
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .height(46.dp)
                    .clip(CircleShape)
                    .background(MaterialTheme.colorScheme.primary)
                    .pressClickable(CircleShape, onClick = onNewTask)
                    .padding(horizontal = 16.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Icon(
                    imageVector = Icons.Filled.Add,
                    contentDescription = null,
                    modifier = Modifier.size(20.dp),
                    tint = MaterialTheme.colorScheme.onPrimary,
                )
                Spacer(Modifier.width(10.dp))
                Text(
                    text = "新建任务",
                    style = MaterialTheme.typography.bodyLarge,
                    fontWeight = FontWeight.SemiBold,
                    color = MaterialTheme.colorScheme.onPrimary,
                )
            }

            Spacer(Modifier.height(18.dp))

            destinations.forEachIndexed { index, item ->
                SidebarItem(
                    label = item.label,
                    icon = item.icon,
                    selected = current == index,
                    onClick = { onSelect(index) },
                )
                Spacer(Modifier.height(4.dp))
            }

            Spacer(Modifier.weight(1f))

            HorizontalDivider(
                color = MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.6f),
            )
            Spacer(Modifier.height(12.dp))
            Row(verticalAlignment = Alignment.CenterVertically) {
                Box(
                    modifier = Modifier
                        .size(8.dp)
                        .clip(CircleShape)
                        .background(
                            if (configured) Color(0xFF22C55E) else Color(0xFF9AA0A6),
                        ),
                )
                Spacer(Modifier.width(8.dp))
                Text(
                    text = if (configured) "API 已配置" else "API 未配置",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            Spacer(Modifier.height(6.dp))
            Text(
                text = "V1.0.1Beta",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant.copy(alpha = 0.7f),
            )
        }
    }
}

@Composable
private fun SidebarItem(
    label: String,
    icon: ImageVector,
    selected: Boolean,
    onClick: () -> Unit,
) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .height(46.dp)
            .clip(RoundedCornerShape(12.dp))
            .background(
                if (selected) {
                    MaterialTheme.colorScheme.primaryContainer
                } else {
                    Color.Transparent
                },
            )
            .pressClickable(RoundedCornerShape(12.dp), onClick = onClick)
            .padding(horizontal = 12.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.Start,
    ) {
        Icon(
            imageVector = icon,
            contentDescription = null,
            modifier = Modifier.size(20.dp),
            tint = if (selected) {
                MaterialTheme.colorScheme.onPrimaryContainer
            } else {
                MaterialTheme.colorScheme.onSurfaceVariant
            },
        )
        Spacer(Modifier.width(12.dp))
        Text(
            text = label,
            style = MaterialTheme.typography.bodyLarge,
            fontWeight = if (selected) FontWeight.SemiBold else FontWeight.Normal,
            color = if (selected) {
                MaterialTheme.colorScheme.onPrimaryContainer
            } else {
                MaterialTheme.colorScheme.onSurface
            },
        )
    }
}
