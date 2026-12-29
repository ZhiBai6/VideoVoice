"""Opt-in model downloads. Fixed official release URLs, resumable locally, verified before publication."""
from dataclasses import dataclass
import hashlib
from http.client import IncompleteRead
import os
from pathlib import Path
import shutil
import tarfile
from tempfile import TemporaryDirectory
import time
from urllib.request import Request, urlopen

from engines import MODEL, MELO_DIR, QWEN_DIR, Cancelled
from model_paths import GROUP, QWEN17_DIR, active_dir, metadata, local as check_path

GITHUB = 'https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/'
HF = ('https://huggingface.co/Serveurperso/Qwen3-TTS-GGUF/resolve/'
      'b7ee2e8c7459c3bea99da23e3d178125a7d1713c/')
CHUNK=1024*512


@dataclass(frozen=True)
class Asset:
    name: str
    size: int
    digest: str
    url: str
    folder: str = QWEN_DIR
    stamp: str = ''
    revision: str = ''


def _asset(name,size,digest,folder=QWEN_DIR):
    stamp={MELO_DIR:'2026-12-22T08:34:42Z', MODEL:'2026-10-26T09:09:44Z',
           QWEN_DIR:'2026-09-09T15:05:30Z'}[folder]
    return Asset(name,size,digest,HF+name+'?download=true' if folder==QWEN_DIR else GITHUB+name,
                 folder,stamp,HF.split('/')[-2] if folder==QWEN_DIR else '')


KOKORO=_asset(MODEL+'.tar.bz2',364855331,'b78e1ac42b852e839cceaafbe88f66806bf5860992d1d7b9a3f2ad1198427aed',MODEL)
MELO=_asset(MELO_DIR+'.tar.bz2',167218472,'826530766943389dad1512371db97997f51676922039268178105d79b5db8217',MELO_DIR)
TOKEN=_asset('qwen-tokenizer-12hz-Q8_0.gguf',291150624,'1883beeed99348fc35e23dd225e9082f93f6f8c109330a33d935baa8acdbfd94')
CUSTOM=_asset('qwen-talker-0.6b-customvoice-Q8_0.gguf',968588544,'4eb38675c736ed6ac72012846ac8d6ef80e5af8bc05726870f0b3a6569588519')
BASE=_asset('qwen-talker-0.6b-base-Q8_0.gguf',992615488,'d54dbaf10591421fa764ed630d764efa717ae40cd959bd48c66d4eb1af226426')
def _large(kind,size,digest):
    name=f'qwen-talker-1.7b-{kind}-Q8_0.gguf'
    return Asset(name,size,digest,HF.replace('huggingface.co','hf-mirror.net')+name+'?download=true',
                 QWEN17_DIR,TOKEN.stamp,TOKEN.revision)


CUSTOM17=_large('customvoice',2042834304,'cab2cff67a0a557310febe558dc83076b28ed790e491867eb2751759f4cd89fa')
BASE17=_large('base',2079448256,'4b9a33a236908dd9435a42f7a396e38038329d053b704342a6413c08544c4fda')
LARGE_MODELS={'qwen17':CUSTOM17,'clone17':BASE17}
CATALOG={'melo':(MELO,), 'kokoro':(KOKORO,), 'qwen':(TOKEN,CUSTOM), 'clone':(TOKEN,BASE),
         **{k:(TOKEN,a) for k,a in LARGE_MODELS.items()}}
COMPONENTS={'melo':MELO,'kokoro':KOKORO,'token':TOKEN,'qwen':CUSTOM,'clone':BASE}
GROUP_KEYS={'melo':('melo',),'kokoro':('kokoro',),'qwen':('token','qwen','clone')}
KEY_FILES={MODEL:{'model.onnx':325561476,'voices.bin':53790720,'tokens.txt':1111,'date-zh.fst':59154,
                  'lexicon-zh.txt':2120131,'lexicon-us-en.txt':5956885,'phone-zh.fst':88630,'number-zh.fst':64482},
           MELO_DIR:{'model.onnx':170429550,'tokens.txt':655,'lexicon.txt':6837671,
                     'date.fst':59154,'phone.fst':88630,'number.fst':64482}}


def current_assets(root,group):
    from model_sources import decode
    info=metadata(root/'models',group)
    return {key:decode(key,info['releases'][key]) if info else COMPONENTS[key] for key in GROUP_KEYS[group]}


def installed(root,a):
    try:
        models=root/'models'
        folder=active_dir(models,a.folder)
        info=metadata(models,GROUP[a.folder])
        if a.folder==MODEL and not (folder/'espeak-ng-data'/'phondata').is_file():
            return False
        files=KEY_FILES.get(a.folder,{a.name:a.size})
        if info:
            files={name:info['sizes'][name] for name in files}
        return all(check_path(folder/name).is_file() and (folder/name).stat().st_size==size for name,size in files.items())
    except (OSError,KeyError,ValueError):
        return False


def available(root):
    return {key for key,items in CATALOG.items() if all(installed(root,a) for a in items)}


def required(root,keys):
    want=[]
    for key in keys:
        if key in LARGE_MODELS:
            for a in (current_assets(root,'qwen')['token'], LARGE_MODELS[key]):
                if a not in want and not installed(root,a):
                    want.append(a)
            continue
        group='qwen' if key=='clone' else key
        active=current_assets(root,group)
        for name in (('token',key) if group=='qwen' else (key,)):
            a=active[name]
            if a not in want and not installed(root,a):
                want.append(a)
    return want


def check_stop(stop):
    if stop():
        raise Cancelled()


def verify(path,a,stop):
    if path.stat().st_size!=a.size:
        return False
    h=hashlib.sha256()
    with path.open('rb') as file:
        for chunk in iter(lambda:file.read(CHUNK),b''):
            check_stop(stop)
            h.update(chunk)
    return h.hexdigest()==a.digest


def fetch(a,path,progress,stop,opener=urlopen):
    """Only resume a matching byte range. A server ignoring Range restarts the file."""
    if path.is_symlink():
        raise ValueError('下载缓存不能是文件链接。')
    for attempt in range(3):
        check_stop(stop)
        start=path.stat().st_size if path.exists() else 0
        if start==a.size:
            break
        if start>a.size:
            start=0
        headers={'User-Agent':'VideoVoice/1.0','Accept-Encoding':'identity'}
        if start:
            headers['Range']=f'bytes={start}-'
        try:
            progress(start,'连接下载源')
            url=a.url
            if url.startswith(('https://huggingface.co/', 'https://hf-mirror.net/')):
                host='huggingface.co' if attempt==1 else 'hf-mirror.net'
                url='https://'+host+'/'+url.split('/',3)[3]
            with opener(Request(url,headers=headers),timeout=20) as res:
                if not res.geturl().lower().startswith('https://'):
                    raise ValueError('下载源未使用 HTTPS。')
                if res.status==200:
                    start=0
                elif res.status==206:
                    if not res.headers.get('Content-Range','').startswith(f'bytes {start}-'):
                        raise ValueError('服务器返回了错误的续传位置，请重试。')
                else:
                    raise ValueError('下载源暂时不可用。')
                with path.open('ab' if start else 'wb') as stream:
                    while True:
                        check_stop(stop)
                        data=res.read(CHUNK)
                        if not data:
                            break
                        start+=len(data)
                        if start>a.size:
                            raise ValueError('下载数据超出预期大小。')
                        stream.write(data)
                        progress(start,'正在下载')
            if start!=a.size:
                raise OSError('连接提前结束')
            break
        except (OSError,IncompleteRead) as exc:
            check_stop(stop)
            if attempt==2:
                source='千问模型源' if a.folder not in KEY_FILES else 'GitHub'
                raise ValueError(f'暂时无法从 {source} 完成下载。已保留进度，可重试或导入本地文件。') from exc
            progress(start,'连接中断，正在重试')
            for _ in range(10):
                check_stop(stop)
                time.sleep(.15)
    progress(a.size,'校验模型')
    if not verify(path,a,stop):
        path.unlink(missing_ok=True)
        raise ValueError('模型校验失败，已清除损坏的下载缓存，请重试。')


def _unpack(path,a,destination,stop):
    """The pinned archive has already passed SHA-256. Never extract links or absolute paths."""
    import re
    remaining=min(3*a.size+16000000,1200000000)
    count=0
    with tarfile.open(path,'r|bz2') as archive:
        for member in archive:
            check_stop(stop)
            parts=member.name.split('/')
            count+=1
            remaining-=member.size
            if (not parts or parts[0]!=a.name.removesuffix('.tar.bz2') or count>5000 or remaining<0 or
                    len(parts)>15 or len(member.name)>260 or any(
                    not p or p.endswith(('.',' ')) or any(c in p for c in ':\\*?"<>|') or
                    re.fullmatch(r'(?i)(con|prn|aux|nul|com\d|lpt\d)(\..*)?',p)
                    for p in parts) or not (member.isdir() or member.isfile())):
                raise ValueError('模型压缩包的目录结构异常。')
            if member.isdir():
                continue
            # Sherpa also ships an optional dictionary-building script. Inference never uses it.
            if parts[1:]==['dict','generate_user_dict.py']:
                continue
            file=destination.joinpath(a.folder,*parts[1:])
            if file.suffix.lower() in {'.exe','.dll','.cmd','.bat','.ps1','.py','.pyd','.lnk','.msi'}:
                raise ValueError('模型包包含不需要的可执行文件。')
            file.parent.mkdir(parents=True,exist_ok=True)
            with archive.extractfile(member) as src,file.open('xb') as dst:
                for block in iter(lambda:src.read(CHUNK),b''):
                    check_stop(stop)
                    dst.write(block)


def _publish(path,a,root,stop):
    models=root/'models'
    final=active_dir(models,a.folder)
    models.mkdir(exist_ok=True)
    if models.is_symlink() or models.is_junction() or final.is_symlink() or final.is_junction():
        raise ValueError('请使用本地模型目录。')
    if a.folder in (QWEN_DIR,QWEN17_DIR):
        final.mkdir(exist_ok=True)
        check_stop(stop)
        os.replace(path,final/a.name)
        return
    with TemporaryDirectory(dir=models,prefix='.install-') as tmp:
        dest=Path(tmp)
        _unpack(path,a,dest,stop)
        check_stop(stop)
        if not final.exists():
            os.replace(dest/a.folder,final)
        else:
            # Repair only the validated release's own files. Keep unrelated files intact.
            for f in (dest/a.folder).rglob('*'):
                if not f.is_file():
                    continue
                output=final/f.relative_to(dest/a.folder)
                if not output.resolve().is_relative_to(final.resolve()):
                    raise ValueError('模型文件路径异常。')
                output.parent.mkdir(parents=True,exist_ok=True)
                os.replace(f,output)
    path.unlink(missing_ok=True)


def install(root,assets,tell,stop,local=None):
    cache=root/'data'/'model-downloads'
    cache.mkdir(parents=True,exist_ok=True)
    total=sum(a.size for a in assets)
    completed=0
    for index,a in enumerate(assets,1):
        check_stop(stop)
        if not installed(root,a):
            part=cache/(a.name+'.part')
            if part.is_symlink() or cache.is_symlink() or cache.is_junction():
                raise ValueError('下载缓存目录异常。')
            def progress(count,label):
                # Units are KiB so that several GB fit the signed Qt progress signal.
                tell((completed+count)//1024,total//1024,f'{label}  {index}/{len(assets)}  ·  {a.name}')
            existing=part.stat().st_size if part.exists() else 0
            extra=max(a.size*2,215000000) if a.folder in KEY_FILES else 0
            if shutil.disk_usage(root).free < a.size-min(existing,a.size)+extra+16000000:
                raise ValueError('空间不足，请先腾出磁盘空间。')
            if local is None:
                fetch(a,part,progress,stop)
            else:
                src=local[a]
                progress(0,'校验本地文件')
                if not verify(src,a,stop):
                    raise ValueError('文件与指定模型的校验值不符，请使用本版本对应的原始文件。')
                if src.resolve()!=part.resolve():
                    with src.open('rb') as source,part.open('wb') as target:
                        for chunk in iter(lambda:source.read(CHUNK),b''):
                            check_stop(stop)
                            target.write(chunk)
                            progress(target.tell(),'复制模型')
                    if not verify(part,a,stop):
                        raise ValueError('模型复制校验失败。')
            progress(a.size,'正在解压安装' if a.folder in KEY_FILES else '正在安装')
            _publish(part,a,root,stop)
            if not installed(root,a):
                raise ValueError('模型文件不完整，请检查目录或重试。')
        completed+=a.size
    return len(assets)
