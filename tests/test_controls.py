"""Drive widgets and real worker signals. All files are confined to pytest's temporary folder."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from pathlib import Path
import time

import numpy as np
import pytest
from PySide6.QtCore import Qt, QPoint, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox, QFileDialog

from app import Studio, configure, cleanup
from engine import RATE, Line, Settings
from dialogs import LineDialog, ExportDialog, HistoryDialog


@pytest.fixture
def studio(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    configure(app)
    window = Studio(tmp_path)
    window.resize(1050,680)
    window.renderer.synth = lambda *_: np.full(RATE, .1, dtype='float32')
    window.audio.setMuted(True)
    window.show()
    QTest.qWait(40)
    monkeypatch.setattr(QMessageBox, 'question', lambda *a: QMessageBox.StandardButton.Yes)
    yield window
    wait(window)
    window.close()
    QTest.qWait(15)


def wait(w):
    until = time.monotonic()+12
    while w.busy:
        assert time.monotonic()<until
        QTest.qWait(15)


def test_voice_buttons(studio):
    w = studio
    panel = w.voice_panel
    panel.group.button(1).click()
    panel.nxt.click()
    card = panel.cards[0]
    assert card.sid == 64
    click = Qt.MouseButton.LeftButton
    QTest.mouseClick(card,click,pos=QPoint(60,20))
    assert w.settings().sid == 64
    panel.prev.click()
    card = panel.cards[0]
    assert card.sid == 58
    QTest.mouseClick(card,click,pos=QPoint(card.width()-15,20))
    assert panel.favorites == [58] and w.settings().sid == 64
    panel.group.button(2).click()
    QTest.mouseClick(card,click,pos=QPoint(24,20))
    wait(w)
    assert w.loaded is not None and not w.take and w.settings().sid == 64
    panel.favorite(58)
    assert not panel.favorites
    w.speed.setValue(110)
    w.reset()
    assert w.settings().speed == 100
    w.preview_btn.click()
    w.example_btn.click()
    w.preview_btn.click()
    wait(w)
    assert w.loaded and not w.export_btn.isEnabled()
    w.clear_btn.click()
    assert not w.lines and not w.loaded


def test_adjust_export_reopen(studio, tmp_path, monkeypatch):
    w = studio
    w.set_text('南京。重庆。')
    w.tab(1)
    w.table.selectRow(1)
    def adjust_line():
        d = QApplication.activeModalWidget()
        d.reset()
        d.reading.setText('崇庆。')
        d.voice.setCurrentIndex(56)
        d.confirm()
    QTimer.singleShot(30,adjust_line)
    w.adjust()
    assert w.lines[1] == Line('重庆。',58,'崇庆。')
    w.regenerate()
    wait(w)
    assert w.take is not None
    results = []
    monkeypatch.setattr(w,'show_export',lambda paths: results.extend(paths))
    def confirm_export():
        dlg = QApplication.activeModalWidget()
        dlg.filename.setText('带字幕的视频')
        dlg.formats['mp3'].setChecked(True)
        dlg.confirm()
    QTimer.singleShot(30,confirm_export)
    w.export_btn.click()
    wait(w)
    assert len(results) == 3
    assert '重庆。' in results[-1].read_text(encoding='utf-8-sig')
    w.clear_text()
    QTimer.singleShot(30,lambda:QApplication.activeModalWidget().open_row())
    w.history()
    assert w.take and w.lines[1].reading == '崇庆。'
    dlg = HistoryDialog(w,w.db)
    dlg.delete_row()
    assert not w.db.history() and not w.take
    assert all(file.exists() for file in results)


def test_batch_and_srt(studio, tmp_path, monkeypatch):
    w = studio
    srt = tmp_path/'样例.srt'
    srt.write_text('1\n00:00:00,000 --> 00:01:00,000\n原字幕',encoding='utf-8')
    txt = tmp_path/'普通.txt'
    txt.write_text('今天真好。',encoding='utf8')
    monkeypatch.setattr(QFileDialog,'getOpenFileName',lambda *a:(str(srt),''))
    w.browse()
    assert w.editor.toPlainText() == '原字幕'
    monkeypatch.setattr(QFileDialog,'getOpenFileNames',lambda *a:([str(txt),str(srt),str(tmp_path/'missing.txt')],''))
    results,errors = [],[]
    def ready(paths,err):
        results.extend(paths)
        errors.extend(err)
    monkeypatch.setattr(w,'show_export',ready)
    QTimer.singleShot(40,lambda:QApplication.activeModalWidget().confirm())
    w.batch()
    wait(w)
    assert len(results)==4 and len(errors)==1
    assert all(p.exists() for p in results)
    assert '00:00:01,000' in (w.folder()/'样例.srt').read_text(encoding='utf-8-sig')
    cleanup(w.data)
    assert all(p.exists() for p in results)
    assert not list((w.data/'preview').glob('*/voice.wav'))


def test_cancellation_and_worker_error(studio,monkeypatch):
    w = studio
    def slow(*_):
        time.sleep(.1)
        return np.full(RATE,.1,dtype='float32')
    w.renderer.synth = slow
    w.example()
    w.generate()
    w.generate_action()
    wait(w)
    assert not w.take and not w.db.history()
    errors = []
    monkeypatch.setattr(QMessageBox,'warning',lambda *a: errors.append(a[2]))
    w.renderer.synth = lambda *_: np.zeros(RATE)
    w.generate()
    wait(w)
    assert errors and not w.take and w.generate_btn.isEnabled()


def test_switch_engines_and_restore(studio):
    w = studio
    w.set_text('清晨。你好。')
    w.voice_panel.select(59)
    w.voice_panel.favorite(59)
    w.lines[1] = Line('你好。', 59, '您好。')
    w.generate()
    wait(w)
    w.engine_combo.setCurrentText('Qwen3-TTS')
    assert w.settings().sid == 110 and w.device_combo.isEnabled()
    assert w.lines[1] == Line('你好。',59,'您好。')
    assert not w.export_btn.isEnabled()
    w.voice_panel.select(114)
    w.device_combo.setCurrentIndex(1)
    assert w.settings().device=='vulkan'
    w.generate()
    wait(w)
    assert w.take.reused == 1
    record = w.db.history()[0]
    w.engine_combo.setCurrentText('MeloTTS')
    assert w.settings().sid==103 and not w.device_combo.isEnabled()
    assert w.voice_panel.cards[1].isHidden()
    w.engine_combo.setCurrentText('Kokoro')
    assert w.settings().sid == 59 and 59 in w.voice_panel.favorites
    w.restore(*record[3:])
    assert w.settings()==Settings(114,device='vulkan')
    assert w.engine_combo.currentText()=='Qwen3-TTS'
    assert w.take and w.export_btn.isEnabled()
    dlg = LineDialog(w,2,w.lines[1],w.settings().sid)
    assert dlg.voice.currentData()==59
    dlg.voice.setCurrentIndex(dlg.voice.findData(103))
    dlg.confirm()
    assert dlg.result_line.sid==103
    w.engine_combo.setCurrentText('Kokoro')
    w.lines[0] = Line('清晨。', 110)
    w.changed()
    assert w.device_combo.isEnabled()


def results(winner):
    def row(seconds):
        return dict(seconds=seconds,runs=[seconds]*3,error=None,audio=3.4)
    return {'cpu':row(4.5),'vulkan':row(2.2),'winner':winner}


def test_auto_device_and_reopen(studio,monkeypatch):
    w=studio
    w.example()
    w.generate()
    wait(w)
    original, text, count=w.take,w.editor.toPlainText(),len(w.db.history())
    monkeypatch.setattr('app.compare', lambda *a: results('vulkan'))
    w.benchmark_btn.click()
    wait(w)
    assert w.take is original and w.export_btn.isEnabled()
    assert w.editor.toPlainText()==text and len(w.db.history())==count
    assert w.engine_combo.currentText()=='Kokoro' and w.preferred_device=='vulkan'
    assert w.db.get('qwen_device')=='vulkan'
    assert w.db.get('speed_result')['winner']=='vulkan'
    w.speed_dialog.accept()
    w.save_draft()
    reopened=Studio(w.root,w.data)
    try:
        reopened.engine_combo.setCurrentText('Qwen3-TTS')
        assert reopened.device_combo.currentData()=='vulkan'
        reopened.device_combo.setCurrentIndex(0)
        assert reopened.db.get('qwen_device')=='cpu'
    finally:
        reopened.close()


def test_cancel_and_failure_keep_device(studio,monkeypatch):
    w=studio
    w.engine_combo.setCurrentText('Qwen3-TTS')
    w.device_combo.setCurrentIndex(1)
    def slow(root,tell,stop):
        while not stop():
            time.sleep(.01)
        from engines import Cancelled
        raise Cancelled()
    monkeypatch.setattr('app.compare',slow)
    w.benchmark_btn.click()
    w.speed_dialog.reject()
    wait(w)
    assert w.settings().device=='vulkan'
    assert not w.db.get('speed_result')
    failed=dict(seconds=None,runs=[],audio=None,error='失败')
    monkeypatch.setattr('app.compare',lambda *a:{'winner':None,'cpu':failed,'vulkan':failed})
    w.benchmark_btn.click()
    wait(w)
    assert w.settings().device=='vulkan' and w.db.get('qwen_device')=='vulkan'
    w.speed_dialog.accept()


def test_device_fallback_after_benchmark(studio,monkeypatch):
    w=studio
    w.engine_combo.setCurrentText('Qwen3-TTS')
    w.device_combo.setCurrentIndex(1)
    w.set_text('测试后仍可导出。')
    w.generate()
    wait(w)
    original=w.take
    data=results('cpu')
    data['vulkan']=dict(seconds=None,runs=[],error='设备不可用',audio=None)
    def compare(root,tell,stop):
        tell(1,8,dict(device='cpu',runs=[],phase='测试'))
        return data
    monkeypatch.setattr('app.compare',compare)
    w.benchmark_btn.click()
    assert not w.benchmark_btn.isEnabled()
    wait(w)
    assert w.device_combo.currentData()==w.db.get('qwen_device')=='cpu'
    assert w.take is original and w.export_btn.isEnabled()
    assert '设备不可用' in w.speed_dialog.detail.text()
    w.speed_dialog.done_btn.click()
    w.save_draft()
    second=Studio(w.root,w.data)
    try:
        assert second.take.wav==original.wav and second.settings().device=='cpu'
        assert second.editor.toPlainText()==w.editor.toPlainText()
        assert second.export_btn.isEnabled() and second.benchmark_btn.isEnabled()
    finally:
        second.close()
