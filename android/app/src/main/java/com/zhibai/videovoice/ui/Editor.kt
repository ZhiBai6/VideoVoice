package com.zhibai.videovoice.ui

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.*
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.*
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.zhibai.videovoice.domain.*
import kotlin.math.*

const val EXAMPLE = "清晨，第一缕阳光落在窗台。推开窗，听见风吹过树梢的声音。新的一天，就从这里开始。"
const val AUDITION = "你好，欢迎使用离线配音。"

@Composable
fun Editor(
    script: Script, profiles: List<Profile>, byLine: Boolean, changeTab: (Boolean) -> Unit,
    changeText: (String) -> Unit, importFile: () -> Unit,
    clear: () -> Unit, editLine: (Int) -> Unit, playLine: (Line) -> Unit,
) {
    Column(Modifier.panel().padding(horizontal = 16.dp, vertical = 5.dp)) {
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            listOf("文案", "逐句调整").forEachIndexed { index, label ->
                val selected = (index == 1) == byLine
                Column(Modifier.clip(Small).selectableTab(selected) { changeTab(index == 1) }
                    .padding(top = 10.dp, bottom = 4.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                    Text(label, color = if (selected) Ink else Muted,
                        fontWeight = if (selected) FontWeight.Bold else FontWeight.Medium, fontSize = 17.sp)
                    Spacer(Modifier.padding(top = 7.dp).width(24.dp).height(3.dp)
                        .background(if (selected) Sea else Color.Transparent, CircleShape))
                }
                Spacer(Modifier.width(20.dp))
            }
            Spacer(Modifier.weight(1f))
            Tool("导入", Symbol.IMPORT, action = importFile)
        }
        HorizontalDivider(color = Outline)
        if (!byLine) {
            BasicTextField(
                value = script.text,
                onValueChange = changeText,
                modifier = Modifier.fillMaxWidth().heightIn(min = if (LocalCompact.current) 80.dp else 132.dp, max = 248.dp)
                    .testTag("editor").semantics { contentDescription = "配音文案" }
                    .padding(vertical = 12.dp),
                textStyle = TextStyle(color = Ink, fontSize = 17.sp, lineHeight = 27.sp),
                cursorBrush = SolidColor(Sea),
                decorationBox = { inner ->
                    Box {
                        if (script.text.isEmpty()) {
                            Text("输入或粘贴你的配音文案…", fontSize = 17.sp, lineHeight = 27.sp, color = Muted)
                        }
                        inner()
                    }
                }
            )
        } else if (script.lines.isEmpty()) {
            Box(Modifier.height(132.dp).fillMaxWidth(), contentAlignment = Alignment.Center) {
                Text("输入文案后，可逐句修改音色和读音", color = Muted, fontSize = 14.sp)
            }
        } else {
            LazyColumn(Modifier.heightIn(min = 132.dp, max = 320.dp)) {
                itemsIndexed(script.lines) { i, line ->
                    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                        Column(Modifier.weight(1f).clickable { editLine(i) }.padding(vertical = 10.dp)) {
                            Text("${i + 1}.  ${line.text}", fontSize = 16.sp, color = Ink)
                            val voice = if (script.settings.model == Model.MELO) "中英女声"
                                else line.assigned(script.settings.model)?.let { label(it, profiles) } ?: "跟随全局"
                            Text(if (line.reading.isEmpty()) voice else "$voice  ·  读作 ${line.reading}",
                                color = Sea, fontSize = 13.sp, maxLines = 2, overflow = TextOverflow.Ellipsis)
                        }
                        IconButton({ editLine(i) }) { Glyph(Symbol.EDIT, "编辑第 ${i+1} 句", color = Muted) }
                        IconButton({ playLine(line) }) { Glyph(Symbol.PLAY, "试听第 ${i+1} 句", color = Sea) }
                    }
                    HorizontalDivider(color = Base)
                }
            }
        }
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text("${script.text.length} 字   ·   ${script.lines.size} 句", color = Muted, fontSize = 13.sp)
            Spacer(Modifier.weight(1f))
            if (script.text.isEmpty()) Tool("填入示例", Symbol.FILE) { changeText(EXAMPLE) }
            else Tool("清空", Symbol.TRASH, Muted, clear)
        }
    }
}

private fun Modifier.selectableTab(chosen: Boolean, action: () -> Unit) =
    semantics { selected = chosen }.clickable(role = Role.Tab, onClick = action)

@Composable
fun VoiceCard(id: Int, model: Model, title: String, open: () -> Unit, preview: () -> Unit) {
    val single = model == Model.MELO
    val backdrop = Brush.linearGradient(listOf(Color(0xff103B40), Color(0xff075D57), Color(0xff0C806B)))
    Row(
        Modifier.fillMaxWidth().heightIn(min = if (LocalCompact.current) 86.dp else 108.dp).clip(Section).background(backdrop),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Box(Modifier.weight(1f).then(if (single) Modifier else
            Modifier.clickable(role = Role.Button, onClickLabel = "切换音色", onClick = open))) {
            Canvas(Modifier.matchParentSize()) {
                // A set of fine, tapered curves marks the selected voice.
                val w = size.width
                val h = size.height
                val start = maxOf(w * .45f, 125.dp.toPx()).coerceAtMost(w * .86f)
                val ink = Color(0xff8BF1CC)
                val brush = Brush.horizontalGradient(
                    0f to ink.copy(alpha = 0f), .32f to ink, .76f to ink, 1f to ink.copy(alpha = .2f),
                    startX = start, endX = w
                )
                repeat(23) { k ->
                    val path = Path()
                    val phase = k / 22f
                    for (i in 0..110) {
                        val t = i / 110f
                        val x = start + (w - start) * t
                        val a = sin(PI * t).toFloat()
                        val y = h * (.51f + .245f * a * sin(9f * t + phase * 2f + (id % 128) * .03f) +
                            (.5f - phase) * (.28f - .19f * a * cos(8f * t)))
                        if (i == 0) path.moveTo(x, y) else path.lineTo(x, y)
                    }
                    drawPath(path, brush, alpha = .16f + phase * .45f, style = Stroke(0.8.dp.toPx()))
                }
            }
            Column(Modifier.padding(horizontal = 19.dp, vertical = if (LocalCompact.current) 12.dp else 20.dp)) {
                val caption = when (model) {
                    Model.MELO -> "全局音色  ·  单音色"
                    Model.CLONE, Model.CLONE17 -> "个人音色  ·  ${if (id >= 1100000000) "电脑共享" else "本机保存"}"
                    Model.QWEN, Model.QWEN17 -> "全局音色  ·  9 种可选"
                    else -> "全局音色  ·  100 种可选"
                }
                Text(caption, color = Color(0xffB1E5D7), fontSize = 13.sp)
                Row(Modifier.padding(top = 6.dp), verticalAlignment = Alignment.CenterVertically) {
                    Text(title, Modifier.weight(1f, fill = false), color = Paper,
                        fontSize = if (title.length > 7) 19.sp else 24.sp, fontWeight = FontWeight.Bold,
                        maxLines = 1, overflow = TextOverflow.Ellipsis)
                    Spacer(Modifier.width(6.dp))
                    if (!single) Glyph(Symbol.NEXT, color = Paper, size = 18.dp)
                }
            }
        }
        Box(Modifier.padding(end = 18.dp).size(48.dp).clip(CircleShape).background(Paper)
            .clickable(role = Role.Button, onClick = preview), contentAlignment = Alignment.Center) {
            Glyph(Symbol.PLAY, "试听音色", 22.dp, Sea)
        }
    }
}

@Composable
fun Controls(settings: Settings, update: (Settings) -> Unit) {
    Column(Modifier.panel().padding(horizontal = 16.dp, vertical = if (LocalCompact.current) 3.dp else 8.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Heading("配音参数")
            Spacer(Modifier.weight(1f))
            Tool("重置", Symbol.RESET, Muted) { update(settings.copy(speed = 100, volume = 100, gap = 250)) }
        }
        Adjust("语速", speed(settings.speed), settings.speed, 65, 155, 5) { update(settings.copy(speed = it)) }
        Adjust("音量", "${settings.volume}%", settings.volume, 10, 160, 5) { update(settings.copy(volume = it)) }
        Adjust("句间隔", gap(settings.gap), settings.gap, 0, 2000, 50) { update(settings.copy(gap = it)) }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun Adjust(label: String, valueText: String, value: Int, low: Int, high: Int, step: Int, set: (Int) -> Unit) {
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        Text(label, Modifier.widthIn(min = 52.dp), fontSize = 15.sp, color = Ink)
        Slider(value.toFloat(), {
            set((low + ((it - low) / step).roundToInt() * step).coerceIn(low, high))
        }, Modifier.weight(1f).padding(horizontal = 8.dp).semantics {
            contentDescription = label
            stateDescription = valueText
        }, valueRange = low.toFloat()..high.toFloat(), steps = (high - low) / step - 1,
            thumb = {
                Box(Modifier.size(19.dp).background(Paper, CircleShape).border(2.5.dp, Sea, CircleShape))
            },
            track = {
                Box(Modifier.fillMaxWidth().height(5.dp).background(Outline, CircleShape)) {
                    Box(Modifier.fillMaxWidth((value - low).toFloat() / (high - low))
                        .fillMaxHeight().background(Sea, CircleShape))
                }
            })
        Box(Modifier.widthIn(min = 65.dp).background(Base, RoundedCornerShape(8.dp))
            .padding(horizontal = 6.dp, vertical = 5.dp), contentAlignment = Alignment.Center) {
            Text(valueText, fontSize = 14.sp, color = Deep, fontWeight = FontWeight.SemiBold)
        }
    }
}
