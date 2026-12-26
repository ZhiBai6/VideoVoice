import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from pathlib import Path
import numpy as np
import pytest
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest
from PySide6.QtCore import Qt

from app import Studio, configure
from engine import RATE, Settings


@pytest.fixture(scope='module')
def qt():
    app = QApplication.instance() or QApplication([])
    configure(app)
    return app


@pytest.fixture
def window(tmp_path, qt):
    w = Studio(tmp_path, tmp_path / 'data')
    w.renderer.synth = lambda *_: np.full(RATE, 0.3, dtype=np.float32)
    w.show()
    QTest.qWait(80)
    yield w
    wait_ready(w)
    w.close()
    QTest.qWait(30)


def wait_ready(w):
    for _ in range(250):
        QTest.qWait(20)
        if not w.busy:
            return
    pytest.fail('Window is still busy')


def test_editor(window):
    w = window
    assert not w.export_btn.isEnabled()
    w.example_btn.click()
    assert len(w.lines) >= 2
    w.sentence_tab.click()
    assert w.table.rowCount() == len(w.lines)
    w.voice_panel.select(60)
    assert w.settings().sid == 60
    w.voice_panel.favorite(60)
    assert 60 in w.db.get('favorites')
    w.speed.setValue(120)
    assert w.settings().speed == 120
    w.generate_btn.click()
    wait_ready(w)
    assert w.take and w.take.ms > 1000 and w.export_btn.isEnabled()
    assert len(w.db.history()) == 1
    w.volume.setValue(105)
    assert not w.export_btn.isEnabled()
    w.generate_btn.click()
    wait_ready(w)
    assert w.take.reused == len(w.lines)
    assert len(w.db.history()) == 2


def test_load_text_and_cache(window, tmp_path):
    w = window
    p = tmp_path / '测试.txt'
    p.write_text('江边。早安。', encoding='utf8')
    w.load_file(p)
    w.generate_btn.click()
    wait_ready(w)
    assert w.take.ms == 2250
    w.editor.setPlainText('江边。晚安。')
    w.generate_btn.click()
    wait_ready(w)
    assert w.take.reused == 1
    w.generate(force=1)
    wait_ready(w)
    assert w.take.reused == 1
    w.restore(*w.db.history()[-1][3:])
    assert w.editor.toPlainText() == '江边。早安。'
    assert w.take is not None
