package com.zhibai.videovoice.ui

import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.lazy.grid.rememberLazyGridState
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.zhibai.videovoice.BuildConfig
import com.zhibai.videovoice.StudioViewModel
import com.zhibai.videovoice.domain.*
import com.zhibai.videovoice.storage.Format
import com.zhibai.videovoice.storage.Take
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun Sheet(title: String, dismiss: () -> Unit, content: @Composable ColumnScope.() -> Unit) {
    ModalBottomSheet(
        onDismissRequest = dismiss, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true),
        containerColor = Paper, contentColor = Ink, dragHandle = null
    ) {
        Column(Modifier.fillMaxWidth().navigationBarsPadding().padding(horizontal = 20.dp, vertical = 12.dp)) {
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                Heading(title)
                Spacer(Modifier.weight(1f))
                IconButton(dismiss) { Glyph(Symbol.CLOSE, "关闭", color = Muted) }
            }
            Spacer(Modifier.height(8.dp))
            content()
        }
    }
}

@Composable
fun Confirm(title: String, detail: String, verb: String, dismiss: () -> Unit, action: () -> Unit) {
    AlertDialog(
        onDismissRequest = dismiss, containerColor = Paper,
        title = { Heading(title) }, text = { Text(detail, fontSize = 15.sp) },
        confirmButton = { TextButton(action) { Text(verb) } },
        dismissButton = { TextButton(dismiss) { Text("取消") } }
    )
}

@Composable
internal fun Option(name: String, chosen: Boolean, modifier: Modifier = Modifier, action: () -> Unit) {
    Box(
        modifier.heightIn(min = 48.dp).clip(Small).background(if (chosen) Mist else Base)
            .border(1.dp, if (chosen) Sea else Base, Small)
            .semantics { selected = chosen }.clickable(role = Role.RadioButton, onClick = action)
            .padding(horizontal = 6.dp, vertical = 10.dp),
        contentAlignment = Alignment.Center
    ) {
        Text(name, fontWeight = if (chosen) FontWeight.Bold else FontWeight.Medium,
            color = if (chosen) Sea else Ink, fontSize = 15.sp)
    }
}

@Composable
fun VoiceSheet(model: Model?, speaker: Int?, profiles: List<Profile>, dismiss: () -> Unit, choose: (Int) -> Unit) {
    val qwen = model?.isQwen == true
    var male by rememberSaveable { mutableStateOf((speaker ?: 0) >= if (qwen) 114 else 58) }
    val group = if (qwen) { if (male) 114..118 else 110..113 } else if (male) 58..102 else 3..57
    Sheet("选择音色", dismiss) {
        if (model?.isClone == true) {
            val compatible = profiles.filter { it.model == model }
            if (compatible.isEmpty()) Text("请先为${model.group.title}创建个人音色。")
            LazyColumn(Modifier.fillMaxWidth().heightIn(max = 380.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                items(compatible) { item ->
                    Option(item.name, speaker == item.id, Modifier.fillMaxWidth()) { choose(item.id) }
                }
            }
            return@Sheet
        }
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            Option(if (qwen) "女声 (4)" else "女声 (55)", !male, Modifier.weight(1f)) { male = false }
            Option(if (qwen) "男声 (5)" else "男声 (45)", male, Modifier.weight(1f)) { male = true }
        }
        Spacer(Modifier.height(16.dp))
        key(male) {
            val state = rememberLazyGridState(if (speaker != null && speaker in group) speaker - group.first else 0)
            LazyVerticalGrid(
                GridCells.Adaptive(94.dp), Modifier.fillMaxWidth().heightIn(max = 380.dp), state,
                horizontalArrangement = Arrangement.spacedBy(10.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp),
                contentPadding = PaddingValues(bottom = 16.dp),
            ) {
                items(group.toList()) { id ->
                    Option(speakerName(id), speaker == id, Modifier.fillMaxWidth()) { choose(id) }
                }
            }
        }
    }
}

@Composable
fun EditLine(index: Int, line: Line, settings: Settings, profiles: List<Profile>, dismiss: () -> Unit, apply: (Line) -> Unit) {
    val model = settings.model
    var voice by rememberSaveable { mutableStateOf(line.assigned(model)) }
    var reading by rememberSaveable { mutableStateOf(line.reading) }
    var chooseVoice by rememberSaveable { mutableStateOf(false) }
    if (chooseVoice) {
        VoiceSheet(model, voice ?: settings.selected, profiles, { chooseVoice = false }) {
            voice = it
            chooseVoice = false
        }
        return
    }
    val valid = reading.isBlank() || canSpeak(reading)
    Sheet("编辑第 ${index + 1} 句", dismiss) {
        Column(Modifier.verticalScroll(rememberScrollState()).imePadding(),
            verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Text(line.text, color = Ink, fontSize = 17.sp, lineHeight = 26.sp)
            if (model != Model.MELO) Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                Option("跟随全局", voice == null, Modifier.weight(1f)) { voice = null }
                Spacer(Modifier.width(12.dp))
                Option(voice?.let { label(it, profiles) } ?: "指定音色", voice != null, Modifier.weight(1f)) {
                    chooseVoice = true
                }
            } else Text("MeloTTS 使用中英女声。切回 Kokoro 后恢复逐句音色。", color = Muted, fontSize = 14.sp)
            OutlinedTextField(reading, {
                if (it.length <= MAX_READING) reading = it
            }, Modifier.fillMaxWidth(), label = { Text("自定义读音") },
                placeholder = { Text("留空时朗读原文") }, maxLines = 3, isError = !valid,
                shape = Small, supportingText = {
                    Text(if (valid) "只改变朗读内容，字幕保留原文   ${reading.length} / $MAX_READING"
                    else "请输入可朗读的中英文或数字。")
                })
            Button({ apply(line.withVoice(model, voice).copy(reading = reading.trim())) },
                Modifier.fillMaxWidth().heightIn(min = 50.dp), enabled = valid, shape = Small) {
                Text("保存修改", fontSize = 16.sp)
            }
        }
    }
}

@Composable
fun HistorySheet(
    takes: List<Take>, script: Script, dismiss: () -> Unit, open: (Take) -> Unit, delete: (Take) -> Unit,
) {
    var remove by remember { mutableStateOf<Take?>(null) }
    var restore by remember { mutableStateOf<Take?>(null) }
    val date = remember { SimpleDateFormat("yyyy-MM-dd  HH:mm", Locale.ROOT) }
    Sheet("我的作品", dismiss) {
        if (takes.isEmpty()) {
            Box(Modifier.fillMaxWidth().height(148.dp), contentAlignment = Alignment.Center) {
                Text("生成配音后，作品会保存在这台手机上。", color = Muted, fontSize = 15.sp)
            }
        } else {
            LazyColumn(Modifier.fillMaxWidth().heightIn(max = 490.dp)) {
                items(takes, key = { it.id }) { take ->
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Column(Modifier.weight(1f).clickable {
                            if (script.text.isBlank() || takes.any { it.script == script }) open(take)
                            else restore = take
                        }.padding(vertical = 14.dp)) {
                            Text(take.title, fontSize = 16.sp, fontWeight = FontWeight.SemiBold,
                                maxLines = 1, overflow = TextOverflow.Ellipsis)
                            Spacer(Modifier.height(5.dp))
                            Text("${date.format(Date(take.created))}    ·    ${take.script.lines.size} 句    ·    ${time(take.info.durationMs)}",
                                color = Muted, fontSize = 13.sp)
                            take.script.settings.model?.let { Text(it.title, color = Sea, fontSize = 13.sp) }
                        }
                        IconButton({ remove = take }) { Glyph(Symbol.TRASH, "删除作品", color = Muted) }
                    }
                    HorizontalDivider(color = Outline)
                }
            }
        }
    }
    remove?.let { take ->
        Confirm("删除作品？", "将删除本机内的这条配音和字幕，已导出的文件保留。", "删除", { remove = null }) {
            remove = null
            delete(take)
        }
    }
    restore?.let { take ->
        Confirm("打开作品？", "当前未生成的草稿会被替换。", "打开", { restore = null }) {
            restore = null
            open(take)
        }
    }
}

@Composable
fun ExportSheet(dismiss: () -> Unit, choose: (Format, Boolean) -> Unit) {
    var selected by rememberSaveable { mutableStateOf(Format.WAV) }
    Sheet("导出作品", dismiss) {
        Column(Modifier.verticalScroll(rememberScrollState())) {
            Format.entries.forEach { format ->
                Row(Modifier.fillMaxWidth().clip(Small).background(if (format == selected) Mist else Paper)
                    .clickable(role = Role.RadioButton) { selected = format }
                    .padding(horizontal = 14.dp, vertical = 16.dp), verticalAlignment = Alignment.CenterVertically) {
                    Glyph(if (format == Format.SRT) Symbol.FILE else Symbol.SOUND, color = Sea)
                    Text(format.label, Modifier.weight(1f).padding(start = 12.dp), fontSize = 16.sp)
                    if (format == selected) Glyph(Symbol.CHECK, "已选择", color = Sea)
                }
            }
            Spacer(Modifier.height(18.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                Button({ choose(selected, true) }, Modifier.weight(1f).heightIn(min = 50.dp),
                    colors = ButtonDefaults.buttonColors(containerColor = Mist, contentColor = Sea), shape = Small) {
                    Glyph(Symbol.SHARE)
                    Spacer(Modifier.width(8.dp))
                    Text("分享", fontSize = 16.sp)
                }
                Button({ choose(selected, false) }, Modifier.weight(1.25f).heightIn(min = 50.dp), shape = Small) {
                    Glyph(Symbol.IMPORT)
                    Spacer(Modifier.width(8.dp))
                    Text("保存到文件", fontSize = 16.sp)
                }
            }
        }
    }
}

@Composable
fun AboutSheet(studio: StudioViewModel, dismiss: () -> Unit) {
    var licenses by rememberSaveable { mutableStateOf(false) }
    if (licenses) {
        val assets = LocalContext.current.assets
        val notices by produceState<List<String>>(emptyList()) {
            value = withContext(Dispatchers.IO) {
                listOf(
                    "Qwen3-TTS / Kokoro / sherpa-onnx / AndroidX / Apache Commons" to "licenses/Apache-2.0.txt",
                    "qwentts.cpp" to "licenses/qwentts.cpp.txt",
                    "ggml" to "licenses/ggml.txt",
                    "MeloTTS" to "licenses/MeloTTS.txt",
                    "ONNX Runtime" to "licenses/ONNX-Runtime.txt",
                    "eSpeak NG" to "licenses/eSpeak-NG.txt",
                    "Jump3r (LAME)" to "licenses/Jump3r.txt"
                ).flatMap { (name, path) ->
                    listOf(name) + assets.open(path).bufferedReader().use { it.readText() }
                        .split(Regex("\\r?\\n\\s*\\r?\\n"))
                }
            }
        }
        Sheet("开源许可", { licenses = false }) {
            LazyColumn(Modifier.heightIn(max = 520.dp)) {
                items(notices) { Text(it, Modifier.padding(vertical = 6.dp), fontSize = 14.sp) }
            }
        }
        return
    }
    val saveApk = rememberLauncherForActivityResult(
        ActivityResultContracts.CreateDocument("application/vnd.android.package-archive")
    ) { uri -> if (uri != null) studio.saveAppUpdate(uri) }
    Sheet("关于 VideoVoice", dismiss) {
        Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(14.dp)) {
            Column(Modifier.fillMaxWidth().background(Mist, Small).padding(14.dp),
                verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text("安卓离线版  ${BuildConfig.VERSION_NAME}", Modifier.weight(1f), color = Deep,
                        fontSize = 16.sp, fontWeight = FontWeight.Bold)
                    TextButton(studio::checkAppUpdates, contentPadding = PaddingValues(horizontal = 4.dp)) {
                        Text("检查应用更新")
                    }
                }
                if (studio.appStatus.isNotEmpty()) {
                    Text(studio.appStatus, color = Deep, fontSize = 14.sp, lineHeight = 20.sp)
                }
                studio.appRelease?.let { update ->
                    if (studio.apkReady) {
                        Button({
                            runCatching { saveApk.launch(update.fileName) }
                                .onFailure { studio.notifyUser("无法打开文件选择器。") }
                        }, Modifier.fillMaxWidth(), shape = Small) { Text("保存安装包") }
                    } else {
                        Button(studio::downloadAppUpdate, Modifier.fillMaxWidth(), shape = Small) {
                            Text("下载 ${update.version}  ·  ${sizeText(update.bytes)}")
                        }
                    }
                }
            }
            Text("首次配音请先安装并选择模型。可按需下载，或从本地导入官方 .tar.bz2 和千问 GGUF 文件。")
            Text("默认在本机离线配音。选择「PC 计算」后，文案和所需的音色特征、录音原文或新录音将加密发送至配对电脑。配音和字幕保存在手机。")
            Text("手动检查更新或下载时会访问 GitHub、Hugging Face 或其镜像。本机模型更新在「模型管理」中单独检查。")
            Text("仅使用本人或已获授权的声音。提取的特征和填写的录音原文保存在应用私有目录，请妥善保管设备。删除个人音色不会删除已生成的作品。")
            Text("支持导入 TXT 和 SRT 文案。原字幕时间会按新配音重算。长文生成时请保持应用在前台。")
            Text("卸载应用会清除草稿和本机作品。需要保留的作品请先导出。")
            Text("sherpa-onnx 1.13.8  ·  ONNX Runtime  ·  eSpeak NG  ·  Jump3r",
                color = Muted, fontSize = 13.sp)
            Tool("查看开源许可", Symbol.FILE) { licenses = true }
        }
    }
}
