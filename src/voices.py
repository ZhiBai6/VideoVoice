"""Local Qwen Base prompts and portable, data-only VideoVoice packs."""
from __future__ import annotations

import base64
from dataclasses import dataclass, replace
import hashlib
import json
import re
import struct
import subprocess
from pathlib import Path
from tempfile import NamedTemporaryFile

import numpy as np

FORMAT = 'VideoVoice/Qwen3-TTS-0.6B-Base/1'
MULTI_FORMAT = 'VideoVoice/Qwen3-TTS-Base/2'
MAX_PACK = 16 * 1024 * 1024
MAX_COUNT = 256
RATE = 24000


def is_personal(sid):
    return isinstance(sid,str) and re.fullmatch(r'vv(?:17)?-[a-f0-9]{64}',sid) is not None


def clean_name(name):
    if not isinstance(name,str) or not name.strip() or len(name.strip())>32 or not name.strip().isprintable():
        raise ValueError('请填写 1 至 32 个字符的音色名称。')
    return name.strip()


def clean_text(text):
    if not isinstance(text,str) or len(text)>400 or '\x00' in text:
        raise ValueError('参考文字不能超过 400 字。')
    text=' '.join(text.split())
    if text and not re.search(r'[a-zA-Z0-9\u3400-\u9fff]',text):
        raise ValueError('请填写录音实际朗读的内容，或留空。')
    return text


@dataclass(frozen=True)
class Voice:
    sid: str
    name: str
    transcript: str
    features: bytes

    @classmethod
    def create(cls,name,transcript,features):
        name,transcript=clean_name(name),clean_text(transcript)
        if not isinstance(features,bytes) or len(features)<12:
            raise ValueError('缺少可用的音色特征。')
        dim,frames,books=struct.unpack_from('<III',features)
        if (dim not in (1024,2048) or books!=16 or frames>375 or (frames and frames<37)
                or bool(frames)!=bool(transcript) or len(features)!=12+4*(dim+frames*books)):
            raise ValueError('音色数据与千问 Base 模型不匹配。')
        embedding=np.frombuffer(features,'<f4',count=dim,offset=12)
        codes=np.frombuffer(features,'<i4',offset=12+4*dim)
        if (not np.isfinite(embedding).all() or not 1e-7<float(np.max(np.abs(embedding)))<=1000
                or np.any(codes<0) or np.any(codes>=2048)):
            raise ValueError('音色特征无效，请换一段清晰录音。')
        digest=hashlib.sha256(features+b'\0'+transcript.encode('utf8')).hexdigest()
        return cls(('vv17-' if dim==2048 else 'vv-')+digest,name,transcript,features)

    @property
    def large(self):
        return self.sid.startswith('vv17-')

    def packet(self):
        text=self.transcript.encode('utf8')
        return struct.pack('<I',len(text))+self.features+text

    def as_dict(self):
        return dict(id=self.sid,name=self.name,transcript=self.transcript,
                    features=base64.b64encode(self.features).decode('ascii'))


def read_audio(root,path):
    """Decode a local file or an in-memory microphone WAV to the same 24 kHz input."""
    data=path if isinstance(path,bytes) else None
    if data is None:
        path=Path(path)
        fmt=path.suffix.lower().lstrip('.')
        if fmt not in ('wav','mp3','flac'):
            raise ValueError('支持 WAV、MP3、FLAC 录音。')
        size,protocol,source=path.stat().st_size,'file',str(path.resolve())
    else:
        size,protocol,source,fmt=len(data),'pipe','pipe:0','wav'
    if size>64*1024*1024:
        raise ValueError('录音太大，请先截取 3 至 30 秒的单人语音。')
    cmd=[str(root/'backends'/'ffmpeg.exe'),'-nostdin','-hide_banner','-loglevel','error',
         '-protocol_whitelist',protocol,'-f',fmt,'-i',source,'-t','31',
         '-vn','-ac','1','-ar',str(RATE),'-f','f32le','pipe:1']
    try:
        res=subprocess.run(cmd,input=data,capture_output=True,timeout=25,creationflags=subprocess.CREATE_NO_WINDOW)
    except (OSError,subprocess.TimeoutExpired) as exc:
        raise ValueError('录音解码失败，请检查 backends 中的 FFmpeg。') from exc
    if res.returncode or not res.stdout:
        raise ValueError('无法读取录音，请尝试导出为 WAV 再导入。')
    samples=np.frombuffer(res.stdout,'<f4')
    if not RATE*3<=len(samples)<=RATE*30:
        raise ValueError(f'录音需为 3 至 30 秒。当前长度约 {len(samples)/RATE:.1f} 秒' +
                         ('或更长。' if len(samples)>RATE*30 else '。'))
    samples,peak=check_signal(samples,RATE)
    return (samples*(.92/peak)).astype('<f4')


def check_signal(samples,rate):
    samples=samples-np.mean(samples)
    peak=float(np.max(np.abs(samples)))
    if not np.isfinite(peak) or peak<.003 or np.count_nonzero(abs(samples)>.02*peak)<rate//4:
        raise ValueError('有效声音太少，请检查麦克风或录音音量，并使用清晰的单人录音。')
    return samples,peak


def read_pack(file):
    with Path(file).open('rb') as stream:
        raw=stream.read(MAX_PACK+1)
    if len(raw)>MAX_PACK:
        raise ValueError('音色包超过 16 MB，请分批导出。')
    try:
        pack=json.loads(raw.decode('utf8'))
        if not isinstance(pack,dict) or pack.get('format') not in (FORMAT,MULTI_FORMAT):
            raise ValueError()
        rows=pack['voices']
        if not isinstance(rows,list) or not 1<=len(rows)<=MAX_COUNT:
            raise ValueError()
        voices=[]
        for obj in rows:
            if not isinstance(obj,dict) or not isinstance(obj['features'],str) or len(obj['features'])>44000:
                raise ValueError()
            voice=Voice.create(obj['name'],obj['transcript'],base64.b64decode(obj['features'],validate=True))
            if obj['id']!=voice.sid or (voice.large and pack['format']==FORMAT):
                raise ValueError()
            voices.append(voice)
        return voices
    except (KeyError,ValueError,TypeError,RecursionError) as exc:
        raise ValueError('无法导入。请使用完整的 VideoVoice 音色包（.vvpack）。') from exc


class VoiceLibrary:
    """Only the UI thread writes. Renderers read immutable profiles by stable content ID."""
    def __init__(self,store):
        self.db=store.db
        self.db.execute('CREATE TABLE IF NOT EXISTS personal_voices('
                        'id TEXT PRIMARY KEY, name TEXT UNIQUE, transcript TEXT, features BLOB)')
        self.voices={}
        for sid,name,transcript,features in self.db.execute(
                'SELECT id,name,transcript,features FROM personal_voices ORDER BY rowid'):
            try:
                v=Voice.create(name,transcript,features)
            except ValueError:
                continue
            if v.sid==sid:
                self.voices[sid]=v

    def _insert(self,profiles):
        additions={}
        names={v.name.casefold() for v in self.voices.values()}
        for v in profiles:
            if v.sid in self.voices or v.sid in additions:
                continue
            name=v.name
            i=2
            while name.casefold() in names:
                suffix=f' ({i})'
                name=v.name[:32-len(suffix)]+suffix
                i+=1
            names.add(name.casefold())
            additions[v.sid]=replace(v,name=name)
        with self.db:
            self.db.executemany('INSERT INTO personal_voices VALUES(?,?,?,?)',
                                [(v.sid,v.name,v.transcript,v.features) for v in additions.values()])
        self.voices.update(additions)
        return list(additions)

    def add(self,v):
        self._insert([v])
        return v.sid

    def rename(self,sid,name):
        name=clean_name(name)
        if any(v.sid!=sid and v.name.casefold()==name.casefold() for v in self.voices.values()):
            raise ValueError('这个名称已被使用。')
        new=replace(self.voices[sid],name=name)
        with self.db:
            self.db.execute('UPDATE personal_voices SET name=? WHERE id=?',(name,sid))
        self.voices[sid]=new

    def remove(self,sid):
        with self.db:
            self.db.execute('DELETE FROM personal_voices WHERE id=?',(sid,))
        self.voices.pop(sid,None)

    def import_pack(self,path):
        return self._insert(read_pack(path))

    def export_pack(self,path,ids):
        if not 1<=len(ids)<=MAX_COUNT:
            raise ValueError('每个包可导出 1 至 256 个音色。')
        path=Path(path)
        fmt=MULTI_FORMAT if any(self.voices[s].large for s in ids) else FORMAT
        pack=dict(format=fmt,voices=[self.voices[s].as_dict() for s in ids])
        tmp=None
        try:
            with NamedTemporaryFile(dir=path.parent,mode='w',encoding='utf8',delete=False) as f:
                tmp=Path(f.name)
                json.dump(pack,f,ensure_ascii=False,separators=(',',':'))
            tmp.replace(path)
        finally:
            if tmp:
                tmp.unlink(missing_ok=True)
