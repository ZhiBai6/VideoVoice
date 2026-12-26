"""Record a bounded voice reference locally, only after explicit user action."""
import io
import time
import wave

import numpy as np
from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtMultimedia import QAudioFormat, QAudioSource, QtAudio

from voices import check_signal

MIN_SECONDS, MAX_SECONDS = 3, 30
OPEN_ERROR = '无法打开麦克风。请检查 Windows 麦克风权限是否允许桌面应用访问，或换一个输入设备。'
INPUT_ERROR = '录音中断。请检查麦克风连接、输入设备和麦克风权限，再试一次。'
F = QAudioFormat.SampleFormat
FORMATS = {F.Float: ('<f4', 1), F.Int16: ('<i2', 32768),
           F.Int32: ('<i4', 2147483648), F.UInt8: ('u1', 128)}


def mono(raw, fmt):
    """Convert complete device frames to mono at the original sample rate."""
    dtype, scale = FORMATS[fmt.sampleFormat()]
    samples = np.frombuffer(raw, dtype=dtype).astype(np.float32)
    if fmt.sampleFormat() == F.UInt8:
        samples -= 128
    samples /= scale
    if fmt.channelCount() > 1:
        samples = samples.reshape(-1, fmt.channelCount()).mean(axis=1)
    np.nan_to_num(samples, copy=False, nan=0., posinf=0., neginf=0.)
    return np.clip(samples, -1., 1.)


def wav_bytes(samples, rate):
    buf = io.BytesIO()
    with wave.open(buf, 'wb') as stream:
        stream.setparams((1, 2, rate, 0, 'NONE', 'PCM'))
        stream.writeframes((np.clip(samples, -1., 1.)*32767).astype('<i2').tobytes())
    return buf.getvalue()


class Recorder(QObject):
    meter = Signal(float, int)
    ready = Signal(bytes, float)
    failed = Signal(str)

    def __init__(self, parent):
        super().__init__(parent)
        self.source = self.stream = None
        self.parts = []
        self.tail = b''
        self.timer = QTimer(self)
        self.timer.setInterval(50)
        self.timer.timeout.connect(self.poll)

    @property
    def active(self):
        return self.source is not None

    def start(self, device):
        if self.active:
            return
        if device is None or device.isNull():
            self.failed.emit('未检测到麦克风，请连接后再试。')
            return
        fmt = device.preferredFormat()
        if not fmt.isValid() or fmt.sampleFormat() not in FORMATS:
            self.failed.emit('此麦克风的音频格式不受支持，请选择其他输入设备。')
            return
        self.fmt = fmt
        self.rate = fmt.sampleRate()
        self.frames = 0
        try:
            self.source = QAudioSource(device, fmt, self)
            self.source.setBufferSize(fmt.bytesForDuration(500000))
            self.stream = self.source.start()
            if self.stream is None or self.source.state() == QtAudio.State.StoppedState:
                self.fail(OPEN_ERROR)
                return
        except (OSError, RuntimeError):
            self.fail(OPEN_ERROR)
            return
        self.began = self.last_data = time.monotonic()
        self.timer.start()

    def cancel(self):
        self.timer.stop()
        source, self.source = self.source, None
        self.stream = None
        self.parts.clear()
        self.tail = b''
        if source is not None:
            source.stop()
            source.deleteLater()

    def fail(self, message):
        self.cancel()
        self.failed.emit(message)

    def poll(self, finish=False):
        if not self.active:
            return
        try:
            if (self.source.state() == QtAudio.State.StoppedState
                    or self.source.error() not in (QtAudio.Error.NoError, QtAudio.Error.UnderrunError)):
                self.fail(INPUT_ERROR)
                return
            raw = self.tail + bytes(self.stream.readAll())
        except (OSError, RuntimeError):
            self.fail(INPUT_ERROR)
            return
        now = time.monotonic()
        frame_size = self.fmt.bytesPerFrame()
        end = len(raw) // frame_size * frame_size
        self.tail = raw[end:]
        if end:
            self.last_data = now
            chunk = mono(raw[:end], self.fmt)[:MAX_SECONDS*self.rate-self.frames]
            self.parts.append(chunk)
            self.frames += len(chunk)
            peak = float(np.max(np.abs(chunk)))
            self.meter.emit(self.frames/self.rate, round(100*peak**.5))
        elif now-self.last_data > 3:
            self.fail(INPUT_ERROR)
            return
        if finish or self.frames >= MAX_SECONDS*self.rate or now-self.began >= MAX_SECONDS:
            self.finish()

    def finish(self):
        parts, self.parts = self.parts, []
        self.cancel()
        if self.frames < self.rate*MIN_SECONDS:
            self.failed.emit('录音不足 3 秒，请再录一次。建议用自然语速朗读 5 至 15 秒。')
            return
        samples = np.concatenate(parts)
        try:
            check_signal(samples, self.rate)
        except ValueError as exc:
            self.failed.emit(str(exc))
            return
        self.ready.emit(wav_bytes(samples, self.rate), self.frames/self.rate)
