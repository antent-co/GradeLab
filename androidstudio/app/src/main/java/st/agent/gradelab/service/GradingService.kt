package st.agent.gradelab.service

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.net.Uri
import android.os.Build
import android.os.IBinder
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import androidx.core.net.toUri
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import st.agent.gradelab.AppGraph
import st.agent.gradelab.MainActivity
import st.agent.gradelab.domain.GradingEngine

/** 前台服务：批量批改在后台跑，锁屏也不中断。 */
class GradingService : Service() {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
    private var job: Job? = null

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        when (intent?.action) {
            ACTION_CANCEL -> cancelTask()
            ACTION_START -> startTask(intent)
        }
        return START_NOT_STICKY
    }

    private fun startTask(intent: Intent) {
        if (job?.isActive == true) return
        val tree = intent.getStringExtra(EXTRA_TREE)?.toUri() ?: return
        val prompt = intent.getStringExtra(EXTRA_PROMPT).orEmpty()
        val teaching = intent.getBooleanExtra(EXTRA_TEACHING, false)
        val exam = intent.getStringExtra(EXTRA_EXAM)?.toUri()
        val answer = intent.getStringExtra(EXTRA_ANSWER)?.toUri()
        val rule = intent.getStringExtra(EXTRA_RULE)?.toUri()
        val templatePrompt = intent.getStringExtra(EXTRA_TEMPLATE_PROMPT).orEmpty()

        createChannel()
        startForegroundCompat(buildNotification("准备中…", 0, 0))
        GradingStateHolder.state.value = GradingState.Running(0, 0, "准备中…")

        job = scope.launch {
            try {
                val results = GradingEngine(applicationContext).run(
                    tree = tree,
                    instruction = prompt,
                    teaching = teaching,
                    config = AppGraph.settings.activeConfig(),
                    exam = exam,
                    answer = answer,
                    rule = rule,
                    templatePrompt = templatePrompt,
                ) { done, total, current ->
                    GradingStateHolder.state.value = GradingState.Running(done, total, current)
                    notify(buildNotification(current, done, total))
                }
                GradingStateHolder.state.value = GradingState.Finished(results)
                notify(buildNotification("批改完成", results.size, results.size, finished = true))
            } catch (e: CancellationException) {
                GradingStateHolder.state.value = GradingState.Idle
                throw e
            } catch (e: Exception) {
                GradingStateHolder.state.value =
                    GradingState.Failed(e.message ?: "批改失败，请稍后重试")
                notify(buildNotification("批改失败", 0, 0, finished = true))
            } finally {
                withContext(NonCancellable) {
                    stopForeground(STOP_FOREGROUND_REMOVE)
                    stopSelf()
                }
            }
        }
    }

    private fun cancelTask() {
        job?.cancel()
        job = null
        GradingStateHolder.state.value = GradingState.Idle
        stopForeground(STOP_FOREGROUND_REMOVE)
        stopSelf()
    }

    private fun createChannel() {
        val manager = getSystemService(NotificationManager::class.java)
        if (manager.getNotificationChannel(CHANNEL_ID) == null) {
            manager.createNotificationChannel(
                NotificationChannel(
                    CHANNEL_ID,
                    "批改任务",
                    NotificationManager.IMPORTANCE_LOW,
                ),
            )
        }
    }

    private fun startForegroundCompat(notification: Notification) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            startForeground(
                NOTIFICATION_ID,
                notification,
                ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC,
            )
        } else {
            startForeground(NOTIFICATION_ID, notification)
        }
    }

    private fun notify(notification: Notification) {
        runCatching {
            NotificationManagerCompat.from(this).notify(NOTIFICATION_ID, notification)
        }
    }

    private fun buildNotification(
        text: String,
        done: Int,
        total: Int,
        finished: Boolean = false,
    ): Notification {
        val openIntent = PendingIntent.getActivity(
            this,
            0,
            Intent(this, MainActivity::class.java),
            PendingIntent.FLAG_IMMUTABLE,
        )
        val cancelIntent = PendingIntent.getService(
            this,
            1,
            Intent(this, GradingService::class.java).setAction(ACTION_CANCEL),
            PendingIntent.FLAG_IMMUTABLE,
        )

        return NotificationCompat.Builder(this, CHANNEL_ID)
            .setSmallIcon(android.R.drawable.stat_sys_download)
            .setContentTitle("GradeLab")
            .setContentText(text)
            .setContentIntent(openIntent)
            .setOngoing(!finished)
            .setOnlyAlertOnce(true)
            .apply {
                if (!finished) {
                    addAction(
                        android.R.drawable.ic_menu_close_clear_cancel,
                        "取消",
                        cancelIntent,
                    )
                }
                if (total > 0) setProgress(total, done, false)
            }
            .build()
    }

    override fun onDestroy() {
        scope.cancel()
        super.onDestroy()
    }

    companion object {
        const val ACTION_START = "st.agent.gradelab.action.START"
        const val ACTION_CANCEL = "st.agent.gradelab.action.CANCEL"
        const val EXTRA_TREE = "tree"
        const val EXTRA_PROMPT = "prompt"
        const val EXTRA_TEACHING = "teaching"
        const val EXTRA_EXAM = "exam"
        const val EXTRA_ANSWER = "answer"
        const val EXTRA_RULE = "rule"
        const val EXTRA_TEMPLATE_PROMPT = "template_prompt"
        private const val CHANNEL_ID = "grading"
        private const val NOTIFICATION_ID = 1001

        fun start(
            context: Context,
            tree: Uri,
            prompt: String,
            teaching: Boolean,
            exam: Uri? = null,
            answer: Uri? = null,
            rule: Uri? = null,
            templatePrompt: String = "",
        ) {
            val intent = Intent(context, GradingService::class.java).apply {
                action = ACTION_START
                putExtra(EXTRA_TREE, tree.toString())
                putExtra(EXTRA_PROMPT, prompt)
                putExtra(EXTRA_TEACHING, teaching)
                if (exam != null) putExtra(EXTRA_EXAM, exam.toString())
                if (answer != null) putExtra(EXTRA_ANSWER, answer.toString())
                if (rule != null) putExtra(EXTRA_RULE, rule.toString())
                putExtra(EXTRA_TEMPLATE_PROMPT, templatePrompt)
            }
            ContextCompat.startForegroundService(context, intent)
        }

        fun cancel(context: Context) {
            val intent = Intent(context, GradingService::class.java).setAction(ACTION_CANCEL)
            runCatching { context.startService(intent) }
        }
    }
}
