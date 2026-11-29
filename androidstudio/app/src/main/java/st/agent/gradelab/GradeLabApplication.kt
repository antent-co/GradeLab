package st.agent.gradelab

import android.app.Application
import st.agent.gradelab.ui.theme.AppThemeState

class GradeLabApplication : Application() {
    override fun onCreate() {
        super.onCreate()
        AppGraph.init(this)
        AppThemeState.load(AppGraph.settings)
    }
}
