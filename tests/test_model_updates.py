"""No network calls, native code or real models required for transaction tests."""
from dataclasses import replace
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import tarfile

import pytest

import model_updates as updates
import model_sources as feeds
import model_install as mi
from model_paths import active_dir, read_state
from engines import Cancelled, MELO_DIR, QWEN_DIR
from engine import Renderer, Settings


def digest(data):
    return hashlib.sha256(data).hexdigest()


def test_official_lists_and_fixed_download_hosts():
    gh={'tag_name':'tts-models','assets':[
        {'name':a.name,'state':'uploaded','size':a.size,'digest':'sha256:'+a.digest,
         'updated_at':a.stamp,'browser_download_url':'https://invalid.test/bad'}
        for a in (mi.MELO,mi.KOKORO)]}
    assert feeds.github_assets(gh)=={'melo':mi.MELO,'kokoro':mi.KOKORO}
    hf={'sha':'f'*40,'lastModified':'2026-12-22T10:01:02.000Z',
        'siblings':[{'rfilename':a.name,'size':a.size,'lfs':{'sha256':a.digest}}
                    for a in (mi.BASE,mi.TOKEN,mi.CUSTOM)]}
    files=feeds.huggingface_assets(hf)
    assert set(files)=={'token','clone','qwen'}
    assert all('/'+'f'*40+'/' in a.url for a in files.values())
    hf['sha']='../main'
    with pytest.raises(ValueError):
        feeds.huggingface_assets(hf)
    gh['assets'][0]['digest']='sha256:invalid'
    assert 'melo' not in feeds.github_assets(gh)


def test_github_fallback_and_offline(monkeypatch):
    a=mi.MELO
    html=f'<li><a href="/k2-fsa/sherpa-onnx/releases/download/tts-models/{a.name}">link</a>' \
         f'<span>sha256:{a.digest}</span><relative-time datetime="{a.stamp}"></relative-time></li>'
    monkeypatch.setattr(feeds,'request',lambda url,**kw: html.encode() if 'expanded_assets' in url else b'{}')
    files,errors=feeds.check_sources()
    assert files=={'melo':a} and errors and 'clone' in errors and 'kokoro' in errors


def package(data=b'new audio model'):
    buf=BytesIO()
    with tarfile.open(fileobj=buf,mode='w:bz2') as arc:
        for name in mi.KEY_FILES[MELO_DIR]:
            member=tarfile.TarInfo(MELO_DIR+'/'+name)
            member.size=len(data)
            arc.addfile(member,BytesIO(data))
    return buf.getvalue()


@pytest.fixture
def melo(tmp_path,monkeypatch):
    monkeypatch.setitem(mi.KEY_FILES,MELO_DIR,dict.fromkeys(mi.KEY_FILES[MELO_DIR],128))
    folder=tmp_path/'models'/MELO_DIR
    folder.mkdir(parents=True)
    for name,size in mi.KEY_FILES[MELO_DIR].items():
        with (folder/name).open('wb') as f:
            f.truncate(size)
    (folder/'notes.txt').write_text('keep')
    raw=package()
    newer=replace(mi.MELO,size=len(raw),digest=digest(raw),stamp='2027-02-03T04:05:06Z')
    def download(a,path,progress,stop):
        path.write_bytes(raw)
    monkeypatch.setattr(updates,'fetch',download)
    monkeypatch.setattr(updates,'probe',lambda *args:None)
    return tmp_path,folder,{'melo':newer}


def run(root,latest):
    return updates.apply(root,latest,lambda *a:None,lambda:False)


def test_update_restarts_cache_and_offline_rollback(melo):
    root,folder,latest=melo
    render=Renderer(root/'models',root/'work')
    first=render._cache_path('你好',103,Settings())
    assert updates.plan(root,latest)=={'melo':(latest['melo'],)}
    run(root,latest)
    assert (active_dir(root/'models', MELO_DIR)/'model.onnx').read_bytes()==b'new audio model'
    assert mi.available(root)=={'melo'} and mi.required(root,['melo'])==[]
    assert updates.plan(root,latest)=={}
    assert render._cache_path('你好',103,Settings())!=first
    assert read_state(root/'models')['melo']['previous']=='original'
    updates.rollback(root,'melo',lambda *a:None,lambda:False)
    assert active_dir(root/'models', MELO_DIR)==folder
    assert render._cache_path('你好',103,Settings())==first
    assert (folder/'notes.txt').read_text()=='keep'
    assert updates.plan(root,latest)


def test_failed_probe_cancel_and_bad_digest_leave_working_copy(melo,monkeypatch):
    root,folder,latest=melo
    def reject(*args):
        raise ValueError('不兼容')
    monkeypatch.setattr(updates,'probe',reject)
    with pytest.raises(ValueError,match='不兼容'):
        run(root,latest)
    assert not read_state(root/'models')
    with pytest.raises(Cancelled):
        updates.apply(root,latest,lambda *a:None,lambda:True)
    monkeypatch.setattr(updates,'fetch',lambda a,p,*args:p.write_bytes(b'corrupt'))
    with pytest.raises(ValueError,match='校验'):
        run(root,latest)
    assert active_dir(root/'models',MELO_DIR)==folder
    assert mi.available(root)=={'melo'}


def test_shared_token_once_and_matching_versions(tmp_path,monkeypatch):
    folder=tmp_path/'models'/QWEN_DIR
    folder.mkdir(parents=True)
    keys=('token','qwen','clone')
    old={}
    for k in keys:
        a=mi.COMPONENTS[k]
        data=k.encode()
        (folder/a.name).write_bytes(data)
        old[k]=replace(a,size=len(data),digest=digest(data))
        monkeypatch.setitem(mi.COMPONENTS,k,old[k])
    for k in ('qwen','clone'):
        monkeypatch.setitem(mi.CATALOG,k,(old['token'],old[k]))
    raw=b'updated token'
    new={**old,'token':replace(old['token'],size=len(raw),digest=digest(raw),
                               revision='f'*40,stamp='2027-01-23T00:00:00Z')}
    calls=[]
    def fetch(a,path,progress,stop):
        calls.append(a.name)
        path.write_bytes(raw)
    monkeypatch.setattr(updates,'fetch',fetch)
    monkeypatch.setattr(updates,'probe',lambda *a:None)
    assert updates.plan(tmp_path,new)=={'qwen':(new['token'],)}
    run(tmp_path,new)
    assert calls==[mi.TOKEN.name]
    assert not mi.required(tmp_path,['qwen','clone'])
    target=active_dir(tmp_path/'models',QWEN_DIR)
    assert (target/mi.TOKEN.name).read_bytes()==raw
    assert (target/mi.CUSTOM.name).read_bytes()==b'qwen'
    assert (target/mi.BASE.name).read_bytes()==b'clone'
    assert mi.available(tmp_path)=={'qwen','clone'}
    assert not updates.plan(tmp_path,old)
    updates.rollback(tmp_path,'qwen',lambda *a:None,lambda:False)
    assert active_dir(tmp_path/'models',QWEN_DIR)==folder
    assert mi.available(tmp_path)=={'qwen','clone'}
    assert (folder/mi.TOKEN.name).read_bytes()==b'token'


def test_damaged_rollback_is_rejected_and_unrelated_files_preserved(melo):
    root,folder,latest=melo
    run(root,latest)
    old=read_state(root/'models')
    (folder/'model.onnx').write_bytes(b'changed')
    with pytest.raises(ValueError,match='旧版'):
        updates.rollback(root,'melo',lambda *a:None,lambda:False)
    assert read_state(root/'models')==old
    assert mi.available(root)=={'melo'}


def test_newer_local_and_atomic_failure(melo,monkeypatch):
    root,folder,latest=melo
    assert not updates.plan(root,{'melo':replace(latest['melo'],stamp='2024-01-01T00:00:00Z')})
    def denied(path,data):
        if path.name=='active.json':
            raise OSError('denied')
        import model_paths
        model_paths.atomic_json(path,data)
    monkeypatch.setattr(updates,'atomic_json',denied)
    with pytest.raises(OSError):
        run(root,latest)
    assert active_dir(root/'models',MELO_DIR)==folder
    assert not list((root/'models'/'.vv-versions').iterdir())


def test_repeated_updates_and_stable_fallback(melo,monkeypatch):
    root,folder,latest=melo
    run(root,latest)
    first=active_dir(root/'models',MELO_DIR)
    raw=package(b'second model')
    monkeypatch.setattr(updates,'fetch',lambda a,p,*args:p.write_bytes(raw))
    new={'melo':replace(latest['melo'],stamp='2027-04-05T06:07:08Z',digest=digest(raw),size=len(raw))}
    run(root,new)
    assert (active_dir(root/'models',MELO_DIR)/'model.onnx').read_bytes()==b'second model'
    updates.rollback(root,'melo',lambda *a:None,lambda:False)
    assert active_dir(root/'models',MELO_DIR)==first
    updates.rollback(root,'melo',lambda *a:None,lambda:False)
    assert active_dir(root/'models',MELO_DIR)==folder


def test_invalid_state_cannot_point_outside(tmp_path):
    path=tmp_path/'models'/'.vv-versions'
    path.mkdir(parents=True)
    (path/'active.json').write_text(json.dumps({'qwen':{'current':'../bad','previous':'original'}}))
    with pytest.raises(ValueError):
        read_state(tmp_path/'models')


def test_unsafe_archive_rejected(tmp_path):
    path=tmp_path/'bad.tar.bz2'
    with tarfile.open(path,'w:bz2') as tar:
        tar.addfile(tarfile.TarInfo(MELO_DIR+'/../outside.txt'))
    with pytest.raises(ValueError):
        mi._unpack(path,replace(mi.MELO,size=path.stat().st_size),tmp_path,lambda:False)
    assert not (tmp_path/'outside.txt').exists()


@pytest.fixture
def ui(melo):
    os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
    from PySide6.QtWidgets import QApplication
    from app import Studio,Task,configure
    from model_dialog import ModelDialog
    app=QApplication.instance() or QApplication([])
    configure(app)
    root,folder,latest=melo
    studio=Studio(root,manage_models=True)
    d=ModelDialog(studio,root,Task)
    d.show()
    d.update_tab.click()
    yield studio,d,d.updates,latest
    d.reject()
    studio.close()
    app.processEvents()


def wait_until(predicate):
    from PySide6.QtCore import QTimer,QEventLoop
    if predicate():
        return
    loop=QEventLoop()
    poll=QTimer()
    poll.timeout.connect(lambda:loop.quit() if predicate() else None)
    poll.start(25)
    QTimer.singleShot(15000,loop.quit)
    loop.exec()
    poll.stop()
    assert predicate()


def test_daily_manual_toggle_apply_and_rollback(ui,monkeypatch):
    import model_monitor as monitor
    from PySide6.QtWidgets import QMessageBox
    w,d,u,latest=ui
    m=w.update_monitor
    seen=[]
    def read():
        seen.append(1)
        return latest,{}
    monkeypatch.setattr(monitor,'check_sources',read)
    m.start()
    wait_until(lambda:not m.busy)
    assert seen==[1] and u.apply_btn.isEnabled() and '可更新' in u.total.text()
    m.maybe_check()
    assert seen==[1] and not m.busy
    u.auto.click()
    saved=monitor.ModelMonitor(w,w.root)
    assert not saved.automatic and saved.pending()
    saved.last=0
    saved.start()
    assert not saved.busy
    u.check_btn.click()
    wait_until(lambda:not m.busy)
    assert seen==[1,1]
    u.apply_btn.click()
    assert u.job and not d.install_tab.isEnabled()
    wait_until(lambda:not u.job)
    assert '已更新' in u.info.text() and not u.apply_btn.isEnabled()
    assert '最新' in u.rows['melo'][3].text()
    monkeypatch.setattr(monitor,'check_sources',lambda:({},dict.fromkeys(mi.COMPONENTS,'GitHub')))
    u.check_btn.click()
    wait_until(lambda:not m.busy)
    assert '失败' in u.total.text() and u.rows['melo'][4].isEnabled()
    monkeypatch.setattr(QMessageBox,'question',lambda *a:QMessageBox.StandardButton.Yes)
    u.rows['melo'][4].click()
    wait_until(lambda:not u.job)
    assert '已回退' in u.info.text() and not u.rows['melo'][4].isEnabled()
    assert len(seen)==2


def test_close_during_download_waits_and_preserves_active(ui,monkeypatch):
    import time
    w,d,u,latest=ui
    def slow(asset,path,progress,stop):
        while not stop():
            time.sleep(.01)
        raise Cancelled()
    monkeypatch.setattr(updates,'fetch',slow)
    w.update_monitor.latest=latest
    w.update_monitor.changed.emit()
    u.apply_btn.click()
    assert u.job
    d.reject()
    wait_until(lambda:not u.job)
    assert not d.isVisible() and mi.available(w.root)=={'melo'}
    assert not read_state(w.root/'models')

