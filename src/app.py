"""VideoVoice – standalone Windows offline Chinese voice-over workstation."""
from __future__ import annotations

import logging
import os
import re
import sys
import time
from pathlib import Path

from PySide6.QtCore import Qt, QThread, Signal, QTimer, QUrl, QSize, QLockFile, QTranslator, QLibraryInfo
from PySide6.QtGui import QFontDatabase, QIcon, QKeySequence, QShortcut, QDesktopServices, QColor
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtWidgets import (QApplication, QWidget, QMainWindow, QButtonGroup, QStackedWidget,
                               QSlider, QHeaderView, QMessageBox, QFileDialog, QProgressBar,
                               QSizePolicy)
from benchmark import compare, NAMES
from voices import VoiceLibrary, is_personal
from voice_dialog import VoiceDialog
from model_dialog import ModelDialog
from model_install import available
from model_monitor import ModelMonitor
from app_version import VERSION
from program_ui import ProgramDialog, ProgramMonitor
from program_update import previous_result
from dialogs import LineDialog, ExportDialog, HistoryDialog, SpeedDialog, item, table_widget
from engines import ENGINES, QWEN, QWEN17, QWENS, label_for, engine_for
from engines import KOKORO, MELO
from engine import (Renderer, Line, Settings, Store, Take, Cancelled, export_files, split_text,
                    fields, from_fields, revise, clock, read_script, available_base)
from widgets import (Editor, Selector, VoicePanel, Waveform, box, button, label, frame, divider, icon,
                     logo, STYLE, SEA, font)

ROOT = Path(sys.executable).parent if getattr(sys, 'frozen', False) else Path(__file__).resolve().parents[1]
EXAMPLE = ('清晨六点，第一班渡轮划开了江面的薄雾。\n'
           '沿着石阶往上走，街角的早餐店刚刚开门。\n'
           '今天，我们就从一碗热气腾腾的小面开始，去认识这座城市。')
PREVIEW = '清晨，第一缕阳光照进了安静的小巷。'
ENGINE_MODELS={KOKORO:'kokoro',MELO:'melo',QWEN:'qwen',QWEN17:'qwen17'}
CLONE_MODELS={QWEN:'clone',QWEN17:'clone17'}


def voice_model(sid):
    return (CLONE_MODELS if is_personal(sid) else ENGINE_MODELS)[engine_for(sid)]


def configure(app):
    app.setApplicationName('VideoVoice')
    app.setApplicationDisplayName('VideoVoice')
    app.setStyle('Fusion')
    if app.platformName() == 'offscreen':
        for f in ('msyh.ttc','msyhbd.ttc','segoeui.ttf','segoeuib.ttf'):
            QFontDatabase.addApplicationFont('C:/Windows/Fonts/'+f)
    app.setFont(font(14))
    app.setWindowIcon(QIcon(logo(128)))
    app.setStyleSheet(STYLE)
    app.translator = QTranslator(app)
    loc = QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
    if app.translator.load('qtbase_zh_CN', loc):
        app.installTranslator(app.translator)


class Task(QThread):
    report = Signal(int, int, object)

    def __init__(self, operation):
        super().__init__()
        self.operation = operation
        self.result = self.error = None
        self.cancelled = False

    def run(self):
        try:
            self.result = self.operation(self.report.emit, self.isInterruptionRequested)
        except Cancelled:
            self.cancelled = True
        except Exception as e:
            logging.exception('Processing failed')
            self.error = str(e) or type(e).__name__


class Studio(QMainWindow):
    def __init__(self, root=ROOT, data=None, manage_models=False):
        super().__init__()
        self.setWindowTitle('视频配音助手')
        self.setMinimumSize(915, 610)
        size = QApplication.primaryScreen().availableGeometry().size()
        self.resize(min(1150, int(size.width()*.93)), min(782, int(size.height()*.90)))
        self.root = root
        self.data = data or root / 'data'
        self.db = Store(self.data)
        self.library = VoiceLibrary(self.db)
        self.lan = None
        self.voice_dialog = None
        self.manage_models = manage_models
        self.model_dialog = None
        self.update_monitor = ModelMonitor(self,root)
        self.program_dialog = None
        self.program_monitor = ProgramMonitor(self,root)
        self.renderer = Renderer(root / 'models', self.data, voices=self.library.voices)
        self.preferred_device = self.db.get('qwen_device','cpu')
        self.measuring = self.stopping_speed = False
        self.busy = False
        self.closing = False
        self.restoring = True
        self.take = self.loaded = None
        self.lines = []
        self.job = None
        self.draft_timer = QTimer(self)
        self.draft_timer.setSingleShot(True)
        self.draft_timer.setInterval(450)
        self.draft_timer.timeout.connect(self.save_draft)
        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.player.setAudioOutput(self.audio)
        self.player.playbackStateChanged.connect(self.play_state)
        self.player.positionChanged.connect(self.position)
        self.player.mediaStatusChanged.connect(self.media_status)
        self.player.errorOccurred.connect(self.play_error)
        self.wrapper = QWidget()
        self.wrapper.setObjectName('studio')
        self.setCentralWidget(self.wrapper)
        root_box = box(self.wrapper, True, 0)
        root_box.addWidget(self.make_header())
        self.body = QWidget()
        row = box(self.body, gap=16, margin=(22,18,22,18))
        row.addWidget(self.make_editor(),1)
        side = QWidget()
        side.setMinimumWidth(344)
        side.setMaximumWidth(410)
        stack = box(side,True,14)
        self.voice_panel = VoicePanel(self.db,self.library.voices)
        self.voice_panel.library_requested.connect(self.manage_voices)
        self.voice_panel.models_btn.clicked.connect(lambda:self.open_models())
        self.update_monitor.changed.connect(self.update_notice)
        self.program_monitor.changed.connect(self.update_software_notice)
        self.update_software_notice()
        self.update_notice()
        self.voice_panel.changed.connect(self.changed)
        self.voice_panel.preview.connect(self.preview_voice)
        stack.addWidget(self.voice_panel, 1)
        stack.addWidget(self.make_controls())
        row.addWidget(side)
        self.side = side
        root_box.addWidget(self.body, 1)
        root_box.addWidget(self.make_player())
        self.restoring = False
        state = self.db.get('draft')
        if state:
            self.restore(state,self.db.get('draft_take',''))
        else:
            self.update_info()
        self.shortcut = QShortcut(QKeySequence('Ctrl+Return'), self)
        self.shortcut.activated.connect(lambda:self.generate())
        self.save_shortcut = QShortcut(QKeySequence('Ctrl+S'), self)
        self.save_shortcut.activated.connect(self.export)
        self.editor.setFocus()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self,'side'):
            self.side.setFixedWidth(max(344,min(410,int(self.width()*.338))))
            compact=self.width()<1045
            self.header_layout.setSpacing(6 if compact else 10)
            self.header_layout.setContentsMargins(15 if compact else 25,0,15 if compact else 22,0)
            self.engine_combo.setFixedWidth(124 if compact else 145)
            self.device_combo.setFixedWidth(85 if compact else 99)
            self.folder_btn.setText(' 目录' if self.width()<975 else ' 导出目录')
            self.badge.setVisible(self.width()>=1270)
            self.engine_label.setVisible(self.width()>=1105)
            self.update_software_notice()
            pad = 8 if self.height()<664 else 18
            self.body.layout().setContentsMargins(22,pad,22,pad)

    def make_header(self):
        bar = frame('top')
        bar.setFixedHeight(68)
        line = box(bar, gap=10, margin=(25,0,22,0))
        self.header_layout = line
        mark = label()
        mark.setPixmap(logo(108).scaled(36,36,Qt.AspectRatioMode.KeepAspectRatio,
                                         Qt.TransformationMode.SmoothTransformation))
        line.addWidget(mark)
        line.addWidget(label('VideoVoice','brand'))
        stripe = frame('line')
        stripe.setFixedSize(1,20)
        line.addSpacing(4)
        line.addWidget(stripe)
        line.addSpacing(3)
        self.engine_label = label('语音引擎','muted')
        line.addWidget(self.engine_label)
        self.engine_combo = Selector()
        self.engine_combo.setAccessibleName('语音引擎')
        self.engine_combo.setObjectName('engine')
        self.engine_combo.setFixedSize(145,36)
        self.engine_combo.addItems(ENGINES)
        descriptions = ('中文男女声 100 种，适合日常配音。','中英文混读，单一女声，适合批量口播。',
                        '千问 0.6B，9 种音色，可选 CPU 或 Vulkan。','千问 1.7B，支持 9 种音色与个人音色克隆。')
        for i,tip in enumerate(descriptions):
            self.engine_combo.setItemData(i,tip,Qt.ItemDataRole.ToolTipRole)
        self.engine_combo.currentTextChanged.connect(self.switch_engine)
        self.engine_combo.setToolTip('切换全局引擎。逐句指定的音色及引擎会保留。')
        line.addWidget(self.engine_combo)
        self.device_combo = Selector()
        self.device_combo.setObjectName('device')
        self.device_combo.setAccessibleName('千问运行设备')
        self.device_combo.addItem('CPU','cpu')
        self.device_combo.addItem('Vulkan','vulkan')
        self.device_combo.setFixedSize(99,36)
        self.device_combo.currentIndexChanged.connect(self.switch_device)
        line.addWidget(self.device_combo)
        self.benchmark_btn = button('一键测速','gauge','soft',self.benchmark)
        self.benchmark_btn.setFixedHeight(36)
        self.speed_tip(self.db.get('speed_result'))
        line.addWidget(self.benchmark_btn)
        line.addStretch()
        self.badge = local = label('●  本地离线','badge')
        local.setFixedHeight(27)
        local.setToolTip('Kokoro / MeloTTS / Qwen3-TTS  ·  24 kHz  ·  本地生成')
        line.addWidget(local)
        self.lan_btn=button('局域网',tag='soft',fn=self.open_lan,hint='局域网配音 · 连接手机')
        self.lan_btn.setAccessibleName('局域网配音')
        line.addWidget(self.lan_btn)
        self.software_btn = button('软件更新','reset','ghost',self.open_software)
        line.addWidget(self.software_btn)
        line.addSpacing(8)
        self.batch_btn = button('批量配音','batch',fn=self.batch)
        self.history_btn = button('历史记录','history',fn=self.history)
        line.addWidget(self.batch_btn)
        line.addWidget(self.history_btn)
        self.folder_btn=button('导出目录','folder','outline',self.open_folder,'打开导出目录')
        line.addWidget(self.folder_btn)
        return bar

    def make_editor(self):
        card = frame()
        layout = box(card,True,0, (18,0,18,0))
        head = box(gap=8)
        head.setContentsMargins(2,0,0,0)
        self.text_tab = button('文案编辑',tag='inactive',fn=lambda:self.tab(0))
        self.sentence_tab = button('逐句调整',tag='inactive',fn=lambda:self.tab(1))
        self.tabs = QButtonGroup(self)
        for b in (self.text_tab,self.sentence_tab):
            b.setFixedHeight(59)
            b.setCheckable(True)
            self.tabs.addButton(b)
            head.addWidget(b)
            head.addSpacing(10)
        self.text_tab.setChecked(True)
        head.addStretch()
        self.example_btn = button('示例文案',tag='ghost',fn=self.example)
        head.addWidget(self.example_btn)
        head.addWidget(button('导入文件','import','outline',self.browse, '导入 TXT 或 SRT 文案'))
        layout.addLayout(head)
        layout.addWidget(divider())
        self.stack = QStackedWidget()
        self.editor = Editor()
        self.editor.textChanged.connect(self.text_changed)
        self.editor.dropped.connect(self.load_file)
        self.stack.addWidget(self.editor)
        page = QWidget()
        col = box(page, True, 9, (0,12,0,8))
        self.table = table_widget(['序号','字幕原文','音色'])
        self.table.setColumnWidth(0,54)
        self.table.setColumnWidth(2,156)
        self.table.horizontalHeader().setSectionResizeMode(1,QHeaderView.ResizeMode.Stretch)
        self.table.doubleClicked.connect(lambda _: self.adjust())
        col.addWidget(self.table,1)
        self.no_lines = label('请先在「文案编辑」中输入内容。', 'muted', True)
        col.addWidget(self.no_lines,1)
        tools = box()
        self.hint = label('双击可修改读音和音色','subtle')
        tools.addWidget(self.hint)
        tools.addStretch()
        self.edit_line = button('调整本句','edit','outline',self.adjust)
        self.redo = button('重生成本句','reset','outline',self.regenerate,
                           '重新合成选中句，并用缓存中的其他句子拼成完整作品')
        tools.addWidget(self.edit_line)
        tools.addWidget(self.redo)
        col.addLayout(tools)
        self.stack.addWidget(page)
        layout.addWidget(self.stack,1)
        layout.addWidget(divider())
        foot = box(gap=10, margin=(0,11,0,11))
        self.count = label('', 'muted')
        foot.addWidget(self.count)
        foot.addStretch()
        self.clear_btn = button('清空','trash',fn=self.clear_text)
        self.preview_btn = button('试听首句','play','soft',self.preview)
        self.preview_btn.setMinimumHeight(35)
        foot.addWidget(self.clear_btn)
        foot.addWidget(self.preview_btn)
        layout.addLayout(foot)
        return card

    def make_controls(self):
        card = frame()
        layout = box(card,True,7,(18,10,18,13))
        head = box()
        head.addWidget(label('语音参数','heading'))
        head.addStretch()
        head.addWidget(button('重置','reset',fn=self.reset))
        layout.addLayout(head)
        def control(title, low, high, value, step, fmt):
            row = box(gap=12)
            txt = label(title)
            txt.setFixedWidth(40)
            row.addWidget(txt)
            slider = QSlider(Qt.Orientation.Horizontal)
            slider.setRange(low,high)
            slider.setValue(value)
            slider.setSingleStep(step)
            slider.setPageStep(step*5)
            slider.setAccessibleName(title)
            slider.setFixedHeight(29)
            slider.setCursor(Qt.CursorShape.PointingHandCursor)
            row.addWidget(slider,1)
            out = label(fmt(value),'numeric',True)
            out.setFixedWidth(61)
            row.addWidget(out)
            slider.valueChanged.connect(lambda v:out.setText(fmt(v)))
            slider.valueChanged.connect(self.changed)
            layout.addLayout(row)
            return slider
        self.speed = control('语速',65,155,100,5,lambda v:f'{v/100:.2f}×')
        self.volume = control('音量',10,160,100,5,lambda v:f'{v}%')
        self.gap = control('句间隔',0,200,25,5,lambda v:f'{v/100:.2f} s')
        return card

    def make_player(self):
        card = frame('bottom')
        card.setFixedHeight(100)
        row = box(card,gap=16,margin=(24,14,22,14))
        self.play_btn = button('', 'play','play',self.play_toggle,'播放 / 暂停')
        self.play_btn.setIconSize(QSize(23,23))
        self.play_btn.setFixedSize(46,46)
        self.play_btn.setEnabled(False)
        row.addWidget(self.play_btn)
        track = box(vertical=True,gap=4)
        info = box()
        self.status = label('准备就绪','muted')
        self.status.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred)
        self.timer = label('00:00  /  00:00','subtle')
        info.addWidget(self.status,1)
        info.addWidget(self.timer)
        track.addLayout(info)
        self.wave = Waveform()
        self.wave.seek.connect(self.seek)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(6)
        self.progress.hide()
        track.addWidget(self.wave,1)
        track.addWidget(self.progress)
        row.addLayout(track,1)
        row.addSpacing(4)
        self.generate_btn = button('生成配音','generate','primary',self.generate_action,'生成全部配音  Ctrl + Enter')
        self.generate_btn.setFixedSize(148,46)
        self.export_btn = button('导出作品','export','outline',self.export,'选择 WAV、MP3、SRT  Ctrl + S')
        self.export_btn.setFixedSize(118,46)
        self.export_btn.setEnabled(False)
        row.addWidget(self.generate_btn)
        row.addWidget(self.export_btn)
        return card

    def uses_qwen(self):
        return (engine_for(self.voice_panel.sid) in QWENS or
                any(line.sid is not None and engine_for(line.sid) in QWENS for line in self.lines))

    def sync_device(self):
        qwen = self.uses_qwen()
        self.device_combo.setEnabled(qwen and not self.busy)
        selected = self.preferred_device if qwen else 'cpu'
        self.device_combo.blockSignals(True)
        self.device_combo.setCurrentIndex(1 if selected=='vulkan' else 0)
        self.device_combo.blockSignals(False)
        self.device_combo.setToolTip(
            '千问运行设备。独显可试 Vulkan，失败自动改用 CPU。其他引擎使用 CPU。'
            if qwen else '此引擎使用 CPU。切换到 Qwen3-TTS 后可选 Vulkan。')

    def setup_models(self):
        if not available(self.root):
            self.open_models()
        else:
            self.pick_available()

    def pick_available(self):
        ready=available(self.root)
        current=voice_model(self.voice_panel.sid)
        if not ready:
            self.status.setText('请点击右侧「模型」安装配音模型。')
        elif current not in ready and not self.take:
            pick=next((k for k,v in ENGINE_MODELS.items() if v in ready),QWEN17 if 'clone17' in ready else QWEN)
            self.engine_combo.setCurrentText(pick)
            if pick in QWENS and ENGINE_MODELS[pick] not in ready:
                matching=[s for s in self.library.voices if engine_for(s)==pick]
                if matching:
                    self.voice_panel.select(matching[0])
                else:
                    self.voice_panel.filter(3)
                    self.status.setText('已安装克隆模型，点击「音色库」创建或导入个人音色。')

    def update_software_notice(self):
        ready=self.program_monitor.new_release
        brief=self.width()<1000
        self.software_btn.setText((' 新版' if brief else ' 发现新版') if ready else
                                  (' 更新' if brief else ' 软件更新'))
        hint='有新版本 '+self.program_monitor.release['version'] if ready else '设置软件更新地址并检查新版'
        self.software_btn.setToolTip('VideoVoice '+VERSION+' · '+hint)
        self.software_btn.setAccessibleName('软件更新 · '+hint)
        self.software_btn.setStyleSheet('background:#DCF5E9;color:#076B58;' if ready else '')

    def open_software(self):
        if self.busy or self.program_dialog or self.closing:
            return
        self.player.pause()
        dialog=self.program_dialog=ProgramDialog(self,self.program_monitor,Task)
        dialog.exec()
        self.program_dialog=None
        if dialog.restarting or self.closing:
            self.closing=True
            QTimer.singleShot(0,self.close)
        dialog.deleteLater()

    def update_notice(self):
        button=self.voice_panel.models_btn
        count=len(self.update_monitor.pending())
        button.setText('模型 •' if count else '模型')
        button.setToolTip(f'有 {count} 组模型更新，点击查看' if count else '安装、检查更新和回退本机模型')
        button.setStyleSheet('padding:4px 3px;'+('background:#DCF5E9;color:#076B58;' if count else ''))

    def open_lan(self):
        from lan_dialog import LanDialog
        dialog=LanDialog(self)
        dialog.exec()
        dialog.deleteLater()

    def stop_lan(self):
        if self.lan:
            self.lan.close()
            self.lan=None
            self.lan_btn.setText('局域网')

    def release_models(self):
        self.stop_lan()
        self.renderer.close()
        self.renderer.bank.kokoro.engine=None
        self.renderer.bank.melo=None
        self.renderer.bank.retry_gpu()

    def open_models(self,keys=(),owner=None):
        if self.busy or self.model_dialog:
            return
        self.player.pause()
        dialog=self.model_dialog=ModelDialog(owner or self,self.root,Task,keys,self.update_monitor,self.release_models)
        dialog.exec()
        self.model_dialog=None
        dialog.deleteLater()
        if self.closing:
            QTimer.singleShot(0,self.close)
        elif not keys:
            self.pick_available()

    def ensure_models(self,keys,owner=None):
        if not self.manage_models:
            return True
        missing=set(keys)-available(self.root)
        if missing:
            self.open_models(missing,owner)
        return not self.closing and set(keys)<=available(self.root)

    def switch_engine(self, key):
        if self.restoring or self.busy:
            return
        if self.manage_models:
            needed=ENGINE_MODELS[key]
            if key in QWENS and CLONE_MODELS[key] in available(self.root):
                needed=CLONE_MODELS[key]
            if not self.ensure_models([needed]):
                self.engine_combo.blockSignals(True)
                self.engine_combo.setCurrentText(engine_for(self.voice_panel.sid))
                self.engine_combo.blockSignals(False)
                return
        self.voice_panel.switch(key)
        if self.manage_models and key in QWENS and ENGINE_MODELS[key] not in available(self.root):
            matching=[s for s in self.library.voices if engine_for(s)==key]
            if matching and not is_personal(self.voice_panel.sid):
                self.voice_panel.select(matching[0])
            self.voice_panel.filter(3)
        if not self.uses_qwen():
            self.renderer.close()

    def switch_device(self, index):
        if self.restoring or self.busy:
            return
        self.preferred_device = self.device_combo.itemData(index)
        self.db.save('qwen_device',self.preferred_device)
        self.renderer.bank.retry_gpu()
        self.renderer.close()
        self.changed()

    def settings(self):
        return Settings(self.voice_panel.sid,self.speed.value(),self.volume.value(),self.gap.value()*10,
                        self.preferred_device if self.uses_qwen() else 'cpu')

    def reset(self):
        self.speed.setValue(100)
        self.volume.setValue(100)
        self.gap.setValue(25)

    def state(self):
        return fields(self.editor.toPlainText(), self.lines, self.settings())

    def save_draft(self):
        self.db.save('draft', self.state())
        self.db.save('draft_take', self.take.wav.parent.name if self.take else '')

    def restore(self,state,folder):
        self.restoring = True
        self.unload()
        text, self.lines, opts = from_fields(state)
        self.editor.setPlainText(text)
        self.speed.setValue(opts.speed)
        self.volume.setValue(opts.volume)
        self.gap.setValue(opts.gap//10)
        self.engine_combo.setCurrentText(opts.engine)
        self.preferred_device = self.db.get('qwen_device',opts.device)
        self.voice_panel.select(opts.sid)
        self.renderer.bank.retry_gpu()
        self.tab(0)
        self.restoring = False
        self.take = None
        self.update_info()
        if folder and re.fullmatch('[a-f0-9]{32}',folder):
            try:
                take = Take.open(self.data/'takes'/folder)
            except Exception:
                self.status.setText('文案已恢复，请重新生成配音。')
            else:
                self.take = take
                self.load_audio(take)
                self.export_btn.setEnabled(True)
                self.status.setText('已恢复配音  ·  '+label_for(opts.sid,self.library.voices))
        self.draft_timer.start()

    def text_changed(self):
        if self.restoring:
            return
        self.lines = revise(self.lines,self.editor.toPlainText())
        self.changed()

    def changed(self, *_):
        if self.restoring:
            return
        self.take = None
        if self.loaded:
            self.unload()
        self.export_btn.setEnabled(False)
        self.update_info()
        self.draft_timer.start()

    def update_info(self):
        self.sync_device()
        text = self.editor.toPlainText()
        chars = len(''.join(text.split()))
        self.count.setText(f'{chars:,} 字    ·    {len(self.lines)} 句')
        self.clear_btn.setEnabled(bool(text))
        self.preview_btn.setEnabled(bool(self.lines))
        self.generate_btn.setEnabled(bool(self.lines))
        self.status.setText(label_for(self.voice_panel.sid,self.library.voices)+'   ·   '+('准备生成' if self.lines else '等待输入文案'))
        if self.stack.currentIndex() == 1:
            self.refresh_table()

    def tab(self,index):
        self.stack.setCurrentIndex(index)
        (self.sentence_tab if index else self.text_tab).setChecked(True)
        self.preview_btn.setText(' 试听本句' if index else ' 试听首句')
        if index:
            self.refresh_table()

    def refresh_table(self):
        r = max(0,self.table.currentRow())
        self.table.setRowCount(len(self.lines))
        for i,line in enumerate(self.lines):
            self.table.setItem(i,0,item(str(i+1),True))
            text = item(line.text + ('   · 已校音' if line.reading else ''))
            if line.reading:
                text.setForeground(QColor(SEA))
                text.setToolTip('实际朗读   '+line.reading)
            self.table.setItem(i,1,text)
            self.table.setItem(i,2,item(label_for(line.sid,self.library.voices) if line.sid is not None else '跟随全局'))
        self.table.setVisible(bool(self.lines))
        self.no_lines.setVisible(not self.lines)
        self.edit_line.setEnabled(bool(self.lines))
        self.redo.setEnabled(bool(self.lines))
        if self.lines:
            self.table.selectRow(min(r,len(self.lines)-1))

    def adjust(self):
        i = self.table.currentRow()
        if i >= 0:
            dlg = LineDialog(self,i+1,self.lines[i],self.settings().sid)
            if dlg.exec() and self.lines[i] != dlg.result_line:
                self.lines[i] = dlg.result_line
                self.changed()
                self.status.setText('本句已调整，生成时会复用其他未修改的片段。')

    def regenerate(self):
        i = self.table.currentRow()
        if i >= 0:
            self.generate(force=i)

    def confirm_replace(self):
        if not self.editor.toPlainText().strip() or self.take:
            return True
        return QMessageBox.question(self,'替换当前文案','当前文案还未生成完整配音，确定替换吗？',
                                    QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,
                                    QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes

    def set_text(self,text):
        if self.confirm_replace():
            self.lines = []
            self.tab(0)
            self.editor.setPlainText(text)
            self.editor.setFocus()

    def example(self):
        self.set_text(EXAMPLE)

    def clear_text(self):
        if self.confirm_replace():
            self.tab(0)
            self.editor.clear()
            self.editor.setFocus()

    def browse(self):
        path, _ = QFileDialog.getOpenFileName(self,'导入文案（SRT 仅提取文字，按新配音重新计时）','',
                                              '文案及字幕 (*.txt *.srt)')
        if path:
            self.load_file(path)

    def load_file(self, path):
        path = Path(path)
        try:
            if path.suffix.lower() not in ('.txt','.srt'):
                raise ValueError('支持 .txt 和 .srt 文件。')
            text = read_script(path)
        except (OSError,ValueError) as e:
            QMessageBox.warning(self,'无法导入',str(e))
            return
        self.set_text(text)
        if path.suffix.lower()=='.srt' and self.editor.toPlainText()==text:
            self.status.setText('已提取字幕文字，时间轴会按新配音重新生成。')

    def unload(self):
        self.loaded = None
        self.player.stop()
        self.player.setSource(QUrl())
        self.play_btn.setEnabled(False)
        self.wave.load([])
        self.position(0)

    def load_audio(self, take, play=False):
        self.player.stop()
        self.loaded = take
        self.player.setSource(QUrl.fromLocalFile(str(take.wav.resolve())))
        self.play_btn.setEnabled(True)
        self.wave.load(take.peaks)
        self.position(0)
        if play:
            self.player.play()

    def position(self,value):
        total = self.loaded.ms if self.loaded else 0
        self.timer.setText(f'{clock(value)}  /  {clock(total)}')
        self.wave.position(value / max(1,total))

    def seek(self, fraction):
        if self.loaded and not self.busy:
            self.player.setPosition(int(fraction*self.loaded.ms))

    def play_toggle(self):
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
        elif self.loaded:
            self.player.play()

    def play_state(self, state):
        playing = state == QMediaPlayer.PlaybackState.PlayingState
        self.play_btn.setIcon(icon('pause' if playing else 'play','white'))

    def play_error(self, code, message):
        if self.loaded and message:
            self.status.setText('播放器无法打开音频，可尝试导出 WAV。')
            logging.warning('Media error %s: %s',code,message)

    def media_status(self, state):
        if state == QMediaPlayer.MediaStatus.EndOfMedia and self.take and self.loaded != self.take:
            QTimer.singleShot(0,self.back_to_mix)

    def back_to_mix(self):
        if self.take and not self.busy and self.loaded != self.take:
            self.load_audio(self.take)
            self.status.setText('试听结束  ·  已返回完整配音')

    def set_busy(self, busy, cancellable=True):
        self.busy = busy
        self.device_combo.setEnabled(not busy and self.uses_qwen())
        for w in (self.body,self.history_btn,self.batch_btn,self.engine_combo,self.benchmark_btn,self.software_btn):
            w.setEnabled(not busy)
        self.play_btn.setEnabled(not busy and self.loaded is not None)
        self.export_btn.setEnabled(not busy and self.take is not None)
        self.generate_btn.setText((' 取消生成' if cancellable else ' 导出中') if busy else ' 生成配音')
        if busy and self.measuring:
            self.generate_btn.setText(' 取消测速')
        self.generate_btn.setIcon(icon('stop' if busy else 'generate','white'))
        self.generate_btn.setEnabled(cancellable if busy else bool(self.lines))
        self.progress.setVisible(busy)
        self.wave.setVisible(not busy)

    def start(self, operation, done, message='正在准备本地语音引擎…', cancellable=True):
        if self.busy:
            return
        self.player.stop()
        self.set_busy(True, cancellable)
        self.progress.setRange(0,0)
        self.status.setText(message)
        self.began = time.monotonic()
        self.job = Task(operation)
        self.on_done = done
        self.job.report.connect(self.report)
        self.job.finished.connect(self.finished)
        self.job.start()

    def report(self, i, count, text):
        if not self.busy or self.stopping_speed or self.job.isInterruptionRequested():
            return
        self.progress.setRange(0,max(1,count))
        self.progress.setValue(i)
        if self.measuring:
            self.speed_dialog.report(i,text)
            self.status.setText('千问测速  ·  '+self.speed_dialog.phase.text())
        elif text.startswith('批量配音'):
            self.status.setText(text[:46])
        else:
            self.status.setText(f'正在合成  {min(i+1,count)} / {count}    {text[:24]}' if i<count else '正在合并配音…')

    def finished(self):
        job = self.job
        self.job = None
        self.set_busy(False)
        if self.measuring:
            self.measuring = False
            if self.closing or self.stopping_speed or job.cancelled:
                self.stopping_speed = False
                self.speed_dialog.active = False
                self.speed_dialog.reject()
                self.status.setText('已取消测速，保留原设置')
            elif job.error:
                self.speed_dialog.finish({},job.error)
                self.status.setText('测速未完成，保留原设置')
            else:
                self.on_done(job.result)
            job.deleteLater()
            if self.closing:
                self.close()
            return
        fallback = self.renderer.bank.warning if self.preferred_device=='vulkan' else ''
        if fallback:
            self.preferred_device = 'cpu'
            self.db.save('qwen_device','cpu')
            self.sync_device()
            self.draft_timer.start()
        if job.error:
            self.status.setText('操作未完成，请检查文案或模型。')
            if not self.closing:
                QMessageBox.warning(self,'操作未完成',job.error)
        elif job.cancelled:
            self.status.setText('已取消  ·  再次生成可复用已完成的片段')
        else:
            self.on_done(job.result)
        if fallback:
            self.status.setText(fallback+'  ·  '+self.status.text())
        job.deleteLater()
        if self.closing:
            self.close()

    def speed_tip(self, result):
        tip = '比较千问的 CPU 和 Vulkan 配音速度，自动选择更快的方式。\n不改变当前引擎和已有配音。'
        if result:
            def score(key):
                value = result[key]['seconds']
                return f'{value:.2f} 秒' if value is not None else '不可用'
            tip += f"\n上次测速    CPU  {score('cpu')}    Vulkan  {score('vulkan')}"
        self.benchmark_btn.setToolTip(tip)

    def benchmark(self):
        if self.busy or not self.ensure_models(['qwen']):
            return
        self.measuring = True
        self.stopping_speed = False
        self.speed_dialog = SpeedDialog(self)
        self.speed_dialog.show()
        def run(tell, stop):
            self.renderer.close()
            return compare(self.root,tell,stop)
        self.start(run,self.benchmark_done,'正在准备千问测速…')

    def cancel_benchmark(self):
        if self.measuring and self.job:
            self.stopping_speed = True
            self.job.requestInterruption()
            self.status.setText('正在停止测速…')

    def benchmark_done(self, result):
        winner = result['winner']
        if winner:
            self.preferred_device = winner
            self.db.save('qwen_device',winner)
            self.db.save('speed_result',result)
            self.renderer.bank.retry_gpu()
            self.sync_device()
            self.speed_tip(result)
            self.draft_timer.start()
            self.status.setText('测速完成  ·  千问已选择 '+NAMES[winner])
        else:
            self.status.setText('测速未完成，保留原设置')
        self.speed_dialog.finish(result)

    def generate_action(self):
        if self.measuring:
            self.speed_dialog.reject()
        elif self.busy:
            self.job.requestInterruption()
            self.generate_btn.setEnabled(False)
            self.status.setText('正在完成当前句，随后停止…')
        else:
            self.generate()

    def generate(self,force=-1):
        if self.busy or not self.lines:
            return
        opts = self.settings()
        lines = self.lines.copy()
        if not self.ensure_models({voice_model(line.sid or opts.sid) for line in lines}):
            return
        self.start(lambda tell,stop:self.renderer.render(lines,opts,tell,stop,force=force), self.generated)

    def generated(self,take):
        self.take = take
        self.load_audio(take)
        self.db.add(self.lines[0].text, self.state(), take.wav.parent.name)
        self.save_draft()
        self.export_btn.setEnabled(True)
        seconds = time.monotonic()-self.began
        summary = f'已生成 {len(self.lines)} 句  ·  时长 {take.ms/1000:.1f} 秒  ·  耗时 {seconds:.1f} 秒'
        if take.reused:
            summary += f'  ·  复用 {take.reused} 句'
        self.status.setText(summary)

    def manage_voices(self):
        if self.busy or self.voice_dialog:
            return
        self.player.pause()
        dlg=self.voice_dialog=VoiceDialog(self,Task)
        dlg.exec()
        self.voice_dialog=None
        panel=self.voice_panel
        voices=self.library.voices
        panel.favorites[:]=[sid for sid in panel.favorites if not is_personal(sid) or sid in voices]
        self.db.save('favorites',panel.favorites)
        if dlg.selected_sid in voices:
            self.engine_combo.blockSignals(True)
            self.engine_combo.setCurrentText(engine_for(dlg.selected_sid))
            self.engine_combo.blockSignals(False)
            panel.select(dlg.selected_sid)
        panel.refresh()
        self.update_info()
        if any(is_personal(s) and s not in voices for s in [panel.sid]+[line.sid for line in self.lines]):
            self.status.setText('个人音色已移除，请重新导入或更换该音色。已有配音仍可导出。')
        dlg.deleteLater()
        if self.closing:
            self.close()

    def preview_voice(self,sid):
        text = (self.lines[0].reading or self.lines[0].text) if self.lines else PREVIEW
        self.audition(Line(text,sid))

    def preview(self):
        if self.lines:
            i = max(0,self.table.currentRow()) if self.stack.currentIndex() else 0
            self.audition(self.lines[i])

    def audition(self,line):
        opts = self.settings()
        sid = line.sid or opts.sid
        if not self.ensure_models([voice_model(sid)]):
            return
        def ready(take):
            self.status.setText(f'试听  ·  {label_for(sid,self.library.voices)}  ·  耗时 {time.monotonic()-self.began:.1f} 秒' +
                                ('  ·  导出将使用完整配音' if self.take else ''))
            self.load_audio(take,True)
        self.start(lambda tell,stop:self.renderer.render([line],opts,tell,stop,preview=True),ready)

    def folder(self):
        return Path(self.db.get('export_dir', str(self.root/'exports')))

    def open_folder(self):
        try:
            path = self.folder()
            path.mkdir(exist_ok=True,parents=True)
            if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
                raise OSError(str(path))
        except OSError as e:
            QMessageBox.warning(self,'无法打开导出目录',str(e))

    def export(self):
        if self.busy or not self.take:
            return
        dlg = ExportDialog(self,self.folder(),self.lines[0].text)
        if not dlg.exec():
            return
        self.db.save('export_dir',str(dlg.target))
        base, fmts = available_base(dlg.base), dlg.selected
        def exported(paths):
            self.status.setText(f'已导出 {len(paths)} 个文件，点击右上角「导出目录」查看')
            self.show_export(paths)
        self.start(lambda *_:export_files(self.take,base,fmts), exported, '正在导出作品…',False)

    def show_export(self, paths, errors=None):
        msg = QMessageBox(self)
        msg.setWindowTitle('导出结果')
        msg.setText(f'成功导出 {len(paths)} 个文件' + (f'，{len(errors)} 份文案失败' if errors else ''))
        detail = [str(self.folder()),''] + [p.name for p in paths[:8]]
        if len(paths)>8:
            detail.append('…')
        if errors:
            detail.extend([''] + errors[:4])
        msg.setInformativeText('\n'.join(detail))
        msg.setTextFormat(Qt.TextFormat.PlainText)
        show = msg.addButton('打开文件夹',QMessageBox.ButtonRole.AcceptRole)
        msg.addButton('完成',QMessageBox.ButtonRole.RejectRole)
        msg.exec()
        if msg.clickedButton()==show:
            self.open_folder()

    def batch(self):
        if not self.ensure_models([voice_model(self.voice_panel.sid)]):
            return
        paths,_ = QFileDialog.getOpenFileNames(self,'选择多份文案或字幕','','文案及字幕 (*.txt *.srt)')
        if not paths:
            return
        dlg = ExportDialog(self,self.folder(),batch_count=len(paths))
        if not dlg.exec():
            return
        self.db.save('export_dir',str(dlg.target))
        target, formats, opts = dlg.target, dlg.selected, self.settings()
        def run(tell,stop):
            written, errors = [],[]
            for idx, name in enumerate(paths):
                path = Path(name)
                if stop():
                    raise Cancelled()
                try:
                    lines = [Line(t) for t in split_text(read_script(path))]
                    def progress(i,n,text):
                        tell(idx*100+round(100*i/n),len(paths)*100,
                             f'批量配音 {idx+1}/{len(paths)}   ·   {min(i+1,n)}/{n} 句   ·   {path.stem}')
                    take = self.renderer.render(lines, opts, progress, stop,preview=True)
                    written.extend(export_files(take,available_base(target/path.stem),formats))
                except Cancelled:
                    raise
                except Exception as e:
                    errors.append(f'{path.name}  ·  {e}')
            return written, errors
        def done(result):
            written,errors = result
            self.status.setText(f'批量配音完成，已导出 {len(written)} 个文件')
            self.show_export(written,errors)
        self.start(run,done)

    def history(self):
        self.player.pause()
        dlg = HistoryDialog(self,self.db)
        if dlg.exec() and self.confirm_replace():
            self.restore(*dlg.record[3:])

    def delete_take(self,rowid,folder):
        if self.take and self.take.wav.parent.name==folder:
            self.changed()
        self.db.remove(rowid)
        if re.fullmatch('[a-f0-9]{32}',folder):
            location = self.data / 'takes'/folder
            for name in ('voice.wav','voice.srt'):
                try:
                    (location/name).unlink(missing_ok=True)
                except OSError:
                    logging.warning('File in use %s', location)

    def closeEvent(self,event):
        if self.program_dialog:
            self.closing=True
            self.program_dialog.reject()
            event.ignore()
            return
        if self.model_dialog:
            self.closing=True
            self.model_dialog.reject()
            event.ignore()
            return
        if self.voice_dialog:
            self.closing=True
            self.voice_dialog.reject()
            event.ignore()
            return
        if self.busy:
            self.closing = True
            self.job.requestInterruption()
            event.ignore()
            self.status.setText('正在结束任务，请稍候…')
            return
        self.draft_timer.stop()
        self.save_draft()
        self.stop_lan()
        self.unload()
        self.renderer.close()
        self.db.close()
        super().closeEvent(event)


def cleanup(folder):
    # Only expire known generated previews and cached fragments. Never touch exports.
    import time
    for preview in (folder/'preview').glob('*'):
        if re.fullmatch('[a-f0-9]{32}',preview.name) and preview.is_dir() and not preview.is_symlink():
            try:
                for file in ('voice.wav','voice.srt'):
                    (preview/file).unlink(missing_ok=True)
                preview.rmdir()
            except OSError:
                pass
    deadline = time.time()-30*24*3600
    for clip in (folder/'cache').glob('*.pcm'):
        if re.fullmatch('[a-f0-9]{32}',clip.stem):
            try:
                if clip.stat().st_mtime<deadline:
                    clip.unlink()
            except OSError:
                pass


def main():
    os.chdir(ROOT)
    if '--probe-model' in sys.argv:
        from model_probe import run_probe
        return run_probe(ROOT,*sys.argv[2:]) if len(sys.argv)==4 else 2
    if '--check-upgrade' in sys.argv:
        try:
            from tempfile import TemporaryDirectory
            import sherpa_onnx, lameenc
            from lan import identity
            import segno
            if sys.argv[1:]!=['--check-upgrade',VERSION] or (ROOT/'backends'/'version.txt').read_text().strip()!=VERSION:
                return 3
            app=QApplication(sys.argv)
            configure(app)
            # Exercise packaged QR and TLS dependencies without opening a listener.
            segno.make(identity()[1])
            with TemporaryDirectory() as folder:
                probe=Studio(Path(folder))
                probe.close()
            return 0
        except Exception:
            return 4
    app = QApplication(sys.argv)
    configure(app)
    if '--self-test' in sys.argv:
        from verify_app import verify
        return verify(app, ROOT, Studio)
    try:
        data = ROOT/'data'
        data.mkdir(exist_ok=True)
        lock = QLockFile(str(data/'app.lock'))
        lock.setStaleLockTime(0)
        if not lock.tryLock(100):
            QMessageBox.information(None,'VideoVoice','配音助手已经打开，请查看任务栏。如果无法启动，请检查 data 目录写入权限。')
            return 0
        logging.basicConfig(filename=data/'app.log',level=logging.WARNING,encoding='utf-8',
                            format='%(asctime)s  %(levelname)s %(message)s')
        def problem(kind, error, tb):
            logging.error('Unexpected failure',exc_info=(kind,error,tb))
            QMessageBox.warning(None,'VideoVoice', f'操作未完成。\n{error}\n\n详情见 data/app.log')
        sys.excepthook = problem
        cleanup(data)
        window = Studio(manage_models=True)
        window.show()
        window.update_monitor.start()
        window.program_monitor.start()
        QTimer.singleShot(0,window.setup_models)
        try:
            message=previous_result(ROOT)
            if message:
                QTimer.singleShot(350,lambda:window.status.setText(message))
        except (OSError,ValueError):
            logging.exception('Unable to read previous software update result')
        result = app.exec()
        lock.unlock()
        return result
    except Exception as e:
        logging.exception('Startup error')
        QMessageBox.critical(None,'VideoVoice 无法启动',f'{e}\n请确认模型、runtime 和程序保存在同一目录，并允许写入项目文件夹。')
        return 1


if __name__ == '__main__':
    sys.exit(main())
