"""Resolve stable engine paths through one atomic model selection file."""
import json
import os
from pathlib import Path
import re
from uuid import uuid4

MODEL='kokoro-multi-lang-v1_1'
MELO_DIR='vits-melo-tts-zh_en'
QWEN_DIR='qwen3-tts-0.6b'
QWEN17_DIR='qwen3-tts-1.7b'
FOLDERS={'melo':MELO_DIR,'kokoro':MODEL,'qwen':QWEN_DIR,'qwen17':QWEN17_DIR}
GROUP={v:k for k,v in FOLDERS.items()}
ORIGINAL='original'


def local(path):
    if path.is_symlink() or path.is_junction():
        raise ValueError('模型及其版本目录不能使用文件链接。')
    return path


def atomic_json(path,data):
    local(path.parent)
    path.parent.mkdir(exist_ok=True,parents=True)
    tmp=path.with_name('.'+uuid4().hex+'.tmp')
    try:
        with tmp.open('x',encoding='utf-8') as f:
            json.dump(data,f,ensure_ascii=False,separators=(',',':'))
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp,local(path))
    finally:
        tmp.unlink(missing_ok=True)


def versions(models):
    return local(local(Path(models))/'.vv-versions')


def slot_dir(models,slot):
    if slot==ORIGINAL:
        return local(models)
    if not isinstance(slot,str) or not re.fullmatch('[a-f0-9]{32}',slot):
        raise ValueError('模型版本标识无效。')
    return local(versions(models)/slot)


def read_state(models):
    state=local(versions(models)/'active.json')
    if not state.exists():
        return {}
    try:
        data=json.loads(state.read_text(encoding='utf8'))
        if not isinstance(data,dict) or not data.keys()<=FOLDERS.keys():
            raise ValueError()
        for pair in data.values():
            for name in ('current','previous'):
                slot_dir(models,pair[name])
        return data
    except (ValueError,TypeError,KeyError) as exc:
        raise ValueError('模型版本记录损坏，请恢复 models/.vv-versions/active.json 文件。') from exc


def selected(models,group):
    return read_state(models).get(group,{}).get('current',ORIGINAL)


def active_dir(models,folder):
    return local(slot_dir(models,selected(models,GROUP[folder]))/folder)


def metadata(models,group):
    slot=selected(models,group)
    if slot==ORIGINAL:
        return {}
    path=local(slot_dir(models,slot)/'meta.json')
    try:
        data=json.loads(path.read_text(encoding='utf8'))
        if (data['group']!=group or not isinstance(data['sizes'],dict)
                or not isinstance(data['releases'],dict) or not isinstance(data['hashes'],dict)):
            raise ValueError()
        return data
    except (OSError,ValueError,TypeError,KeyError) as exc:
        raise ValueError('当前模型版本记录不完整，请在模型管理中回退旧版。') from exc
