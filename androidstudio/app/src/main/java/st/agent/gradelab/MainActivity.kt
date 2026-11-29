package st.agent.gradelab

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import st.agent.gradelab.service.LanService
import st.agent.gradelab.ui.GradeLabApp

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (AppGraph.settings.lanEnabled()) {
            runCatching { LanService.start(this) }
        }
        enableEdgeToEdge()
        setContent {
            GradeLabApp()
        }
    }
}
