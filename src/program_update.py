"""Public HTTPS release feeds. Trust comes from the pinned publisher key, not the host."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from urllib.parse import urlsplit,unquote
from urllib.request import build_opener,HTTPRedirectHandler,Request
from uuid import uuid4

from app_version import VERSION
from model_install import Asset,fetch,check_stop
from model_paths import local

LIMIT=2*1024*1024
FEED='VideoVoice.json'
REPO=re.compile(r'[a-zA-Z0-9][a-zA-Z0-9-]{0,38}/[a-zA-Z0-9_.-]{1,100}')
EXE='VideoVoice.Update.exe'


def address(value):
    value=value.strip()
    if not value:
        return ''
    if len(value)>1500 or any(ch.isspace() or ord(ch)<32 for ch in value):
        raise ValueError('请输入不含空格的发布地址。')
    if REPO.fullmatch(value):
        value='https://github.com/'+value
    parts=urlsplit(value)
    if (parts.scheme!='https' or not parts.hostname or parts.username is not None or
        parts.password is not None or parts.query or parts.fragment or '\\' in unquote(value) or
        any(seg in ('.','..') for seg in unquote(parts.path).split('/'))):
        raise ValueError('请填 GitHub 的 用户名/仓库名，或不含令牌和查询参数的 HTTPS 地址。')
    if parts.port is not None and parts.port<1:
        raise ValueError('更新地址端口无效。')
    if parts.hostname.lower()=='github.com':
        repo=parts.path.strip('/')
        for suffix in ('/releases/latest/download/VideoVoice.json','/releases/latest','/releases'):
            if repo.endswith(suffix):
                repo=repo[:-len(suffix)]
                break
        if not REPO.fullmatch(repo):
            raise ValueError('请填写 GitHub 仓库地址，例如 owner/VideoVoice。')
        return 'https://github.com/'+repo+'/releases/latest/download/'+FEED
    path=parts.path.rstrip('/')
    if not path.lower().endswith('.json'):
        path+='/'+FEED
    return 'https://'+parts.netloc+path


class SecureRedirect(HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        dest=urlsplit(newurl)
        if dest.scheme!='https' or not dest.hostname or dest.username is not None:
            raise ValueError('拒绝不安全的更新下载地址。')
        return super().redirect_request(req,fp,code,msg,headers,newurl)


def newer(remote,installed=VERSION):
    return tuple(map(int,remote.split('.')))>tuple(map(int,installed.split('.')))


def choose(release,installed=VERSION):
    delta=release.get('patch')
    return delta if delta and delta.get('from')==installed and delta['size']<release['full']['size'] else release['full']


def helper(root):
    path=local(local(root/'backends')/EXE)
    if not path.is_file():
        raise ValueError('更新工具缺失，请重新解压完整本体包。')
    return path


def verify(root,raw):
    if not 0<len(raw)<=LIMIT:
        raise ValueError('软件版本清单为空或过大。')
    result=subprocess.run([str(helper(root)),'--verify'],input=raw,capture_output=True,
                          timeout=20,creationflags=subprocess.CREATE_NO_WINDOW)
    if result.returncode or not result.stdout:
        raise ValueError('更新清单未通过发布签名验证，请确认更新地址和发布者。')
    return json.loads(result.stdout)


def check(root,source):
    url=address(source)
    if not url:
        raise ValueError('请先设置软件更新地址。')
    try:
        req=Request(url,headers={'User-Agent':'VideoVoice/'+VERSION,'Cache-Control':'no-cache'})
        with build_opener(SecureRedirect()).open(req,timeout=14) as res:
            if res.status!=200 or urlsplit(res.geturl()).scheme!='https':
                raise ValueError('无法获取有效的 HTTPS 版本清单。')
            raw=res.read(LIMIT+1)
    except OSError as exc:
        raise ValueError('未能读取版本清单。请检查网络、更新地址和公开访问权限。') from exc
    return verify(root,raw),raw


def workdir(root):
    return local(local(root/'data')/'software-updates')


def job_path(root,key):
    if not re.fullmatch('[0-9a-f]{32}',key):
        raise ValueError('软件更新任务编号无效。')
    return local(workdir(root)/key)


def drop_job(root,key):
    job=job_path(root,key)
    if not job.is_dir():
        return
    if job.resolve().parent!=workdir(root).resolve() or workdir(root).resolve().parent!=local(root/'data').resolve():
        raise ValueError('临时更新目录异常。')
    for part in job.rglob('*'):
        local(part)
    shutil.rmtree(job)


def prepare(root,source,raw,tell,stop):
    check_stop(stop)
    info=verify(root,raw)
    if not newer(info['version']):
        raise ValueError('此更新不高于当前版本。')
    url=address(source)
    cache=workdir(root)
    cache.mkdir(exist_ok=True,parents=True)
    chosen=choose(info)
    options=[chosen] if chosen==info['full'] else [chosen,info['full']]
    for package in options:
        delta=package==info.get('patch')
        check_stop(stop)
        part=local(cache/(package['sha256']+'.part'))
        need=package['size']+sum(f['size'] for f in info['files'])+32*1024*1024
        if shutil.disk_usage(cache).free<need:
            raise ValueError('更新目录空间不足，建议预留 600 MB 以上空间。')
        download=url.rsplit('/',1)[0]+'/'+package['name']
        a=Asset(package['name'],package['size'],package['sha256'],download,'program')
        def progress(n,text):
            if text=='校验模型':
                text='校验软件包'
            tell(round(n*850/a.size),1000,('增量包' if delta else '完整本体')+f' · {text}  {n/1e6:.1f} / {a.size/1e6:.1f} MB')
        try:
            fetch(a,part,progress,stop,opener=build_opener(SecureRedirect()).open)
        except ValueError as exc:
            if delta and getattr(exc.__cause__,'code',None) in (404,410):
                tell(0,1000,'未找到增量包，改用完整本体。')
                continue
            raise ValueError('软件包下载或校验失败，请核对发布文件和网络后重试。') from exc
        check_stop(stop)
        tell(900,1000,'正在校验签名、软件文件和本机版本…')
        key=uuid4().hex
        job=job_path(root,key)
        job.mkdir()
        try:
            (job/FEED).write_bytes(raw)
            result=subprocess.run([str(helper(root)),'--stage',key,'patch' if delta else 'full'],
                capture_output=True,timeout=240,creationflags=subprocess.CREATE_NO_WINDOW)
            check_stop(stop)
            if result.returncode==12 and delta:
                part.unlink(missing_ok=True)
                drop_job(root,key)
                tell(0,1000,'本机文件与增量包不符，改用完整本体。')
                continue
            if result.returncode:
                detail=result.stderr.decode('utf8',errors='replace')[:120]
                raise ValueError('软件包验证失败。'+detail)
            if (job/'Apply.exe').read_bytes()!=helper(root).read_bytes():
                raise ValueError('更新工具校验失败。')
            part.unlink(missing_ok=True)
            tell(1000,1000,'验证通过，正在准备重启。')
            return key
        except Exception:
            drop_job(root,key)
            raise


def handoff(root,key):
    tool=local(job_path(root,key)/'Apply.exe')
    if tool.read_bytes()!=helper(root).read_bytes():
        raise ValueError('更新工具已被改动。')
    env={k:v for k,v in os.environ.items() if not k.startswith('_PYI_')}
    env['PYINSTALLER_RESET_ENVIRONMENT']='1'
    return subprocess.Popen([str(tool),'--apply',str(os.getpid())],cwd=root,env=env,
         creationflags=subprocess.CREATE_NO_WINDOW,close_fds=True)


def previous_result(root):
    folder=workdir(root)
    if not folder.is_dir():
        return ''
    status=local(folder/'result.txt')
    message=''
    if status.is_file() and status.stat().st_size<8192:
        message=status.read_text(encoding='utf8')
        status.unlink()
    for child in folder.iterdir():
        if re.fullmatch('[0-9a-f]{32}',child.name) and local(child).is_dir():
            done=local(child/'finished')
            if done.is_file() and done.stat().st_size==4 and done.read_bytes()==b'done':
                try:
                    drop_job(root,child.name)
                except OSError:
                    pass  # Apply.exe may still be releasing the file. Retry on next launch.
    return message
