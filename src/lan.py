"""Opt-in LAN rendering in the desktop process. No HTTP, file paths or remote commands."""
from collections import deque
from datetime import datetime, timedelta, timezone
import ipaddress
import json
from pathlib import Path
import secrets
import select
import socket
import ssl
import struct
import tempfile
import threading
import time

import numpy as np

from engines import Cancelled, EngineBank, QwenWorker, RATE
from model_install import available
from voices import Voice, check_signal

PORT = 42861
DISCOVER = b'VideoVoice/1 discover'
MODELS = {'melo':'melo', 'kokoro':'kokoro', 'qwen':'qwen', 'clone':'clone',
          'qwen-1.7b':'qwen17', 'clone-1.7b':'clone17'}
PRIVATE = tuple(map(ipaddress.ip_network, ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16')))
MAX_BODY = 30 * RATE * 4


def private_ip(address):
    return any(ipaddress.IPv4Address(address) in net for net in PRIVATE)


def identity():
    """An ephemeral certificate per start. Pairing pins the DER fingerprint on Android."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, 'VideoVoice LAN')])
    now = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(days=1)).not_valid_after(now + timedelta(days=30))
            .sign(key, hashes.SHA256()))
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / 'identity.pem'
        path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                            serialization.NoEncryption()) + cert.public_bytes(serialization.Encoding.PEM))
        context.load_cert_chain(path)
    return context, cert.fingerprint(hashes.SHA256()).hex()


def receive(sock, count):
    data = bytearray()
    while len(data) < count:
        block = sock.recv(min(65536, count-len(data)))
        if not block:
            raise EOFError()
        data.extend(block)
    return bytes(data)


def reply(sock, data, body=b''):
    frame = json.dumps(dict(data, size=len(body)), ensure_ascii=False, separators=(',',':')).encode()
    if len(frame)>131072:
        raise ValueError('目录过大，请在电脑上关闭个人音色共享。')
    sock.sendall(struct.pack('>I', len(frame)) + frame)
    if body:
        sock.sendall(body)


def text_field(meta, key, limit, optional=False):
    s = meta.get(key, '')
    if not isinstance(s, str) or len(s) > limit or '\0' in s or (not optional and not s.strip()):
        raise ValueError('文案或录音原文不正确。')
    s.encode('utf8')
    return s


class MobileRenderer:
    """Private engine bank. Neither desktop history nor clip cache is used."""
    def __init__(self, root, device, shared=None):
        self.root, self.device = root, device
        self.shared = shared if shared is not None else {}
        self.bank = EngineBank(root / 'models')

    def close(self):
        self.bank.close()
        self.bank.kokoro.engine = None
        self.bank.melo = None

    def catalog(self):
        ready = available(self.root)
        models = [k for k,v in MODELS.items() if v in ready]
        profiles = []
        for voice in self.shared.copy().values():
            key = 'clone-1.7b' if voice.large else 'clone'
            if key in models:
                profiles.append(dict(key=voice.sid, name=voice.name, model=key))
        return dict(models=models, voices=profiles, device=self.device)

    def extract(self, samples, large, with_text, stop):
        if not 3*RATE*4 <= len(samples) <= MAX_BODY or len(samples)%4:
            raise ValueError('录音需要 3–30 秒。')
        pcm = np.frombuffer(samples, '<f4')
        if not np.isfinite(pcm).all() or np.max(np.abs(pcm))>1.1:
            raise ValueError('录音数据不正确。')
        check_signal(pcm, RATE)
        self.close()
        for device in ([self.device,'cpu'] if self.device=='vulkan' else ['cpu']):
            if stop():
                raise Cancelled()
            worker = None
            try:
                worker = QwenWorker(self.root, device, clone=True, large=large)
                result = worker.extract(pcm, stop, with_text)
                voice = Voice.create('临时音色', '参考' if with_text else '', result)
                if voice.large != large:
                    raise ValueError('音色维度不匹配。')
                return result[12:]
            except (OSError,RuntimeError):
                if device=='cpu':
                    raise
            finally:
                if worker:
                    worker.close()

    def run(self, meta, body, stop):
        model = meta.get('model')
        if model not in self.catalog()['models']:
            raise ValueError('该模型在电脑上不可用，请刷新模型。')
        clone = model.startswith('clone')
        large = model.endswith('-1.7b')
        if meta['op']=='extract' and clone and type(meta.get('withText')) is bool:
            return self.extract(body, large, meta['withText'], stop)
        if meta['op']!='speak':
            raise ValueError('不支持的操作。')
        text = text_field(meta,'text',42)
        speed = meta.get('speed')
        if type(speed) is not int or not 65<=speed<=155:
            raise ValueError('语速不正确。')
        sid = meta.get('speaker')
        if clone:
            if body:
                words = text_field(meta,'transcript',240,True)
                dim = 2048 if large else 1024
                frames, rest = divmod(len(body)-4*dim,64)
                if rest or not 0<=frames<=375:
                    raise ValueError('音色数据不完整。')
                voice = Voice.create('手机音色', words, struct.pack('<III',dim,frames,16)+body)
            else:
                voice = self.shared.get(meta.get('profile'))
            if not voice or voice.large!=large:
                raise ValueError('请重新选择匹配的个人音色。')
            sid = voice.sid
            self.bank.voices[sid] = voice
        else:
            valid = {'melo':(103,), 'kokoro':range(3,103)}.get(model,range(110,119))
            if body or type(sid) is not int or sid not in valid:
                raise ValueError('请选择对应模型的音色。')
            if large:
                sid += 10
        try:
            samples = self.bank.generate(text, sid, speed/100, self.device, stop)
            if not 0<len(samples)<=RATE*140 or not np.isfinite(samples).all():
                raise RuntimeError('生成的语音无效。')
            return np.asarray(samples, '<f4').tobytes()
        finally:
            self.bank.voices.clear()


class LanService:
    """One private interface, bounded connections and one inference at a time."""
    def __init__(self, host, renderer, port=PORT):
        if not private_ip(host) and host!='127.0.0.1':
            raise ValueError('请选择局域网 IPv4 地址。')
        self.host, self.port = host, port
        self.renderer = renderer
        self.tls, self.pin = identity()
        self.gate = threading.Lock()
        self.engine_lock = threading.Lock()
        self.stopped = threading.Event()
        self.connections = set()
        self.clients = set()
        self.failures = deque()
        self.code = ''
        self.deadline = self.last_use = 0
        self.status = '等待手机连接'
        self.listener = self.discovery = None

    def pairing(self, enabled):
        with self.gate:
            self.code = f'{secrets.randbelow(1000000):06d}' if enabled else ''
            self.deadline = time.monotonic()+180 if enabled else 0

    def start(self):
        self.listener = socket.socket()
        try:
            self.listener.bind((self.host, self.port))
            self.port = self.listener.getsockname()[1]
            self.listener.listen(5)
            self.listener.settimeout(.4)
            if self.host!='127.0.0.1':
                self.discovery = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                self.discovery.settimeout(.5)
                self.discovery.bind(('', self.port))
                threading.Thread(target=self._discover, daemon=True).start()
            self.pairing(True)
            threading.Thread(target=self._serve, daemon=True).start()
        except Exception:
            self.close()
            raise
        return self

    def _discover(self):
        while not self.stopped.is_set():
            try:
                packet, addr = self.discovery.recvfrom(128)
                if packet==DISCOVER and private_ip(addr[0]):
                    self.discovery.sendto(b'VideoVoice/1 '+self.host.encode('ascii'), addr)
            except socket.timeout:
                continue
            except OSError:
                return

    def _serve(self):
        while not self.stopped.is_set():
            try:
                conn, addr = self.listener.accept()
            except socket.timeout:
                if self.last_use and time.monotonic()-self.last_use>90:
                    self.release_idle()
                continue
            except OSError:
                break
            with self.gate:
                if (self.stopped.is_set() or len(self.connections)>=5 or
                        not (private_ip(addr[0]) or addr[0]=='127.0.0.1')):
                    conn.close()
                    continue
                conn.settimeout(8)
                try:
                    conn = self.tls.wrap_socket(conn,server_side=True,do_handshake_on_connect=False)
                except OSError:
                    conn.close()
                    continue
                self.connections.add(conn)
            threading.Thread(target=self._handle, args=(conn,), daemon=True).start()

    def _authorize(self, meta):
        with self.gate:
            if meta.get('op')=='pair':
                now = time.monotonic()
                while self.failures and now-self.failures[0]>60:
                    self.failures.popleft()
                if len(self.failures)>=5:
                    raise ValueError('尝试过多，请稍后重新配对。')
                code = meta.get('code','')
                if not self.code or now>=self.deadline:
                    raise ValueError('请在电脑的局域网窗口刷新配对码。')
                if not isinstance(code,str) or not code.isascii() or not secrets.compare_digest(code,self.code):
                    self.failures.append(now)
                    raise ValueError('配对码有误。')
                if len(self.clients)>=8:
                    raise ValueError('设备已满，请在电脑重新开启。')
                token = secrets.token_hex(32)
                self.clients.add(token)
                self.code = ''
                self.status = '手机已连接'
                return token
            if not isinstance(meta.get('token'),str) or meta['token'] not in self.clients:
                raise ValueError('连接已失效，请重新配对。')
            if meta['op']=='leave':
                self.clients.discard(meta['token'])
        return None

    def _request(self, conn):
        length, = struct.unpack('>I',receive(conn,4))
        if not 1<=length<=8192:
            return
        meta = json.loads(receive(conn,length).decode('utf8'))
        if not isinstance(meta,dict) or meta.get('version')!=1:
            raise ValueError('协议版本不兼容。')
        token = self._authorize(meta)
        if token:
            reply(conn,dict(self.renderer.catalog(),token=token))
            return
        if meta['op']=='catalog':
            reply(conn,self.renderer.catalog())
            return
        if meta['op']=='leave':
            reply(conn,{})
            return
        size = meta.get('size',0)
        maximum = MAX_BODY if meta['op']=='extract' else 33000
        if type(size) is not int or not 0<=size<=maximum:
            raise ValueError('请求大小不正确。')
        body = receive(conn,size)
        if not self.engine_lock.acquire(blocking=False):
            raise ValueError('电脑正在处理其他配音，请稍后重试。')
        def stop():
            if self.stopped.is_set():
                return True
            try:
                return bool(select.select([conn],[],[],0)[0])
            except (OSError,ValueError):
                return True
        try:
            if stop():
                return
            self.status = '正在提取音色' if meta['op']=='extract' else '正在为手机配音'
            result = self.renderer.run(meta,body,stop)
            if not stop():
                reply(conn,dict(rate=RATE),result)
                self.status = '已发送至手机'
        finally:
            self.last_use = time.monotonic()
            self.engine_lock.release()
            if self.stopped.is_set():
                self.release_idle()

    def _handle(self, conn):
        try:
            conn.do_handshake()
            try:
                self._request(conn)
            except Cancelled:
                self.status = '任务已取消'
            except (KeyError,TypeError,ValueError,RecursionError) as exc:
                reason = str(exc) if isinstance(exc,ValueError) and str(exc).endswith('。') else '请求无效。'
                reply(conn,dict(error=reason))
            except (RuntimeError,OSError,MemoryError):
                self.status = '配音失败，请检查模型和设备'
                reply(conn,dict(error='电脑计算失败，请检查模型和内存，或切换至 CPU。'))
        except (OSError,EOFError):
            pass
        finally:
            conn.close()
            with self.gate:
                self.connections.discard(conn)

    def release_idle(self):
        if self.engine_lock.acquire(blocking=False):
            try:
                self.renderer.close()
                self.last_use = 0
            finally:
                self.engine_lock.release()

    def close(self):
        self.stopped.set()
        with self.gate:
            self.clients.clear()
            self.code = ''
            for conn in [self.listener,self.discovery,*self.connections]:
                if conn:
                    conn.close()
        self.release_idle()
