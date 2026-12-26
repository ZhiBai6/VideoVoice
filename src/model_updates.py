"""Prepare immutable engine snapshots and publish all selected groups in one switch."""
import hashlib
import json
import logging
import os
import shutil
from uuid import uuid4

from model_install import (GROUP_KEYS, KEY_FILES, CHUNK, available, check_stop,
                           current_assets, fetch, verify, _unpack)
from model_paths import (FOLDERS, ORIGINAL, MODEL, active_dir, atomic_json, local,
                         read_state, slot_dir, versions)
from model_probe import probe
from model_sources import decode, encode, generation

LABELS={'melo':'MeloTTS','kokoro':'Kokoro','qwen':'千问 0.6B'}


def components(root):
    ready=available(root)
    groups={k:(k,) for k in ('melo','kokoro') if k in ready}
    qwen=tuple(k for k in ('qwen','clone') if k in ready)
    if qwen:
        groups['qwen']=('token',)+qwen
    return groups


def plan(root,latest):
    """Compare actual file identities, not repo timestamps or filenames alone."""
    changes={}
    for group,keys in components(root).items():
        if not all(k in latest for k in GROUP_KEYS[group]):
            continue
        current=current_assets(root,group)
        diff=[k for k in keys if latest[k].digest!=current[k].digest]
        # An older mirror or revision must never overwrite a newer local version.
        if diff and all((generation(latest[k]),latest[k].stamp)>=(generation(current[k]),current[k].stamp)
                        for k in diff):
            changes[group]=tuple(latest[k] for k in diff)
    return changes


def label(items):
    if not items:
        return '—'
    identity=''.join(a.digest for a in items)
    short=items[0].digest[:7] if len(items)==1 else hashlib.sha256(identity.encode()).hexdigest()[:7]
    stamp=max(a.stamp for a in items)[:10].replace('-','.')
    return f'{stamp} · {short}'


def part_path(root,asset):
    return local(local(local(root/'data')/'model-downloads')/(asset.digest[:32]+'.part'))


def _tree(folder,stop):
    """Fingerprint actual installed files, including unpacked dictionaries."""
    files={}
    for entry in sorted(local(folder).rglob('*')):
        check_stop(stop)
        if local(entry).is_dir():
            continue
        if not entry.is_file():
            raise ValueError('模型目录中发现无效文件。')
        h=hashlib.sha256()
        with entry.open('rb') as f:
            for block in iter(lambda:f.read(CHUNK),b''):
                check_stop(stop)
                h.update(block)
        files[entry.relative_to(folder).as_posix()]=h.hexdigest()
    if not files:
        raise ValueError('未找到模型文件。')
    return files


def _signature(files):
    return hashlib.sha256(json.dumps(files,sort_keys=True).encode()).hexdigest()


def _drop(models,slot):
    """Discard only a generated, unselected slot located under this model library."""
    if slot==ORIGINAL:
        return
    base=versions(models).resolve()
    folder=slot_dir(models,slot)
    if not folder.exists():
        return
    if folder.resolve().parent!=base or base.parent!=models.resolve():
        raise ValueError('版本目录位置异常。')
    if any(slot in (s['previous'],s['current']) for s in read_state(models).values()):
        return
    for entry in folder.rglob('*'):
        local(entry)
    shutil.rmtree(folder)


def _retire(models,group,slot):
    # Never remove the original models, a modified backup or anything outside our own slot.
    if slot==ORIGINAL:
        return
    try:
        folder=slot_dir(models,slot)
        if {f.name for f in folder.iterdir()}!={FOLDERS[group],'meta.json'}:
            return
        info=json.loads(local(folder/'meta.json').read_text(encoding='utf8'))
        if info['group']==group and _tree(folder/FOLDERS[group],lambda:False)==info['hashes']:
            _drop(models,slot)
    except Exception:
        logging.warning('Could not retire an obsolete model snapshot',exc_info=True)


def _copy_verified(source,target,asset,stop):
    if not verify(local(source),asset,stop):
        raise ValueError('已安装的千问共用文件未通过校验，请先修复模型。')
    try:
        os.link(source,target)
    except OSError:
        with source.open('rb') as src,target.open('xb') as dest:
            for block in iter(lambda:src.read(CHUNK),b''):
                check_stop(stop)
                dest.write(block)


def _stage(root,slot,group,keys,latest,changed,stop):
    models=root/'models'
    location=slot_dir(models,slot)
    folder=location/FOLDERS[group]
    location.mkdir()
    releases={k:latest[k] for k in GROUP_KEYS[group]}
    if group=='qwen':
        folder.mkdir()
        for key in keys:
            a=latest[key]
            if a in changed:
                _copy_verified(part_path(root,a),folder/a.name,a,stop)
            else:
                _copy_verified(active_dir(models,a.folder)/a.name,folder/a.name,a,stop)
        sizes={a.name:a.size for a in releases.values()}
    else:
        a=latest[group]
        _unpack(part_path(root,a),a,location,stop)
        files=list(KEY_FILES[a.folder])
        if a.folder==MODEL:
            files.append('espeak-ng-data/phondata')
        if not all(local(folder/f).is_file() and (folder/f).stat().st_size>0 for f in files):
            raise ValueError('新版模型缺少必要文件，已保留当前版本。')
        sizes={f:(folder/f).stat().st_size for f in files}
    hashes=_tree(folder,stop)
    if group=='qwen' and any(hashes[a.name]!=a.digest for a in (latest[k] for k in keys)):
        raise ValueError('千问文件校验失败，已保留当前版本。')
    atomic_json(location/'meta.json',dict(group=group,sizes=sizes,hashes=hashes,
                                          releases={k:encode(a) for k,a in releases.items()}))
    return hashes


def _check_space(root,changes):
    need=32*1024*1024
    for group,items in changes.items():
        for a in items:
            part=part_path(root,a)
            have=part.stat().st_size if part.is_file() else 0
            need+=a.size-have if have<=a.size else a.size
            if group!='qwen':
                need+=2*a.size
    if shutil.disk_usage(root).free<need:
        raise ValueError(f'更新需要约 {need/1e9:.2f} GB 可用空间，请清理后重试。')


def apply(root,latest,tell,stop,groups=None):
    latest={k:decode(k,encode(a)) for k,a in latest.items()}
    changes={k:v for k,v in plan(root,latest).items() if groups is None or k in groups}
    if not changes:
        return []
    check_stop(stop)
    models=local(root/'models')
    base=versions(models)
    base.mkdir(exist_ok=True)
    cache=local(local(root/'data')/'model-downloads')
    cache.mkdir(parents=True,exist_ok=True)
    _check_space(root,changes)
    state=read_state(models)
    after=state.copy()
    included=components(root)
    total=sum(a.size for items in changes.values() for a in items)
    completed=0
    created={}
    try:
        for group,items in changes.items():
            for a in items:
                check_stop(stop)
                part=part_path(root,a)
                def progress(n,msg):
                    # Qt signals carry signed 32-bit ints. Reserve the last 20% for local validation.
                    tell(round((completed+n)/total*800),1000,f'{LABELS[group]} · {msg}  {(completed+n)/1e6:.1f} / {total/1e6:.1f} MB')
                fetch(a,part,progress,stop)
                if not verify(part,a,stop):
                    raise ValueError('更新文件校验失败。')
                completed+=a.size
        for index,(group,items) in enumerate(changes.items()):
            check_stop(stop)
            tell(800+round(index*190/len(changes)),1000,LABELS[group]+' · 正在准备新版本并核对旧版')
            current=state.get(group,{}).get('current',ORIGINAL)
            previous=_tree(active_dir(models,FOLDERS[group]),stop)
            slot=uuid4().hex
            created[group]=slot
            _stage(root,slot,group,included[group],latest,items,stop)
            tell(800+round((index+.5)*190/len(changes)),1000,LABELS[group]+' · 正在本机静音试合成')
            probe(root,group,slot,stop)
            original=state.get(group,{}).get('original_signature',_signature(previous))
            before=current_assets(root,group)
            after[group]=dict(current=slot,previous=current,signature=_signature(previous),
                              original_signature=original,previous_label=label([before[k] for k in included[group]]))
        if state!=read_state(models):
            raise ValueError('模型版本已经变化，请重新检查。')
        check_stop(stop)
        atomic_json(base/'active.json',after)
    except Exception:
        for slot in created.values():
            _drop(models,slot)
        raise
    for group,items in changes.items():
        if group in state:
            _retire(models,group,state[group]['previous'])
        for a in items:
            try:
                part_path(root,a).unlink(missing_ok=True)
            except OSError:
                logging.warning('Downloaded archive still in use')
    tell(1000,1000,'模型已切换')
    return list(changes)


def rollback(root,group,tell,stop):
    models=root/'models'
    state=read_state(models)
    if group not in state:
        raise ValueError('没有可以回退的版本。')
    pair=state[group]
    current,old=pair['current'],pair['previous']
    check_stop(stop)
    tell(100,1000,'正在校验本机备份')
    old_folder=slot_dir(models,old)/FOLDERS[group]
    if _signature(_tree(old_folder,stop))!=pair['signature']:
        raise ValueError('旧版文件缺失或已变动，未切换版本。')
    if old!=ORIGINAL:
        record=json.loads(local(old_folder.parent/'meta.json').read_text(encoding='utf8'))
        if record['group']!=group:
            raise ValueError('备份版本不匹配。')
        for k in GROUP_KEYS[group]:
            decode(k,record['releases'][k])
    tell(500,1000,'正在静音验证旧版')
    probe(root,group,old,stop)
    check_stop(stop)
    if state!=read_state(models):
        raise ValueError('模型版本已经变化，请重新检查。')
    # Rollback consumes this restore point. The next check will offer the newer release again.
    if old==ORIGINAL:
        del state[group]
    else:
        # Keep the bundled model available as the final fallback even after multiple updates.
        original=slot_dir(models,ORIGINAL)/FOLDERS[group]
        entries=pair.get('original_signature')
        state[group]=dict(current=old,previous=ORIGINAL,signature=entries or _signature(_tree(original,stop)),
                          previous_label='初始版本')
    check_stop(stop)
    atomic_json(versions(models)/'active.json',state)
    _retire(models,group,current)
    tell(1000,1000,'已回退')
    return [group]
