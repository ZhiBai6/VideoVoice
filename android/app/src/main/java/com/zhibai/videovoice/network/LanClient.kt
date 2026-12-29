package com.zhibai.videovoice.network

import com.zhibai.videovoice.domain.*
import com.zhibai.videovoice.storage.Reference
import org.json.JSONObject
import java.io.DataInputStream
import java.io.DataOutputStream
import java.io.IOException
import java.net.*
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.security.MessageDigest
import java.security.cert.CertificateException
import java.security.cert.X509Certificate
import java.util.concurrent.CancellationException
import javax.net.ssl.SSLContext
import javax.net.ssl.SSLSocket
import javax.net.ssl.X509TrustManager
import kotlin.math.roundToInt

private const val PORT = 42861
private val pinPattern = Regex("[0-9a-f]{64}")
private val codePattern = Regex("[0-9]{6}")

internal fun lanAddress(value: String): InetAddress {
    val pieces = value.split('.')
    require(pieces.size == 4 && pieces.all { it.toIntOrNull() in 0..255 && it.toInt().toString() == it }) {
        "请填写电脑显示的 IPv4 地址。"
    }
    return InetAddress.getByAddress(pieces.map { it.toInt().toByte() }.toByteArray()).also {
        require(it.isSiteLocalAddress) { "仅支持局域网内的电脑。" }
    }
}

internal data class Pairing(val host: String, val pin: String, val code: String) {
    init {
        lanAddress(host)
        require((pinPattern.matches(pin) || pin.matches(Regex("[0-9a-f]{8}"))) && codePattern.matches(code)) {
            "请检查 8 位校验码和 6 位配对码。"
        }
    }
    companion object {
        fun scan(value: String): Pairing {
            val parts = value.split('|')
            require(parts.size == 4 && parts[0] == "VV1" && pinPattern.matches(parts[2]))
            return Pairing(parts[1], parts[2], parts[3])
        }
    }
}

// Discover only by an explicit tap. No hostname resolution, scanning or Internet requests.
internal fun discoverPcs(): List<String> {
    val hosts = linkedSetOf<String>()
    DatagramSocket().use { socket ->
        socket.broadcast = true
        socket.soTimeout = 250
        val targets = mutableSetOf(InetAddress.getByAddress(ByteArray(4) { -1 }))
        NetworkInterface.getNetworkInterfaces()?.toList()?.forEach { net ->
            net.interfaceAddresses.mapNotNullTo(targets) { it.broadcast }
        }
        val hello = "VideoVoice/1 discover".toByteArray()
        targets.forEach { target ->
            runCatching { socket.send(DatagramPacket(hello, hello.size, target, PORT)) }
        }
        val end = System.nanoTime() + 1_600_000_000L
        while (System.nanoTime() < end && hosts.size < 12) {
            val answer = DatagramPacket(ByteArray(96), 96)
            try { socket.receive(answer) } catch (_: SocketTimeoutException) { continue }
            val address = answer.address.hostAddress ?: continue
            if (answer.address.isSiteLocalAddress && answer.port == PORT &&
                String(answer.data, 0, answer.length) == "VideoVoice/1 " + address) hosts.add(address)
        }
    }
    return hosts.toList()
}

internal data class PcCatalog(
    val models: List<Model>, val profiles: Map<Int, Pair<String, Profile>>, val device: String,
)

internal class LanClient(private val host: String, private var pin: String) {
    @Volatile private var pending: Socket? = null
    private var token = ""
    private lateinit var catalog: PcCatalog
    val address get() = host

    fun cancel() { runCatching { pending?.close() } }

    private fun connect(raw: Socket): SSLSocket {
        val trust = object : X509TrustManager {
            override fun getAcceptedIssuers() = emptyArray<X509Certificate>()
            override fun checkClientTrusted(chain: Array<out X509Certificate>?, authType: String?) {
                throw CertificateException()
            }
            override fun checkServerTrusted(chain: Array<out X509Certificate>?, authType: String?) {
                val cert = chain?.firstOrNull() ?: throw CertificateException()
                cert.checkValidity()
                val digest = MessageDigest.getInstance("SHA-256").digest(cert.encoded)
                    .joinToString("") { "%02x".format(it.toInt() and 255) }
                // Manual pairing requires the PC's displayed prefix. All subsequent
                // requests (including the recording) pin the complete fingerprint.
                if (!(pinPattern.matches(pin) && pin == digest ||
                     token.isEmpty() && pin.length == 8 && digest.startsWith(pin))) {
                    throw CertificateException("电脑校验码不匹配。")
                }
                pin = digest
            }
        }
        val tls = SSLContext.getInstance("TLS").apply { init(null, arrayOf(trust), null) }
        val socket = tls.socketFactory.createSocket(raw, host, PORT, true) as SSLSocket
        socket.enabledProtocols = socket.supportedProtocols.filter { it == "TLSv1.2" || it == "TLSv1.3" }.toTypedArray()
        socket.startHandshake()
        return socket
    }

    private fun request(
        meta: JSONObject, payload: ByteArray = byteArrayOf(), maximum: Int = 0, active: () -> Unit = {},
    ): Pair<JSONObject, ByteArray> {
        val bytes = meta.put("version", 1).put("token", token).put("size", payload.size).toString().toByteArray()
        try {
            Socket().use { raw ->
                pending = raw
                active()
                raw.connect(InetSocketAddress(lanAddress(host), PORT), 5000)
                raw.soTimeout = 8000
                connect(raw).use { socket ->
                    active()
                    val output = DataOutputStream(socket.outputStream)
                    output.writeInt(bytes.size)
                    output.write(bytes)
                    output.write(payload)
                    output.flush()
                    socket.soTimeout = if (maximum > 0) 630000 else 10000
                    val input = DataInputStream(socket.inputStream)
                    val length = input.readInt()
                    require(length in 1..131072)
                    socket.soTimeout = 15000
                    val result = JSONObject(String(ByteArray(length).also { input.readFully(it) }, Charsets.UTF_8))
                    if (result.has("error")) error(result.getString("error").take(120))
                    val count = result.getInt("size")
                    require(count in 0..maximum && count % 4 == 0)
                    if (maximum > 0) require(count > 0 && result.getInt("rate") == RATE)
                    val body = ByteArray(count)
                    var pos = 0
                    while (pos < count) {
                        active()
                        val step = minOf(65536, count-pos)
                        input.readFully(body, pos, step)
                        pos += step
                    }
                    return result to body
                }
            }
        } catch (e: CancellationException) {
            throw e
        } catch (e: javax.net.ssl.SSLHandshakeException) {
            active()
            error("电脑身份校验失败，请核对校验码、系统时间或重新扫码。")
        } catch (e: IOException) {
            active()
            error("无法连接电脑，请检查局域网、电脑端开关和防火墙，必要时重新配对。")
        } finally { pending = null }
    }

    private fun parse(meta: JSONObject): PcCatalog {
        val models = meta.getJSONArray("models").let { items ->
            (0 until items.length()).mapNotNull { Model.byKey(items.getString(it)) }.distinct()
        }
        val voices = mutableMapOf<Int, Pair<String, Profile>>()
        val list = meta.getJSONArray("voices")
        for (i in 0 until list.length()) {
            val obj = list.getJSONObject(i)
            val model = requireNotNull(Model.byKey(obj.getString("model")))
            val key = obj.getString("key")
            require(model in models && model.isClone && key.matches(Regex("vv(17)?-[0-9a-f]{64}")))
            // Disjoint from phone IDs. Never resolve a deleted PC voice to a local profile.
            val id = 1_100_000_000 + key.takeLast(7).toInt(16)
            require(id !in voices) { "电脑音色编号冲突，请调整共享音色。" }
            voices[id] = key to Profile(id, "PC · " + obj.getString("name").take(32), false, model)
        }
        val device = if (meta.optString("device") == "vulkan") "Vulkan" else "CPU"
        return PcCatalog(models, voices, device).also { catalog = it }
    }

    fun pair(code: String): PcCatalog {
        require(token.isEmpty() && codePattern.matches(code))
        val result = request(JSONObject().put("op","pair").put("code",code)).first
        token = result.getString("token").also { require(pinPattern.matches(it)) }
        return parse(result)
    }

    fun refresh() = parse(request(JSONObject().put("op","catalog")).first)
    fun leave() { runCatching { request(JSONObject().put("op","leave")) } }

    fun extract(model: Model, audio: FloatArray, withText: Boolean, active: () -> Unit): ByteArray {
        require(model.isClone && audio.size in 3*RATE..30*RATE)
        val payload = ByteBuffer.allocate(audio.size*4).order(ByteOrder.LITTLE_ENDIAN)
        payload.asFloatBuffer().put(audio)
        val meta = JSONObject().put("op","extract").put("model",model.key).put("withText",withText)
        return request(meta, payload.array(), model.voiceDim*4 + 375*64, active).second
    }

    fun speech(model: Model, load: (Int) -> Reference, active: () -> Unit) = Speech { text, speaker, speed ->
        val meta = JSONObject().put("op","speak").put("model",model.key).put("speaker",speaker)
            .put("speed",(speed*100).roundToInt()).put("text",text)
        var body = byteArrayOf()
        if (model.isClone) {
            val remote = catalog.profiles[speaker]
            if (remote != null) {
                require(remote.second.model == model)
                meta.put("profile",remote.first)
            } else {
                val ref = load(speaker)
                require(ref.profile.model == model)
                meta.put("transcript",ref.text)
                body = ref.features
            }
        }
        val audio = request(meta, body, RATE*140*4, active).second
        val floats = ByteBuffer.wrap(audio).order(ByteOrder.LITTLE_ENDIAN).asFloatBuffer()
        FloatArray(floats.remaining()).also {
            floats.get(it)
            require(it.all { sample -> sample.isFinite() }) { "电脑返回的语音数据无效。" }
        }
    }
}
