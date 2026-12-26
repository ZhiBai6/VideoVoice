import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import time
from pathlib import Path
import pytest
from PySide6.QtWidgets import QApplication,QFileDialog
from PySide6.QtTest import QTest
from PySide6.QtCore import QTimer, QEventLoop
from app import Studio,Task,configure
from model_dialog import ModelDialog
from model_install import available,install,MELO,CUSTOM,BASE,TOKEN
from engines import Cancelled


@pytest.fixture
def window(tmp_path):
    app=QApplication.instance() or QApplication([])
    configure(app)
    w=Studio(tmp_path,manage_models=True)
    w.show()
    yield w
    w.close()
    QTest.qWait(30)


def wait(d):
    loop=QEventLoop()
    if d.job:
        d.job.finished.connect(loop.quit)
        timer=QTimer()
        timer.setSingleShot(True)
        timer.timeout.connect(loop.quit)
        timer.start(80000)
        loop.exec()
        assert not d.job


def test_options_and_pause(window,monkeypatch):
    w=window
    QTimer.singleShot(60,lambda:w.model_dialog.reject())
    w.setup_models()
    assert '安装配音模型' in w.status.text()
    d=ModelDialog(w,w.root,Task)
    d.show()
    urls=[]
    class Copy:
        def setText(self,v):urls.append(v)
    monkeypatch.setattr(QApplication,'clipboard',lambda:Copy())
    assert d.selected()==['melo']
    d.checks['melo'].click()
    d.checks['clone'].click()
    d.checks['qwen'].click()
    assert '2.25 GB' in d.total.text()
    d.copy_urls()
    assert len(urls[0].splitlines())==3
    def slow(root,assets,tell,stop,local):
        tell(1,2,'进度')
        while not stop():
            time.sleep(.01)
        raise Cancelled()
    monkeypatch.setattr('model_dialog.install',slow)
    d.get_btn.click()
    QTest.qWait(100)
    d.stop_btn.click()
    wait(d)
    assert d.get_btn.isEnabled() and '已停止' in d.info.text()
    d.download()
    d.reject()
    wait(d)
    assert not d.isVisible()
    QTimer.singleShot(60,lambda:w.model_dialog.reject())
    w.engine_combo.setCurrentText('MeloTTS')
    assert w.engine_combo.currentText()=='Kokoro'


def test_real_import(window,monkeypatch):
    path=os.getenv('VV_MELO_ARCHIVE')
    if not path:
        pytest.skip('Set VV_MELO_ARCHIVE for the offline installer')
    w=window
    monkeypatch.setattr(QFileDialog,'getOpenFileNames',lambda *_:([path],''))
    d=ModelDialog(w,w.root,Task)
    d.show()
    d.manual.click()
    wait(d)
    assert available(w.root)=={'melo'},d.info.text()
    d.manual.click()
    assert '均已安装' in d.info.text()
    d.reject()
    w.setup_models()
    assert w.engine_combo.currentText()=='MeloTTS' and w.settings().sid==103
    assert w.ensure_models(['melo'])
    assert not (w.root/'models'/MELO.folder/'user.txt').exists()


def test_embedded_manager(window):
    w=window
    def cancel():
        w.model_dialog.close_btn.click()
    QTimer.singleShot(60,cancel)
    w.voice_panel.models_btn.click()
    w.editor.setPlainText('测试新文案。')
    QTimer.singleShot(60,cancel)
    w.generate()
    assert not w.busy and w.editor.toPlainText()=='测试新文案。'
    QTimer.singleShot(60,cancel)
    w.benchmark()
    assert not w.measuring
