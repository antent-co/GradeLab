package st.agent.gradelab.lan

import android.content.Context
import st.agent.gradelab.AppGraph
import java.io.IOException

/** 全局只保留一个局域网服务实例。 */
object LanHub {
    @Volatile
    private var server: LanServer? = null

    @Synchronized
    fun start(context: Context): String {
        val settings = AppGraph.settings
        val port = settings.lanPort().coerceIn(1024, 65535)
        stop()
        val instance = LanServer(
            context = context.applicationContext,
            settings = settings,
            templates = AppGraph.templates,
            port = port,
        )
        try {
            instance.start(5000, false)
        } catch (e: IOException) {
            throw IllegalStateException("端口可能被占用，换一个端口再试：${e.message}")
        }
        server = instance
        return address()
    }

    @Synchronized
    fun stop() {
        runCatching { server?.stop() }
        server = null
    }

    fun isRunning(): Boolean = server != null

    fun address(): String {
        val active = server ?: return ""
        return "http://${LanServer.localIp()}:${active.listeningPort}/"
    }

    fun gateCode(): String = server?.gateCode.orEmpty()
}
