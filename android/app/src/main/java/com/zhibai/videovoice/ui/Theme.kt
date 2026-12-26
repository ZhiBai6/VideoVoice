package com.zhibai.videovoice.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.*
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.scale
import androidx.compose.ui.platform.LocalWindowInfo
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.graphics.PathParser
import java.util.Locale

val Ink = Color(0xff193441)
val Muted = Color(0xff617681)
val Sea = Color(0xff087B6C)
val Deep = Color(0xff114441)
val Mist = Color(0xffE2F5EF)
val Base = Color(0xffF2F6F6)
val Outline = Color(0xffDBE6E6)
val Paper = Color.White
val Section = RoundedCornerShape(20.dp)
val Small = RoundedCornerShape(13.dp)
val LocalCompact = compositionLocalOf { false }

@Composable
fun VideoVoiceTheme(content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = lightColorScheme(
            primary = Sea, onPrimary = Paper, primaryContainer = Mist, onPrimaryContainer = Deep,
            background = Base, surface = Paper, onSurface = Ink, onBackground = Ink,
            surfaceContainer = Paper, surfaceContainerHigh = Paper, surfaceContainerHighest = Base,
            secondaryContainer = Mist, onSecondaryContainer = Sea, onSurfaceVariant = Muted,
            outline = Muted, outlineVariant = Outline
        ),
    ) {
        val height = LocalWindowInfo.current.containerSize.height
        CompositionLocalProvider(LocalCompact provides (height < with(LocalDensity.current) { 810.dp.toPx() })) { content() }
    }
}

enum class Symbol(val path: String, val fill: Boolean = false) {
    MIC("M9 5a3 3 0 0 1 6 0v7a3 3 0 0 1-6 0z M5 10v2a7 7 0 0 0 14 0v-2 M12 19v3 M9 22h6"),
    HISTORY("M3 11a9 9 0 1 1 2 7 M3 5v6h6 M12 7v5l3 2"),
    IMPORT("M4 15v4a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-4 M12 3v12 M7 10l5 5 5-5"),
    EXPORT("M4 15v4a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-4 M12 15V3 M7 8l5-5 5 5"),
    TRASH("M4 6h16 M6 6l1 15h10l1-15 M9 6V3h6v3 M10 10v7 M14 10v7"),
    NEXT("M9 5l7 7-7 7"),
    CLOSE("M5 5l14 14 M19 5 5 19"),
    PLAY("M6 4Q6 2 8 3L21 11Q22 12 21 13L8 21Q6 22 6 20Z", true),
    PAUSE("M6 4h4v16H6zM14 4h4v16h-4z", true),
    HEADSET("M3 14v-2a9 9 0 0 1 18 0v2M3 14a2 2 0 0 1 2-2h2v8H5a2 2 0 0 1-2-2zM21 14a2 2 0 0 0-2-2h-2v8h2a2 2 0 0 0 2-2z"),
    SOUND("M3 10v4 M7.5 6v12 M12 3v18 M16.5 7v10 M21 10v4"),
    FILE("M14 3H5v18h14V8z M14 3v6h5 M8 13h8 M8 17h6"),
    RESET("M3 11a9 9 0 1 1 2 7 M3 5v6h6"),
    EDIT("M14 5l5 5M3 21l5-1L21 7l-4-4L4 16z"),
    CHECK("M4 12l5 5L20 6"),
    SHARE("M6.5 10.5L16 5.5 M6.5 13.5L16 18.5 M7 12a2.5 2.5 0 1 1-5 0a2.5 2.5 0 1 1 5 0 M21 5a2.5 2.5 0 1 1-5 0a2.5 2.5 0 1 1 5 0 M21 19a2.5 2.5 0 1 1-5 0a2.5 2.5 0 1 1 5 0"),
}

@Composable
fun Glyph(icon: Symbol, label: String? = null, size: Dp = 20.dp, color: Color = LocalContentColor.current) {
    val path = remember(icon) { PathParser.createPathFromPathData(icon.path).asComposePath() }
    val semantics = if (label == null) Modifier else Modifier.semantics { contentDescription = label }
    Canvas(Modifier.size(size).then(semantics)) {
        scale(this.size.width / 24f, pivot = Offset.Zero) {
            if (icon.fill) drawPath(path, color)
            else drawPath(path, color, style = Stroke(1.9f, cap = StrokeCap.Round, join = StrokeJoin.Round))
        }
    }
}

@Composable
fun Logo() {
    val gradient = Brush.linearGradient(listOf(Color(0xff1AB69A), Color(0xff00685F)))
    Canvas(Modifier.size(36.dp).background(gradient, RoundedCornerShape(11.dp))) {
        scale(size.width / 40f, pivot = Offset.Zero) {
            listOf(17f to 22f, 11f to 27f, 8f to 32f, 14f to 25f, 17f to 21f)
                .forEachIndexed { i, (start, end) ->
                    val x = 9f + i * 5.5f
                    drawLine(if (i == 3) Color(0xffBAFADE) else Paper,
                        Offset(x, start), Offset(x, end), 3.2f, StrokeCap.Round)
                }
        }
    }
}

@Composable
fun Tool(text: String, symbol: Symbol, color: Color = Sea, action: () -> Unit) {
    Row(
        Modifier.heightIn(min = 46.dp).clip(Small).clickable(role = Role.Button, onClick = action)
            .padding(horizontal = 6.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(5.dp)
    ) {
        Glyph(symbol, size = 17.dp, color = color)
        Text(text, color = color, fontSize = 14.sp, fontWeight = FontWeight.Medium)
    }
}

@Composable
fun Heading(text: String) {
    Text(text, color = Ink, fontSize = 18.sp, fontWeight = FontWeight.Bold)
}

fun Modifier.panel() = fillMaxWidth().background(Paper, Section).border(1.dp, Outline, Section)

fun time(ms: Int): String = String.format(Locale.ROOT, "%02d:%02d", ms / 60000, ms / 1000 % 60)
fun speed(value: Int): String = String.format(Locale.ROOT, "%.2f×", value / 100f)
fun gap(value: Int): String = String.format(Locale.ROOT, "%.2f s", value / 1000f)
