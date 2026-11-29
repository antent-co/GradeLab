package st.agent.gradelab.ui

import androidx.activity.compose.LocalActivityResultRegistryOwner
import androidx.activity.result.ActivityResultRegistry
import androidx.activity.result.ActivityResultRegistryOwner
import androidx.activity.result.contract.ActivityResultContract
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.tooling.preview.Preview
import androidx.core.app.ActivityOptionsCompat
import st.agent.gradelab.ui.theme.GradeLabTheme

/**
 * 预览用：提供一个空的 ActivityResultRegistry，
 * 让带 SAF 选择器的页面也能在 Android Studio 预览中渲染。
 */
private class PreviewRegistry : ActivityResultRegistry() {
    override fun <I, O> onLaunch(
        requestCode: Int,
        contract: ActivityResultContract<I, O>,
        input: I,
        options: ActivityOptionsCompat?,
    ) = Unit
}

private class PreviewRegistryOwner : ActivityResultRegistryOwner {
    override val activityResultRegistry: ActivityResultRegistry = PreviewRegistry()
}

@Composable
private fun PreviewShell() {
    CompositionLocalProvider(
        LocalActivityResultRegistryOwner provides PreviewRegistryOwner(),
    ) {
        GradeLabTheme {
            GradeLabApp()
        }
    }
}

@Preview(name = "手机竖屏", widthDp = 390, heightDp = 844, showBackground = true)
@Composable
private fun PhonePortraitPreview() {
    PreviewShell()
}

@Preview(name = "平板横屏", widthDp = 1280, heightDp = 800, showBackground = true)
@Composable
private fun TabletLandscapePreview() {
    PreviewShell()
}
