"""Personal voices are portable model prompts, not user projects or audio recordings."""
import json
import os
import struct
import wave
from pathlib import Path

import numpy as np
import pytest
from engine import Store, Renderer, Settings, Line
from engines import QwenWorker, QWEN, engine_for, RATE
from voices import Voice, VoiceLibrary, read_audio, is_personal

ROOT = Path(os.environ.get('VV_MODELS',Path(__file__).resolve().parents[1]/'models')).resolve().parent


def feature(value=1):
    return (struct.pack('<III',1024,50,16) + np.full(1024,.03,dtype='<f4').tobytes()
            + np.full(50*16,value,dtype='<i4').tobytes())


def profile(name='解说员',value=1):
    return Voice.create(name,'今天是晴天。',feature(value))


def test_load_rename_delete_and_share(tmp_path):
    a,b=Store(tmp_path/'one'),Store(tmp_path/'two')
    v=profile()
    first=VoiceLibrary(a)
    assert first.add(v)==v.sid
    assert is_personal(v.sid) and engine_for(v.sid)==QWEN
    first.rename(v.sid,'视频旁白')
    second=VoiceLibrary(b)
    other=profile('视频旁白',2)
    second.add(other)
    first.add(profile('第二个',3))
    packed=tmp_path/'所有音色.vvpack'
    first.export_pack(packed,list(first.voices))
    assert packed.stat().st_size<50000
    assert b'RIFF' not in packed.read_bytes()
    imported=second.import_pack(packed)
    assert len(imported)==2 and v.sid in imported
    assert len(second.voices)==3 and second.voices[v.sid].name!='视频旁白'
    assert second.voices[other.sid]==other
    assert second.voices[v.sid].features==v.features
    assert second.import_pack(packed)==[]
    first.remove(v.sid)
    assert v.sid not in VoiceLibrary(a).voices
    assert second.voices[v.sid]==VoiceLibrary(b).voices[v.sid]
    assert a.history()==b.history()==[]
    a.close()
    b.close()


@pytest.mark.parametrize('bad',[b'',feature()[:-1],feature(-1),feature(2048),feature()[:12]+b'\xff'*4+feature()[16:]])
def test_reject_bad_voice(bad):
    with pytest.raises(ValueError):
        Voice.create('样本','',bad)


def test_invalid_import_atomic(tmp_path):
    db=Store(tmp_path)
    lib=VoiceLibrary(db)
    v=profile()
    lib.add(v)
    with pytest.raises(ValueError):
        lib.add(profile('  '))
    with pytest.raises(ValueError):
        lib.rename(v.sid,' ')
    packed=tmp_path/'voice.vvpack'
    lib.export_pack(packed,[v.sid])
    obj=json.loads(packed.read_text(encoding='utf8'))
    obj['voices'].append(dict(obj['voices'][0],features='bad'))
    packed.write_text(json.dumps(obj),encoding='utf8')
    lib.remove(v.sid)
    with pytest.raises(ValueError):
        lib.import_pack(packed)
    assert not lib.voices and not VoiceLibrary(db).voices
    packed.write_bytes(b'PK fake')
    with pytest.raises(ValueError):
        lib.import_pack(packed)
    db.close()


def test_voice_cache_and_missing(tmp_path):
    v,w=profile(),profile('另一位',2)
    voices={v.sid:v,w.sid:w}
    r=Renderer(ROOT/'models',tmp_path,lambda *_:np.ones(RATE),voices=voices)
    lines=[Line('你好。')]
    assert not r.render(lines,Settings(v.sid)).reused
    assert r.render(lines,Settings(v.sid)).reused
    assert not r.render(lines,Settings(w.sid)).reused
    assert not r.render(lines,Settings(w.sid,device='vulkan')).reused
    del voices[v.sid]
    with pytest.raises(ValueError,match='音色'):
        r.render(lines,Settings(v.sid))


def test_decode_wav_silence_and_short(tmp_path):
    path=tmp_path/'普通 录音.wav'
    for seconds,volume in [(2,.1),(4,0),(31,.1),(5,.2)]:
        with wave.open(str(path),'wb') as f:
            f.setparams((1,2,16000,0,'NONE','PCM'))
            f.writeframes((np.sin(np.arange(16000*seconds)*.1)*volume*32767).astype('<i2').tobytes())
        if seconds==5:
            assert len(read_audio(ROOT,path))==5*RATE
        else:
            with pytest.raises(ValueError):
                read_audio(ROOT,path)


@pytest.mark.skipif(not os.environ.get('VV_CLONE_TEST'), reason='Requires a local, permitted reference sample')
def test_real_clone_and_roundtrip(tmp_path):
    audio=read_audio(ROOT,Path(os.environ['VV_CLONE_TEST']))
    worker=QwenWorker(ROOT,'cpu',clone=True)
    try:
        data=worker.extract(audio,lambda:False)
        v=Voice.create('配音测试',os.getenv('VV_CLONE_TEXT',''),data)
    finally:
        worker.close()
    db=Store(tmp_path/'first')
    lib=VoiceLibrary(db)
    lib.add(v)
    lib.export_pack(tmp_path/'demo.vvpack',[v.sid])
    db2=Store(tmp_path/'second')
    dest=VoiceLibrary(db2)
    assert dest.import_pack(tmp_path/'demo.vvpack')==[v.sid]
    r=Renderer(ROOT/'models',tmp_path/'second',voices=dest.voices)
    try:
        result=r.render([Line('今天我们来听听这段新的旁白。')],Settings(v.sid))
        assert 800<result.ms<12000 and max(result.peaks)>.01
    finally:
        r.close()
        db.close()
        db2.close()
