"""Text preparation, local persistence and sample-accurate narration assembly."""
from __future__ import annotations

import difflib
import hashlib
import json
import re
import shutil
import sqlite3
import time
import uuid
import wave
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
from voices import is_personal

from engines import (RATE, MODEL, KOKORO, MELO, QWEN, QWEN17, QWENS, Cancelled, EngineBank,
                     engine_for, voice_name, voice_code)


@dataclass(frozen=True)
class Line:
    text: str
    sid: int | str | None = None
    reading: str = ''


@dataclass(frozen=True)
class Settings:
    sid: int | str = 3
    speed: int = 100
    volume: int = 100
    gap: int = 250
    device: str = 'cpu'

    @property
    def engine(self):
        return engine_for(self.sid)


def fields(text, lines, opts):
    return dict(text=text, lines=[asdict(line) for line in lines], opts=asdict(opts))


def from_fields(state):
    return (state['text'], [Line(**i) for i in state['lines']], Settings(**state['opts']))


def speakable(text):
    return bool(re.search(r'[a-zA-Z0-9\u3400-\u9fff]', text))


def split_text(text):
    """Keep final punctuation and quotes, preserve decimals, cap model inputs."""
    parts = []
    for paragraph in text.splitlines():
        paragraph = re.sub(r'[ \t\u3000]+', ' ', paragraph).strip()
        # A full stop before a space or Chinese character ends a sentence.
        endings = r'(?:[。！？!?；;…]+|\.+(?=\s|$|[\u4e00-\u9fff]))[”」』’"）】\)]*'
        for sentence in re.sub(endings, lambda m: m[0] + '\n', paragraph).splitlines():
            sentence = sentence.strip()
            while len(sentence) > 42:
                positions = [m.end() for m in re.finditer(r'[，、：,：: ]', sentence[:40]) if m.end() >= 12]
                n = positions[-1] if positions else 36
                if speakable(sentence[:n]):
                    parts.append(sentence[:n].strip())
                sentence = sentence[n:].strip()
            if speakable(sentence):
                parts.append(sentence)
    return parts


def revise(old, text):
    """Keep custom readings only on unchanged lines. Rewording retains assigned speakers."""
    new = [Line(s) for s in split_text(text)]
    if not any(line.sid is not None or line.reading for line in old):
        return new
    match = difflib.SequenceMatcher(None, [i.text for i in old], [i.text for i in new], autojunk=False)
    for kind, i, j, a, b in match.get_opcodes():
        if kind == 'equal':
            new[a:b] = old[i:j]
        elif kind == 'replace' and j-i == b-a:
            new[a:b] = [Line(n.text, o.sid) for o, n in zip(old[i:j], new[a:b])]
    return new


def read_script(path):
    data = Path(path).read_bytes()
    encodings = ['utf-16'] if data[:2] in (b'\xff\xfe', b'\xfe\xff') else ['utf-8-sig', 'gb18030']
    for enc in encodings:
        try:
            text = data.decode(enc)
            break
        except UnicodeError:
            continue
    else:
        raise ValueError('无法读取文件，请另存为 UTF-8 文本。')
    text = text.replace('\r\n', '\n').replace('\r', '\n')
    if Path(path).suffix.lower() == '.srt':
        content = []
        for block in re.split(r'\n[ \t]*\n+', text.strip()):
            stamp = re.search(r'(?m)^\s*\d+:\d+:\d+[,.]\d+\s*-->[^\n]*\n', block)
            if stamp:
                caption = re.sub(r'<[^>]*>|\{\\[^}]*\}', '', block[stamp.end():]).strip()
                content.append(' '.join(caption.splitlines()))
        text = '\n'.join(content)
    if not speakable(text):
        raise ValueError('没有找到可以朗读的中英文文案。请检查文件内容和格式。')
    return text.strip()


class Store:
    def __init__(self, folder):
        folder.mkdir(exist_ok=True, parents=True)
        self.db = sqlite3.connect(folder / 'studio.sqlite')
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS config (key TEXT PRIMARY KEY, value TEXT);
            CREATE TABLE IF NOT EXISTS takes (
                id INTEGER PRIMARY KEY, created TEXT, title TEXT, state TEXT, folder TEXT);
        """)

    def save(self, key, value):
        with self.db:
            self.db.execute('INSERT OR REPLACE INTO config VALUES (?,?)',
                            (key, json.dumps(value, ensure_ascii=False)))

    def get(self, key, default=None):
        row = self.db.execute('SELECT value FROM config WHERE key=?', (key,)).fetchone()
        return json.loads(row[0]) if row else default

    def add(self, title, state, folder):
        with self.db:
            self.db.execute('INSERT INTO takes (created,title,state,folder) VALUES (?,?,?,?)',
                            (time.strftime('%Y-%m-%d %H:%M:%S'), title, json.dumps(state, ensure_ascii=False), folder))

    def history(self):
        return [(i, date, title, json.loads(state), folder) for i, date, title, state, folder in
                self.db.execute('SELECT * FROM takes ORDER BY id DESC')]

    def remove(self, rowid):
        with self.db:
            self.db.execute('DELETE FROM takes WHERE id=?', (rowid,))

    def close(self):
        self.db.close()


def timestamp(ms):
    sec, ms = divmod(ms, 1000)
    minutes, sec = divmod(sec, 60)
    hours, minutes = divmod(minutes, 60)
    return f'{hours:02}:{minutes:02}:{sec:02},{ms:03}'


def clock(ms):
    whole = timestamp(max(0, ms)).split(',')[0]
    return whole[3:] if whole.startswith('00:') else whole


@dataclass
class Take:
    wav: Path
    srt: Path
    ms: int
    peaks: list
    reused: int = 0

    @classmethod
    def open(cls, folder, reused=0):
        wav = folder / 'voice.wav'
        peaks = []
        with wave.open(str(wav), 'rb') as stream:
            n = stream.getnframes()
            step = max(1, (n + 599) // 600)
            for _ in range(0, n, step):
                a = np.frombuffer(stream.readframes(step), dtype='<i2')
                peaks.append(float(max(abs(int(a.min())), int(a.max()))) / 32768)
        return cls(wav, folder / 'voice.srt', round(n * 1000 / RATE), peaks, reused)


class Renderer:
    """One serial worker owns the inference engine. Cache speech before applying gain or gaps."""
    def __init__(self, models, folder, synth=None, voices=None):
        self.folder = folder
        self.cache = folder / 'cache'
        self.cache.mkdir(parents=True, exist_ok=True)
        self.bank = EngineBank(models,voices)
        self.synth = synth

    def close(self):
        self.bank.close()

    def _cache_path(self, text, sid, settings):
        from model_paths import selected, ORIGINAL
        # Preserve existing Kokoro caches exactly. Different models and devices never collide.
        kind = engine_for(sid)
        model = {KOKORO:MODEL, MELO:'melo-zh-en-v1', QWEN:'qwen3-06b-q8-v1',QWEN17:'qwen3-17b-q8-v1'}[kind]
        if is_personal(sid):
            if sid not in self.bank.voices:
                raise ValueError('个人音色已移除，请重新导入音色包或选择其他音色。')
            model='qwen-base-17b-q8-v1' if kind==QWEN17 else 'qwen-base-06b-q8-v1'
        if kind in QWENS:
            model += '-' + self.bank.device_for(sid,settings.device)
        slot = selected(self.bank.models,{KOKORO:'kokoro',MELO:'melo',QWEN:'qwen',QWEN17:'qwen'}[kind])
        if slot!=ORIGINAL:
            model += '-'+slot
        key = f'v1-{model}-{sid}-{settings.speed}-{text}'
        return self.cache / (hashlib.sha256(key.encode()).hexdigest()[:32] + '.pcm')

    def _clip(self, line, settings, force, stop):
        text = line.reading.strip() or line.text.strip()
        if not speakable(text):
            raise ValueError('请给这一句添加可朗读的文字。')
        sid = line.sid if line.sid is not None else settings.sid
        path = self._cache_path(text, sid, settings)
        if not force and path.exists() and path.stat().st_size > 0:
            return np.frombuffer(path.read_bytes(), dtype='<i2'), True
        if self.synth is not None:
            audio = self.synth(text, sid, settings.speed / 100)
        else:
            audio = self.bank.generate(text, sid, settings.speed / 100, settings.device, stop)
            # A failed Vulkan job may have returned a CPU take.
            path = self._cache_path(text, sid, settings)
        active = np.flatnonzero(np.abs(audio) > .003)
        if not len(active) or not np.isfinite(audio).all():
            raise ValueError('没有生成可用声音，请检查文字或换一种音色。')
        lo = max(0, int(active[0]) - int(RATE * .035))
        hi = int(active[-1]) + int(RATE * .075)
        audio = audio[lo:hi].copy()
        fade = min(len(audio) // 2, 96)
        if fade:
            audio[:fade] *= np.linspace(0., 1., fade)
            audio[-fade:] *= np.linspace(1., 0., fade)
        pcm = (np.clip(audio, -1., 1.) * 32767).astype('<i2')
        tmp = self.cache / (uuid.uuid4().hex + '.tmp')
        try:
            tmp.write_bytes(pcm.tobytes())
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)
        return pcm, False

    def render(self, lines, settings, progress=lambda *_: None, stop=lambda: False,
               force=-1, preview=False):
        if not lines:
            raise ValueError('请先输入可以朗读的文案。')
        destination = self.folder / ('preview' if preview else 'takes') / uuid.uuid4().hex
        destination.mkdir(parents=True)
        frames = reused = 0
        captions = []
        gap = round(settings.gap * RATE / 1000)
        try:
            with wave.open(str(destination / 'voice.wav'), 'wb') as stream:
                stream.setparams((1, 2, RATE, 0, 'NONE', 'PCM'))
                for i, line in enumerate(lines):
                    if stop():
                        raise Cancelled()
                    progress(i, len(lines), line.text)
                    try:
                        buf, hit = self._clip(line, settings, i == force, stop)
                    except ValueError as e:
                        raise ValueError(f'第 {i+1} 句「{line.text[:26]}」\n{e}') from e
                    if stop():
                        raise Cancelled()
                    reused += int(hit)
                    if i:
                        stream.writeframesraw(bytes(gap * 2))
                        frames += gap
                    start = timestamp(round(frames * 1000 / RATE))
                    if settings.volume != 100:
                        buf = np.clip(buf.astype(np.float32) * settings.volume / 100, -32767, 32767).astype('<i2')
                    stream.writeframesraw(buf.tobytes())
                    frames += len(buf)
                    end = timestamp(round(frames * 1000 / RATE))
                    captions.append(f'{i+1}\n{start} --> {end}\n{line.text}\n\n')
            (destination / 'voice.srt').write_text(''.join(captions), encoding='utf-8-sig')
            progress(len(lines), len(lines), '')
            return Take.open(destination, reused)
        except BaseException:
            shutil.rmtree(destination, ignore_errors=True)
            raise


def available_base(base):
    candidate = base
    count = 1
    while any(Path(f'{candidate}.{ext}').exists() for ext in ('wav', 'mp3', 'srt')):
        count += 1
        candidate = base.with_name(f'{base.name} ({count})')
    return candidate


def safe_name(text):
    title = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', ' ', text).strip()[:32].strip(' .，。！？')
    if not title or re.match(r'(?i)^(con|aux|nul|prn|com[1-9]|lpt[1-9])(?:\.|$)', title):
        return '视频配音'
    return title


def _mp3(source, out):
    import lameenc
    encoder = lameenc.Encoder()
    encoder.set_channels(1)
    encoder.set_bit_rate(128)
    encoder.set_in_sample_rate(RATE)
    encoder.set_quality(2)
    with wave.open(str(source), 'rb') as stream:
        while block := stream.readframes(32768):
            out.write(encoder.encode(block))
    out.write(encoder.flush())


def export_files(take, base, formats):
    """Create a matched set without replacing any user's previous files."""
    made = []
    try:
        for ext in formats:
            if ext not in ('wav', 'srt', 'mp3'):
                raise ValueError('不支持的导出格式')
            path = Path(f'{base}.{ext}')
            with path.open('xb') as out:
                made.append(path)
                if ext == 'mp3':
                    _mp3(take.wav, out)
                else:
                    with getattr(take, ext).open('rb') as src:
                        shutil.copyfileobj(src, out)
    except BaseException:
        for path in made:
            path.unlink(missing_ok=True)
        raise
    return made
