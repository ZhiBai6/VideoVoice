"""Exercise the desktop sharing switch and the real TLS framing on loopback only."""
import hashlib
import json
import socket
import ssl
import struct
import threading
import time

import numpy as np
import pytest

import lan
from model_install import BASE17, CUSTOM17, TOKEN, required
from voices import Voice


@pytest.fixture
def host(tmp_path, monkeypatch):
    monkeypatch.setattr(lan, 'available', lambda root: {'qwen', 'qwen17', 'clone17', 'clone'})
    service = lan.LanService('127.0.0.1', lan.MobileRenderer(tmp_path,'cpu'), port=0).start()
    try:
        yield service
    finally:
        service.close()


def send(service, op, body=b'', **kwargs):
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    raw = socket.create_connection((service.host,service.port),timeout=5)
    conn = context.wrap_socket(raw)
    assert hashlib.sha256(conn.getpeercert(binary_form=True)).hexdigest() == service.pin
    meta = dict(version=1, op=op, size=len(body))
    meta.update(kwargs)
    data = json.dumps(meta).encode()
    conn.sendall(struct.pack('>I',len(data)) + data + body)
    return conn


def call(service, op, **kwargs):
    with send(service, op, **kwargs) as conn:
        length, = struct.unpack('>I', lan.receive(conn,4))
        data = json.loads(lan.receive(conn,length))
        return data, lan.receive(conn,data['size'])


def pair(host):
    return call(host,'pair',code=host.code)[0]['token']


def test_pairing_single_use_scoped_and_revoked(host):
    code = host.code
    assert 'error' in call(host,'catalog')[0]
    response, _ = call(host,'pair',code=code)
    assert response['voices'] == []
    assert 'clone-1.7b' in response['models']
    assert 'error' in call(host,'pair',code=code)[0]
    token = response['token']
    assert 'models' in call(host,'catalog',token=token)[0]
    call(host,'leave',token=token)
    assert 'error' in call(host,'catalog',token=token)[0]
    host.pairing(True)
    host.deadline = 0
    assert 'error' in call(host,'pair',code=host.code)[0]
    host.pairing(True)
    for _ in range(5):
        assert 'error' in call(host,'pair',code='wrong')[0]
    assert '尝试过多' in call(host,'pair',code=host.code)[0]['error']


def test_private_models_and_shared_voices(host,monkeypatch):
    renderer = host.renderer
    token = pair(host)
    features = np.full(2048,.05,'<f4').tobytes()
    voice = Voice.create('测试','',struct.pack('<III',2048,0,16)+features)
    params = dict(token=token,text='你好。',speed=100,speaker=110)
    ids = []

    def generate(text,sid,speed,device,stop):
        ids.append(sid)
        if isinstance(sid,str):
            assert renderer.bank.voices[sid].features == voice.features
        return np.array([.1,-.1],'<f4')

    monkeypatch.setattr(renderer.bank,'generate',generate)
    for model in ['qwen','qwen-1.7b']:
        data, pcm = call(host,'speak',model=model,**params)
        assert data['rate']==24000 and len(pcm)==8
    assert ids==[110,120]
    assert 'error' in call(host,'speak',model='clone-1.7b',profile=voice.sid,**params)[0]
    assert 'error' in call(host,'speak',model='clone',body=features,**params)[0]
    assert call(host,'speak',model='clone-1.7b',body=features,**params)[1]
    assert not renderer.bank.voices and not renderer.shared
    renderer.shared[voice.sid] = voice
    assert call(host,'catalog',token=token)[0]['voices']==[
        dict(name=voice.name,key=voice.sid,model='clone-1.7b')]
    assert call(host,'speak',model='clone-1.7b',profile=voice.sid,**params)[1]
    assert ids[2:] == [voice.sid,voice.sid]
    assert 'error' in call(host,'extract',token=token,model='clone-1.7b',withText=True,body=b'1234')[0]
    assert 'error' in call(host,'speak',model='melo',**params)[0]
    assert 'error' in call(host,'speak',model='qwen',size=33001,**params)[0]


@pytest.mark.parametrize('shutdown',[True,False])
def test_stop_or_disconnect_cancels_only_mobile_inference(host, monkeypatch, shutdown):
    start, done = threading.Event(), threading.Event()

    def run(meta,body,stop):
        start.set()
        while not stop():
            time.sleep(.01)
        done.set()
        raise lan.Cancelled()

    monkeypatch.setattr(host.renderer,'run',run)
    token = pair(host)
    with send(host,'speak',token=token):
        assert start.wait(3)
        assert '正在处理' in call(host,'speak',token=token)[0]['error']
        if shutdown:
            host.close()
            assert not host.clients and not host.code
    assert done.wait(3)


def test_opt_in_existing_desktop_dialog(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication
    from app import Studio
    import lan_dialog
    app = QApplication.instance() or QApplication([])
    window = Studio(tmp_path)
    assert window.lan is None
    monkeypatch.setattr(lan_dialog, 'addresses',lambda:['127.0.0.1'])
    monkeypatch.setattr(lan_dialog, 'LanService',lambda host,r:lan.LanService(host,r,port=0))
    dialog = lan_dialog.LanDialog(window)
    try:
        assert not dialog.share.isChecked()
        dialog.switch()
        service = window.lan
        assert service.code and not dialog.qr.pixmap().isNull()
        pair(service)
        dialog.accept()
        assert not service.code and service.clients and not service.stopped.is_set()
        window.close()
        app.processEvents()
        assert service.stopped.is_set() and not service.clients
    finally:
        window.stop_lan()


def test_17_shared_token_and_private_host(tmp_path):
    assert required(tmp_path,['qwen17','clone17'])==[TOKEN,CUSTOM17,BASE17]
    for host in ('0.0.0.0','8.8.8.8','169.254.1.1'):
        with pytest.raises(ValueError):
            lan.LanService(host, None, port=0)
