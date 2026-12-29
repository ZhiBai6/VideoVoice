package com.zhibai.videovoice.ui

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.zhibai.videovoice.StudioViewModel
import com.zhibai.videovoice.domain.*
import com.zhibai.videovoice.network.DownloadRoute

@Composable
fun ModelControl(studio: StudioViewModel, manage: () -> Unit, voice: () -> Unit, preview: () -> Unit) {
    val model = studio.selectedModel
    val original = studio.script.settings.model
    if (model == null) {
        val gradient = Brush.linearGradient(listOf(Color(0xff103B40), Color(0xff087D6B)))
        Row(Modifier.fillMaxWidth().clip(Section).background(gradient)
            .clickable(role = Role.Button, onClick = manage).padding(18.dp),
            verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text("选择模型", color = Paper, fontWeight = FontWeight.Bold, fontSize = 21.sp)
                Spacer(Modifier.height(5.dp))
                val tip = when {
                    studio.usePc -> "从已配对电脑选择模型，无需下载"
                    original != null -> "${original.title} 未安装，可重新选择"
                    studio.inventory.installed.isEmpty() -> "下载或本地导入后，即可离线配音"
                    else -> "已安装 ${studio.inventory.installed.size} 个模型，点此选用"
                }
                Text(tip, color = Color(0xffCCF0E5), fontSize = 14.sp)
            }
            Box(Modifier.size(44.dp).background(Paper, CircleShape), contentAlignment = Alignment.Center) {
                Glyph(Symbol.NEXT, color = Sea)
            }
        }
    } else {
        Column(Modifier.panel()) {
            Row(Modifier.fillMaxWidth().clip(Section).clickable(role = Role.Button, onClick = manage)
                .heightIn(min = 49.dp).padding(horizontal = 16.dp), verticalAlignment = Alignment.CenterVertically) {
                Text(model.title, modifier = Modifier.weight(1f), color = Deep, fontSize = 16.sp, fontWeight = FontWeight.Bold)
                Text(if (studio.usePc) "电脑模型" else "模型管理", fontSize = 14.sp, color = Sea)
                Glyph(Symbol.NEXT, size = 17.dp, color = Sea)
            }
            val id = studio.script.settings.selected
            val title = id?.let { label(it, studio.profiles) } ?: "创建个人音色"
            val missing = model.isClone && studio.profilesFor(model).none { it.id == id }
            VoiceCard(id ?: 0, model, title, voice, if (missing) voice else preview)
        }
    }
}

@Composable
fun ModelSheet(studio: StudioViewModel, dismiss: () -> Unit, profiles: (Model) -> Unit, importPackage: () -> Unit) {
    val state = studio.inventory
    var get by remember { mutableStateOf<Release?>(null) }
    var remove by remember { mutableStateOf<Model?>(null) }
    var clear by remember { mutableStateOf<Model?>(null) }
    var group by rememberSaveable { mutableStateOf(studio.script.settings.model?.group ?: ModelGroup.CLASSIC) }
    var previous by remember { mutableStateOf(state.installed) }
    val scroll = rememberScrollState()
    LaunchedEffect(state.installed) {
        val changed = state.installed.filter { (model, release) -> previous[model] != release }
        changed.keys.map { it.group }.distinct().singleOrNull()?.let { group = it }
        previous = state.installed
    }
    LaunchedEffect(studio.modelStatus) {
        if (studio.modelStatus.isNotBlank()) scroll.scrollTo(0)
    }
    Sheet("模型管理", dismiss) {
        Column(Modifier.fillMaxWidth().verticalScroll(scroll),
            verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                FilledTonalButton(importPackage, Modifier.weight(1f).heightIn(min = 48.dp), shape = Small,
                    contentPadding = PaddingValues(horizontal = 6.dp)) {
                    Glyph(Symbol.FILE, size = 18.dp)
                    Spacer(Modifier.width(5.dp))
                    Text("本地导入", fontSize = 15.sp)
                }
                OutlinedButton(studio::checkUpdates, Modifier.weight(1f).heightIn(min = 48.dp), shape = Small,
                    contentPadding = PaddingValues(horizontal = 6.dp)) {
                    Glyph(Symbol.RESET, size = 18.dp)
                    Spacer(Modifier.width(5.dp))
                    Text("检查模型更新", fontSize = 14.sp)
                }
            }
            RouteSelector(studio.route, studio::chooseRoute)
            Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                ModelGroup.entries.forEach { item ->
                    Option(item.title, item == group, Modifier.weight(if (item == ModelGroup.CLASSIC) 1.25f else 1f)) {
                        group = item
                    }
                }
            }
            val tip = when (group) {
                ModelGroup.CLASSIC -> "可本地导入原始 .tar.bz2 模型包。下载中断后可以换线续传。"
                ModelGroup.QWEN06 -> "建议使用 6 GB 及以上内存。"
                ModelGroup.QWEN17 -> "内存占用较高，合成较慢，建议使用 8 GB 及以上内存。"
            }
            Text(tip + if (group == ModelGroup.CLASSIC) "" else
                "千问共享语音组件。首次导入请同时选择 tokenizer 和所需的 talker 文件。",
                color = Muted, fontSize = 13.sp, lineHeight = 19.sp)
            if (studio.modelStatus.isNotBlank()) {
                Text(studio.modelStatus, Modifier.fillMaxWidth().background(Mist, Small).padding(12.dp),
                    color = Deep, fontSize = 14.sp, lineHeight = 20.sp)
            }
            Model.entries.filter { it.group == group }.forEach { model ->
                val active = studio.selectedModel == model
                val installed = state.installed[model]
                val available = state.available.getValue(model)
                val update = state.hasUpdate(model)
                val partial = state.partial[model]
                Column(Modifier.fillMaxWidth().background(if (active) Mist else Base, Small)
                    .border(1.dp, if (active) Sea else Outline, Small).padding(horizontal = 14.dp, vertical = 10.dp)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text(model.title, Modifier.weight(1f), color = Ink, fontWeight = FontWeight.Bold, fontSize = 17.sp)
                        Text(when {
                            active -> "使用中"
                            installed != null -> "已安装"
                            partial != null -> "未完成"
                            else -> "未安装"
                        }, fontWeight = FontWeight.Medium, color = if (installed == null) Muted else Sea, fontSize = 13.sp)
                    }
                    Text(model.description, color = Muted, fontSize = 14.sp, lineHeight = 20.sp)
                    val bytes = state.downloadBytes(available)
                    val size = if (bytes == 0L) "已缓存，待安装" else sizeText(bytes)
                    Text((installed ?: available).version + if (installed == null) "  ·  $size" else "",
                        color = Muted, fontSize = 13.sp, lineHeight = 20.sp)
                    if (update) Text("可更新至 ${available.version}  ·  $size",
                        color = Sea, fontSize = 13.sp, fontWeight = FontWeight.Medium)
                    if (partial != null && (installed == null || update)) {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Text("已下载 ${sizeText(partial)}", Modifier.weight(1f), fontSize = 13.sp, color = Muted)
                            TextButton({ clear = model }) { Text("清除缓存") }
                        }
                    }
                    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(6.dp, Alignment.End),
                        verticalAlignment = Alignment.CenterVertically) {
                        if (installed != null) {
                            IconButton({ remove = model }) { Glyph(Symbol.TRASH, "移除${model.title}", color = Muted) }
                            Spacer(Modifier.weight(1f))
                        }
                        if (installed == null || update) {
                            val label = when {
                                bytes == 0L -> "安装"
                                partial != null -> "继续下载"
                                update -> "更新"
                                else -> "下载"
                            }
                            Button({ get = available }, shape = Small, contentPadding = PaddingValues(horizontal = 15.dp)) {
                                Glyph(Symbol.IMPORT, size = 16.dp)
                                Spacer(Modifier.width(5.dp))
                                Text(label)
                            }
                        }
                        if (installed != null && !active) {
                            Button({
                                studio.chooseModel(model)
                                if (model.isClone && studio.profilesFor(model).none { it.id == studio.script.settings.selected })
                                    profiles(model) else dismiss()
                            }, shape = Small,
                                contentPadding = PaddingValues(horizontal = 18.dp)) { Text("选用") }
                        }
                        if (active && !update) {
                            TextButton(dismiss) { Glyph(Symbol.CHECK, size = 16.dp); Text(" 已选用") }
                        }
                    }
                    if (model.isClone) {
                        val count = studio.profilesFor(model).size
                        if (count > 0 || installed != null) {
                            TextButton({ profiles(model) }, Modifier.fillMaxWidth()) { Text("个人音色管理（$count）") }
                        }
                    }
                }
            }
            Spacer(Modifier.height(4.dp))
        }
    }
    get?.let { release ->
        val size = state.downloadBytes(release)
        val verb = if (release.model in state.installed) "更新" else if (size == 0L) "安装" else "下载"
        val from = when (studio.route) {
            DownloadRoute.AUTO -> "优先使用国内镜像，失败时切换备用镜像和原站。"
            else -> "使用${studio.route.title}。"
        }
        val info = if (size == 0L) "已缓存所有所需文件。" else "需下载约 ${sizeText(size)}。$from"
        Confirm("$verb${release.model.title}？",
            "${info}校验与加载可能需要几分钟，请保持应用在前台。安装失败时保留原版。",
            "确认$verb", { get = null }) { get = null; studio.downloadModel(release) }
    }
    remove?.let { model ->
        Confirm("移除${model.title}？", "移除后需要重新安装才能用它配音。已有作品、草稿和导出文件都会保留。",
            "移除", { remove = null }) { remove = null; studio.removeModel(model) }
    }
    clear?.let { model ->
        val shared = if (model.isQwen) "包括尚未安装的千问共享组件。" else ""
        Confirm("清除未完成的下载？", "将删除${model.title}的下载缓存。${shared}已安装的版本不受影响。",
            "清除", { clear = null }) { clear = null; studio.clearDownload(model) }
    }
}

@Composable
private fun RouteSelector(route: DownloadRoute, select: (DownloadRoute) -> Unit) {
    var show by rememberSaveable { mutableStateOf(false) }
    Row(Modifier.fillMaxWidth().clip(Small).background(Base)
        .clickable(role = Role.Button) { show = true }
        .heightIn(min = 48.dp).padding(horizontal = 14.dp), verticalAlignment = Alignment.CenterVertically) {
        Text("下载线路", fontSize = 15.sp, color = Ink)
        Spacer(Modifier.weight(1f))
        Text(if (route == DownloadRoute.AUTO) "自动 · 国内镜像优先" else route.title, color = Sea, fontSize = 14.sp)
        Glyph(Symbol.NEXT, size = 17.dp, color = Sea)
    }
    if (show) AlertDialog(
        onDismissRequest = { show = false }, containerColor = Paper,
        title = { Heading("模型下载线路") },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState())) {
                DownloadRoute.entries.forEach { option ->
                    val detail = when (option) {
                        DownloadRoute.AUTO -> "依次尝试镜像 1、镜像 2、原站"
                        DownloadRoute.PRIMARY -> "gh-proxy.com  /  hf-mirror.net"
                        DownloadRoute.SECONDARY -> "ghproxy.net  /  hf-mirror.com"
                        DownloadRoute.DIRECT -> "GitHub  /  Hugging Face"
                    }
                    Row(Modifier.fillMaxWidth().clip(Small).background(if (option == route) Mist else Paper)
                        .clickable(role = Role.RadioButton) { select(option); show = false }
                        .padding(horizontal = 12.dp, vertical = 10.dp), verticalAlignment = Alignment.CenterVertically) {
                        Column(Modifier.weight(1f)) {
                            Text(option.title, color = Ink, fontWeight = FontWeight.Medium, fontSize = 16.sp)
                            Text(detail, color = Muted, fontSize = 13.sp, lineHeight = 19.sp)
                        }
                        if (option == route) Glyph(Symbol.CHECK, "已选择", color = Sea, size = 18.dp)
                    }
                }
                Text("仅影响模型下载。所有线路均核对文件大小和 SHA-256。", Modifier.padding(top = 10.dp),
                    fontSize = 13.sp, lineHeight = 19.sp, color = Muted)
            }
        },
        confirmButton = { TextButton({ show = false }) { Text("关闭") } }
    )
}
