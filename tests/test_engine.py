from pathlib import Path
import wave
import numpy as np
import pytest

from engine import (Line, Settings, Renderer, Store, Take, Cancelled, split_text, revise, read_script,
                    fields, from_fields, voice_name, timestamp, export_files, available_base, RATE)


@pytest.mark.parametrize('raw,target', [
    (' 你好！\n第二句话。 第三句？', ['你好！', '第二句话。', '第三句？']),
    ('他说：“你好！”然后走了。', ['他说：“你好！”', '然后走了。']),
    ('3.14 小时，售 12.5 元。Hi!  Fine.', ['3.14 小时，售 12.5 元。', 'Hi!', 'Fine.']),
    ('…… \n!!!', []), ('  ', []), ('第一句\n第二句', ['第一句', '第二句'])
])
def test_split(raw, target):
    assert split_text(raw) == target


def test_long_text():
    original = ('你好呀' * 100) + '。'
    parts = split_text(original)
    assert ''.join(parts) == original
    assert max(map(len, parts)) <= 42


def test_revise():
    lines = [Line('第一句。', 58, '第壹句。'), Line('第二句。', 8, '第二句啦。')]
    new = revise(lines, '第一句。更改了。')
    assert new == [lines[0], Line('更改了。', 8)]
    assert revise(lines, '新增！第一句。第二句。')[1:] == lines


def test_script_files(tmp_path):
    p = tmp_path / '字幕.srt'
    p.write_text('1\n00:00:00,000 --> 00:00:01,200\n<i>第一</i>段\n\n2\n00:00:01,300 --> 00:00:02,410\n第二段\n', encoding='utf-8-sig')
    assert read_script(p) == '第一段\n第二段'
    p.write_text('不是字幕', encoding='utf8')
    with pytest.raises(ValueError):
        read_script(p)
    p = p.with_suffix('.txt')
    for enc in ['gbk', 'utf-16', 'utf-8-sig']:
        p.write_text('剪映配音', encoding=enc)
        assert read_script(p) == '剪映配音'


def test_store(tmp_path):
    state = fields('甲。乙。', [Line('甲。', 3, '假。'), Line('乙。')], Settings(sid=100))
    db = Store(tmp_path)
    db.save('draft', state)
    assert db.get('draft') == state
    assert from_fields(state)[1][0].reading == '假。'
    assert from_fields(state)[2].sid == 100
    db.add('测试', state, 'take123')
    assert db.history()[0][2:] == ('测试', state, 'take123')
    assert db.get('none', 5) == 5
    db.close()


def test_labels():
    assert '女声' in voice_name(3) and '男声' in voice_name(58)
    assert timestamp(3600123) == '01:00:00,123'


@pytest.fixture
def dummy(tmp_path):
    calls = []
    def synth(text, sid, speed):
        calls.append((text, sid, speed))
        return np.full(RATE, 0.4, dtype=np.float32)
    return Renderer(tmp_path, tmp_path, synth), calls


def test_render_cache_sync(dummy, tmp_path):
    r, calls = dummy
    lines = [Line('重庆。', 59, '崇庆。'), Line('好。')]
    options = Settings(sid=5, speed=90, volume=50, gap=300)
    take = r.render(lines, options)
    assert calls == [('崇庆。', 59, 0.9), ('好。', 5, 0.9)]
    with wave.open(str(take.wav)) as wav:
        assert wav.getnframes() == 55200 and wav.getframerate() == RATE
        samples = np.frombuffer(wav.readframes(55200), dtype='<i2')
        assert not samples[24000:31200].any()
        assert 6500 < samples.max() < 6600
    captions = take.srt.read_text('utf-8-sig')
    assert '重庆。' in captions and '崇' not in captions
    assert '00:00:01,300 --> 00:00:02,300' in captions
    assert Take.open(take.wav.parent).ms == 2300
    assert r.render(lines, options).reused == 2
    assert r.render(lines, Settings(5, 90, 110, 450), force=1).reused == 1
    assert len(calls) == 3
    assert r.render(lines, Settings(sid=7, speed=90)).reused == 1
    base = tmp_path / '导出.01'
    output = export_files(take, base, ['wav', 'srt', 'mp3'])
    assert len(output) == 3 and all(f.stat().st_size > 64 for f in output)
    assert output[0].name == '导出.01.wav'
    assert available_base(base) != base
    with pytest.raises(FileExistsError):
        export_files(take, base, ['wav'])


def test_cancel_silent_and_bad_input(dummy, tmp_path):
    renderer, _ = dummy
    with pytest.raises(Cancelled):
        renderer.render([Line('台词')], Settings(), stop=lambda: True)
    with pytest.raises(ValueError):
        renderer.render([], Settings())
    with pytest.raises(ValueError):
        renderer.render([Line(' ！')], Settings())
    silent = Renderer(tmp_path, tmp_path, lambda *_: np.zeros(8000))
    with pytest.raises(ValueError):
        silent.render([Line('静音')], Settings())
