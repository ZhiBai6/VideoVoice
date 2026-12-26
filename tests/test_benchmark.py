"""The speed check must execute fresh native inference and leave user audio untouched."""
from types import SimpleNamespace

import numpy as np
import pytest

from benchmark import compare, SAMPLE, SPEAKER, RUNS
from engines import Cancelled, RATE


class Clock:
    def __init__(self):
        self.value=0.
        self.requests=[]
        self.closed=[]

    def __call__(self):
        return self.value

    def workers(self, times):
        def factory(root, device, benchmark=False):
            assert benchmark
            values = iter(times[device])

            def generate(text,sid,stop):
                self.requests.append((device,text,sid))
                sec=next(values)
                if isinstance(sec,Exception):
                    raise sec
                self.value+=sec
                return np.full(3*RATE,.03,dtype='float32')
            return SimpleNamespace(generate=generate,close=lambda:self.closed.append(device))
        return factory


@pytest.mark.parametrize('cpu,gpu,expected', [
    ([25,2,3,4],[2,1,9,2],'vulkan'),
    ([20,1,1,11],[2,3,3,3],'cpu'),
    ([2,2,2,2],[1,2,2,2],'cpu'),
    ([1,2,2,2],[OSError('gpu failed')],'cpu'),
    ([RuntimeError('cpu failed')],[1,2,2,2],'vulkan'),
    ([1,2,2,2],[1,1,TimeoutError()],'cpu'),
    ([RuntimeError()],[OSError()],None),
])
def test_winner_and_errors(tmp_path,cpu,gpu,expected):
    clock=Clock()
    scores=compare(tmp_path,lambda *_:None,lambda:False,clock.workers({'cpu':cpu,'vulkan':gpu}),clock)
    assert scores['winner']==expected
    assert clock.closed==['cpu','vulkan']
    assert all(t==SAMPLE and s==SPEAKER for _,t,s in clock.requests)
    for name,seq in [('cpu',cpu),('vulkan',gpu)]:
        if len(seq)==4:
            assert scores[name]['seconds']==sorted(seq[1:])[1]
            assert len(scores[name]['runs'])==RUNS
        else:
            assert scores[name]['seconds'] is None
            assert scores[name]['error']
    assert list(tmp_path.iterdir())==[]


def test_cancel_before_gpu(tmp_path):
    c=Clock()
    with pytest.raises(Cancelled):
        compare(tmp_path,lambda *_:None,lambda:len(c.requests)>=3,
                c.workers({'cpu':[3,4,5,6]}),c)
    assert c.closed==['cpu']


def test_invalid_audio_excluded(tmp_path):
    def invalid(*args, **kwargs):
        return SimpleNamespace(generate=lambda *_:np.zeros(RATE,dtype='float32'),close=lambda:None)
    assert compare(tmp_path,lambda *_:None,lambda:False,invalid)['winner'] is None
