import hashlib
from io import BytesIO
from pathlib import Path

import pytest

from model_install import Asset, fetch, required, available, install, CATALOG
from engines import Cancelled


class Reply(BytesIO):
    def __init__(self,body,code,start):
        super().__init__(body)
        self.status=code
        self.headers={'Content-Range':f'bytes {start}-5/6'}
    def geturl(self):
        return 'https://example.com/model'


def fake():
    return Asset('test.gguf',6,hashlib.sha256(b'abcdef').hexdigest(),'https://example.com/model')


@pytest.mark.parametrize('supports',[True,False])
def test_resume_or_restart(tmp_path,supports):
    tmp=tmp_path/'test.partial'
    tmp.write_bytes(b'abc')
    def request(req,timeout):
        assert req.get_header('Range')=='bytes=3-'
        return Reply(b'def' if supports else b'abcdef',206 if supports else 200,3)
    fetch(fake(),tmp,lambda *_:None,lambda:False,request)
    assert tmp.read_bytes()==b'abcdef'


def test_reject_bad_hash_and_cancel(tmp_path):
    tmp=tmp_path/'test.partial'
    with pytest.raises(ValueError,match='校验'):
        fetch(fake(),tmp,lambda *_:None,lambda:False,lambda *a,**kw:Reply(b'badbad',200,0))
    assert not tmp.exists()
    with pytest.raises(Cancelled):
        fetch(fake(),tmp,lambda *_:None,lambda:True)
    assert not tmp.exists()


def test_shared_component(tmp_path):
    assert available(tmp_path)==set()
    need=required(tmp_path,['qwen','clone'])
    assert len(need)==3 and sum(i.size for i in need)==2252354656
    assert required(tmp_path,['clone'])[0].name.startswith('qwen-tokenizer')
    assert required(tmp_path,['melo'])[0].size==167218472


def test_existing_installation(tmp_path):
    from os import environ
    p=Path(environ.get('VV_MODELS',tmp_path))
    if not (p/'qwen3-tts-0.6b'/'qwen-talker-0.6b-base-Q8_0.gguf').is_file():
        pytest.skip('Requires existing full model library')
    assert available(p.parent)==set(CATALOG)
    assert required(p.parent,list(CATALOG))==[]
