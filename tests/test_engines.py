from pathlib import Path
import json
import os
import numpy as np
import pytest

from engine import RATE, Line, Renderer, Settings, fields, from_fields
from engines import (KOKORO, MELO, QWEN, engine_for, voices_for, voice_name, voice_code,
                     EngineBank, convert, Cancelled)


def test_ids_and_compatibility():
    ids = [sid for name in (KOKORO, MELO, QWEN) for sid in voices_for(name)]
    assert len(set(ids)) == len(ids) == 110
    assert engine_for(3) == KOKORO and engine_for(102)==KOKORO
    assert voice_code(110)=='vivian'
    assert '女声' in voice_name(103)
    assert engine_for(118)==QWEN
    assert sorted(voices_for(QWEN))==list(range(110,119))
    state = fields('你好',[Line('你好',58)],Settings())
    state['opts'].pop('device')
    assert from_fields(state)[-1].device=='cpu'
    assert from_fields(state)[-1].engine==KOKORO
    assert Settings(103).engine==MELO
    with pytest.raises(ValueError):
        engine_for(666)


def test_device_aware_cache_and_override(tmp_path):
    calls = []
    def synth(text,sid,speed):
        calls.append((text,sid))
        return np.full(RATE,.1,dtype='float32')
    r = Renderer(tmp_path, tmp_path, synth)
    lines=[Line('你好'),Line('固定使用老音色',58)]
    r.render(lines,Settings())
    assert r.render(lines,Settings(103)).reused==1
    assert r.render(lines,Settings(110)).reused==1
    assert r.render(lines,Settings(110,device='vulkan')).reused==1
    assert r.render(lines,Settings()).reused==2
    assert [sid for _,sid in calls]==[3,58,103,110,110]


def test_device_fallback(tmp_path, monkeypatch):
    bank=EngineBank(tmp_path)
    seen=[]
    def fake(text, sid, speed, device, stop):
        seen.append(device)
        if device=='vulkan':
            raise RuntimeError('Vulkan unavailable')
        return np.ones(10)
    monkeypatch.setattr(bank,'qwen',fake)
    assert len(bank.generate('测试',110,1.0,'vulkan',lambda:False))==10
    assert seen==['vulkan','cpu'] and bank.warning
    assert bank.device_for(110,'vulkan')=='cpu'
    bank.retry_gpu()
    assert bank.device_for(110,'vulkan')=='vulkan'
    def cancel(*args):
        raise Cancelled()
    monkeypatch.setattr(bank,'qwen',cancel)
    with pytest.raises(Cancelled):
        bank.generate('测试',110,1.0,'vulkan',lambda:True)
    assert not bank.warning


def test_missing_models(tmp_path):
    for sid in [3,103,110]:
        with pytest.raises((FileNotFoundError,RuntimeError)):
            EngineBank(tmp_path).generate('测试',sid,1.0,'cpu',lambda:False)


models=Path(os.environ.get('VV_MODELS',Path(__file__).resolve().parents[1]/'models'))


@pytest.mark.skipif(not (models/'vits-melo-tts-zh_en').exists(), reason='Install MeloTTS')
def test_melo_model_and_conversion(tmp_path):
    r=Renderer(models,tmp_path)
    t=r.render([Line('你好，欢迎使用本地配音。')], Settings(103))
    assert 900<t.ms<7000 and max(t.peaks)>.01
    faster=convert(models.parent/'backends',np.sin(np.arange(RATE)*0.1).astype('float32'),RATE,1.25)
    assert 17000 < len(faster) < 21000


@pytest.mark.skipif(not ((models.parent/'backends'/'qwen-cpu.exe').is_file() and
                        (models/'qwen3-tts-0.6b/qwen-talker-0.6b-customvoice-Q8_0.gguf').is_file() and
                        (models/'qwen3-tts-0.6b/qwen-tokenizer-12hz-Q8_0.gguf').is_file()),
                    reason='Requires the Qwen CPU backend and preset model weights')
def test_qwen_cpu_integration(tmp_path):
    r=Renderer(models,tmp_path)
    try:
        t=r.render([Line('今天的天气很好。')],Settings(111,105))
        assert 400<t.ms<11000 and max(t.peaks)>.01
    finally:
        r.close()
