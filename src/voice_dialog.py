"""Create, audition and transfer local Qwen Base voices."""
from dataclasses import replace
from pathlib import Path
import sqlite3

from PySide6.QtCore import Qt, QBuffer, QIODevice, QUrl
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer, QMediaDevices
from PySide6.QtWidgets import (QWidget, QDialog, QLineEdit, QPlainTextEdit, QStackedWidget,
                               QFileDialog, QInputDialog, QHeaderView, QMessageBox, QProgressBar,
                               QMenu, QSizePolicy, QComboBox)

from dialogs import item,table_widget
from engine import safe_name,speakable
from engines import QwenWorker, Cancelled, RATE, engine_for, QWEN17
from voices import Voice,read_audio,clean_name,clean_text
from widgets import label,button,box,divider,frame,icon,SEA
from microphone import Recorder, wav_bytes

SAMPLE='你好，欢迎收听今天的视频解说。'
PROMPT='清晨的阳光穿过树叶，落在窗边的书桌上。推开窗，我听见远处传来清脆的鸟鸣。'
FILE_HINT='可直接录音，或选择 WAV、MP3、FLAC 文件'


def synthesize(root,device,profile,recording,name,text,sample,tell,stop,large=False):
    """References and previews stay in memory, outside the normal take and fragment caches."""
    pcm=None
    if profile is None:
        tell(0,3,'正在检查录音…')
        pcm=read_audio(root,recording)
    for mode in (['vulkan','cpu'] if device=='vulkan' else ['cpu']):
        if stop():
            raise Cancelled()
        worker=None
        try:
            device_name='Vulkan' if mode=='vulkan' else 'CPU'
            prefix='Vulkan 不可用，已改用 CPU  ·  ' if mode!=device else device_name+'  ·  '
            tell(1,3,prefix+'正在加载千问 '+('1.7B' if large else '0.6B')+' Base…')
            worker=QwenWorker(root,mode,clone=True,large=large)
            voice=profile
            if voice is None:
                tell(1,3,prefix+'正在提取音色特征…')
                features=worker.extract(pcm,stop,bool(text))
                voice=Voice.create(name,text,features)
            tell(2,3,prefix+'正在生成试听…')
            audio=worker.generate(sample,voice,stop)
            if stop():
                raise Cancelled()
            return voice,audio,mode
        except (OSError,RuntimeError,ValueError):
            if stop():
                raise Cancelled()
            if mode=='cpu':
                raise
        finally:
            if worker:
                worker.close()


class VoiceDialog(QDialog):
    def __init__(self,parent,task_class):
        super().__init__(parent)
        self.library=parent.library
        self.task_class=task_class
        self.selected_sid=self.job=self.pending=self.recording=None
        self.cancelled=False
        self.exit_after_stop=False
        self.setWindowTitle('个人音色库')
        self.setMinimumWidth(690)
        self.setStyleSheet('QPushButton#ghost:disabled {color:#8A9EA5; background:transparent;}')
        self.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,
                          parent.testAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen))
        self.player=QMediaPlayer(self)
        self.output=QAudioOutput(self)
        self.output.setMuted(parent.audio.isMuted())
        self.player.setAudioOutput(self.output)
        self.buffer=QBuffer(self)
        self.original=QBuffer(self)
        self.recorder=Recorder(self)
        self.recorder.meter.connect(self.show_level)
        self.recorder.ready.connect(self.recorded)
        self.recorder.failed.connect(self.recording_error)
        self.devices=QMediaDevices(self)
        layout=box(self,True,12,22)
        self.pages=QStackedWidget()
        self.pages.addWidget(self.list_page())
        self.pages.addWidget(self.clone_page())
        layout.addWidget(self.pages,1)
        layout.addWidget(divider())
        bar=box()
        self.message=label('','muted')
        self.message.setWordWrap(True)
        self.message.setMinimumHeight(38)
        self.message.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred)
        bar.addWidget(self.message,1)
        self.abort=button('取消任务',tag='outline',fn=self.cancel_job)
        self.abort.hide()
        bar.addWidget(self.abort)
        layout.addLayout(bar)
        self.progress=QProgressBar()
        self.progress.setRange(0,0)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(5)
        self.progress.hide()
        layout.addWidget(self.progress)
        self.player.errorOccurred.connect(lambda *_:self.message.setText('无法播放试听，请检查音频设备。'))
        self.refresh(parent.voice_panel.sid)
        self.note()
        self.devices.audioInputsChanged.connect(self.refresh_mics)
        self.finished.connect(self.clear_reference)

    def list_page(self):
        page=QWidget()
        layout=box(page,True,13)
        top=box()
        top.addWidget(label('我的音色','title'))
        self.count=label('','badge')
        top.addWidget(self.count)
        top.addStretch()
        self.import_btn=button('导入音色包','import','outline',self.import_pack)
        self.new_btn=button('克隆音色','mic','primary',self.new_voice)
        top.addWidget(self.import_btn)
        top.addWidget(self.new_btn)
        layout.addLayout(top)
        layout.addWidget(label('音色保存在本机，可用于整篇配音、逐句调整和批量配音。','muted'))
        self.table=table_widget(['音色名称','参考方式','模型'])
        self.table.horizontalHeader().setSectionResizeMode(0,QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(1,132)
        self.table.setColumnWidth(2,130)
        self.table.setMinimumHeight(194)
        self.table.doubleClicked.connect(lambda *_:self.use_voice())
        self.table.itemSelectionChanged.connect(self.selection)
        layout.addWidget(self.table,1)
        self.blank=frame()
        center=box(self.blank,True,10,20)
        center.addStretch()
        center.addWidget(label('添加第一个个人音色','heading',True))
        center.addWidget(label('用一段 3 至 30 秒的单人录音创建，也可以从另一台电脑导入。','muted',True))
        row=box()
        row.addStretch()
        row.addWidget(button('直接录音或选择文件','mic','soft',self.new_voice))
        row.addStretch()
        center.addLayout(row)
        center.addStretch()
        layout.addWidget(self.blank,1)
        actions=box(gap=4)
        self.try_btn=button('试听','play','soft',self.preview)
        self.rename_btn=button('重命名','edit',fn=self.rename)
        self.export_btn=button('导出音色包','export',fn=self.choose_export)
        self.delete_btn=button('删除','trash',fn=self.remove)
        self.use_btn=button('使用音色',tag='primary',fn=self.use_voice)
        self.tools=(self.try_btn,self.rename_btn,self.export_btn,self.delete_btn,self.use_btn)
        for b in self.tools[:-1]:
            actions.addWidget(b)
        actions.addStretch()
        actions.addWidget(button('关闭',tag='outline',fn=self.reject))
        actions.addWidget(self.use_btn)
        layout.addLayout(actions)
        return page

    def clone_page(self):
        page=QWidget()
        layout=box(page,True,10)
        title=box()
        title.addWidget(label('克隆音色','title'))
        title.addStretch()
        self.size_choice=QComboBox()
        self.size_choice.addItems(['千问 0.6B Base','千问 1.7B Base'])
        self.size_choice.setAccessibleName('克隆模型')
        self.size_choice.currentIndexChanged.connect(self.invalidate)
        title.addWidget(self.size_choice)
        layout.addLayout(title)
        layout.addWidget(label('请使用本人或已获授权的单人录音。时长 3 至 30 秒，建议 5 至 15 秒，避免背景音乐。','muted'))
        row=box()
        row.addWidget(label('麦克风'))
        self.mics=QComboBox()
        self.mics.setAccessibleName('选择麦克风')
        self.mics.setStyleSheet('QComboBox {font-size:13px; background:#F8FAFA;}')
        self.mics.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.mics.setMinimumContentsLength(8)
        self.mics.currentTextChanged.connect(self.mics.setToolTip)
        row.addWidget(self.mics,1)
        self.record_btn=button('开始录音','mic','soft',self.toggle_record)
        row.addWidget(self.record_btn)
        self.choose_btn=button('选择文件','folder','outline',self.choose_file)
        self.choose_btn.setMinimumWidth(100)
        row.addWidget(self.choose_btn)
        self.cancel_record_btn=button('取消录音',tag='outline',fn=self.cancel_record)
        self.cancel_record_btn.setMinimumWidth(100)
        self.cancel_record_btn.hide()
        row.addWidget(self.cancel_record_btn)
        layout.addLayout(row)
        self.input_status=QStackedWidget()
        status=QWidget()
        self.input_status.addWidget(status)
        monitor=QWidget()
        self.input_status.addWidget(monitor)
        meter=box(monitor)
        self.elapsed=label('','numeric',True)
        self.elapsed.setFixedWidth(113)
        meter.addWidget(self.elapsed)
        meter.addWidget(label('输入音量','muted'))
        self.level=QProgressBar()
        self.level.setRange(0,100)
        self.level.setAccessibleName('麦克风输入音量')
        self.level.setTextVisible(False)
        self.level.setFixedHeight(9)
        meter.addWidget(self.level,1)
        row=box(status)
        self.file_label=label(FILE_HINT,'modelInfo')
        self.file_label.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred)
        row.addWidget(self.file_label,1)
        self.source_btn=button('听原音','play','ghost',self.play_source)
        row.addWidget(self.source_btn)
        self.wav_btn=button('另存 WAV','export','outline',self.save_wav)
        self.wav_btn.hide()
        row.addWidget(self.wav_btn)
        self.input_status.setSizePolicy(QSizePolicy.Policy.Preferred,QSizePolicy.Policy.Fixed)
        layout.addWidget(self.input_status)
        self.name=QLineEdit()
        self.name.setMaxLength(32)
        self.name.setPlaceholderText('例如  频道旁白')
        row=box()
        row.addWidget(label('音色名称'))
        row.addWidget(self.name,1)
        layout.addLayout(row)
        desc=box()
        desc.addWidget(label('录音原文'))
        desc.addWidget(label('可选，建议准确填写，有助于还原语气。','muted'))
        desc.addStretch()
        self.prompt_btn=button('填入朗读示例',tag='ghost',fn=lambda:self.transcript.setPlainText(PROMPT))
        desc.addWidget(self.prompt_btn)
        layout.addLayout(desc)
        self.transcript=QPlainTextEdit()
        self.transcript.setAccessibleName('录音原文')
        self.transcript.setPlaceholderText('填写录音里实际说的话。留空时仅提取说话人的音色。')
        self.transcript.setStyleSheet('border:1px solid #D2DFE3; border-radius:8px; padding:6px; font-size:14px;')
        self.transcript.setFixedHeight(78)
        self.transcript.textChanged.connect(self.invalidate)
        self.transcript.textChanged.connect(self.update_prompt)
        layout.addWidget(self.transcript)
        self.sample=QLineEdit(SAMPLE)
        self.sample.setMaxLength(50)
        self.sample.setPlaceholderText('用一句新文案检查克隆效果')
        row=box()
        row.addWidget(label('试听文案'))
        row.addWidget(self.sample,1)
        layout.addLayout(row)
        layout.addStretch()
        actions=box()
        actions.addWidget(button('返回音色库','left',fn=self.back))
        actions.addStretch()
        self.replay=button('再听一次','play','ghost',self.play_buffer)
        self.clone_btn=button('克隆并试听','mic','soft',self.preview)
        self.save_btn=button('保存音色',tag='primary',fn=self.save)
        for b in (self.replay,self.clone_btn,self.save_btn):
            actions.addWidget(b)
        layout.addLayout(actions)
        return page

    def note(self):
        self.message.setText('双击音色即可使用。点击“克隆音色”可以用麦克风录音或导入文件。')

    def current(self):
        row=self.table.currentRow()
        return self.library.voices.get(self.ids[row]) if 0<=row<len(self.ids) else None

    def selection(self):
        for b in self.tools:
            b.setEnabled(self.current() is not None)

    def refresh(self,selected=None):
        self.ids=list(self.library.voices)
        self.count.setText(f'{len(self.ids)} 个')
        self.table.setRowCount(len(self.ids))
        for row,sid in enumerate(self.ids):
            v=self.library.voices[sid]
            for c,value in enumerate([v.name,'录音与原文' if v.transcript else '仅音色','千问 1.7B' if v.large else '千问 0.6B']):
                self.table.setItem(row,c,item(value))
        self.table.setVisible(bool(self.ids))
        self.blank.setVisible(not self.ids)
        for b in self.tools:
            b.setVisible(bool(self.ids))
        if self.ids:
            self.table.selectRow(self.ids.index(selected) if selected in self.ids else 0)
        self.selection()

    def new_voice(self):
        self.clear_reference()
        self.size_choice.setCurrentIndex(int(engine_for(self.parent().voice_panel.sid)==QWEN17))
        self.pages.setCurrentIndex(1)
        self.file_label.setText(FILE_HINT)
        self.file_label.setToolTip('')
        self.name.clear()
        self.transcript.clear()
        self.sample.setText(SAMPLE)
        self.refresh_mics()
        self.message.setText('点击“开始录音”才会启用麦克风。原始录音只在本次窗口中保留，可另存 WAV。')

    def clear_reference(self):
        self.recorder.cancel()
        self.recording=None
        self.invalidate()

    def refresh_mics(self):
        if self.pages.currentIndex()!=1:
            return
        selected=self.mics.currentData()
        self.inputs=QMediaDevices.audioInputs()
        ids=[bytes(d.id()) for d in self.inputs]
        if self.recorder.active and selected not in ids:
            self.recorder.fail('麦克风已断开，已停止录音。请检查连接或选择其他设备。')
        self.mics.clear()
        if self.inputs:
            for d,key in zip(self.inputs,ids):
                self.mics.addItem(('默认 · ' if d.isDefault() else '')+d.description(),key)
            default=next((i for i,d in enumerate(self.inputs) if d.isDefault()),0)
            self.mics.setCurrentIndex(ids.index(selected) if selected in ids else default)
        else:
            self.mics.addItem('未检测到麦克风，请连接设备')
        self.record_controls()

    def update_prompt(self):
        self.prompt_btn.setEnabled(not self.recorder.active and not self.transcript.toPlainText().strip())

    def record_controls(self):
        active=self.recorder.active
        recorded=isinstance(self.recording,bytes)
        self.mics.setEnabled(not active and bool(self.inputs))
        self.record_btn.setEnabled(bool(self.inputs))
        self.record_btn.setText(' 停止录音' if active else (' 重新录音' if recorded else ' 开始录音'))
        self.record_btn.setIcon(icon('stop','#BC393D') if active else icon('mic',SEA))
        self.record_btn.setStyleSheet(
            'QPushButton#soft {background:#FCE8E7; color:#A32731;}'
            'QPushButton#soft:hover {background:#F9DADA;}' if active else '')
        self.input_status.setCurrentIndex(int(active))
        self.cancel_record_btn.setVisible(active)
        self.choose_btn.setVisible(not active)
        self.choose_btn.setEnabled(not active)
        self.source_btn.setEnabled(not active and self.recording is not None)
        self.wav_btn.setVisible(not active and recorded)
        self.clone_btn.setEnabled(not active)
        self.save_btn.setEnabled(not active and self.pending is not None)
        self.replay.setEnabled(not active and self.pending is not None)
        self.transcript.setReadOnly(active)
        self.update_prompt()

    def toggle_record(self):
        if self.recorder.active:
            self.recorder.poll(finish=True)
            return
        if self.job or not self.inputs:
            return
        self.stop_sound()
        self.recorder.start(self.inputs[self.mics.currentIndex()])
        if self.recorder.active:
            self.show_level(0,0)
            self.record_controls()
            self.message.setText('正在录音，请自然朗读。录满 3 秒后可停止，30 秒自动停止。')

    def show_level(self,seconds,level):
        self.elapsed.setText(f'{seconds:.1f} s  /  30 s')
        self.level.setValue(level)

    def cancel_record(self):
        self.recorder.cancel()
        self.recording_error('本次录音已取消。')

    def recording_error(self,text):
        self.record_controls()
        self.message.setText(text+(' 已保留原录音。' if self.recording else ''))

    def recorded(self,audio,seconds):
        self.invalidate()
        self.recording=audio
        self.file_label.setText(f'麦克风录音  ·  {seconds:.1f} 秒')
        self.file_label.setToolTip('录音暂存在内存中，返回音色库或关闭窗口后释放。')
        if not self.name.text().strip():
            self.name.setText('我的旁白')
        self.record_controls()
        self.message.setText('可以点“听原音”检查录音。核对录音原文后点击“克隆并试听”。')

    def save_wav(self):
        if not isinstance(self.recording,bytes) or self.recorder.active:
            return
        path,_=QFileDialog.getSaveFileName(self,'另存麦克风录音',safe_name(self.name.text())+'.wav','WAV 音频 (*.wav)')
        if not path:
            return
        dest=Path(path)
        if dest.suffix.lower()!='.wav':
            dest=dest.with_name(dest.name+'.wav')
            if dest.exists():
                self.message.setText('同名文件已存在，请换一个文件名。')
                return
        try:
            dest.write_bytes(self.recording)
            self.message.setText('录音已保存到 '+str(dest))
        except OSError as exc:
            self.message.setText(f'无法保存录音。{exc}')

    def invalidate(self):
        self.pending=None
        self.save_btn.setEnabled(False)
        self.replay.setEnabled(False)
        self.clone_btn.setText(' 克隆并试听')
        self.stop_sound()
        self.buffer.setData(b'')

    def choose_file(self):
        path,_=QFileDialog.getOpenFileName(self,'选择参考录音','','录音文件 (*.wav *.mp3 *.flac)')
        if path:
            self.set_file(Path(path))

    def set_file(self,path):
        if self.recording and self.recording!=path:
            self.transcript.clear()
        self.invalidate()
        self.recording=path
        self.file_label.setText(self.file_label.fontMetrics().elidedText(path.name,Qt.TextElideMode.ElideMiddle,310))
        self.file_label.setToolTip(str(path))
        self.record_controls()
        if not self.name.text().strip():
            self.name.setText(path.stem[:32])
        self.message.setText('核对原文后点「克隆并试听」，满意再保存。')

    def back(self):
        self.clear_reference()
        self.pages.setCurrentIndex(0)
        self.note()

    def stop_sound(self):
        self.player.stop()
        self.player.setSource(QUrl())
        self.buffer.close()
        self.original.close()
        self.original.setData(b'')

    def play_source(self):
        self.stop_sound()
        if isinstance(self.recording,bytes):
            self.original.setData(self.recording)
            self.original.open(QIODevice.OpenModeFlag.ReadOnly)
            self.player.setSourceDevice(self.original,QUrl('microphone.wav'))
        elif self.recording:
            self.player.setSource(QUrl.fromLocalFile(str(self.recording.resolve())))
        else:
            return
        self.player.play()

    def play_buffer(self):
        self.stop_sound()
        self.buffer.open(QIODevice.OpenModeFlag.ReadOnly)
        self.player.setSourceDevice(self.buffer,QUrl('sample.wav'))
        self.player.play()

    def preview(self):
        if self.job or self.recorder.active:
            return
        creating=self.pages.currentIndex()==1
        profile=self.pending if creating else self.current()
        try:
            if creating and not self.recording:
                raise ValueError('请先用麦克风录音，或选择已有的录音文件。')
            if not creating and not profile:
                return
            name=clean_name(self.name.text()) if creating else profile.name
            text=clean_text(self.transcript.toPlainText()) if creating else profile.transcript
            sample=self.sample.text().strip() if creating else SAMPLE
            if not speakable(sample):
                raise ValueError('请填写可朗读的试听文案。')
        except ValueError as exc:
            self.message.setText(str(exc))
            return
        self.stop_sound()
        studio=self.parent()
        large=self.size_choice.currentIndex()==1 if creating else profile.large
        if not studio.ensure_models(['clone17' if large else 'clone'],self):
            return
        device=studio.preferred_device
        recording=self.recording
        self.cancelled=False
        def run(tell,stop):
            studio.renderer.close()
            args=(studio.root,device,profile,recording,name,text,sample,tell,stop)
            return synthesize(*args,large=True) if large else synthesize(*args)
        self.job=self.task_class(run)
        self.job.report.connect(self.report)
        self.job.finished.connect(self.completed)
        self.pages.setEnabled(False)
        self.message.setText('正在准备本地引擎…')
        self.progress.show()
        self.abort.setEnabled(True)
        self.abort.show()
        self.job.start()

    def report(self,i,total,text):
        if self.job and not self.cancelled:
            self.message.setText(text)

    def cancel_job(self):
        if self.job:
            self.cancelled=True
            self.job.requestInterruption()
            self.abort.setEnabled(False)
            self.message.setText('正在停止…')

    def completed(self):
        job,self.job=self.job,None
        self.pages.setEnabled(True)
        self.progress.hide()
        self.abort.hide()
        job.deleteLater()
        if self.exit_after_stop:
            self.reject()
            return
        if job.cancelled or self.cancelled:
            self.message.setText('已取消本次试听，未新增音色。')
            return
        if job.error:
            self.message.setText(job.error)
            return
        voice,audio,mode=job.result
        if self.pages.currentIndex()==1:
            self.pending=voice
            self.save_btn.setEnabled(True)
            self.replay.setEnabled(True)
            self.clone_btn.setText(' 重新合成')
        label='CPU' if mode=='cpu' else 'Vulkan'
        if mode!=self.parent().preferred_device:
            label='Vulkan 不可用，本次使用 CPU'
        note='确认效果后点「保存音色」。' if self.pending else voice.name
        self.message.setText(f'{label}  ·  试听 {len(audio)/RATE:.1f} 秒    {note}')
        self.buffer.setData(wav_bytes(audio,RATE))
        self.play_buffer()

    def save(self):
        if self.pending is None:
            return
        try:
            v=replace(self.pending,name=clean_name(self.name.text()))
            exists=v.sid in self.library.voices
            sid=self.library.add(v)
        except (ValueError,sqlite3.Error) as exc:
            self.message.setText(str(exc))
            return
        self.back()
        self.refresh(sid)
        name=self.library.voices[sid].name
        self.message.setText(('已存在相同音色，已选中' if exists else '已保存')+f'「{name}」，点击「使用音色」开始配音。')

    def use_voice(self):
        if self.current() and not self.job:
            self.selected_sid=self.current().sid
            self.accept()

    def rename(self):
        v=self.current()
        name,ok=QInputDialog.getText(self,'重命名音色','音色名称',text=v.name)
        if ok:
            try:
                self.library.rename(v.sid,name)
                self.refresh(v.sid)
                self.message.setText('已更新音色名称。')
            except (ValueError,sqlite3.Error) as exc:
                self.message.setText(str(exc))

    def remove(self):
        v=self.current()
        if QMessageBox.question(self,'删除个人音色','确认从本机移除此音色？已有作品仍可播放和导出。'
                                '再次合成需要重新导入或更换音色。',
                                QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,
                                QMessageBox.StandardButton.No)==QMessageBox.StandardButton.Yes:
            self.stop_sound()
            self.library.remove(v.sid)
            self.refresh()
            self.message.setText('已从本机音色库移除。')

    def import_pack(self):
        path,_=QFileDialog.getOpenFileName(self,'导入个人音色','','VideoVoice 音色包 (*.vvpack)')
        if not path:
            return
        try:
            added=self.library.import_pack(path)
            self.refresh(added[0] if added else None)
            self.message.setText(f'已导入 {len(added)} 个音色，重复项自动跳过，同名音色自动编号。')
        except (OSError,ValueError,sqlite3.Error) as exc:
            self.message.setText(str(exc))

    def choose_export(self):
        if len(self.ids)==1:
            return self.export_pack(False)
        menu=QMenu(self)
        one=menu.addAction('导出选中的音色')
        all_voices=menu.addAction(f'导出全部音色（{len(self.ids)} 个）')
        action=menu.exec(self.export_btn.mapToGlobal(self.export_btn.rect().bottomLeft()))
        if action in (one,all_voices):
            self.export_pack(action==all_voices)
        menu.deleteLater()

    def export_pack(self,all_voices):
        ids=self.ids if all_voices else [self.current().sid]
        if QMessageBox.question(self,'导出音色包',
                f'导出 {len(ids)} 个音色？音色包包含可复现声音的特征和已填写的录音原文。'
                '请妥善保管，仅传给可信且获授权的使用者。',
                QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No)!=QMessageBox.StandardButton.Yes:
            return
        name='我的音色' if all_voices else safe_name(self.current().name)
        path,_=QFileDialog.getSaveFileName(self,'保存音色包',name+'.vvpack','VideoVoice 音色包 (*.vvpack)')
        if path:
            try:
                dest=Path(path)
                if dest.suffix.lower()!='.vvpack':
                    dest=dest.with_name(dest.name+'.vvpack')
                    if dest.exists():
                        raise ValueError('同名文件已存在，请换一个文件名。')
                self.library.export_pack(dest,ids)
                self.message.setText(f'已导出 {len(ids)} 个音色。另一台电脑打开「音色库 → 导入音色包」即可。')
            except (OSError,ValueError) as exc:
                self.message.setText(str(exc))

    def reject(self):
        if self.job:
            self.exit_after_stop=True
            self.cancel_job()
        else:
            super().reject()
