"""Read metadata only. Never accept a URL, executable or arbitrary filename from a feed."""
from dataclasses import replace
from datetime import datetime, timezone
import json
import re
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from model_install import COMPONENTS, GITHUB, HF, QWEN_DIR

GH_API='https://api.github.com/repos/k2-fsa/sherpa-onnx/releases/tags/tts-models'
GH_HTML='https://github.com/k2-fsa/sherpa-onnx/releases/expanded_assets/tts-models'
HF_API='https://huggingface.co/api/models/Serveurperso/Qwen3-TTS-GGUF?blobs=true'
HF_BASE=HF.rsplit('/',2)[0]+'/'
ONNX=('melo','kokoro')
GGUF=('token','qwen','clone')


def request(url,*,head=False):
    headers={'User-Agent':'VideoVoice/1.2','Accept-Encoding':'identity','Cache-Control':'no-cache'}
    if url==GH_API:
        headers['Accept']='application/vnd.github+json'
    with urlopen(Request(url,headers=headers,method='HEAD' if head else 'GET'),timeout=9) as res:
        dest=urlsplit(res.geturl())
        if dest.scheme!='https' or (not head and dest.hostname!=urlsplit(url).hostname):
            raise ValueError('版本源地址不匹配')
        if head:
            return int(res.headers['Content-Length'])
        limit=6*1024*1024
        body=res.read(limit+1)
        if len(body)>limit:
            raise ValueError('版本信息过大')
        return body


def encode(a):
    return {k:getattr(a,k) for k in ('name','size','stamp','digest','revision')}


def decode(key,info):
    """Constrain remote and cached releases to the supported engine families."""
    base=COMPONENTS[key]
    name,sz,digest,ref=(info[k] for k in ('name','size','digest','revision'))
    if key=='kokoro':
        if not re.fullmatch(r'kokoro-multi-lang-v1_[1-9]\d?\.tar\.bz2',name):
            raise ValueError('不支持的 Kokoro 系列')
    elif name!=base.name:
        raise ValueError('不支持的模型文件')
    if type(sz) is not int or not 0<sz<=max(base.size*2,200000000):
        raise ValueError('更新文件大小异常')
    if not re.fullmatch('[0-9a-f]{64}',digest):
        raise ValueError('缺少 SHA-256')
    created=datetime.fromisoformat(info['stamp'])
    if created.tzinfo is None:
        raise ValueError('缺少日期')
    stamp=created.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    if base.folder==QWEN_DIR:
        if not re.fullmatch('[0-9a-f]{40}',ref):
            raise ValueError('无效的千问版本')
        url=HF_BASE+ref+'/'+name+'?download=true'
    else:
        ref=''
        url=GITHUB+name
    return replace(base,name=name,size=sz,digest=digest,stamp=stamp,revision=ref,url=url)


def huggingface_assets(obj):
    rows={f['rfilename']:f for f in obj['siblings']}
    assets={}
    for key in GGUF:
        a=COMPONENTS[key]
        f=rows[a.name]
        assets[key]=decode(key,dict(name=a.name,size=f['size'],stamp=obj['lastModified'],
                                    digest=f['lfs']['sha256'],revision=obj['sha']))
    return assets


def gh_key(name):
    if name==COMPONENTS['melo'].name:
        return 'melo'
    if re.fullmatch(r'kokoro-multi-lang-v1_[1-9]\d?\.tar\.bz2',name):
        return 'kokoro'


def generation(a):
    return int(a.name.split('_')[-1].split('.')[0]) if gh_key(a.name)=='kokoro' else 0


def github_assets(obj):
    if obj.get('tag_name')!='tts-models':
        return {}
    assets={}
    for row in obj['assets']:
        key=gh_key(row['name'])
        if not key or row.get('state')!='uploaded':
            continue
        try:
            digest=(row.get('digest') or '').removeprefix('sha256:')
            info=dict(name=row['name'],size=row['size'],stamp=row['updated_at'],digest=digest,revision='')
            a=decode(key,info)
            if key not in assets or generation(a)>generation(assets[key]):
                assets[key]=a
        except (KeyError,ValueError,TypeError):
            continue
    return assets


def release_page():
    # GitHub's assets page exposes the same digests, even when the API is rate limited.
    html=request(GH_HTML).decode('utf8')
    rows=[]
    for block in html.split('</li>'):
        match=re.search(r'href="/k2-fsa/sherpa-onnx/releases/download/tts-models/([^"/]+\.tar\.bz2)"',block)
        if not match:
            continue
        name=match[1]
        key=gh_key(name)
        if not key:
            continue
        block=block[match.end():]
        h=re.search(r'sha256:([0-9a-f]{64})\b',block)
        date=re.search(r'datetime="([^"]+)"',block)
        if h and date:
            a=COMPONENTS[key]
            size=a.size if h[1]==a.digest else request(GITHUB+name,head=True)
            rows.append(dict(name=name,digest=h[1],size=size,updated_at=date[1],state='uploaded'))
    return github_assets({'tag_name':'tts-models','assets':rows})


def github():
    try:
        data=github_assets(json.loads(request(GH_API)))
    except (OSError,ValueError,TypeError,KeyError):
        data={}
    if len(data)<2:
        try:
            data={**release_page(),**data}
        except (OSError,ValueError,TypeError,KeyError):
            pass
    return data


def check_sources():
    """A failure on one host must never mask another host's updates."""
    files,errors={},{}
    sources=[('GitHub',ONNX,github),('Hugging Face',GGUF,lambda:huggingface_assets(json.loads(request(HF_API))))]
    for host,keys,read in sources:
        try:
            files.update(read())
        except Exception:
            pass
        for key in keys:
            if key not in files:
                errors[key]=host
    return files,errors
