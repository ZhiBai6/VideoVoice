package com.zhibai.videovoice.storage

import com.zhibai.videovoice.domain.Profile
import com.zhibai.videovoice.domain.canSpeak
import java.io.DataInputStream
import java.io.DataOutputStream
import java.io.File
import java.security.SecureRandom

data class Reference(val profile: Profile, val text: String, val features: ByteArray)
const val MAX_TRANSCRIPT = 240

/** No reference waveform is persisted. Each private file contains one embedding and optional ICL codes. */
class Profiles(private val root: File) {
    private fun file(id: Int) = File(root, "$id.voice")
    private val random = SecureRandom()

    fun list(): List<Profile> {
        root.listFiles().orEmpty().filter { it.name.endsWith(".part") }.forEach { it.delete() }
        return root.listFiles().orEmpty().filter { it.extension == "voice" }
            .sortedByDescending { it.lastModified() }.mapNotNull { entry ->
                runCatching { load(entry.nameWithoutExtension.toInt()).profile }.getOrNull()
            }
    }

    private fun validate(text: String, size: Int) {
        require(text.isEmpty() || (text.length <= MAX_TRANSCRIPT && '\u0000' !in text && canSpeak(text))) {
            "请填写与录音一致的文字，或留空。"
        }
        val extra = size - 4096
        require(if (text.isEmpty()) extra == 0 else extra in 64..375 * 64 && extra % 64 == 0) {
            "音色信息不完整，请重新创建。"
        }
    }

    fun save(name: String, text: String, features: ByteArray): Profile {
        val clean = name.trim()
        require(clean.length in 1..24 && clean.none { it.isISOControl() }) { "请为音色填写 1–24 个字符的名字。" }
        validate(text, features.size)
        require(list().none { it.name == clean }) { "已有同名音色，请换一个名字。" }
        check(root.isDirectory || root.mkdirs()) { "无法创建个人音色目录。" }
        var id: Int
        do { id = random.nextInt(1_000_000_000) + 1000 } while (file(id).exists())
        val pending = File(root, "$id.part")
        try {
            DataOutputStream(pending.outputStream().buffered()).use {
                it.writeInt(1)
                it.writeUTF(clean)
                it.writeUTF(text)
                it.writeInt(features.size)
                it.write(features)
            }
            check(pending.renameTo(file(id))) { "保存音色失败，请检查存储空间。" }
        } finally {
            pending.delete()
        }
        return Profile(id, clean, text.isNotEmpty())
    }

    fun load(id: Int): Reference {
        val source = file(id)
        require(id >= 1000 && source.length() in 4096..35000) { "未找到个人音色，请重新选择。" }
        return DataInputStream(source.inputStream().buffered()).use {
            require(it.readInt() == 1)
            val name = it.readUTF()
            val text = it.readUTF()
            val size = it.readInt()
            validate(text, size)
            val features = ByteArray(size)
            it.readFully(features)
            require(it.read() == -1)
            Reference(Profile(id, name, text.isNotEmpty()), text, features)
        }
    }

    fun remove(profile: Profile) {
        check(profile.id >= 1000 && file(profile.id).delete()) { "无法删除这个音色，请重试。" }
    }
}
