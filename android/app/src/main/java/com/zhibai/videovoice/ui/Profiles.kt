package com.zhibai.videovoice.ui

import android.Manifest
import android.content.pm.PackageManager
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.selection.toggleable
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.zhibai.videovoice.StudioViewModel
import com.zhibai.videovoice.domain.*
import com.zhibai.videovoice.storage.MAX_TRANSCRIPT
import java.util.Locale

@Composable
fun ProfileSheet(studio: StudioViewModel, model: Model, dismiss: () -> Unit, models: () -> Unit, create: () -> Unit) {
    var removal by remember { mutableStateOf<Profile?>(null) }
    val ready = studio.ready(model)
    val profiles = studio.profilesFor(model)
    Sheet("个人音色 · ${model.group.title}", dismiss) {
        Column(Modifier.fillMaxWidth().verticalScroll(rememberScrollState()),
            verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Text(if (studio.usePc) "使用手机音色时，将发送音色特征和原文到配对电脑。PC 共享音色仅可选用。"
                else "个人音色只保存在本机。0.6B 和 1.7B 需分别创建，可使用同一段已获授权的录音。",
                color = Muted, fontSize = 14.sp)
            Button({
                if (ready) {
                    studio.discardReference()
                    create()
                } else models()
            }, Modifier.fillMaxWidth().heightIn(min = 50.dp), shape = Small) {
                Glyph(Symbol.SOUND)
                Spacer(Modifier.width(7.dp))
                Text(if (ready) "创建个人音色" else "安装${model.title}", fontSize = 16.sp)
            }
            if (studio.voiceStatus.isNotBlank()) Text(studio.voiceStatus, color = Deep, fontSize = 14.sp)
            if (profiles.isEmpty()) {
                Text("还没有个人音色。准备一段 3–30 秒的清晰人声，即可创建。",
                    Modifier.fillMaxWidth().background(Base, Small).padding(16.dp),
                    fontSize = 15.sp, lineHeight = 22.sp, color = Muted)
            }
            profiles.forEach { voice ->
                val selected = studio.selectedModel == model && studio.script.settings.selected == voice.id
                Row(Modifier.fillMaxWidth().background(if (selected) Mist else Base, Small)
                    .padding(start = 14.dp, end = 4.dp, top = 6.dp, bottom = 6.dp),
                    verticalAlignment = Alignment.CenterVertically) {
                    Column(Modifier.weight(1f)) {
                        Text(voice.name, fontSize = 16.sp, fontWeight = FontWeight.Bold)
                        Text(if (studio.onComputer(voice.id)) "来自配对电脑" else if (voice.transcribed) "含录音原文"
                            else "仅音色特征", color = Muted, fontSize = 13.sp)
                    }
                    if (ready) {
                        TextButton({
                            studio.changeSettings(studio.script.settings.copy(model = model).choose(voice.id))
                            dismiss()
                        }) { Text(if (selected) "已选用" else "选用") }
                    }
                    if (!studio.onComputer(voice.id)) {
                        IconButton({ removal = voice }) { Glyph(Symbol.TRASH, "删除音色 ${voice.name}", color = Muted) }
                    }
                }
            }
        }
    }
    removal?.let { profile ->
        Confirm("删除「${profile.name}」？", "音色特征与录音原文将从本机移除。使用它的句子需要重新选择音色，已生成的音频会保留。",
            "删除", { removal = null }) {
            removal = null
            studio.removeVoice(profile)
        }
    }
}

@Composable
fun CreateSheet(studio: StudioViewModel, model: Model, dismiss: () -> Unit, done: () -> Unit) {
    val context = LocalContext.current
    var name by rememberSaveable { mutableStateOf("") }
    var words by rememberSaveable { mutableStateOf("") }
    val clip = studio.reference
    var consent by remember(clip) { mutableStateOf(false) }
    // Observe completion from the current composition, including after a screen rotation.
    val initialCount = rememberSaveable { studio.profiles.size }
    LaunchedEffect(studio.profiles.size) {
        if (studio.profiles.size > initialCount) done()
    }
    val recording = studio.recording
    val permission = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        if (granted) studio.record() else studio.voiceNotice("未授权麦克风，仍可导入音频。")
    }
    val picker = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri != null) studio.importRecording(uri)
    }
    Sheet("创建个人音色 · ${model.group.title}", dismiss) {
        Column(Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).imePadding(),
            verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Text("选择 3–30 秒的单人讲话。尽量在安静的地方录制，避免背景音乐。",
                color = Muted, fontSize = 14.sp, lineHeight = 21.sp)
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                OutlinedButton({
                    studio.stopReference()
                    runCatching { picker.launch(arrayOf("audio/*")) }
                        .onFailure { studio.voiceNotice("无法打开文件选择器。") }
                }, Modifier.weight(1f).heightIn(min = 50.dp), shape = Small,
                    enabled = !recording, contentPadding = PaddingValues(horizontal = 6.dp)) {
                    Glyph(Symbol.IMPORT, size = 18.dp)
                    Spacer(Modifier.width(6.dp))
                    Text("导入音频")
                }
                FilledTonalButton({
                    studio.stopReference()
                    when {
                        recording -> studio.finishRecording()
                        context.checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED ->
                            studio.record()
                        else -> permission.launch(Manifest.permission.RECORD_AUDIO)
                    }
                }, Modifier.weight(1f).heightIn(min = 50.dp), shape = Small,
                    contentPadding = PaddingValues(horizontal = 6.dp)) {
                    Glyph(if (recording) Symbol.PAUSE else Symbol.MIC, size = 18.dp)
                    Spacer(Modifier.width(6.dp))
                    Text(if (recording) "停止录音" else "开始录音")
                }
            }
            if (recording) {
                Text("正在录音   ${time(studio.recordedMs)} / 00:30", color = Sea)
                LinearProgressIndicator(progress = { studio.recordedMs / 30000f }, Modifier.fillMaxWidth())
            } else if (clip != null) {
                Row(Modifier.fillMaxWidth().background(Mist, Small).padding(horizontal = 12.dp),
                    verticalAlignment = Alignment.CenterVertically) {
                    Text(String.format(Locale.ROOT, "参考录音  %.1f 秒", clip.size.toDouble() / RATE),
                        Modifier.weight(1f), color = Deep, fontSize = 15.sp)
                    TextButton(studio::playReference) { Text(if (studio.listening) "停止" else "回听") }
                    IconButton(studio::discardReference) { Glyph(Symbol.CLOSE, "移除参考录音", color = Muted) }
                }
            }
            if (studio.voiceStatus.isNotBlank()) {
                Text(studio.voiceStatus, color = MaterialTheme.colorScheme.error, fontSize = 14.sp)
            }
            OutlinedTextField(name, { if (it.length <= 24) name = it }, Modifier.fillMaxWidth(),
                label = { Text("音色名称") }, singleLine = true, shape = Small,
                placeholder = { Text("例如，我的旁白") })
            OutlinedTextField(words, { if (it.length <= MAX_TRANSCRIPT) words = it }, Modifier.fillMaxWidth(),
                label = { Text("录音原文（可选）") }, minLines = 2, maxLines = 4, shape = Small,
                placeholder = { Text("完整填写录音中说的内容") },
                supportingText = { Text("留空只提取音色。填写时请与录音一致。") })
            val canAuthorize = clip != null && !recording
            Row(Modifier.fillMaxWidth().clip(Small).toggleable(consent, enabled = canAuthorize, role = Role.Checkbox) { consent = it },
                verticalAlignment = Alignment.CenterVertically) {
                Checkbox(checked = consent, onCheckedChange = null, enabled = canAuthorize)
                Text("我确认这是本人的声音或已获得克隆授权", Modifier.padding(start = 10.dp, top = 10.dp, bottom = 10.dp),
                    fontSize = 14.sp, lineHeight = 20.sp)
            }
            Text(if (studio.usePc) "录音将加密发送至 ${studio.pcAddress} 提取音色，特征和原文保存在手机。电脑不保存录音。"
                else "仅在手机上处理。保存音色特征和所填原文，应用不保留原始录音。", fontSize = 13.sp, color = Muted)
            Button({
                studio.stopReference()
                studio.createVoice(model, name, words, consent)
            }, Modifier.fillMaxWidth().heightIn(min = 52.dp), shape = Small,
                enabled = !recording && clip != null && consent && name.isNotBlank()) {
                Text("创建并选用", fontSize = 16.sp)
            }
        }
    }
}
