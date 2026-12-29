"""Local engines. Every visible speaker has a stable product ID, including old Kokoro projects."""
from __future__ import annotations

import logging
import os
import queue
import struct
import subprocess
import threading
import time
from pathlib import Path

import numpy as np
from voices import is_personal
from model_paths import MODEL, MELO_DIR, QWEN_DIR, QWEN17_DIR, active_dir

RATE = 24000
FEMALE = (1,2,3,4,5,6,7,8,17,18,19,21,22,23,24,26,27,28,32,36,38,39,40,42,
          43,44,46,47,48,49,51,59,60,67,70,71,72,73,74,75,76,77,78,79,83,84,85,86,87,88,90,92,93,94,99)
MALE = (9,10,11,12,13,14,15,16,20,25,29,30,31,33,34,35,37,41,45,50,52,53,
        54,55,56,57,58,61,62,63,64,65,66,68,69,80,81,82,89,91,95,96,97,98,100)



KOKORO = 'Kokoro'
MELO = 'MeloTTS'
QWEN = 'Qwen3-TTS'
QWEN17 = '千问 1.7B'
QWENS = (QWEN, QWEN17)
ENGINES = (KOKORO, MELO, *QWENS)
# Worker indices are stable across builds. Never derive them from translated display names.
_QWEN = [('vivian', 'Vivian'), ('serena','Serena'), ('ono_anna','安奈'), ('sohee','素熙'),
         ('uncle_fu','傅叔'), ('dylan','京腔'), ('eric','川话'), ('ryan','Ryan'), ('aiden','Aiden')]
_GROUPS = {KOKORO:(range(3,58),range(58,103)), MELO:((103,),()), QWEN:(range(110,114),range(114,119))}
_GROUPS[QWEN17]=(range(120,124),range(124,129))
_BY_ID = {sid: key for key, groups in _GROUPS.items() for group in groups for sid in group}


def engine_for(sid):
    if is_personal(sid):
        return QWEN17 if sid.startswith('vv17-') else QWEN
    if sid not in _BY_ID:
        raise ValueError('找不到该音色，请重新选择。')
    return _BY_ID[sid]


def voices_for(engine, group=None):
    f, m = _GROUPS[engine]
    return list(f) + list(m) if group is None else list(_GROUPS[engine][group])


def voice_name(sid,voices=None):
    if is_personal(sid):
        return voices[sid].name if voices and sid in voices else '音色已移除'
    if engine_for(sid) in QWENS:
        return _QWEN[sid%10][1]
    if sid==103:
        return '中英女声'
    return f'女声 {sid-2:02}' if sid < 58 else f'男声 {sid-57:02}'


def voice_code(sid):
    if is_personal(sid):
        return '我的音色'
    if engine_for(sid) in QWENS:
        return _QWEN[sid%10][0]
    if sid==103:
        return 'zh_en'
    return f'zf_{FEMALE[sid-3]:03}' if sid < 58 else f'zm_{MALE[sid-58]:03}'


def label_for(sid,voices=None):
    return f'{engine_for(sid)} · {voice_name(sid,voices)}'


def native_path(folder):
    # Relative paths also work when an unpacked Windows directory contains commas or CJK.
    path = folder.resolve()
    cwd = Path.cwd()
    return path.relative_to(cwd) if path.is_relative_to(cwd) else path


class Cancelled(Exception):
    pass


class Kokoro:
    def __init__(self, models):
        self.models = models
        self.engine = None

    def _load(self):
        import sherpa_onnx as so
        p = native_path(active_dir(self.models,MODEL))
        files = ['model.onnx', 'tokens.txt', 'voices.bin', 'espeak-ng-data', 'lexicon-zh.txt',
                 'lexicon-us-en.txt', 'date-zh.fst', 'phone-zh.fst', 'number-zh.fst']
        missing = [name for name in files if not (p / name).exists()]
        if missing:
            raise FileNotFoundError('缺少模型文件 ' + ', '.join(missing) + '\n请检查 ' + str(p))
        # The native library expects comma-delimited paths.
        def absolute(name):
            return str(p / name)
        kokoro = so.OfflineTtsKokoroModelConfig(
            model=absolute('model.onnx'), voices=absolute('voices.bin'),
            tokens=absolute('tokens.txt'), data_dir=absolute('espeak-ng-data'),
            lexicon=absolute('lexicon-us-en.txt') + ',' + absolute('lexicon-zh.txt'))
        config = so.OfflineTtsConfig(
            model=so.OfflineTtsModelConfig(kokoro=kokoro, provider='cpu',
                                          num_threads=min(5, max(1, (os.cpu_count() or 4) // 2))),
            rule_fsts=','.join(absolute(f) for f in files[-3:]))
        if not config.validate():
            raise RuntimeError('模型未通过校验，请检查 models 文件夹。')
        self.engine = so.OfflineTts(config)

    def __call__(self, text, sid, speed):
        if self.engine is None:
            self._load()
        audio = self.engine.generate(text=text, sid=sid, speed=speed)
        if audio.sample_rate != RATE:
            raise ValueError('模型采样率不匹配，请使用 Kokoro v1.1 中文模型。')
        return np.array(audio.samples, dtype=np.float32)


class Melo:
    def __init__(self, models):
        import sherpa_onnx as so
        p = native_path(active_dir(models,MELO_DIR))
        files = ('model.onnx','tokens.txt','lexicon.txt','date.fst','phone.fst','number.fst')
        if not all((p / f).is_file() for f in files):
            raise FileNotFoundError(f'MeloTTS 文件不完整，请检查 {p}')
        vits = so.OfflineTtsVitsModelConfig(model=str(p / files[0]),tokens=str(p / files[1]),
                                           lexicon=str(p / files[2]))
        config = so.OfflineTtsConfig(
            model=so.OfflineTtsModelConfig(vits=vits,num_threads=min(5,max(1,(os.cpu_count() or 4)//2)),provider='cpu'),
            rule_fsts=','.join(str(p / f) for f in files[3:]))
        if not config.validate():
            raise RuntimeError('MeloTTS 模型校验未通过。')
        self.engine = so.OfflineTts(config)
        self.tools = models.parent/'backends'

    def __call__(self, text, speed):
        audio = self.engine.generate(text=text,sid=0,speed=speed)
        return convert(self.tools, np.array(audio.samples,dtype=np.float32),audio.sample_rate)


def convert(tools, audio, rate, speed=1.0):
    """Convert only in memory. atempo changes duration while retaining voice pitch."""
    if rate==RATE and speed==1.0:
        return audio
    ff = tools/'ffmpeg.exe'
    if not ff.is_file():
        raise FileNotFoundError('找不到音频转换组件，请保留 backends 文件夹。')
    cmd = [str(ff),'-nostdin','-hide_banner','-loglevel','error','-f','f32le',
           '-ar',str(rate),'-ac','1','-i','pipe:0']
    if speed != 1.0:
        cmd += ['-af', f'atempo={speed:.2f}']
    cmd += ['-ar',str(RATE),'-ac','1','-f','f32le','pipe:1']
    result = subprocess.run(cmd,input=np.asarray(audio,dtype='<f4').tobytes(),
                            capture_output=True,timeout=45,creationflags=subprocess.CREATE_NO_WINDOW)
    if result.returncode or not result.stdout:
        raise RuntimeError('音频转换失败，请检查 backends 文件夹。')
    return np.frombuffer(result.stdout,'<f4')


class QwenWorker:
    """One private child process. Fixed frames keep text out of filenames, argv and logs."""
    def __init__(self, root, device, benchmark=False, clone=False, probe_folder=None, large=False):
        self.large=large
        program = root/'backends'/f'qwen-{device}.exe'
        if device=='vulkan' and not (Path(os.getenv('SystemRoot','C:/Windows'))/'System32/vulkan-1.dll').is_file():
            raise RuntimeError('未检测到 Vulkan 运行库。')
        self.device = device
        self.clone = clone
        self.writer = None
        args = [str(program)] + (['--benchmark'] if benchmark else [])
        folder=probe_folder or active_dir(root/'models',QWEN_DIR)
        if large:
            from model_install import available, TOKEN
            if ('clone17' if clone else 'qwen17') not in available(root):
                raise FileNotFoundError('请先在模型管理中安装对应的千问 1.7B 模型。')
            codec=folder/TOKEN.name
            folder=active_dir(root/'models',QWEN17_DIR)
            args.extend(['--clone17' if clone else '--preset17',os.path.relpath(codec,folder)])
        elif clone:
            from model_install import available
            if probe_folder is None and 'clone' not in available(root):
                raise FileNotFoundError('千问 0.6B Base 音色克隆模型缺失或不完整，请安装含克隆模型的版本。')
            args.append('--clone')
        self.process = subprocess.Popen(args, cwd=folder,
                                        creationflags=subprocess.CREATE_NO_WINDOW,
                                        stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
        self.replies = queue.Queue()
        self.thread = threading.Thread(target=self._read,daemon=True)
        self.thread.start()

    def _read(self):
        try:
            while True:
                header = self.process.stdout.read(4)
                if len(header) != 4:
                    break
                n, = struct.unpack('<I', header)
                if not 0 < n <= RATE*85:
                    break
                pcm = self.process.stdout.read(4*n)
                if len(pcm)!=4*n:
                    break
                self.replies.put(pcm)
        except (OSError,ValueError):
            pass
        finally:
            self.replies.put(None)

    def _request(self,packet,stop,timeout):
        def send():
            try:
                self.process.stdin.write(packet)
                self.process.stdin.flush()
            except (ValueError,OSError):
                self.replies.put(None)
        if stop():
            raise Cancelled()
        if self.clone:
            # Large reference packets may fill the pipe before the model is ready.
            self.writer=threading.Thread(target=send,daemon=True)
            self.writer.start()
        else:
            send()
        deadline = time.monotonic() + timeout
        while True:
            if stop():
                raise Cancelled()
            if time.monotonic()>deadline:
                raise TimeoutError('千问合成超时，请尝试缩短句子。')
            try:
                raw = self.replies.get(timeout=.12)
            except queue.Empty:
                continue
            if raw is None:
                raise RuntimeError('千问推理程序已退出，请检查电脑内存、驱动和模型文件。')
            return raw

    def extract(self,pcm,stop,with_codes=True):
        if not self.clone or not 3*RATE<=len(pcm)<=30*RATE:
            raise ValueError('请选择 3 至 30 秒的参考音频。')
        packet=struct.pack('<III',len(pcm),1,int(with_codes))+np.asarray(pcm,'<f4').tobytes()
        return self._request(packet,stop,300 if self.large else 150)

    def generate(self,text,sid,stop):
        raw = text.replace('\0','').encode('utf8')
        max_frames = min(980, max(110, len(text)*9+50))
        if not 0<len(raw)<=4096:
            raise ValueError('此句过长，请拆分后再合成。')
        if self.clone and sid.large!=self.large:
            raise ValueError('音色与模型大小不匹配。')
        packet=struct.pack('<III',len(raw),0 if self.clone else sid-(120 if self.large else 110),max_frames)+raw
        if self.clone:
            packet+=sid.packet()
        timeout=max(95,min(300,len(text)*5))
        samples=np.frombuffer(self._request(packet,stop,timeout*2 if self.large else timeout),'<f4')
        if not np.all(np.isfinite(samples)) or np.max(np.abs(samples))<.003:
            raise RuntimeError('千问没有生成可用语音。')
        return samples

    def close(self):
        p = self.process
        if self.writer and self.writer.is_alive():
            if p.poll() is None:
                p.kill()
            self.writer.join(timeout=2)
        try:
            p.stdin.close()
        except OSError:
            pass
        try:
            p.wait(timeout=.65)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()
        self.thread.join(timeout=1)
        p.stdout.close()


class EngineBank:
    def __init__(self, models, voices=None):
        self.models = Path(models).resolve()
        self.kokoro = Kokoro(self.models)
        self.melo = None
        self.worker = None
        self.warning = ''
        self.voices = voices if voices is not None else {}

    def close(self):
        if self.worker:
            worker, self.worker = self.worker, None
            worker.close()

    def retry_gpu(self):
        self.warning = ''

    def device_for(self,sid,requested):
        return 'vulkan' if engine_for(sid) in QWENS and requested=='vulkan' and not self.warning else 'cpu'

    def qwen(self, text, sid, speed, device, stop):
        clone=is_personal(sid)
        large=engine_for(sid)==QWEN17
        if self.worker is not None and (self.worker.device!=device or self.worker.clone!=clone or self.worker.large!=large):
            self.close()
        from model_install import available
        if not clone and not large and 'qwen' not in available(self.models.parent):
            raise FileNotFoundError('千问模型不完整，请到模型管理中检查。')
        if self.worker is None:
            self.worker = QwenWorker(self.models.parent, device,clone=clone,large=large)
        samples = self.worker.generate(text,self.voices[sid] if clone else sid,stop)
        return convert(self.models.parent/'backends', samples,RATE,speed)

    def generate(self,text,sid,speed,requested,stop):
        kind = engine_for(sid)
        if stop():
            raise Cancelled()
        if kind==KOKORO:
            return self.kokoro(text,sid,speed)
        if kind==MELO:
            if self.melo is None:
                self.melo = Melo(self.models)
            return self.melo(text,speed)
        device = self.device_for(sid,requested)
        try:
            return self.qwen(text,sid,speed,device,stop)
        except Cancelled:
            self.close()
            raise
        except (OSError, RuntimeError) as exc:
            self.close()
            if device!='vulkan' or stop():
                if stop():
                    raise Cancelled() from exc
                raise RuntimeError(f'千问 CPU 合成失败。{exc}') from exc
            logging.warning('Vulkan backend unavailable, falling back to CPU: %s', exc)
            self.warning = 'Vulkan 不可用，已改用 CPU'
            try:
                return self.qwen(text,sid,speed,'cpu',stop)
            except Exception:
                self.close()
                raise
