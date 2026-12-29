"""VideoVoice desktop controls and vector artwork. No network or external font assets."""
from PySide6.QtCore import Qt, Signal, QSize, QRectF, QPointF, QRect
from PySide6.QtGui import (QColor, QPainter, QPen, QFont, QLinearGradient, QPixmap,
                           QIcon)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (QWidget, QPushButton, QLabel, QFrame, QHBoxLayout, QVBoxLayout,
                               QPlainTextEdit, QSizePolicy, QGridLayout, QButtonGroup, QComboBox)
from engines import KOKORO, QWENS, MELO, engine_for, voices_for, voice_name, voice_code
from voices import is_personal

INK, DIM, SEA, LIGHT = '#1B3041', '#657886', '#087F72', '#E5F6F1'
MID = Qt.AlignmentFlag.AlignCenter
LEFT = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
ROUND = Qt.PenCapStyle.RoundCap

STYLE = """
QWidget { font-family: "Microsoft YaHei UI"; font-size: 14px; color: #1B3041; }
QWidget#studio { background: #F1F5F6; }
QDialog, QFrame#white { background: white; }
QFrame#top { background: white; border-bottom: 1px solid #DFE6E9; }
QFrame#bottom { background: white; border-top: 1px solid #DBE3E6; }
QFrame#card { background: white; border: 1px solid #DCE5E8; border-radius: 16px; }
QFrame#line { background: #E7ECEF; border: none; }
QLabel#muted { color: #728490; font-size: 13px; }
QLabel#subtle { color: #607887; font-size: 12px; }
QLabel#brand { font-family: "Segoe UI"; font-weight: 700; font-size: 21px; color: #162E39; }
QLabel#heading { font-size: 16px; font-weight: 600; }
QLabel#title { font-size: 20px; font-weight: 600; }
QLabel#badge { font-size: 12px; font-weight: 600; color: #087466; background: #E5F6F1; padding: 4px 10px; border-radius: 11px; }
QLabel#accent { color: #087F72; font-weight: 600; font-size: 13px; }
QLabel#numeric { background: #F2F6F6; color: #354F5C; font-family: "Segoe UI"; font-size: 13px; font-weight: 600; border-radius: 6px; padding: 4px; }
QPushButton { background: transparent; border: 1px solid transparent; border-radius: 8px;
              color: #425866; padding: 5px 9px; font-size: 13px; }
QPushButton:hover { background: #F0F5F6; color: #173A3B; }
QPushButton:pressed { background: #E3EEEE; }
QPushButton:focus { border-color: #64B6AB; }
QPushButton#outline { border: 1px solid #D2DCDF; background: #FFFFFF; }
QPushButton#outline:hover { border-color:#84BEB6; background:#F0FAF7; }
QPushButton#inactive { color: #667C86; font-weight: 600; font-size:16px; border-radius:0; border:0; border-bottom:3px solid transparent; padding: 0 2px; }
QPushButton#inactive:hover { background: transparent; color: #087F72; }
QPushButton#inactive:checked { color: #087F72; border-bottom-color: #0C9988; }
QPushButton#ghost { color: #087F72; font-weight:600; padding: 4px 8px; }
QPushButton#ghost:hover { background: #E8F6F2; }
QPushButton#soft { background: #E5F6F1; color: #057567; padding: 6px 12px; font-weight:600; }
QPushButton#soft:hover { background: #D3EFE7; }
QPushButton#primary { background: #087F72; color: white; font-size: 15px; font-weight:600; border-radius:10px; padding: 7px 18px; }
QPushButton#primary:hover { background: #06695F; }
QPushButton#primary:pressed { background: #05544F; }
QPushButton#play { background: #133D43; border-radius: 23px; padding:0; }
QPushButton#play:hover { background: #087F72; }
QPushButton#small { padding: 0; border-radius: 6px; }
QPushButton#chip { color: #596D77; border-radius: 7px; background:#F3F6F7; font-size:13px; padding:4px 6px; }
QPushButton#chip:hover { background: #E7F0F1; }
QPushButton#chip:checked { background: #DAF2EB; color: #066F60; font-weight: 600; }
QPushButton:disabled, QPushButton#outline:disabled, QPushButton#soft:disabled, QPushButton#primary:disabled,
QPushButton#play:disabled { color: #93A5AC; background: #EEF2F4; border-color: #E6ECEE; }
QPushButton#small:disabled { background: transparent; border-color:transparent; }
QPlainTextEdit { border:none; font-size:17px; color:#1D3543; selection-background-color:#BCEDE1; selection-color:#103934; background:white; }
QLineEdit, QComboBox { border:1px solid #D2DFE3; border-radius:7px; padding:7px; background:white; selection-background-color: #087F72; }
QComboBox#engine { color:#075F55; font-weight:600; background:#F1FBF8; border:1px solid #A6D8CD; }
QComboBox#device { color:#294655; background:#F8FAFA; font-size:13px; }
QComboBox#device:disabled { color:#778A95; background:#F4F7F8; border-color:#E3EBEE; }
QComboBox#device::drop-down, QComboBox#engine::drop-down { width:24px; border:0; }
QComboBox QAbstractItemView { background:white; border:1px solid #C8DDDA; padding:4px; outline:none; selection-background-color:#117D71; selection-color:white; }
QComboBox QAbstractItemView::item { min-height:28px; }
QLabel#modelInfo { color:#477066; background:#F1F8F6; border-radius:8px; padding:8px; font-size:13px; }
QLineEdit:focus, QComboBox:focus { border-color:#159383; }
QTableWidget { border:none; outline:none; background:white; alternate-background-color:#F9FBFC; selection-background-color:#E3F5F0; selection-color:#145849; }
QTableWidget::item { padding: 5px; border-bottom:1px solid #ECF0F2; }
QHeaderView::section { padding:7px; background:#F4F7F8; font-size:12px; color:#657986; border: none; }
QSlider::groove:horizontal { height: 5px; border-radius: 2px; background: #E4EBED; }
QSlider::sub-page:horizontal { background: #1B9F8B; border-radius: 2px; }
QSlider::handle:horizontal { background: white; border: 2px solid #0E9481; margin: -5px 0; width: 11px; border-radius: 7px; }
QScrollBar:vertical { background: #F8FAFB; width: 9px; margin: 0; border:none; }
QScrollBar::handle:vertical { background: #CFDADD; min-height:28px; border-radius: 4px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {height:0;}
QProgressBar { border:none; border-radius:3px; background:#E5EEEF; }
QProgressBar::chunk { background:#0F9785; border-radius:3px; }
QToolTip { color:white; background:#24414D; border:0; padding:5px; }
QCheckBox { spacing:7px; }
"""

PATHS = {
    'gauge':'M3 18a10 10 0 1 1 18 0H3Z M12 14l5-6 M6 12h1 M12 6v1 M17 12h1',
    'file':'M14 3H5v18h14V8z M14 3v6h5 M8 13h8 M8 17h6',
    'history':'M3 11a9 9 0 1 1 2 7 M3 5v6h6 M12 7v5l3 2',
    'folder':'M3 7V5a1 1 0 0 1 1-1h5l3 3h8a1 1 0 0 1 1 1v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z M3 11h18',
    'batch':'m12 3 10 5-10 5L2 8z M2 12l10 5 10-5 M2 16l10 5 10-5',
    'import':'M4 16v4h16v-4 M12 3v12 M7 8l5-5 5 5',
    'download':'M4 16v4h16v-4 M12 3v12 M7 10l5 5 5-5',
    'export':'M4 16v4h16v-4 M12 3v12 M7 10l5 5 5-5',
    'reset':'M3 11a9 9 0 1 1 2 7 M3 5v6h6',
    'trash':'M4 6h16 M6 6l1 15h10l1-15 M9 6V3h6v3 M10 10v7 M14 10v7',
    'play':'M7 4.5 19.5 12 7 19.5Z', 'pause':'M7 5h3v14H7z M14 5h3v14h-3z',
    'right':'m9 6 6 6-6 6', 'left':'m15 6-6 6 6 6',
    'check':'m5 12 4 4L19 6',
    'star':'m12 3 2.7 5.6 6.2.9-4.5 4.4 1.1 6.2-5.5-3-5.5 3 1.1-6.2-4.5-4.4 6.2-.9z',
    'generate':'M3 10v4 M7.5 6v12 M12 3v18 M16.5 7v10 M21 10v4',
    'stop':'M6 6h12v12H6z',
    'edit':'M4 20h4L20 8l-4-4L4 16z M14 6l4 4 M13 20h7',
    'mic':'M9 6a3 3 0 0 1 6 0v6a3 3 0 0 1-6 0z M5 11v1a7 7 0 0 0 14 0v-1 M12 19v3 M9 22h6',
    'sound':'M3 9h4l5-4v14l-5-4H3z M15 9a4 4 0 0 1 0 6 M18 6a8 8 0 0 1 0 12',
}


def icon(name, color=DIM, filled=False):
    data = PATHS[name]
    fill = color if filled or name in ('play','pause','stop') else 'none'
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path d="{data}" '
           f'fill="{fill}" stroke="{color}" stroke-width="1.8" stroke-linecap="round" '
           'stroke-linejoin="round"/></svg>').encode()
    pix = QPixmap(64, 64)
    pix.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pix)
    QSvgRenderer(svg).render(painter)
    painter.end()
    return QIcon(pix)


def logo(size=128):
    pix = QPixmap(size, size)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(size/40, size/40)
    gradient = QLinearGradient(0, 0, 38, 40)
    gradient.setColorAt(0, QColor('#1AB69A'))
    gradient.setColorAt(1, QColor('#00685F'))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(gradient)
    p.drawRoundedRect(QRectF(0,0,40,40), 11, 11)
    for i, (top, bottom) in enumerate([(17,22),(11,27),(8,32),(14,25),(17,21)]):
        p.setPen(QPen(QColor('white' if i != 3 else '#BAFADE'), 3.2, Qt.PenStyle.SolidLine,ROUND))
        p.drawLine(QPointF(9+5.5*i,top), QPointF(9+5.5*i,bottom))
    p.end()
    return pix


def label(text='', tag='', center=False):
    w = QLabel(text)
    w.setTextFormat(Qt.TextFormat.PlainText)
    w.setObjectName(tag)
    if center:
        w.setAlignment(MID)
    return w


def button(text='', glyph='', tag='', fn=None, hint='', color=None):
    w = QPushButton((' ' if glyph and text else '') + text)
    w.setObjectName(tag)
    w.setCursor(Qt.CursorShape.PointingHandCursor)
    w.setAutoDefault(False)
    if glyph:
        tint = color or ('white' if tag in ('primary','play') else SEA if tag in ('soft','ghost') else DIM)
        w.setIcon(icon(glyph, tint))
        w.setIconSize(QSize(17,17))
    if fn:
        w.clicked.connect(lambda checked=False: fn())
    if hint:
        w.setToolTip(hint)
        w.setAccessibleName(hint)
    return w


def box(owner=None, vertical=False, gap=8, margin=0):
    l = (QVBoxLayout if vertical else QHBoxLayout)(owner)
    l.setSpacing(gap)
    l.setContentsMargins(*(margin if isinstance(margin, tuple) else (margin,) * 4))
    return l


def frame(tag='card'):
    w = QFrame()
    w.setObjectName(tag)
    return w


def divider():
    line = frame('line')
    line.setFixedHeight(1)
    return line


def font(size, bold=False):
    f = QFont('Microsoft YaHei UI')
    f.setPixelSize(size)
    if bold:
        f.setWeight(QFont.Weight.DemiBold)
    return f


class Selector(QComboBox):
    """Non-editable engine and device menus, with a high-DPI chevron."""
    def __init__(self):
        super().__init__()
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def paintEvent(self,event):
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(SEA if self.isEnabled() else '#A3B4BA'),1.6,Qt.PenStyle.SolidLine,ROUND))
        x,y = self.width()-16,self.height()//2
        p.drawLine(x-4,y-2,x,y+2)
        p.drawLine(x,y+2,x+4,y-2)
        p.end()


class Editor(QPlainTextEdit):
    dropped = Signal(str)

    def __init__(self):
        super().__init__()
        self.document().setDocumentMargin(10)
        self.setAccessibleName('配音文案')
        self.setAcceptDrops(True)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dragMoveEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragMoveEvent(event)

    def dropEvent(self, event):
        if event.mimeData().hasUrls():
            self.dropped.emit(event.mimeData().urls()[0].toLocalFile())
            event.acceptProposedAction()
        else:
            super().dropEvent(event)

    def paintEvent(self, event):
        super().paintEvent(event)
        if not self.document().isEmpty():
            return
        p = QPainter(self.viewport())
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        cx, cy = self.viewport().width()/2, self.viewport().height()/2
        p.translate(cx, cy-30)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor('#ECF7F4'))
        p.drawEllipse(QRectF(-52,-50,104,100))
        p.save()
        p.rotate(-10)
        p.setBrush(QColor('#BDE8DC'))
        p.drawRoundedRect(QRectF(-29,-34,50,63),7,7)
        p.restore()
        p.setBrush(QColor('white'))
        p.setPen(QPen(QColor('#80C9B9'),1.5))
        p.drawRoundedRect(QRectF(-21,-31,50,63),7,7)
        for y, end in ((-17,15),(-9,18),(-1,8)):
            p.setPen(QPen(QColor('#93D2C4'),2.8,Qt.PenStyle.SolidLine,ROUND))
            p.drawLine(-11,y,end,y)
        p.setBrush(QColor('#118A78'))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QRectF(3,1,40,40))
        p.setPen(QPen(QColor('white'), 2.6, Qt.PenStyle.SolidLine,ROUND))
        for i, x in enumerate((3,7,10,6,3)):
            p.drawLine(13+5*i,21-x,13+5*i,21+x)
        p.setPen(QPen(QColor('#E2AD51'),2.5,Qt.PenStyle.SolidLine,ROUND))
        p.drawLine(40,-33,40,-22)
        p.drawLine(35,-28,45,-28)
        p.setPen(QColor('#405D67'))
        p.setFont(font(16, True))
        p.drawText(QRectF(-cx,59,cx*2,27), MID, '在这里输入或粘贴配音文案')
        p.setPen(QColor('#7B8F99'))
        p.setFont(font(13))
        p.drawText(QRectF(-cx,90,cx*2,23), MID, '也可以将 TXT 或 SRT 文件拖到这里')
        p.end()


class Waveform(QWidget):
    seek = Signal(float)

    def __init__(self):
        super().__init__()
        self.peaks = []
        self.ratio = 0.
        self.setMinimumHeight(30)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def load(self, peaks):
        self.peaks = peaks
        self.ratio = 0
        self.setCursor(Qt.CursorShape.PointingHandCursor if peaks else Qt.CursorShape.ArrowCursor)
        self.update()

    def position(self, ratio):
        self.ratio = ratio
        self.update()

    def mousePressEvent(self, event):
        if self.peaks:
            self.seek.emit(max(0., min(1., event.position().x()/max(self.width(),1))))

    mouseMoveEvent = mousePressEvent

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        n = max(1, self.width()//4)
        height = self.height()/2 - 2
        count = len(self.peaks)
        max_peak = max(self.peaks, default=1) or 1
        for i in range(n):
            x = i*self.width()/n + 1
            if count:
                a,b = int(i*count/n), int((i+1)*count/n)
                y = max(self.peaks[a:max(b, a+1)])/max_peak
                size = max(1., y**.68 * height)
                color = SEA if i/n < self.ratio else '#92BBB8'
            else:
                size, color = 1., '#CEDBDF'
            p.setPen(QPen(QColor(color), 2.4, Qt.PenStyle.SolidLine,ROUND))
            p.drawLine(QPointF(x, height+2-size), QPointF(x, height+2+size))
        p.end()


class VoiceCard(QPushButton):
    """The left circle previews this voice. The star never changes selection."""
    audition = Signal(object)
    starred = Signal(object)
    palette = [('#DFF0F8','#447BA7'),('#FBE4CC','#CB7936'),('#E8E5FB','#786BC2'),
               ('#D6F2EA','#168F7D'),('#FAE3E6','#C26C7E'),('#E1EAFD','#547BC9')]

    def __init__(self):
        super().__init__()
        self.setFlat(True)
        self.setAttribute(Qt.WidgetAttribute.WA_LayoutUsesWidgetRect, True)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMinimumSize(134, 35)
        self.setMaximumHeight(76)
        self.sid = 3
        self.name = ''
        self.saved = self.active = False
        self.hover = ''

    def update_voice(self, sid, active, saved, voices=None):
        self.sid, self.active, self.saved = sid, active, saved
        self.name = voice_name(sid,voices)
        self.setAccessibleName(self.name)
        self.setToolTip(f'{self.name}  ·  {voice_code(sid)}\n点击左侧圆形图标试听，点击星标收藏')
        self.update()

    def zone(self, x):
        return 'star' if x >= self.width()-30 else 'play' if x <= 45 else 'select'

    def mouseMoveEvent(self, event):
        self.hover = self.zone(event.position().x())
        self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):
        self.hover = ''
        self.update()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            zone = self.zone(event.position().x())
            if zone in ('play','star'):
                self.setDown(False)
                (self.audition if zone == 'play' else self.starred).emit(self.sid)
                return
        super().mouseReleaseEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w,h = self.width(), self.height()
        border = '#159982' if self.active else '#9FCBC3' if self.underMouse() or self.hasFocus() else '#DEE7EA'
        p.setPen(QPen(QColor(border), 1.5 if self.active else 1))
        p.setBrush(QColor('#EBF9F5' if self.active else '#FAFCFC' if self.underMouse() else 'white'))
        p.drawRoundedRect(QRectF(1,1,w-2,h-2),10,10)
        index = int(self.sid[-4:],16) if is_personal(self.sid) else self.sid
        bg,fg = self.palette[index%len(self.palette)]
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(fg if self.hover == 'play' else bg))
        p.drawEllipse(QRectF(10,h/2-15,30,30))
        icon('play', 'white' if self.hover == 'play' else fg).paint(p, QRect(17,h//2-9,18,18))
        p.setPen(QColor(SEA if self.active else INK))
        p.setFont(font(13,True))
        p.drawText(QRect(47,0,w-74,h),LEFT,p.fontMetrics().elidedText(self.name,Qt.TextElideMode.ElideRight,w-74))
        star = '#D99825' if self.saved or self.hover == 'star' else '#94A6B0'
        icon('star',star,self.saved).paint(p,QRect(w-26,h//2-9,18,18))
        p.end()


class VoicePanel(QFrame):
    changed = Signal()
    preview = Signal(object)
    library_requested = Signal()

    def __init__(self, db, voices=None):
        super().__init__()
        self.db = db
        self.voices = voices if voices is not None else {}
        self.sid = 3
        self.recent = db.get('speaker_by_engine', {})
        self.favorites = db.get('favorites', [])
        self.setObjectName('card')
        main = box(self, True, 11, (18,14,18,16))
        top = box(gap=3)
        top.addWidget(label('配音音色','heading'))
        self.library_btn=button('音色库','mic','ghost',self.library_requested.emit,'克隆音色、管理个人音色和导入导出音色包')
        top.addWidget(self.library_btn)
        self.models_btn=button('模型',tag='ghost',hint='管理和下载本地配音模型')
        for action in (self.library_btn,self.models_btn):
            action.setStyleSheet('padding: 4px 3px')
            action.setMinimumWidth(action.sizeHint().width())
        top.addWidget(self.models_btn)
        top.addStretch()
        self.prev = button('', 'left','small', lambda:self.turn(-1),'上一页')
        self.nxt = button('', 'right','small', lambda:self.turn(1),'下一页')
        self.page_label = label('1 / 10','muted',True)
        self.page_label.setFixedWidth(48)
        for b in (self.prev, self.nxt):
            b.setFixedSize(24,26)
        top.addWidget(self.prev)
        top.addWidget(self.page_label)
        top.addWidget(self.nxt)
        main.addLayout(top)
        filters = box()
        self.group = QButtonGroup(self)
        for i,title in enumerate(['女声  55','男声  45','收藏','我的']):
            b = button(title,tag='chip')
            b.setCheckable(True)
            b.setFixedHeight(32)
            self.group.addButton(b,i)
            filters.addWidget(b,1)
        self.group.button(0).setChecked(True)
        self.group.idClicked.connect(self.filter)
        main.addLayout(filters)
        self.card_box = QWidget()
        self.grid = QGridLayout(self.card_box)
        self.grid.setContentsMargins(0,0,0,0)
        self.grid.setSpacing(7)
        self.cards = []
        for i in range(6):
            b = VoiceCard()
            b.clicked.connect(lambda checked=False, w=b: self.select(w.sid, False))
            b.starred.connect(self.favorite)
            b.audition.connect(self.preview.emit)
            self.grid.addWidget(b,i//2,i%2)
            self.cards.append(b)
        self.melo_tip = label('中英混读  ·  单一音色\n适合旁白和批量口播。','modelInfo',True)
        self.tip = label('点击音色上的星标，即可收藏。','muted',True)
        main.addWidget(self.tip,1)
        main.addWidget(self.card_box,1)
        self.page = 0
        self.refresh()

    def filter(self, index):
        self.group.button(index).setChecked(True)
        self.page = 0
        self.refresh()

    def turn(self, direction):
        self.page += direction
        self.refresh()

    def switch(self, engine):
        ids = voices_for(engine)
        if engine in QWENS:
            ids.extend(i for i in self.voices if engine_for(i)==engine)
        pick = self.recent.get(engine)
        self.select(pick if pick in ids else ids[0])

    def select(self, sid, follow=True):
        old = self.sid
        self.sid = sid
        engine = engine_for(sid)
        self.recent[engine] = sid
        if follow:
            group = 3 if is_personal(sid) else int(sid in voices_for(engine,1))
            self.group.button(group).setChecked(True)
            ids = [i for i in self.voices if engine_for(i)==engine] if group==3 else voices_for(engine,group)
            self.page = ids.index(sid)//6 if sid in ids else 0
        self.refresh()
        if old != sid:
            self.db.save('speaker_by_engine', self.recent)
            self.changed.emit()

    def favorite(self, sid):
        if sid in self.favorites:
            self.favorites.remove(sid)
        else:
            self.favorites.append(sid)
        self.db.save('favorites', self.favorites)
        self.refresh()

    def refresh(self):
        engine = engine_for(self.sid)
        women, men = voices_for(engine,0), voices_for(engine,1)
        personal = [i for i in self.voices if engine_for(i)==engine]
        favorites = [i for i in self.favorites if i in women or i in men or i in personal]
        self.group.button(3).setVisible(engine in QWENS)
        self.group.button(3).setText(f'我的 {len(personal)}')
        self.group.button(0).setText(f'女声  {len(women)}')
        self.group.button(1).setText(f'男声  {len(men)}')
        self.group.button(1).setVisible(bool(men))
        voices = [women, men, favorites, personal][self.group.checkedId()]
        self.tip.setText('点击上方「音色库」克隆或导入音色。' if self.group.checkedId()==3 else '点击音色上的星标，即可收藏。')
        if engine==MELO and voices:
            self.grid.addWidget(self.melo_tip,1,0,2,2)
            self.melo_tip.show()
        else:
            self.grid.removeWidget(self.melo_tip)
            self.melo_tip.hide()
        for control in (self.prev,self.nxt,self.page_label):
            control.setVisible(engine==KOKORO or len(voices)>6)
        self.grid.addWidget(self.cards[0],0,0,1,2 if engine==MELO else 1)
        count = max(1, (len(voices)+5)//6)
        self.page = min(count-1,max(0,self.page))
        self.prev.setEnabled(self.page > 0)
        self.nxt.setEnabled(self.page < count-1)
        self.page_label.setText(f'{self.page+1} / {count}')
        self.tip.setVisible(not voices)
        self.card_box.setVisible(bool(voices))
        self.group.button(2).setText(f'收藏  {len(favorites)}')
        for i,b in enumerate(self.cards):
            idx = self.page*6+i
            b.setVisible(idx<len(voices))
            if idx<len(voices):
                sid = voices[idx]
                b.update_voice(sid, sid==self.sid, sid in self.favorites,self.voices)
            self.grid.setRowStretch(i//2,1)
            self.grid.setColumnStretch(i%2,1)

