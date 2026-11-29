package st.agent.gradelab

import android.content.Context
import st.agent.gradelab.data.SettingsStore
import st.agent.gradelab.data.TemplateStore

/** 轻量依赖容器：应用启动时初始化一次。 */
object AppGraph {
    lateinit var settings: SettingsStore
        private set

    lateinit var templates: TemplateStore
        private set

    fun init(context: Context) {
        settings = SettingsStore(context.applicationContext)
        templates = TemplateStore(context.applicationContext)
    }
}
