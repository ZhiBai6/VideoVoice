package com.zhibai.videovoice.audio

import android.content.Context
import android.media.AudioAttributes
import android.media.AudioFocusRequest
import android.media.AudioManager
import android.media.MediaPlayer
import androidx.compose.runtime.*
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import java.io.File

class Player(context: Context, private val scope: CoroutineScope, private val error: () -> Unit) {
    private val manager = context.getSystemService(AudioManager::class.java)
    private val attributes = AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA)
        .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build()
    private val focus = AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN_TRANSIENT)
        .setAudioAttributes(attributes)
        .setOnAudioFocusChangeListener { if (it < 0) pause() }.build()

    private var media: MediaPlayer? = null
    private var tick: Job? = null
    private var ready = false
    private var playWhenReady = false
    var position by mutableIntStateOf(0)
        private set
    var playing by mutableStateOf(false)
        private set

    fun load(file: File, autoplay: Boolean) {
        clear()
        playWhenReady = autoplay
        runCatching {
            val player = MediaPlayer()
            media = player
            player.setAudioAttributes(attributes)
            player.setDataSource(file.absolutePath)
            player.setOnPreparedListener {
                if (media === it) {
                    ready = true
                    if (playWhenReady) start()
                }
            }
            player.setOnCompletionListener {
                if (media === it) {
                    pause()
                    seek(0)
                }
            }
            player.setOnErrorListener { mp, _, _ ->
                if (media === mp) failed()
                true
            }
            player.prepareAsync()
        }.onFailure { failed() }
    }

    fun toggle() {
        if (playing) pause() else if (ready) start() else playWhenReady = !playWhenReady
    }

    private fun start() {
        val active = media ?: return
        if (manager.requestAudioFocus(focus) != AudioManager.AUDIOFOCUS_REQUEST_GRANTED) {
            error()
            return
        }
        runCatching {
            active.start()
            playing = true
            tick?.cancel()
            tick = scope.launch {
                while (playing) {
                    position = active.currentPosition
                    delay(80)
                }
            }
        }.onFailure { failed() }
    }

    fun seek(ms: Int) {
        if (!ready) return
        media?.seekTo(ms.toLong(), MediaPlayer.SEEK_CLOSEST)
        position = ms
    }

    fun pause() {
        playWhenReady = false
        tick?.cancel()
        if (playing) runCatching { media?.pause() }
        playing = false
        manager.abandonAudioFocusRequest(focus)
    }

    fun clear() {
        pause()
        ready = false
        media?.release()
        media = null
        position = 0
    }

    private fun failed() {
        clear()
        error()
    }
}
