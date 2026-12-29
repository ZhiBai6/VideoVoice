package com.zhibai.videovoice

import android.app.Application
import android.content.Context
import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioTrack
import android.net.Uri
import androidx.compose.runtime.*
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.zhibai.videovoice.audio.OfflineVoice
import com.zhibai.videovoice.audio.Player
import com.zhibai.videovoice.audio.readReference
import com.zhibai.videovoice.audio.recordReference
import com.zhibai.videovoice.domain.*
import com.zhibai.videovoice.models.*
import com.zhibai.videovoice.network.DownloadRoute
import com.zhibai.videovoice.network.Progress
import com.zhibai.videovoice.network.LanClient
import com.zhibai.videovoice.network.Pairing
import com.zhibai.videovoice.network.PcCatalog
import com.zhibai.videovoice.updates.*
import com.zhibai.videovoice.storage.Format
import com.zhibai.videovoice.storage.Profiles
import com.zhibai.videovoice.storage.MAX_TRANSCRIPT
import com.zhibai.videovoice.storage.StudioStore
import com.zhibai.videovoice.storage.Take
import kotlinx.coroutines.*
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.flow.receiveAsFlow
import java.io.File
import java.io.IOException
import java.util.concurrent.Executors

data class Work(val message: String, val fraction: Float? = null, val cancellable: Boolean = false)
data class Export(val take: Take, val format: Format, val share: Boolean)

class StudioViewModel(app: Application) : AndroidViewModel(app) {
    private val voices = Profiles(File(app.noBackupFilesDir, "profiles"))
    private val engine = OfflineVoice(voices)
    private val library = ModelLibrary(File(app.noBackupFilesDir, "models"))
    private val store = StudioStore(app)
    private val apkStore = ApkStore(app)
    private val preferences = app.getSharedPreferences("downloads", Context.MODE_PRIVATE)
    var route by mutableStateOf(DownloadRoute.entries.firstOrNull {
        it.name == preferences.getString("model-route", null)
    } ?: DownloadRoute.AUTO)
        private set
    var appRelease by mutableStateOf<AndroidRelease?>(null)
        private set
    var appStatus by mutableStateOf("")
        private set
    var apkReady by mutableStateOf(false)
        private set
    private val executor = Executors.newSingleThreadExecutor()
    private val worker = executor.asCoroutineDispatcher()
    private var task: Job? = null
    private var autosave: Job? = null
    private val notifications = Channel<String>(Channel.BUFFERED)
    val messages = notifications.receiveAsFlow()
    val player = Player(app, viewModelScope) { notifyUser("暂时无法播放，请检查手机音频输出。") }
    var script by mutableStateOf(Script())
        private set
    var inventory by mutableStateOf(Inventory())
        private set
    var modelStatus by mutableStateOf("")
        private set
    private var pc: LanClient? = null
    private var pairing: LanClient? = null
    internal var pcCatalog by mutableStateOf<PcCatalog?>(null)
        private set
    var usePc by mutableStateOf(false)
        private set
    var pcStatus by mutableStateOf("")
        private set
    val pcAddress get() = pc?.address
    fun ready(model: Model) = if (usePc) pcCatalog?.models?.contains(model) == true else model in inventory.installed
    val selectedModel get() = script.settings.model?.takeIf(::ready)
    private var localProfiles by mutableStateOf<List<Profile>>(emptyList())
    val profiles get() = if (usePc) localProfiles + pcCatalog?.profiles.orEmpty().values.map { it.second } else localProfiles
    fun onComputer(id: Int) = pcCatalog?.profiles?.containsKey(id) == true
    fun profilesFor(model: Model) = profiles.filter { it.model == model }
    var reference by mutableStateOf<FloatArray?>(null)
        private set
    var voiceStatus by mutableStateOf("")
        private set
    var recordedMs by mutableIntStateOf(0)
        private set
    var recording by mutableStateOf(false)
        private set
    var listening by mutableStateOf(false)
        private set
    private var monitor: Job? = null
    private var microphone: Job? = null
    @Volatile private var finishRecording = false
    var history by mutableStateOf<List<Take>>(emptyList())
        private set
    var current by mutableStateOf<Take?>(null)
        private set
    var preview by mutableStateOf<Take?>(null)
        private set
    var work by mutableStateOf<Work?>(null)
        private set
    var export by mutableStateOf<Export?>(null)
        private set
    var imported by mutableStateOf<String?>(null)
        private set
    var visible = false
    private var loaded = false

    init {
        runTask(Work("正在打开工作室")) {
            val (draft, takes) = withContext(worker) { store.load() }
            inventory = withContext(worker) {
                // Version 1.0 copied its bundled dictionary here. All 1.1 models live in separate slots.
                File(app.noBackupFilesDir, "kokoro-259c9c8b").deleteRecursively()
                library.open()
            }
            script = draft
            localProfiles = withContext(worker) { voices.list() }
            history = takes
            select(takes.firstOrNull { it.script == draft })
            loaded = true
        }
    }

    fun notifyUser(message: String) {
        notifications.trySend(message)
    }

    private fun runTask(initial: Work, block: suspend CoroutineScope.() -> Unit) {
        if (work != null) return
        work = initial
        task = viewModelScope.launch {
            try {
                block()
            } catch (e: CancellationException) {
                throw e
            } catch (_: IOException) {
                notifyUser("文件读写失败，请检查存储空间和文件权限。")
            } catch (_: LinkageError) {
                notifyUser("本机无法加载离线引擎，请使用兼容的 64 位安装包。")
            } catch (_: OutOfMemoryError) {
                notifyUser("可用内存不足，请关闭其他应用后重试。")
            } catch (e: Exception) {
                val reason = e.message?.takeIf { it.any { c -> c in '一'..'鿿' } }
                notifyUser(reason ?: "操作失败，请检查文件或缩短文案后重试。")
            } finally {
                work = null
                if (!visible && !executor.isShutdown) executor.execute { engine.close() }
            }
        }
    }

    fun cancel() {
        if (work?.cancellable == true) {
            work = Work("正在取消，请稍候")
            task?.cancel()
            pairing?.cancel()
            pc?.cancel()
            engine.cancel()
        }
    }

    private fun scheduleSave(delayMs: Long) {
        if (!loaded) return
        autosave?.cancel()
        val snapshot = script
        autosave = viewModelScope.launch {
            delay(delayMs)
            try {
                withContext(worker) { store.save(snapshot) }
            } catch (_: IOException) {
                notifyUser("草稿未保存，请检查可用空间。")
            }
        }
    }

    fun onBackground() {
        visible = false
        player.pause()
        stopReference()
        if (recording) {
            microphone?.cancel()
            voiceStatus = "录音已停止。请在应用前台重新录制。"
        }
        scheduleSave(0)
        if (work == null) executor.execute { engine.close() }
    }

    private fun select(take: Take?) {
        preview = null
        current = take
        if (take == null) player.clear() else player.load(take.file(Format.WAV), false)
    }

    private fun edit(updated: Script) {
        if (work != null || script == updated) return
        if (updated.settings.model != script.settings.model) executor.execute { engine.close() }
        script = updated
        if (current != null || preview != null) select(null)
        scheduleSave(400)
    }

    fun changeText(text: String) {
        if (text.length > MAX_TEXT) {
            notifyUser("最多 $MAX_TEXT 字，请分段配音。")
            return
        }
        edit(script.copy(text = text, lines = revise(script.lines, text)))
    }

    fun changeSettings(settings: Settings) = edit(script.copy(settings = settings))

    fun chooseModel(model: Model) {
        if (!ready(model) || work != null) return
        changeSettings(script.settings.copy(model = model))
        scheduleSave(0)
        modelStatus = ""
    }

    fun computeOnPc(enabled: Boolean) {
        if (work != null || (enabled && pc == null)) return
        usePc = enabled
        preview = null
        player.clear()
        current?.let { player.load(it.file(Format.WAV), false) }
        if (enabled) executor.execute { engine.close() }
    }

    internal fun pairPc(info: Pairing) = pcAction("正在与电脑配对") {
        val client = LanClient(info.host, info.pin)
        pairing = client
        val catalog = withContext(Dispatchers.IO) { client.pair(info.code) }
        pc = client
        pcCatalog = catalog
        usePc = true
        withContext(worker) { engine.close() }
    }

    fun refreshPc() = pcAction("正在读取电脑模型") {
        val client = checkNotNull(pc)
        pcCatalog = withContext(Dispatchers.IO) { client.refresh() }
    }

    private fun pcAction(title: String, action: suspend () -> Unit) = runTask(Work(title, cancellable = true)) {
        pcStatus = ""
        try {
            action()
            pcStatus = if (pcCatalog?.models.isNullOrEmpty()) "电脑上尚无模型，请安装后刷新。" else "已读取电脑模型和共享音色。"
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            pcStatus = e.message?.takeIf { it.any { c -> c in '一'..'鿿' } } ?: "无法连接电脑，请重新配对。"
        } finally {
            pairing = null
        }
    }

    fun disconnectPc() {
        if (work != null) return
        val old = pc
        usePc = false
        pcCatalog = null
        pc = null
        pcStatus = ""
        if (old != null) viewModelScope.launch(Dispatchers.IO) { old.leave() }
    }

    fun chooseRoute(value: DownloadRoute) {
        if (work != null) return
        route = value
        preferences.edit().putString("model-route", value.name).apply()
        modelStatus = ""
    }

    private suspend fun <T> withProgress(
        cancellable: Boolean, operation: (Progress) -> T,
    ): T = withContext(worker) {
        val running = coroutineContext.job
        var last = ""
        var updated = 0L
        operation { stage, done, total ->
            running.ensureActive()
            val now = android.os.SystemClock.elapsedRealtime()
            if (stage != last || now - updated >= 180) {
                last = stage
                updated = now
                val fraction = if (total > 0) done.toFloat() / total else null
                val message = if (fraction == null) stage else "$stage  ${(100 * fraction).toInt()}%"
                viewModelScope.launch {
                    if (running.isActive) work = Work(message, fraction, cancellable)
                }
            }
        }
    }

    private fun appAction(
        title: String, cancellable: Boolean = true, action: suspend () -> Unit,
    ) = runTask(Work(title, cancellable = cancellable)) {
        appStatus = ""
        try {
            action()
        } catch (e: CancellationException) {
            appStatus = "已取消，当前应用版本不变。"
            throw e
        } catch (e: Exception) {
            appStatus = e.message?.takeIf { message -> message.any { it in '一'..'鿿' } }
                ?: "操作失败，请检查网络和可用空间后重试。"
        }
    }

    fun checkAppUpdates() = appAction("正在检查应用更新") {
        appRelease = null
        apkReady = false
        val release = withProgress(true, ::checkAndroidRelease)
        appStatus = when {
            isNewerVersion(release.version, BuildConfig.VERSION_NAME) -> {
                appRelease = release
                "发现安卓新版 ${release.version} · ${sizeText(release.bytes)}"
            }
            release.version == BuildConfig.VERSION_NAME -> "已是最新安卓版本。"
            else -> "当前版本高于公开发布的 ${release.version}，无需更新。"
        }
    }

    fun downloadAppUpdate() {
        val release = appRelease ?: return
        appAction("正在准备安装包") {
            withProgress(true) { apkStore.download(release, it) }
            apkReady = true
            appStatus = "${release.version} 已下载并通过签名验证。保存后请从文件管理器打开 APK。"
        }
    }

    fun saveAppUpdate(destination: Uri) {
        val release = appRelease ?: return
        if (!apkReady) return
        appAction("正在保存安装包", false) {
            apkReady = false
            withContext(worker) { apkStore.save(release, destination) }
            appRelease = null
            appStatus = "已保存 ${release.fileName}，请打开文件确认安装。"
        }
    }

    private fun manage(
        title: String, cancellable: Boolean = true, operation: (Progress) -> String,
    ) = runTask(Work(title, cancellable = cancellable)) {
        modelStatus = ""
        player.pause()
        try {
            modelStatus = withProgress(cancellable, operation)
        } catch (e: CancellationException) {
            modelStatus = "已取消。未完成的下载可继续，已安装的模型不变。"
            throw e
        } catch (_: java.net.UnknownHostException) {
            modelStatus = "无法连接模型源，请检查网络或从本地导入模型。"
        } catch (_: IOException) {
            modelStatus = "无法读取模型数据。请检查网络或文件、存储空间，再重试或从本地导入。"
        } catch (_: OutOfMemoryError) {
            modelStatus = "内存不足，请关闭其他应用或使用量化版。"
        } catch (e: Exception) {
            modelStatus = e.message?.takeIf { it.any { c -> c in '一'..'鿿' } }
                ?: "模型安装失败，请检查模型包或重试。"
        } finally {
            // Returning directly from the worker into a cancelled job drops the refreshed state.
            withContext(NonCancellable) {
                inventory = withContext(worker) { library.inventory() }
            }
        }
    }

    fun checkUpdates() = manage("正在检查模型更新") { progress ->
        val (found, mirror) = ModelSource().check(progress)
        progress("正在记录版本信息", 0, 0)
        library.recordCheck(found.values)
        val state = library.inventory()
        val count = state.installed.keys.count(state::hasUpdate)
        val note = when {
            found.size != Model.entries.size -> "已检查 ${found.size} 个模型，其余版本信息暂时不可用。"
            mirror -> "部分原站不可用，已按本版校验值核对镜像。"
            else -> ""
        }
        note + when {
            count > 0 -> "有 $count 个模型可更新，请按需选择。"
            note.isNotEmpty() -> "仍可使用已安装的模型或下载已知版本。"
            state.installed.isEmpty() -> "已获取最新模型列表，尚未下载模型。"
            else -> "已安装的模型均为最新版本。"
        }
    }

    fun downloadModel(release: Release) {
        val update = release.model in inventory.installed
        val source = route
        manage(if (update) "正在准备更新" else "正在准备下载") { progress ->
            library.download(release, source, progress, engine::probe)
            "${release.model.title} 已${if (update) "更新" else "安装"}，可断网使用。"
        }
    }

    fun importModels(uris: List<Uri>) = manage("正在读取模型包") { progress ->
        require(uris.size in 1..8) { "一次最多选择 8 个模型文件。" }
        val resolver = getApplication<Application>().contentResolver
        val results = uris.distinct().map { uri ->
            require(uri.scheme == "content") { "请通过系统文件选择器打开模型包。" }
            val file = resolver.openAssetFileDescriptor(uri, "r") ?: error("无法打开模型包。")
            file.use {
                val length = it.length
                it.createInputStream().use { stream ->
                    library.importPackage(stream, length, progress, engine::probe)
                }
            }
        }
        results.filter { it.contains("已导入") }.joinToString(" ").ifEmpty { results.last() }
    }

    fun removeModel(model: Model) = manage("正在移除模型", false) {
        engine.close()
        library.remove(model)
        "${model.title} 已移除，已生成的作品仍可播放和导出。"
    }

    fun clearDownload(model: Model) = manage("正在清理下载", false) {
        library.clearDownload(model)
        "已清除未完成的下载。"
    }

    fun discardReference() {
        stopReference()
        microphone?.cancel()
        reference = null
        voiceStatus = ""
        recordedMs = 0
    }

    fun voiceNotice(message: String) { voiceStatus = message }

    fun stopReference() {
        monitor?.cancel()
        listening = false
    }

    fun playReference() {
        if (listening) return stopReference()
        val samples = reference ?: return
        player.pause()
        listening = true
        monitor = viewModelScope.launch {
            try {
                withContext(Dispatchers.IO) {
                    val track = AudioTrack.Builder()
                        .setAudioAttributes(AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA)
                            .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build())
                        .setAudioFormat(AudioFormat.Builder().setSampleRate(RATE)
                            .setChannelMask(AudioFormat.CHANNEL_OUT_MONO).setEncoding(AudioFormat.ENCODING_PCM_FLOAT).build())
                        .setTransferMode(AudioTrack.MODE_STATIC).setBufferSizeInBytes(samples.size * 4).build()
                    try {
                        check(track.write(samples, 0, samples.size, AudioTrack.WRITE_BLOCKING) == samples.size)
                        ensureActive()
                        track.play()
                        delay(samples.size * 1000L / RATE + 100)
                    } finally {
                        track.release()
                    }
                }
            } catch (e: CancellationException) {
                throw e
            } catch (_: Exception) {
                voiceStatus = "回听失败，请检查手机音频输出。"
            } finally {
                if (coroutineContext.job == monitor) listening = false
            }
        }
    }

    fun record() {
        if (work != null || recording || !visible) return
        player.pause()
        voiceStatus = ""
        finishRecording = false
        recordedMs = 0
        recording = true
        microphone = viewModelScope.launch {
            try {
                reference = withContext(Dispatchers.IO) {
                    val running = coroutineContext.job
                    recordReference(getApplication(), { finishRecording }, { running.ensureActive() }) { ms ->
                        viewModelScope.launch { if (running.isActive) recordedMs = ms }
                    }
                }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                voiceStatus = e.message?.takeIf { it.any { c -> c in '一'..'鿿' } } ?: "无法录音，请检查权限或导入音频。"
            } finally {
                recording = false
            }
        }
    }

    fun finishRecording() { finishRecording = true }

    private fun voiceWork(title: String, block: suspend () -> Unit) = runTask(Work(title, cancellable = true)) {
        voiceStatus = ""
        player.pause()
        try {
            block()
        } catch (e: CancellationException) {
            throw e
        } catch (_: OutOfMemoryError) {
            voiceStatus = "可用内存不足，请关闭其他应用后重试。"
        } catch (e: Exception) {
            voiceStatus = e.message?.takeIf { it.any { c -> c in '一'..'鿿' } } ?: "处理失败，请检查录音格式和可用空间。"
        }
    }

    fun importRecording(uri: Uri) = voiceWork("正在读取录音") {
        reference = withContext(Dispatchers.IO) { readReference(getApplication(), uri) { ensureActive() } }
    }

    fun createVoice(model: Model, name: String, transcript: String, authorized: Boolean) =
        voiceWork("正在提取个人音色") {
            require(authorized) { "请确认已获得录音使用授权。" }
            val pcm = checkNotNull(reference) { "请先录音或导入录音。" }
            require(model.isClone)
            check(ready(model)) { "请先安装${model.title}模型。" }
            val remote = if (usePc) checkNotNull(pc) else null
            val words = transcript.trim()
            require(words.isBlank() || (words.length <= MAX_TRANSCRIPT && canSpeak(words))) { "请检查录音原文。" }
            require(profilesFor(model).none { it.name == name.trim() }) { "已有同名音色，请换一个名字。" }
            val features = withContext(worker) {
                if (remote != null) {
                    val job = coroutineContext.job
                    remote.extract(model, pcm, words.isNotEmpty()) { job.ensureActive() }
                } else {
                    engine.prepare(model, library.filesFor(inventory.installed.getValue(model)))
                    ensureActive()
                    engine.extract(pcm, words.isNotEmpty())
                }
            }
            work = Work("正在保存个人音色")
            val profile = withContext(worker) { voices.save(name, words, features, model) }
            localProfiles = listOf(profile) + localProfiles
            script = script.copy(settings = script.settings.copy(model = model).choose(profile.id))
            select(null)
            scheduleSave(0)
            discardReference()
            notifyUser("已选用 ${profile.name}，可以试听和配音。")
        }

    fun removeVoice(profile: Profile) = runTask(Work("正在删除音色")) {
        withContext(worker) {
            engine.close()
            voices.remove(profile)
        }
        localProfiles = localProfiles - profile
        voiceStatus = "该音色已删除，已生成的作品仍可播放。"
    }

    fun changeLine(index: Int, line: Line) {
        val lines = script.lines.toMutableList()
        if (lines.getOrNull(index)?.text != line.text) return
        lines[index] = line
        edit(script.copy(lines = lines))
    }

    fun replaceText(text: String) {
        edit(Script(text, splitText(text).map { Line(it) }, script.settings))
        imported = null
    }

    fun read(uri: Uri) = runTask(Work("正在读取文案")) {
        imported = withContext(Dispatchers.IO) { store.readDocument(uri) }
    }

    fun dismissImport() { imported = null }

    fun generate(sample: Line? = null) {
        val project = if (sample == null) script else script.copy(lines = listOf(sample))
        val model = selectedModel
        val remote = if (usePc) checkNotNull(pc) else null
        if (model == null) {
            notifyUser(if (usePc) "请先选择电脑模型。" else "请先安装并选择模型。")
            return
        }
        if (model.isClone) {
            val available = profilesFor(model).map { it.id }.toSet()
            val missing = project.lines.indexOfFirst { line ->
                (line.assigned(model) ?: project.settings.selected) !in available
            }
            if (missing >= 0) {
                notifyUser("请为第 ${missing + 1} 句重新选择个人音色。")
                return
            }
        }
        val previewOnly = sample != null
        if (project.lines.isEmpty()) {
            notifyUser("请先输入一段中英文文案。")
            return
        }
        runTask(Work(if (remote == null) "正在准备离线音色" else "正在连接电脑", cancellable = true)) {
            player.clear()
            preview = null
            try {
                val take = withContext(worker) {
                    val job = coroutineContext.job
                    val speech = if (remote != null) remote.speech(model, voices::load) { job.ensureActive() }
                    else engine.apply { prepare(model, library.filesFor(inventory.installed.getValue(model))) }
                    job.ensureActive()
                    store.generate(project, speech, previewOnly, { job.ensureActive() }) { index, total ->
                        viewModelScope.launch {
                            if (job.isActive) {
                                val message = if (remote != null) "电脑配音 · 自动接收  ${index + 1} / $total"
                                    else if (previewOnly) "正在生成试听" else "正在配音  ${index + 1} / $total"
                                work = Work(message, index.toFloat() / total, true)
                            }
                        }
                    }
                }
                if (previewOnly) preview = take else {
                    current = take
                    history = listOf(take) + history
                    if (remote != null) notifyUser("配音和字幕已自动保存到手机作品。")
                    scheduleSave(0)
                }
                player.load(take.file(Format.WAV), autoplay = visible)
            } catch (e: Throwable) {
                select(current)
                throw e
            }
        }
    }

    fun dismissPreview() = select(current)

    fun open(take: Take) {
        if (take.script.settings.model != script.settings.model) executor.execute { engine.close() }
        script = take.script
        select(take)
        scheduleSave(0)
    }

    fun delete(take: Take) = runTask(Work("正在删除作品")) {
        if (current == take) select(null)
        withContext(worker) { store.remove(take) }
        history = history - take
    }

    fun prepareExport(format: Format, share: Boolean) {
        val take = current ?: return
        player.pause()
        runTask(Work("正在准备 ${format.ext.uppercase()} 文件", cancellable = true)) {
            withContext(worker) {
                store.prepareFile(take, format) { ensureActive() }
            }
            export = Export(take, format, share)
        }
    }

    fun exportLaunched() { export = null }

    fun saveDocument(id: String, format: Format, destination: Uri) = runTask(Work("正在保存文件")) {
        val take = history.firstOrNull { it.id == id } ?: error("未找到对应作品，请重新导出。")
        withContext(Dispatchers.IO) { store.writeDocument(take.file(format), destination) }
        notifyUser("已保存 ${format.ext.uppercase()} 文件")
    }

    override fun onCleared() {
        player.clear()
        pairing?.cancel()
        pc?.cancel()
        pc?.let { client -> executor.execute { client.leave() } }
        engine.cancel()
        reference = null
        val snapshot = script
        executor.execute {
            engine.close()
            if (loaded) runCatching { store.save(snapshot) }
        }
        worker.close()
    }
}
