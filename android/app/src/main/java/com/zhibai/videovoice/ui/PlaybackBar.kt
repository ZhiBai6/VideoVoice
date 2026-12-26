package com.zhibai.videovoice.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectDragGestures
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.semantics.*
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.zhibai.videovoice.StudioViewModel
import com.zhibai.videovoice.audio.Player
import com.zhibai.videovoice.domain.AudioInfo
import kotlin.math.roundToInt
import kotlin.math.sqrt

@Composable
fun PlaybackBar(studio: StudioViewModel, start: (Boolean) -> Unit, export: () -> Unit) {
    val take = studio.preview ?: studio.current
    Surface(color = Paper, shadowElevation = 5.dp) {
        Column(Modifier.fillMaxWidth().navigationBarsPadding().padding(horizontal = 18.dp, vertical = 12.dp)) {
            if (take != null) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    val playing = studio.player.playing
                    Box(Modifier.size(48.dp).clip(CircleShape).background(Deep)
                        .clickable(role = Role.Button) { studio.player.toggle() },
                        contentAlignment = Alignment.Center) {
                        if (playing) Glyph(Symbol.PAUSE, "暂停", 21.dp, Paper)
                        else Glyph(Symbol.PLAY, "播放", 21.dp, Paper)
                    }
                    Column(Modifier.weight(1f).padding(start = 14.dp, end = 6.dp)) {
                        Waveform(take.info, studio.player)
                        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                            Text(if (studio.preview != null) "片段试听" else "已保存到作品",
                                color = Sea, fontSize = 12.sp)
                            Text("${time(studio.player.position)} / ${time(take.info.durationMs)}",
                                fontSize = 12.sp, color = Muted)
                        }
                    }
                    if (studio.preview != null) {
                        IconButton({ studio.dismissPreview() }) { Glyph(Symbol.CLOSE, "关闭试听", color = Muted) }
                    }
                }
                Spacer(Modifier.height(10.dp))
            }
            Row(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically) {
                val completed = studio.current != null && studio.preview == null
                Button(
                    { start(!completed) }, Modifier.heightIn(min = 52.dp), shape = Small,
                    colors = ButtonDefaults.buttonColors(containerColor = Mist, contentColor = Sea),
                    contentPadding = PaddingValues(horizontal = 16.dp, vertical = 8.dp)
                ) {
                    Glyph(if (completed) Symbol.RESET else Symbol.HEADSET)
                    Spacer(Modifier.width(7.dp))
                    Text(if (completed) "重新生成" else "试听首句", fontSize = 15.sp, fontWeight = FontWeight.SemiBold)
                }
                Button(
                    { if (completed) export() else start(false) },
                    Modifier.weight(1f).heightIn(min = 52.dp), shape = Small,
                    contentPadding = PaddingValues(horizontal = 10.dp, vertical = 8.dp)
                ) {
                    Glyph(if (completed) Symbol.EXPORT else Symbol.SOUND, size = 22.dp)
                    Spacer(Modifier.width(8.dp))
                    Text(if (completed) "导出作品" else "生成配音", fontSize = 17.sp, fontWeight = FontWeight.Bold)
                }
            }
        }
    }
}

@Composable
private fun Waveform(info: AudioInfo, player: Player) {
    val value = player.position.toFloat() / info.durationMs.coerceAtLeast(1)
    fun seek(fraction: Float) = player.seek((fraction.coerceIn(0f, 1f) * info.durationMs).roundToInt())
    Canvas(Modifier.fillMaxWidth().height(38.dp).semantics {
        contentDescription = "播放进度"
        progressBarRangeInfo = ProgressBarRangeInfo(value.coerceIn(0f, 1f), 0f..1f)
        setProgress { seek(it); true }
    }.pointerInput(info) { detectTapGestures { seek(it.x / size.width) } }
        .pointerInput(info) { detectDragGestures { change, _ ->
            change.consume()
            seek(change.position.x / size.width)
        } }
    ) {
        val count = (size.width / 4.dp.toPx()).toInt().coerceIn(1, info.peaks.size)
        val step = size.width / count
        repeat(count) { i ->
            val sample = info.peaks[i * info.peaks.size / count]
            val height = size.height * .44f * sqrt(sample / 255f).coerceAtLeast(.08f)
            val x = step * (i + .5f)
            drawLine(if (x <= value * size.width) Sea else androidx.compose.ui.graphics.Color(0xffA3C6BE),
                Offset(x, center.y - height), Offset(x, center.y + height), step * .58f, StrokeCap.Round)
        }
    }
}
