"""Secondary windows for exporting, revising narration and re-opening earlier takes."""
from pathlib import Path

from PySide6.QtCore import Qt, QElapsedTimer, QTimer
from PySide6.QtWidgets import (
    QDialog, QLineEdit, QFileDialog, QComboBox, QCheckBox, QMessageBox, QTableWidget,
    QTableWidgetItem, QHeaderView, QAbstractItemView, QProgressBar, QGridLayout)

from benchmark import SAMPLE, SPEAKER, RUNS, DEVICES, NAMES, TOTAL
from engine import Line, safe_name, speakable
from engines import ENGINES, QWEN, label_for, engine_for, voices_for, voice_code, voice_name
from widgets import box, label, button, divider, frame, MID


def table_widget(headers):
    table = QTableWidget(0, len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.verticalHeader().setVisible(False)
    table.verticalHeader().setDefaultSectionSize(44)
    table.setShowGrid(False)
    table.setWordWrap(False)
    table.horizontalHeader().setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    return table


def item(text, centered=False):
    it = QTableWidgetItem(text)
    it.setToolTip(text)
    if centered:
        it.setTextAlignment(MID)
    return it


class SpeedDialog(QDialog):
    """One comparison, with both modes measured on exactly the same voice and text."""
    def __init__(self, parent):
        super().__init__(parent)
        self.active = True
        self.setWindowTitle('一键测速')
        self.setWindowModality(Qt.WindowModality.WindowModal)
        self.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,
                          parent.testAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen))
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setFixedWidth(548)
        layout = box(self, True, 13, 24)
        head = box()
        head.addWidget(label('千问配音测速','title'))
        head.addStretch()
        head.addWidget(label('Qwen3-TTS   ·   '+voice_name(SPEAKER),'badge'))
        layout.addLayout(head)
        layout.addWidget(label('测试文案    '+SAMPLE, 'modelInfo'))
        layout.addWidget(label(f'每种方式预热 1 次，再合成 {RUNS} 次。按耗时中位数选择，越短越好。','muted'))

        table = frame()
        grid = QGridLayout(table)
        grid.setContentsMargins(16,12,16,12)
        grid.setSpacing(10)
        headers = ['运行方式'] + [f'第 {i+1} 次' for i in range(RUNS)] + ['中位数']
        for col, title in enumerate(headers):
            grid.addWidget(label(title,'subtle',col>0),0,col)
            grid.setColumnStretch(col,1)
        grid.addWidget(divider(),1,0,1,len(headers))
        self.cells = {}
        for row, device in enumerate(DEVICES,2):
            grid.addWidget(label(NAMES[device],'heading'),row,0)
            cells = [label('—','',True) for _ in range(RUNS)] + [label('—','numeric',True)]
            for col, cell in enumerate(cells,1):
                grid.addWidget(cell,row,col)
            self.cells[device] = cells
        layout.addWidget(table)
        status = box()
        self.phase = label('准备测速…','heading')
        self.elapsed = label('','muted')
        status.addWidget(self.phase)
        status.addStretch()
        status.addWidget(self.elapsed)
        layout.addLayout(status)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(6)
        self.progress.setRange(0,TOTAL)
        layout.addWidget(self.progress)
        self.detail = label('测速期间请尽量避免同时剪辑、渲染或运行游戏。','muted')
        self.detail.setWordWrap(True)
        self.detail.setMinimumHeight(38)
        layout.addWidget(self.detail)
        actions = box()
        actions.addStretch()
        self.cancel = button('取消测速',tag='outline',fn=self.reject)
        self.done_btn = button('完成',tag='primary',fn=self.accept)
        self.done_btn.hide()
        for b in (self.cancel, self.done_btn):
            b.setFixedSize(106,36)
            actions.addWidget(b)
        layout.addLayout(actions)
        self.clock = QElapsedTimer()
        self.clock.start()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(500)
        self.tick()

    def tick(self):
        self.elapsed.setText(f'总用时 {self.clock.elapsed()//1000} 秒')

    def show_row(self, device, row):
        cells = self.cells[device]
        for cell, seconds in zip(cells,row['runs']):
            cell.setText(f'{seconds:.2f} s')
        if row.get('error'):
            cells[-1].setText('不可用')
            cells[-1].setToolTip(row['error'])
        elif row.get('seconds') is not None:
            cells[-1].setText(f"{row['seconds']:.2f} s")

    def report(self, step, info):
        self.progress.setValue(step)
        self.show_row(info['device'],info)
        self.phase.setText(NAMES[info['device']]+'   ·   '+info['phase'])

    def finish(self, result, error=''):
        self.active = False
        self.timer.stop()
        self.tick()
        self.progress.setValue(TOTAL)
        self.cancel.hide()
        self.done_btn.show()
        self.done_btn.setFocus()
        winner = result.get('winner')
        notes = []
        if error:
            notes.append(error)
        else:
            for device in DEVICES:
                row = result[device]
                self.show_row(device,row)
                if row['error']:
                    notes.append(NAMES[device]+'  '+row['error'])
        if winner:
            self.phase.setText('千问已自动选择 '+NAMES[winner])
            self.cells[winner][-1].setStyleSheet('background:#D8F4EC; color:#057567')
            other = 'cpu' if winner=='vulkan' else 'vulkan'
            a, b = result[winner]['seconds'], result[other]['seconds']
            if b is not None:
                if a==b:
                    notes.append('两种方式用时相同，优先使用 CPU。')
                else:
                    notes.append(f'相比 {NAMES[other]}，合成耗时减少 {(1-a/b):.1%}。')
            notes.append('已保存选择。' if self.parent().uses_qwen() else '当前引擎不变，使用千问时生效。')
        else:
            self.phase.setText('测速未完成，保留原设置')
        summary = '  '.join(notes)
        if winner and all(result[d].get('audio') for d in DEVICES):
            lengths = '    '.join(f"{NAMES[d]}  {result[d]['audio']:.2f} 秒" for d in DEVICES)
            summary += '\n样音时长    '+lengths
        self.detail.setText(summary)
        self.adjustSize()

    def reject(self):
        if self.active:
            self.cancel.setEnabled(False)
            self.phase.setText('正在停止测速…')
            self.parent().cancel_benchmark()
        else:
            super().reject()


class LineDialog(QDialog):
    def __init__(self, parent, number, line, default_sid):
        super().__init__(parent)
        self.setWindowTitle('逐句调整')
        self.setMinimumWidth(484)
        self.original = line.text
        layout = box(self, True, 12, 24)
        layout.addWidget(label(f'调整第 {number} 句', 'title'))
        layout.addWidget(label('字幕原文','muted'))
        title = label(line.text)
        title.setWordWrap(True)
        layout.addWidget(title)
        layout.addWidget(divider())
        layout.addWidget(label('本句音色','heading'))
        self.voice = QComboBox()
        personal=parent.library.voices
        self.voice.addItem(f'跟随全局音色  ·  {label_for(default_sid,personal)}', None)
        for sid in personal:
            self.voice.addItem('我的音色  ·  '+voice_name(sid,personal),sid)
        first = engine_for(default_sid)
        for key in [first] + [e for e in ENGINES if e!=first]:
            for sid in voices_for(key):
                self.voice.addItem(f'{label_for(sid)}    {voice_code(sid)}', sid)
        index=0 if line.sid is None else self.voice.findData(line.sid)
        if index<0:
            self.voice.addItem('音色已移除，请重新选择',line.sid)
            index=self.voice.count()-1
        self.voice.setCurrentIndex(index)
        layout.addWidget(self.voice)
        layout.addWidget(label('单独指定音色后，切换全局引擎会保留本句的引擎和音色。','subtle'))
        layout.addWidget(label('朗读文本','heading'))
        self.reading = QLineEdit(line.reading)
        self.reading.setPlaceholderText(line.text)
        self.reading.setMaxLength(80)
        layout.addWidget(self.reading)
        layout.addWidget(label('留空按原文朗读。可用同音字纠正读音，字幕会保留原文。', 'muted'))
        layout.addSpacing(4)
        actions = box()
        actions.addWidget(button('恢复默认', 'reset', fn=self.reset))
        actions.addStretch()
        actions.addWidget(button('取消',tag='outline',fn=self.reject))
        actions.addWidget(button('应用调整',tag='primary',fn=self.confirm))
        layout.addLayout(actions)

    def reset(self):
        self.reading.clear()
        self.voice.setCurrentIndex(0)

    def confirm(self):
        text = self.reading.text().strip()
        if text and not speakable(text):
            QMessageBox.warning(self,'检查朗读文本','请输入可以朗读的文字，或留空恢复原文。')
            return
        self.result_line = Line(self.original, self.voice.currentData(), text if text != self.original else '')
        self.accept()


class ExportDialog(QDialog):
    def __init__(self, parent, folder, name='', batch_count=0):
        super().__init__(parent)
        self.batch = batch_count
        self.setWindowTitle('批量配音' if batch_count else '导出作品')
        self.setMinimumWidth(500)
        layout = box(self,True,13,24)
        layout.addWidget(label(f'批量生成 {batch_count} 份配音' if batch_count else '导出配音','title'))
        if batch_count:
            layout.addWidget(label('使用当前全局音色和语音参数。每份文件单独生成，以原文件名导出。','muted'))
        else:
            layout.addWidget(label('文件名'))
            self.filename = QLineEdit(safe_name(name))
            self.filename.setMaxLength(64)
            layout.addWidget(self.filename)
        layout.addWidget(label('导出位置'))
        folder_bar = box()
        self.directory = QLineEdit(str(folder))
        self.directory.setReadOnly(True)
        folder_bar.addWidget(self.directory,1)
        folder_bar.addWidget(button('浏览','folder','outline',self.choose))
        layout.addLayout(folder_bar)
        layout.addWidget(divider())
        layout.addWidget(label('文件格式','heading'))
        self.formats = {}
        for suffix, caption, enabled in [('wav','WAV    无损音频，适合导入剪辑软件', True),
                                          ('mp3','MP3    压缩音频，方便传输', False),
                                          ('srt','SRT     按实际配音时长生成的分句字幕',True)]:
            check = QCheckBox(caption)
            check.setChecked(enabled)
            self.formats[suffix] = check
            layout.addWidget(check)
        layout.addWidget(label('同名文件将自动添加编号，保留已有文件。','muted'))
        layout.addSpacing(6)
        actions = box()
        actions.addStretch()
        actions.addWidget(button('取消', tag='outline', fn=self.reject))
        actions.addWidget(button('开始批量配音' if batch_count else '导出', 'export','primary', self.confirm))
        layout.addLayout(actions)

    def choose(self):
        path = QFileDialog.getExistingDirectory(self,'选择导出位置', self.directory.text())
        if path:
            self.directory.setText(str(Path(path)))

    def confirm(self):
        self.selected = [k for k, w in self.formats.items() if w.isChecked()]
        if not self.selected:
            QMessageBox.information(self,'文件格式','请至少选择一种导出格式。')
            return
        self.target = Path(self.directory.text())
        try:
            self.target.mkdir(parents=True,exist_ok=True)
        except OSError as e:
            QMessageBox.warning(self, '无法使用此文件夹', str(e))
            return
        if not self.batch:
            self.base = self.target / safe_name(self.filename.text())
        self.accept()


class HistoryDialog(QDialog):
    def __init__(self, parent, db):
        super().__init__(parent)
        self.db = db
        self.setWindowTitle('历史记录')
        self.resize(740,490)
        layout = box(self,True,14,22)
        layout.addWidget(label('历史记录','title'))
        layout.addWidget(label('完整配音会自动保存在本机。双击可恢复文案、音色和生成结果。','muted'))
        self.table = table_widget(['生成时间','文案','默认音色','句数'])
        self.table.setColumnWidth(0,172)
        self.table.setColumnWidth(2,178)
        self.table.setColumnWidth(3,60)
        self.table.horizontalHeader().setSectionResizeMode(1,QHeaderView.ResizeMode.Stretch)
        self.table.doubleClicked.connect(lambda _: self.open_row())
        layout.addWidget(self.table,1)
        self.empty = label('还没有生成记录', 'muted', True)
        layout.addWidget(self.empty,1)
        bar = box()
        self.remove = button('删除记录','trash',fn=self.delete_row)
        bar.addWidget(self.remove)
        bar.addStretch()
        bar.addWidget(button('关闭',tag='outline',fn=self.reject))
        self.choose = button('恢复配音','history','primary',self.open_row)
        bar.addWidget(self.choose)
        layout.addLayout(bar)
        self.refresh()

    def refresh(self):
        self.records = self.db.history()
        self.table.setRowCount(len(self.records))
        for r, (_, created, title, state, _) in enumerate(self.records):
            for c, value in enumerate((created,title,label_for(state['opts']['sid'],self.parent().library.voices),str(len(state['lines'])))):
                self.table.setItem(r,c,item(value))
        self.table.setVisible(bool(self.records))
        self.empty.setVisible(not self.records)
        self.choose.setEnabled(bool(self.records))
        self.remove.setEnabled(bool(self.records))
        if self.records:
            self.table.selectRow(0)

    def open_row(self):
        i = self.table.currentRow()
        if i >= 0:
            self.record = self.records[i]
            self.accept()

    def delete_row(self):
        i = self.table.currentRow()
        if i >= 0 and QMessageBox.question(self,'删除记录','删除这次配音的本机记录和音频？已导出的文件会保留。',
                                          QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,
                                          QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes:
            record = self.records[i]
            self.parent().delete_take(record[0], record[-1])
            self.refresh()
