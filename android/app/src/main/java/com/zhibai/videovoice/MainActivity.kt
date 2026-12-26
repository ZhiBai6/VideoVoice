package com.zhibai.videovoice

import android.app.Activity
import android.content.ClipData
import android.content.Intent
import android.os.Bundle
import android.view.WindowManager
import androidx.activity.ComponentActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.viewModels
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.platform.LocalContext
import androidx.core.content.FileProvider
import com.zhibai.videovoice.storage.Format
import com.zhibai.videovoice.ui.Studio
import com.zhibai.videovoice.ui.VideoVoiceTheme

class MainActivity : ComponentActivity() {
    private val studio by viewModels<StudioViewModel>()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setContent {
            VideoVoiceTheme {
                val busy = studio.work != null
                DisposableEffect(busy) {
                    if (busy) window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
                    onDispose { window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON) }
                }
                HandleExport(studio)
                Studio(studio)
            }
        }
    }

    override fun onStart() {
        super.onStart()
        studio.visible = true
    }

    override fun onStop() {
        if (!isChangingConfigurations) studio.onBackground()
        super.onStop()
    }
}

@Composable
private fun HandleExport(studio: StudioViewModel) {
    val context = LocalContext.current
    var id by rememberSaveable { mutableStateOf("") }
    var selected by rememberSaveable { mutableStateOf(Format.WAV) }
    val save = rememberLauncherForActivityResult(ActivityResultContracts.StartActivityForResult()) { result ->
        if (result.resultCode == Activity.RESULT_OK) {
            result.data?.data?.let { studio.saveDocument(id, selected, it) }
        }
    }
    val request = studio.export
    LaunchedEffect(request) {
        if (request == null) return@LaunchedEffect
        val (take, format, share) = request
        try {
            if (share) {
                val uri = FileProvider.getUriForFile(context, "${context.packageName}.share", take.file(format))
                val intent = Intent(Intent.ACTION_SEND).apply {
                    type = format.mime
                    putExtra(Intent.EXTRA_STREAM, uri)
                    clipData = ClipData.newRawUri(take.fileName(format), uri)
                    addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                }
                context.startActivity(Intent.createChooser(intent, "分享配音"))
            } else {
                id = take.id
                selected = format
                save.launch(Intent(Intent.ACTION_CREATE_DOCUMENT).apply {
                    addCategory(Intent.CATEGORY_OPENABLE)
                    type = format.mime
                    putExtra(Intent.EXTRA_TITLE, take.fileName(format))
                })
            }
        } catch (_: Exception) {
            studio.notifyUser("无法打开系统文件选择器或分享面板。")
        } finally {
            studio.exportLaunched()
        }
    }
}
