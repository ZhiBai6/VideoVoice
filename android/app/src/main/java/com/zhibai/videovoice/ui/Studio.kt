package com.zhibai.videovoice.ui

import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import com.zhibai.videovoice.StudioViewModel
import com.zhibai.videovoice.Work
import com.zhibai.videovoice.domain.Line
import com.zhibai.videovoice.domain.Model

private enum class Panel { VOICE, MODELS, PROFILES, CREATE, CLEAR, HISTORY, EXPORT, ABOUT, COMPUTE }

@Composable
fun Studio(studio: StudioViewModel) {
    var panel by rememberSaveable { mutableStateOf<Panel?>(null) }
    var profileModel by rememberSaveable { mutableStateOf(Model.CLONE) }
    var editing by rememberSaveable { mutableIntStateOf(-1) }
    var byLine by rememberSaveable { mutableStateOf(false) }
    val focus = LocalFocusManager.current
    val script = studio.script
    val snack = remember { SnackbarHostState() }
    val importFile = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) {
        if (it != null) studio.read(it)
    }
    val importModel = rememberLauncherForActivityResult(ActivityResultContracts.OpenMultipleDocuments()) {
        if (it.isNotEmpty()) studio.importModels(it)
    }
    fun open(value: Panel) {
        focus.clearFocus()
        panel = value
    }
    fun manageProfiles(model: Model) {
        profileModel = model
        open(Panel.PROFILES)
    }
    fun start(sample: Line? = null) {
        focus.clearFocus()
        val model = studio.selectedModel
        if (model == null) {
            open(if (studio.usePc) Panel.COMPUTE else Panel.MODELS)
            return
        }
        if (model.isClone && sample?.assigned(model) == null &&
            studio.profilesFor(model).none { it.id == script.settings.selected }) {
            manageProfiles(model)
            return
        }
        studio.generate(sample)
    }
    LaunchedEffect(studio) {
        studio.messages.collect { snack.showSnackbar(it, duration = SnackbarDuration.Short) }
    }
    Scaffold(
        modifier = Modifier.imePadding(),
        containerColor = Base,
        topBar = {
            Row(
                Modifier.fillMaxWidth().statusBarsPadding().padding(horizontal = 18.dp,
                    vertical = if (LocalCompact.current) 4.dp else 9.dp),
                verticalAlignment = Alignment.CenterVertically
            ) {
                Logo()
                Text("VideoVoice", Modifier.padding(start = 9.dp), fontSize = 21.sp,
                    color = Ink, fontWeight = FontWeight.Bold)
                Spacer(Modifier.width(8.dp))
                TextButton(
                    { open(Panel.ABOUT) }, contentPadding = PaddingValues(horizontal = 4.dp)
                ) {
                    Box(Modifier.size(7.dp).background(Sea, CircleShape))
                    Spacer(Modifier.width(4.dp))
                    Text("关于", fontSize = 14.sp)
                }
                Spacer(Modifier.weight(1f))
                Tool("作品", Symbol.HISTORY, Ink) { open(Panel.HISTORY) }
            }
        },
        snackbarHost = { SnackbarHost(snack) },
        bottomBar = {
            PlaybackBar(studio, start = { preview ->
                if (preview) start(script.lines.firstOrNull() ?: Line(AUDITION)) else start()
            }, export = { open(Panel.EXPORT) })
        }
    ) { padding ->
        Column(Modifier.padding(padding).fillMaxSize().verticalScroll(rememberScrollState())
            .padding(horizontal = 16.dp).padding(bottom = 14.dp),
            verticalArrangement = Arrangement.spacedBy(if (LocalCompact.current) 10.dp else 14.dp)) {
            Editor(
                script, studio.profiles, byLine, { focus.clearFocus(); byLine = it }, studio::changeText,
                importFile = {
                    focus.clearFocus()
                    runCatching { importFile.launch(arrayOf("*/*")) }
                        .onFailure { studio.notifyUser("无法打开文件选择器。") }
                },
                clear = { open(Panel.CLEAR) },
                editLine = { editing = it },
                playLine = { start(it) }
            )
            ComputeControl(studio) { open(Panel.COMPUTE) }
            ModelControl(studio, { open(if (studio.usePc) Panel.COMPUTE else Panel.MODELS) }, {
                val model = studio.selectedModel
                if (model?.isClone == true) manageProfiles(model) else open(Panel.VOICE)
            }, { start(Line(AUDITION)) })
            Controls(script.settings, studio::changeSettings)
        }
    }

    val close = { panel = null }
    when (panel) {
        Panel.COMPUTE -> ComputeSheet(studio, close)
        Panel.MODELS -> ModelSheet(studio, close, ::manageProfiles) {
            runCatching { importModel.launch(arrayOf("*/*")) }.onFailure {
                close()
                studio.notifyUser("无法打开文件选择器。")
            }
        }
        Panel.PROFILES -> ProfileSheet(studio, profileModel, close, {
            open(if (studio.usePc) Panel.COMPUTE else Panel.MODELS)
        }) { open(Panel.CREATE) }
        Panel.CREATE -> CreateSheet(studio, profileModel, { studio.discardReference(); open(Panel.PROFILES) }, close)
        Panel.VOICE -> VoiceSheet(script.settings.model, script.settings.selected, studio.profiles, close) {
            studio.changeSettings(script.settings.choose(it))
            close()
        }
        Panel.CLEAR -> Confirm("清空文案？", "逐句设置也会清空，已生成的作品仍会保留。", "清空", close) {
            studio.replaceText("")
            byLine = false
            close()
        }
        Panel.HISTORY -> HistorySheet(studio.history, script, close, {
            studio.open(it)
            byLine = false
            close()
        }, studio::delete)
        Panel.EXPORT -> ExportSheet(close) { format, share ->
            close()
            studio.prepareExport(format, share)
        }
        Panel.ABOUT -> AboutSheet(studio, close)
        null -> Unit
    }
    script.lines.getOrNull(editing)?.let { line ->
        EditLine(editing, line, script.settings, studio.profiles, { editing = -1 }) {
            studio.changeLine(editing, it)
            editing = -1
        }
    }
    studio.imported?.let { incoming ->
        if (script.text.isEmpty()) {
            LaunchedEffect(incoming) { studio.replaceText(incoming); byLine = false }
        } else {
            Confirm("替换当前文案？", "已读入 ${incoming.length} 字。替换后会清除当前文案的逐句设置。", "替换",
                studio::dismissImport) { studio.replaceText(incoming); byLine = false }
        }
    }
    studio.work?.let { Busy(it, studio::cancel) }
}

@Composable
private fun Busy(work: Work, cancel: () -> Unit) {
    Dialog({}, DialogProperties(dismissOnBackPress = false, dismissOnClickOutside = false)) {
        Surface(shape = Section, color = Paper) {
            Column(Modifier.fillMaxWidth().padding(22.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                Heading(work.message)
                Spacer(Modifier.height(18.dp))
                if (work.fraction == null || work.fraction == 0f) LinearProgressIndicator(Modifier.fillMaxWidth())
                else LinearProgressIndicator(progress = { work.fraction }, modifier = Modifier.fillMaxWidth())
                if (work.cancellable) {
                    Spacer(Modifier.height(12.dp))
                    TextButton(cancel) { Text("取消") }
                }
            }
        }
    }
}
