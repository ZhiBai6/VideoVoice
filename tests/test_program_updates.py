import os
import json
from io import BytesIO
from pathlib import Path
from unittest.mock import Mock

import pytest
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtCore import QTimer, QEventLoop
from PySide6.QtWidgets import QApplication

import program_update as update
from program_ui import ProgramDialog,ProgramMonitor
from app_version import DEFAULT_REPO
from app import Studio,Task,configure


@pytest.mark.parametrize('value,expected',[
    ('demo/voice','https://github.com/demo/voice/releases/latest/download/VideoVoice.json'),
    ('https://github.com/demo/voice/','https://github.com/demo/voice/releases/latest/download/VideoVoice.json'),
    ('https://test.invalid/voice','https://test.invalid/voice/VideoVoice.json'),
    ('https://test.invalid/folder/release.json','https://test.invalid/folder/release.json'),
    ('',''),
])
def test_source(value,expected):
    assert update.address(value)==expected


@pytest.mark.parametrize('value',['http://test.invalid','ftp://files/a','file:///d:/x','https://a:b@host.net/test',
                                  'https://host.net/x?token=test','../foo','https://site.invalid/../evil','a/b/c'])
def test_reject_unsafe_addresses(value):
    with pytest.raises(ValueError):
        update.address(value)


def test_version_and_package_selection():
    assert update.newer('1.10.1','1.9.9')
    assert not update.newer('1.2.0','2.0.0')
    assert not update.newer('1.2.0','1.2.0')
    sample={'patch':{'from':'1.0.0','size':4},'full':{'size':45}}
    assert update.choose(sample,'1.0.0')==sample['patch']
    assert update.choose(sample,'0.8.0')==sample['full']


def wait(predicate):
    if predicate():
        return
    loop=QEventLoop()
    timer=QTimer()
    timer.timeout.connect(lambda:loop.quit() if predicate() else None)
    timer.start(35)
    QTimer.singleShot(12000,loop.quit)
    loop.exec()
    assert predicate()


def test_default_release_endpoint_and_check_persistence(tmp_path,monkeypatch):
    app=QApplication.instance() or QApplication([])
    configure(app)
    w=Studio(tmp_path)
    seen=[]
    monkeypatch.setattr(update,'newer',lambda v:v=='2.1.0')
    info=dict(product='VideoVoice-win-x64-stable-v1',version='2.1.0',published='2027-01-01',notes='更好的配音体验',
              patch=None,full=dict(name='VideoVoice-2.1.0-win-x64.zip',size=5123))
    def fake(root,source):
        seen.append(source)
        return info,b'signed'
    monkeypatch.setattr(update,'check',fake)
    mon=w.program_monitor
    assert mon.source=='https://github.com/ZhiBai6/VideoVoice/releases/latest/download/VideoVoice.json'
    assert mon.source==update.address(DEFAULT_REPO) and mon.automatic
    mon.start()
    wait(lambda:not mon.busy)
    assert seen==[update.address(DEFAULT_REPO)]
    mon.maybe_check()
    assert len(seen)==1
    d=ProgramDialog(w,mon,Task)
    d.show()
    assert d.source.text()==DEFAULT_REPO and d.install_btn.isEnabled()
    d.source.setText('test/voice')
    d.check_btn.click()
    wait(lambda:not mon.busy)
    assert len(seen)==2 and '2.1.0' in d.summary.text()
    assert d.install_btn.isEnabled() and mon.new_release
    mon.maybe_check()
    assert len(seen)==2
    d.auto.click()
    assert not ProgramMonitor(w,tmp_path).automatic
    d.source.setText('')
    d.save_btn.click()
    assert not mon.source and not mon.new_release and not d.install_btn.isEnabled()
    assert not ProgramMonitor(w,tmp_path).source
    d.reset_btn.click()
    assert mon.source==update.address(DEFAULT_REPO) and not mon.automatic
    assert d.source.text()==DEFAULT_REPO
    assert ProgramMonitor(w,tmp_path).source==mon.source
    d.reject()
    w.close()
    app.processEvents()


def test_corrupt_manifest_never_accepted():
    root=Path(__file__).resolve().parents[1]
    with pytest.raises(ValueError):
        update.verify(root,b'{"payload":"dGVzdA==","signature":"ZmFrZQ=="}')


def test_cancel_before_update_releases_job(tmp_path,monkeypatch):
    from engines import Cancelled
    with pytest.raises(Cancelled):
        update.prepare(tmp_path,'demo/repo',b'',lambda *a:None,lambda:True)


def test_https_redirect_policy():
    redirect=update.SecureRedirect()
    for value in ['http://example.invalid/update.zip','https://user@test.invalid/x','file:///bad']:
        with pytest.raises(ValueError):
            redirect.redirect_request(None,None,302,'',{},value)


def test_daily_initial_address_and_manual_check(tmp_path,monkeypatch):
    app=QApplication.instance() or QApplication([])
    w=Studio(tmp_path)
    (tmp_path/'update-source.txt').write_text('demo/repo\n')
    m=ProgramMonitor(w,tmp_path)
    assert m.source==update.address('demo/repo')
    seen=[]
    def offline(root,url):
        seen.append(url)
        raise ValueError('网络暂时不可用')
    monkeypatch.setattr(update,'check',offline)
    m.start()
    wait(lambda:not m.busy)
    assert len(seen)==1 and m.error and not m.new_release
    m=ProgramMonitor(w,tmp_path)
    m.start()
    assert len(seen)==1 and not m.busy
    m.check()
    wait(lambda:not m.busy)
    assert len(seen)==2
    m.configure('',True)
    assert not ProgramMonitor(w,tmp_path).source
    w.close()
    app.processEvents()


@pytest.mark.parametrize('cancel',[False,True])
def test_dialog_uses_save_before_handoff(tmp_path,monkeypatch,cancel):
    monkeypatch.setattr(update,'newer',lambda v:v=='999.0.0')
    app=QApplication.instance() or QApplication([])
    w=Studio(tmp_path)
    mon=w.program_monitor
    mon.configure('test/example',False)
    mon.release=dict(version='999.0.0',full={'size':100},notes='新版本')
    mon.raw=b'signed'
    mon.changed.emit()
    assert '新版' in w.software_btn.text()
    w.set_busy(True)
    assert not w.software_btn.isEnabled()
    w.set_busy(False)
    d=ProgramDialog(w,mon,Task)
    d.show()
    order=[]
    monkeypatch.setattr(update,'prepare',lambda *a:'prepared')
    monkeypatch.setattr(update,'drop_job',lambda root,key:order.append('discard'))
    monkeypatch.setattr(w,'save_draft',lambda:order.append('save'))
    monkeypatch.setattr(update,'handoff',lambda root,key:order.append('handoff'))
    d.install_btn.click()
    if cancel:
        d.stop_btn.click()
    wait(lambda:d.job is None)
    assert order==(['discard'] if cancel else ['save','handoff'])
    assert d.restarting is not cancel and not mon.installing
    d.reject()
    w.close()
    app.processEvents()
