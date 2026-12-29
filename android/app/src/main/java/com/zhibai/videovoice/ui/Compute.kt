package com.zhibai.videovoice.ui

import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.journeyapps.barcodescanner.ScanContract
import com.journeyapps.barcodescanner.ScanOptions
import com.zhibai.videovoice.StudioViewModel
import com.zhibai.videovoice.network.Pairing
import com.zhibai.videovoice.network.discoverPcs
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

@Composable
fun ComputeControl(studio: StudioViewModel, connect: () -> Unit) {
    Row(Modifier.fillMaxWidth().clip(Small).background(Paper).padding(horizontal = 8.dp),
        verticalAlignment = Alignment.CenterVertically) {
        Text("计算设备", Modifier.padding(start = 6.dp).weight(1f), color = Deep, fontSize = 15.sp,
            fontWeight = FontWeight.SemiBold)
        TextButton({ studio.computeOnPc(false) }, shape = Small,
            colors = ButtonDefaults.textButtonColors(containerColor = if (!studio.usePc) Deep else Paper)) {
            Text("本机", color = if (!studio.usePc) Paper else Muted)
        }
        TextButton(connect, shape = Small,
            colors = ButtonDefaults.textButtonColors(containerColor = if (studio.usePc) Deep else Paper)) {
            Text(if (studio.usePc) "PC · " + studio.pcCatalog?.device else "PC 计算",
                color = if (studio.usePc) Paper else Sea)
        }
    }
}

@Composable
fun ComputeSheet(studio: StudioViewModel, dismiss: () -> Unit) {
    var host by rememberSaveable { mutableStateOf("") }
    var pin by rememberSaveable { mutableStateOf("") }
    var code by remember { mutableStateOf("") }
    var notice by remember { mutableStateOf("") }
    var found by remember { mutableStateOf(emptyList<String>()) }
    var looking by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    fun pair(info: Pairing) {
        notice = ""
        code = ""
        studio.pairPc(info)
    }
    val scanner = rememberLauncherForActivityResult(ScanContract()) { result ->
        result.contents?.let { raw ->
            runCatching { Pairing.scan(raw) }.onSuccess(::pair)
                .onFailure { notice = "请扫描 VideoVoice 电脑版显示的配对二维码。" }
        }
    }
    Sheet("PC 计算", dismiss) {
        Column(Modifier.fillMaxWidth().imePadding().verticalScroll(rememberScrollState()),
            verticalArrangement = Arrangement.spacedBy(10.dp)) {
            val catalog = studio.pcCatalog
            if (catalog == null) {
                Text("电脑打开 VideoVoice → 局域网 → 开启连接。手机与电脑需连接同一局域网。",
                    color = Deep, lineHeight = 22.sp)
                Text("仅连接你信任的电脑。配对后自动切换到 PC 计算，朗读文字和选用的手机音色特征、原文将加密发送至该电脑。",
                    color = Muted, fontSize = 14.sp, lineHeight = 21.sp)
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Button({
                        runCatching {
                            scanner.launch(ScanOptions().setDesiredBarcodeFormats(ScanOptions.QR_CODE)
                                .setBeepEnabled(false).setPrompt("扫描电脑上的配对码"))
                        }.onFailure { notice = "摄像头不可用，请使用下方手动配对。" }
                    }, Modifier.weight(1f), shape = Small) { Text("扫码配对") }
                    OutlinedButton({
                        looking = true
                        scope.launch {
                            found = withContext(Dispatchers.IO) { runCatching { discoverPcs() }.getOrDefault(emptyList()) }
                            if (found.size == 1) host = found.first()
                            notice = if (found.isEmpty()) "没有发现电脑，可手动填写地址或扫码。" else "请选择电脑并填写校验码和配对码。"
                            looking = false
                        }
                    }, Modifier.weight(1f), shape = Small, enabled = !looking) {
                        Text(if (looking) "正在查找…" else "查找电脑")
                    }
                }
                found.forEach { address ->
                    TextButton({ host = address }) { Text(address + if (host == address) "   ✓" else "") }
                }
                OutlinedTextField(host, { host = it.trim().take(15) }, label = { Text("电脑 IP 地址") },
                    singleLine = true, modifier = Modifier.fillMaxWidth(), shape = Small)
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedTextField(pin, { pin = it.trim().take(8).uppercase() }, label = { Text("8 位校验码") },
                        singleLine = true, modifier = Modifier.weight(1f), shape = Small)
                    OutlinedTextField(code, { code = it.filter(Char::isDigit).take(6) },
                        label = { Text("6 位配对码") }, singleLine = true, modifier = Modifier.weight(1f),
                        shape = Small, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.NumberPassword))
                }
                Button({
                    runCatching { Pairing(host, pin.lowercase(), code) }.onSuccess(::pair)
                        .onFailure { notice = it.message ?: "请核对配对信息。" }
                }, Modifier.fillMaxWidth().heightIn(min = 48.dp), shape = Small,
                    enabled = host.isNotBlank() && pin.length == 8 && code.length == 6) { Text("配对并使用电脑") }
                if (notice.isNotBlank()) Text(notice, color = Deep)
            } else {
                Text("${studio.pcAddress}  ·  千问 ${catalog.device}", color = Deep, fontWeight = FontWeight.Bold)
                Text("仅列出电脑上已安装的模型。手机无需下载。生成后音频和字幕会自动保存到手机「作品」。",
                    color = Muted, fontSize = 14.sp, lineHeight = 21.sp)
                Row(verticalAlignment = Alignment.CenterVertically) {
                    TextButton(studio::refreshPc) { Text("刷新模型和音色") }
                    Spacer(Modifier.weight(1f))
                    TextButton(studio::disconnectPc) { Text("断开连接") }
                }
                if (!studio.usePc) {
                    Button({ studio.computeOnPc(true) }, Modifier.fillMaxWidth(), shape = Small) { Text("使用这台电脑") }
                }
                catalog.models.forEach { model ->
                    val chosen = studio.usePc && studio.selectedModel == model
                    Row(Modifier.fillMaxWidth().clip(Small).background(if (chosen) Deep else Base)
                        .clickable {
                            studio.computeOnPc(true)
                            studio.chooseModel(model)
                            dismiss()
                        }.padding(14.dp), verticalAlignment = Alignment.CenterVertically) {
                        Text(model.title, Modifier.weight(1f), color = if (chosen) Paper else Ink)
                        Text(if (chosen) "已选用" else "选用", color = if (chosen) Paper else Sea)
                    }
                }
            }
            if (studio.pcStatus.isNotBlank()) Text(studio.pcStatus, color = Deep, fontSize = 14.sp)
            Spacer(Modifier.height(12.dp))
        }
    }
}
