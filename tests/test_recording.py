"""Exercise the actual input path with deterministic audio. Never open a real microphone."""
import io
import os
import wave
from pathlib import Path
from unittest.mock import Mock

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import numpy as np
import pytest
from PySide6.QtCore import QByteArray, QEventLoop, QTimer
from PySide6.QtMultimedia import QAudioFormat, QtAudio
from PySide6.QtWidgets import QApplication, QFileDialog

import microphone
from app import Studio, Task, configure
from voice_dialog import VoiceDialog
from voices import read_audio

F = QAudioFormat.SampleFormat


def device(kind=F.Float, rate=48000, channels=2, name='麦克风'):
    fmt = QAudioFormat()
    fmt.setSampleFormat(kind)
    fmt.setChannelCount(channels)
    fmt.setSampleRate(rate)
    dev = Mock()
    dev.description.return_value = name
    dev.preferredFormat.return_value = fmt
    dev.isDefault.return_value = name == '麦克风'
    dev.id.return_value = name.encode()
    dev.isNull.return_value = False
    return dev


def tone(seconds=4, rate=48000):
    x = np.sin(np.arange(int(seconds*rate))*2*np.pi*300/rate)*.25
    return np.column_stack((x, x)).astype('<f4').tobytes()


@pytest.fixture
def dialog(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    configure(app)
    studio = Studio(tmp_path)
    studio.audio.setMuted(True)
    fake = Mock()
    fake.isNull.return_value = False
    fake.error.return_value = QtAudio.Error.NoError
    fake.state.return_value = QtAudio.State.ActiveState
    fake.start.return_value.readAll.return_value = QByteArray()
    factory = Mock(return_value=fake)
    devices = [device(name='耳机'), device()]
    monkeypatch.setattr(microphone, 'QAudioSource', factory)
    monkeypatch.setattr('voice_dialog.QMediaDevices.audioInputs', lambda: devices)
    d = VoiceDialog(studio, Task)
    d.show()
    d.new_btn.click()
    assert not factory.called
    yield d, fake, factory, devices
    d.reject()
    studio.close()
    app.processEvents()


def feed(source, data):
    source.start.return_value.readAll.side_effect = [QByteArray(data), QByteArray()]


def test_record_play_save_and_retake(dialog, tmp_path, monkeypatch):
    d, source, factory, devices = dialog
    assert '麦克风' in d.mics.currentText()
    d.mics.setCurrentIndex(0)
    d.transcript.setPlainText('我的录音原文。')
    d.record_btn.click()
    assert factory.call_args.args[0] is devices[0]
    assert not d.clone_btn.isEnabled() and not d.choose_btn.isEnabled()
    feed(source, tone())
    d.recorder.poll()
    assert d.level.value() > 0 and '4.0' in d.elapsed.text()
    d.record_btn.click()
    assert source.stop.called and d.source_btn.isEnabled() and d.clone_btn.isEnabled()
    assert d.transcript.toPlainText() == '我的录音原文。' and d.name.text()
    assert not list(tmp_path.rglob('*.wav'))
    with wave.open(io.BytesIO(d.recording)) as stream:
        assert stream.getnchannels() == 1 and stream.getframerate() == 48000
        assert stream.getnframes() == 4*48000
    d.source_btn.click()
    events = QEventLoop()
    d.player.durationChanged.connect(events.quit)
    QTimer.singleShot(5000, events.quit)
    if not d.player.duration():
        events.exec()
    assert d.player.duration() == 4000 and not d.player.errorString()
    path = tmp_path/'示例录音.wav'
    monkeypatch.setattr(QFileDialog, 'getSaveFileName', lambda *args: (str(path), ''))
    d.wav_btn.click()
    assert path.read_bytes() == d.recording
    if 'VV_MODELS' in os.environ:
        root = Path(os.environ['VV_MODELS']).parent
        np.testing.assert_allclose(read_audio(root, d.recording), read_audio(root, path))
    old = d.recording
    d.record_btn.click()
    d.cancel_record_btn.click()
    assert d.recording == old and d.source_btn.isEnabled()
    d.record_btn.click()
    feed(source, tone(1))
    d.record_btn.click()
    assert '3 秒' in d.message.text() and d.recording == old
    d.back()
    assert d.recording is None


def test_limit_and_silence(dialog):
    d, source, _, _ = dialog
    d.record_btn.click()
    feed(source, bytes(3*48000*8))
    d.record_btn.click()
    assert d.recording is None and '音量' in d.message.text()
    d.record_btn.click()
    feed(source, tone(31))
    d.recorder.poll()
    with wave.open(io.BytesIO(d.recording)) as stream:
        assert stream.getnframes() == 30*48000
    assert not d.recorder.active
    d.record_btn.click()
    d.reject()
    assert not d.recorder.active and d.recording is None


def test_no_device_open_failure_and_disconnect(dialog):
    d, source, _, devices = dialog
    held = Path('旧的录音.wav')
    d.set_file(held)
    listing = list(devices)
    devices.clear()
    d.refresh_mics()
    assert not d.record_btn.isEnabled() and d.choose_btn.isEnabled()
    devices.extend(listing)
    d.refresh_mics()
    source.start.return_value = None
    d.record_btn.click()
    assert '权限' in d.message.text() and d.recording == held
    source.start.return_value = Mock()
    d.record_btn.click()
    source.error.return_value = QtAudio.Error.IOError
    d.recorder.poll()
    assert not d.recorder.active and d.recording == held and d.source_btn.isEnabled()
    source.error.return_value = QtAudio.Error.NoError
    d.record_btn.click()
    devices.clear()
    d.refresh_mics()
    assert not d.recorder.active and not d.record_btn.isEnabled()
    assert d.recording == held


@pytest.mark.parametrize('kind,dtype,values', [
    (F.Int16, '<i2', [-16384, 0, 16384]),
    (F.Int32, '<i4', [-1073741824, 0, 1073741824]),
    (F.UInt8, 'u1', [64, 128, 192]),
    (F.Float, '<f4', [-.5, 0, .5]),
])
def test_native_sample_formats(kind, dtype, values):
    fmt = device(kind, 44100, 1).preferredFormat()
    raw = np.array(values, dtype=dtype).tobytes()
    np.testing.assert_allclose(microphone.mono(raw, fmt), [-.5, 0, .5])


def test_no_samples_errors_and_recovery(dialog):
    d, source, factory, devices = dialog
    rec = d.recorder
    rec.start(None)
    assert not rec.active and '连接' in d.message.text()
    invalid = device()
    invalid.preferredFormat.return_value = QAudioFormat()
    rec.start(invalid)
    assert not rec.active and '格式' in d.message.text()
    factory.side_effect = RuntimeError('access denied')
    d.record_btn.click()
    assert not rec.active and '权限' in d.message.text()
    factory.side_effect = None
    d.record_btn.click()
    rec.start(devices[0])
    assert factory.call_count == 2
    rec.last_data -= 4
    rec.poll()
    assert not rec.active and '中断' in d.message.text()
    d.record_btn.click()
    source.start.return_value.readAll.side_effect = OSError('disconnected')
    rec.poll()
    assert not rec.active
    rec.poll()
    assert not rec.timer.isActive() and not rec.parts


def test_incomplete_frames_and_switch_to_file(dialog, tmp_path):
    d, source, _, _ = dialog
    d.prompt_btn.click()
    before = d.transcript.toPlainText()
    d.record_btn.click()
    raw = tone(3)
    source.start.return_value.readAll.side_effect = [QByteArray(raw[:47]), QByteArray(raw[47:])]
    d.recorder.poll()
    d.record_btn.click()
    assert d.recording and d.transcript.toPlainText() == before
    d.set_file(tmp_path/'other.flac')
    assert not d.wav_btn.isVisible() and not d.transcript.toPlainText()
    assert d.recording == tmp_path/'other.flac'
    d.record_btn.click()
    d.back()
    assert not d.recorder.active and d.recording is None


@pytest.mark.skipif(not os.environ.get('VV_CLONE_TEST'), reason='Requires a permitted reference sample')
def test_in_memory_mic_to_real_clone(dialog):
    d, source, _, _ = dialog
    root = Path(os.environ.get('VV_MODELS', Path(__file__).resolve().parents[1]/'models')).parent
    d.parent().root = root  # Only use installed model files. Studio data remains in tmp_path.
    d.parent().preferred_device = 'cpu'
    pcm = read_audio(root, Path(os.environ['VV_CLONE_TEST']))
    pcm = np.repeat(pcm, 2)
    d.record_btn.click()
    feed(source, np.column_stack((pcm, pcm)).astype('<f4').tobytes())
    d.record_btn.click()
    d.transcript.setPlainText(os.environ.get('VV_CLONE_TEXT', ''))
    d.sample.setText('今天我们去散步。')
    d.clone_btn.click()
    assert d.job, d.message.text()
    loop = QEventLoop()
    d.job.finished.connect(loop.quit)
    QTimer.singleShot(200000, loop.quit)
    loop.exec()
    assert not d.job and d.pending and d.save_btn.isEnabled(), d.message.text()
    original, preview = d.recording, bytes(d.buffer.data())
    assert original and preview and original != preview
    d.source_btn.click()
    d.replay.click()
    assert d.recording == original and bytes(d.buffer.data()) == preview
    d.save_btn.click()
    assert d.current().name == '我的旁白' and d.recording is None
    assert not d.parent().db.history()
