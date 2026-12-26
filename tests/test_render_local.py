"""Extra integration tests run when Kokoro is installed alongside src/."""
import os
import wave
from pathlib import Path

import pytest
from engine import Renderer, Line, Settings, export_files, MODEL, RATE, voice_code, safe_name

models = Path(os.environ.get('VV_MODELS', Path(__file__).resolve().parents[1] / 'models'))


def test_voice_codes():
    assert len({voice_code(i) for i in range(3, 103)}) == 100
    assert voice_code(33) == 'zf_051'
    assert voice_code(102) == 'zm_100'
    assert safe_name(' /.* ') == '视频配音'
    assert safe_name('测试 | 01？').startswith('测试')


@pytest.mark.skipif(not (models / MODEL).exists(), reason='Install Chinese model for offline integration')
def test_real_narration(tmp_path):
    render = Renderer(models, tmp_path)
    lines = [Line('清晨六点，我们来到江边。', 3), Line('第一班渡轮刚刚靠岸。', 58)]
    take = render.render(lines, Settings())
    with wave.open(str(take.wav)) as audio:
        assert audio.getframerate() == RATE
        assert 3000 < take.ms < 15000
        assert max(take.peaks) > .05
    assert take.srt.read_text('utf-8-sig').count('-->') == len(lines)
    files = export_files(take, tmp_path / '江边清晨', ['mp3', 'wav', 'srt'])
    assert files[0].stat().st_size > 5000
    assert render.render(lines, Settings(gap=450)).ms == take.ms + 200
