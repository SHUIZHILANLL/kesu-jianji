package com.kesu.jianji

import android.annotation.SuppressLint
import android.content.ActivityNotFoundException
import android.content.Intent
import android.net.Uri
import android.os.Bundle
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.Button
import android.widget.EditText
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AlertDialog

/**
 * 可溯剪辑 · Android WebView 薄客户端（P9）。
 * 端侧仅承担交互与文件选择，模型推理与渲染均在服务端。
 * 不做端侧推理、登录、推送、上架。
 */
class MainActivity : ComponentActivity() {

    private lateinit var webView: WebView
    private lateinit var serverUrl: EditText
    private var filePathCallback: ValueCallback<Array<Uri>>? = null

    private val fileChooser = registerForActivityResult(
        ActivityResultContracts.StartActivityForResult()
    ) { result ->
        val cb = filePathCallback
        filePathCallback = null
        if (cb == null) return@registerForActivityResult
        try {
            if (result.resultCode != RESULT_OK || result.data == null) {
                cb.onReceiveValue(null)
                return@registerForActivityResult
            }
            val uris = WebChromeClient.FileChooserParams.parseResult(
                result.resultCode,
                result.data
            )
            cb.onReceiveValue(uris)
        } catch (t: Throwable) {
            cb.onReceiveValue(null)
            showUploadFail(t.message)
        }
    }

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_main)

        serverUrl = findViewById(R.id.serverUrl)
        webView = findViewById(R.id.webView)
        val btnGo = findViewById<Button>(R.id.btnGo)
        val btnReload = findViewById<Button>(R.id.btnReload)

        val prefs = getSharedPreferences("kesu", MODE_PRIVATE)
        val saved = prefs.getString("server_url", BuildConfig.DEFAULT_SERVER_URL)
            ?: BuildConfig.DEFAULT_SERVER_URL
        serverUrl.setText(saved)

        val settings = webView.settings
        settings.javaScriptEnabled = true
        settings.domStorageEnabled = true
        settings.allowFileAccess = true
        settings.allowContentAccess = true
        settings.mediaPlaybackRequiresUserGesture = false
        settings.mixedContentMode = WebSettings.MIXED_CONTENT_COMPATIBILITY_MODE
        settings.userAgentString = settings.userAgentString + " KesuJianjiAndroid/0.9"

        if (BuildConfig.DEBUG) {
            WebView.setWebContentsDebuggingEnabled(true)
        }

        webView.webViewClient = object : WebViewClient() {
            override fun onPageFinished(view: WebView?, url: String?) {
                // 演示：进入页面后尝试加载当前项目 ID 的报告/时间线
                view?.evaluateJavascript(
                    "(function(){try{if(typeof refreshProject==='function'){refreshProject();}}catch(e){}})();",
                    null
                )
            }

            override fun onReceivedError(
                view: WebView,
                request: WebResourceRequest,
                error: WebResourceError
            ) {
                if (request.isForMainFrame) {
                    Toast.makeText(
                        this@MainActivity,
                        getString(R.string.load_fail),
                        Toast.LENGTH_LONG
                    ).show()
                }
            }
        }

        webView.webChromeClient = object : WebChromeClient() {
            override fun onShowFileChooser(
                webView: WebView?,
                filePathCallback: ValueCallback<Array<Uri>>?,
                fileChooserParams: FileChooserParams?
            ): Boolean {
                this@MainActivity.filePathCallback?.onReceiveValue(null)
                this@MainActivity.filePathCallback = filePathCallback
                return try {
                    val intent = fileChooserParams?.createIntent()
                        ?: Intent(Intent.ACTION_GET_CONTENT).apply {
                            addCategory(Intent.CATEGORY_OPENABLE)
                            type = "video/*"
                            putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true)
                        }
                    fileChooser.launch(intent)
                    true
                } catch (e: ActivityNotFoundException) {
                    this@MainActivity.filePathCallback = null
                    filePathCallback?.onReceiveValue(null)
                    showUploadFail(e.message)
                    true
                } catch (t: Throwable) {
                    this@MainActivity.filePathCallback = null
                    filePathCallback?.onReceiveValue(null)
                    showUploadFail(t.message)
                    true
                }
            }
        }

        btnGo.setOnClickListener { loadServer(persist = true) }
        btnReload.setOnClickListener { webView.reload() }
        serverUrl.setOnEditorActionListener { _, _, _ ->
            loadServer(persist = true)
            true
        }

        loadServer(persist = false)
    }

    private fun loadServer(persist: Boolean) {
        var url = serverUrl.text?.toString()?.trim().orEmpty()
        if (url.isEmpty()) {
            url = BuildConfig.DEFAULT_SERVER_URL
            serverUrl.setText(url)
        }
        if (!url.startsWith("http://") && !url.startsWith("https://")) {
            url = "http://$url"
            serverUrl.setText(url)
        }
        if (!url.endsWith("/")) {
            url = "$url/"
        }
        if (persist) {
            getSharedPreferences("kesu", MODE_PRIVATE)
                .edit()
                .putString("server_url", url)
                .apply()
        }
        webView.loadUrl(url)
    }

    private fun showUploadFail(detail: String?) {
        val msg = buildString {
            append(getString(R.string.upload_fail_body))
            if (!detail.isNullOrBlank()) {
                append("\n\n")
                append(detail)
            }
        }
        AlertDialog.Builder(this)
            .setTitle(R.string.upload_fail_title)
            .setMessage(msg)
            .setPositiveButton(android.R.string.ok, null)
            .show()
    }

    @Deprecated("Deprecated in Java")
    override fun onBackPressed() {
        if (webView.canGoBack()) {
            webView.goBack()
        } else {
            @Suppress("DEPRECATION")
            super.onBackPressed()
        }
    }
}
