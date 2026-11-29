package st.agent.gradelab.data

import android.annotation.SuppressLint
import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.os.Handler
import android.os.Looper
import android.view.View
import android.webkit.WebView
import android.webkit.WebViewClient
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.withContext
import kotlin.coroutines.resume

/**
 * 模板预览：用 WebView 离屏渲染 API 生成的 H5，再截成 PNG。
 * 与 PC 端「API 自己写 H5 → 截图」的做法一致。
 */
object TemplatePreviewRenderer {
    private const val TIMEOUT_MS = 20_000L

    @SuppressLint("SetJavaScriptEnabled")
    suspend fun render(context: Context, html: String, width: Int = 900): Bitmap? {
        if (html.isBlank()) return null
        val safeHtml = HtmlSanitizer.sanitize(html)
        if (safeHtml.isBlank()) return null
        return withContext(Dispatchers.Main) {
            suspendCancellableCoroutine { continuation ->
                var finished = false
                lateinit var web: WebView
                var host: android.view.ViewGroup? = null

                fun finish(bitmap: Bitmap?) {
                    if (finished) return
                    finished = true
                    runCatching {
                        web.stopLoading()
                        host?.removeView(web)
                        web.destroy()
                    }
                    if (continuation.isActive) continuation.resume(bitmap)
                }

                runCatching {
                    web = WebView(context)
                    web.setBackgroundColor(Color.WHITE)
                    web.setLayerType(View.LAYER_TYPE_SOFTWARE, null)
                    web.settings.javaScriptEnabled = true
                    web.settings.loadsImagesAutomatically = true
                    web.settings.blockNetworkImage = true
                    web.settings.blockNetworkLoads = true
                    web.settings.allowFileAccess = false
                    web.settings.allowContentAccess = false
                    web.settings.allowFileAccessFromFileURLs = false
                    web.settings.allowUniversalAccessFromFileURLs = false
                    web.settings.mixedContentMode =
                        android.webkit.WebSettings.MIXED_CONTENT_NEVER_ALLOW
                    // 挂到窗口上（移出屏幕外），否则部分机型上 WebView 不会真正绘制内容
                    val decor = (context as? android.app.Activity)?.window?.decorView
                        as? android.view.ViewGroup
                    if (decor != null) {
                        web.layoutParams = android.view.ViewGroup.LayoutParams(width, 600)
                        web.translationX = -20_000f
                        decor.addView(web)
                        host = decor
                    }
                    web.webViewClient = object : WebViewClient() {
                        override fun onPageFinished(view: WebView, url: String?) {
                            view.postDelayed({
                                if (finished) return@postDelayed
                                view.evaluateJavascript(
                                    "Math.ceil(Math.max(document.body.scrollHeight," +
                                        " document.documentElement.scrollHeight))",
                                ) { value ->
                                    if (finished) return@evaluateJavascript
                                    val parsed = value?.trim('"')?.toFloatOrNull()?.toInt() ?: 1200
                                    val height = parsed.coerceIn(400, 8000)
                                    view.postDelayed({
                                        if (finished) return@postDelayed
                                        val bitmap = runCatching {
                                            view.measure(
                                                View.MeasureSpec.makeMeasureSpec(
                                                    width,
                                                    View.MeasureSpec.EXACTLY,
                                                ),
                                                View.MeasureSpec.makeMeasureSpec(
                                                    height,
                                                    View.MeasureSpec.EXACTLY,
                                                ),
                                            )
                                            view.layout(0, 0, width, height)
                                            Bitmap.createBitmap(
                                                width,
                                                height,
                                                Bitmap.Config.ARGB_8888,
                                            ).also { target ->
                                                val canvas = Canvas(target)
                                                canvas.drawColor(Color.WHITE)
                                                view.draw(canvas)
                                            }
                                        }.getOrNull()
                                        finish(bitmap)
                                    }, 300)
                                }
                            }, 400)
                        }
                    }
                    web.loadDataWithBaseURL(null, safeHtml, "text/html", "utf-8", null)
                    Handler(Looper.getMainLooper()).postDelayed({ finish(null) }, TIMEOUT_MS)
                }.onFailure { finish(null) }

                continuation.invokeOnCancellation {
                    runCatching {
                        host?.removeView(web)
                        web.destroy()
                    }
                }
            }
        }
    }
}
