import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import struct
import time
import numpy as np
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication,QFileDialog,QMessageBox,QInputDialog
from PySide6.QtTest import QTest
from app import Studio, Task, configure
from dialogs import LineDialog
from engine import Line
from engines import QWEN, Cancelled, RATE
from voice_dialog import VoiceDialog
from voices import Voice


def make_voice():
    return Voice.create('我的音色','',struct.pack('<III',1024,0,16)+np.full(1024,.05,'<f4').tobytes())


def wait(d):
    until=time.monotonic()+8
    while d.job:
        QTest.qWait(30)
        assert time.monotonic()<until


def test_dialog_create_apply_and_transfer(tmp_path,monkeypatch):
    app=QApplication.instance() or QApplication([])
    configure(app)
    path=tmp_path/'个人音色.vvpack'
    v=make_voice()
    monkeypatch.setattr(QMessageBox,'question',lambda *_:QMessageBox.StandardButton.Yes)
    monkeypatch.setattr(QFileDialog,'getSaveFileName',lambda *_:(str(path),''))
    monkeypatch.setattr(QFileDialog,'getOpenFileName',lambda *_:(str(path),''))
    monkeypatch.setattr(QInputDialog,'getText',lambda *a,**kw:('我的旁白',True))
    monkeypatch.setattr('voice_dialog.synthesize',lambda *_:(v,np.sin(np.arange(RATE)*.03)*.2,'cpu'))
    w=Studio(tmp_path)
    w.audio.setMuted(True)
    w.show()
    w.set_text('测试。第二句。')
    d=VoiceDialog(w,Task)
    d.show()
    d.new_btn.click()
    d.clone_btn.click()
    assert not d.job and '录音' in d.message.text()
    d.set_file(tmp_path/'自己的录音.wav')
    d.name.setText(v.name)
    d.clone_btn.click()
    wait(d)
    assert d.pending and d.save_btn.isEnabled() and not w.db.history()
    d.replay.click()
    d.save_btn.click()
    assert d.current().sid==v.sid and not d.blank.isVisible()
    d.rename_btn.click()
    assert d.current().name=='我的旁白'
    d.export_btn.click()
    assert path.is_file()
    d.delete_btn.click()
    assert not d.ids
    d.import_btn.click()
    d.import_btn.click()
    assert d.ids==[v.sid]
    d.try_btn.click()
    wait(d)
    d.reject()
    QTimer.singleShot(70,lambda:w.voice_dialog.use_btn.click())
    w.voice_panel.library_btn.click()
    assert w.engine_combo.currentText()==QWEN and w.settings().sid==v.sid
    assert w.voice_panel.group.checkedId()==3 and w.voice_panel.cards[0].name=='我的旁白'
    w.voice_panel.favorite(v.sid)
    w.engine_combo.setCurrentText('Kokoro')
    w.engine_combo.setCurrentText(QWEN)
    assert w.settings().sid==v.sid
    line=LineDialog(w,1,Line('第一句。',v.sid),3)
    assert line.voice.currentData()==v.sid
    line.reject()
    w.close()
    restored=Studio(tmp_path)
    assert restored.settings().sid==v.sid and v.sid in restored.voice_panel.favorites
    assert restored.editor.toPlainText()=='测试。第二句。'
    restored.close()


def test_cancel_and_bad_reference(tmp_path,monkeypatch):
    app=QApplication.instance() or QApplication([])
    configure(app)
    w=Studio(tmp_path)
    w.audio.setMuted(True)
    def slow(*args):
        while not args[-1]():
            time.sleep(.01)
        raise Cancelled()
    monkeypatch.setattr('voice_dialog.synthesize',slow)
    d=VoiceDialog(w,Task)
    d.show()
    d.new_voice()
    d.set_file(tmp_path/'sample.mp3')
    d.preview()
    d.abort.click()
    wait(d)
    assert not d.pending and not d.library.voices
    d.name.setText(' ')
    d.preview()
    assert '名称' in d.message.text()
    d.name.setText('旁白')
    d.preview()
    d.reject()
    wait(d)
    assert not d.isVisible() and not d.library.voices
    w.close()
