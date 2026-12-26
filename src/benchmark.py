"""Fair, local and uncached Qwen speed comparison."""
from __future__ import annotations

import logging
import time

import numpy as np
from engines import Cancelled, QwenWorker, RATE

SAMPLE = '这是一段用于测试配音速度的旁白。'
SPEAKER = 111  # Serena, the same native speaker on both devices
RUNS = 3
DEVICES = ('cpu', 'vulkan')
NAMES = {'cpu':'CPU', 'vulkan':'Vulkan'}
TOTAL = (RUNS+1)*len(DEVICES)


def _median(values):
    return sorted(values)[len(values)//2]


def _reason(error):
    if isinstance(error, FileNotFoundError):
        return '找不到后端或模型文件'
    if isinstance(error, TimeoutError):
        return '合成超时'
    if isinstance(error, OSError):
        return '无法启动，请检查驱动和运行库'
    return str(error).replace('\n',' ')[:60] or '设备不可用'


def compare(root, tell, stop, factory=QwenWorker, clock=time.perf_counter):
    """One worker at a time. Neither Renderer caching nor EngineBank's CPU fallback is used."""
    result={'winner':None}
    completed=0
    for device in DEVICES:
        if stop():
            raise Cancelled()
        worker=None
        durations, lengths=[],[]
        row={'runs':durations, 'seconds':None, 'audio':None, 'error':None}
        result[device]=row
        try:
            tell(completed,TOTAL,dict(device=device,phase='加载与预热',runs=[]))
            worker=factory(root,device,benchmark=True)
            for n in range(RUNS+1):
                if stop():
                    raise Cancelled()
                if n:
                    tell(completed,TOTAL,dict(device=device,phase=f'第 {n} / {RUNS} 次',runs=durations.copy()))
                start=clock()
                audio=worker.generate(SAMPLE,SPEAKER,stop)
                elapsed=clock()-start
                if stop():
                    raise Cancelled()
                if not (RATE*.6 <= len(audio) <= 10*RATE and np.isfinite(audio).all()
                        and float(np.max(np.abs(audio))) >= .003):
                    raise RuntimeError('音频无效，未计成绩')
                if n:
                    durations.append(elapsed)
                    lengths.append(len(audio)/RATE)
                completed+=1
            row['seconds'] = _median(durations)
            row['audio'] = _median(lengths)
        except Cancelled:
            raise
        except (OSError, RuntimeError, ValueError) as exc:
            logging.warning('%s benchmark: %s',device,exc)
            row['error']=_reason(exc)
        finally:
            if worker is not None:
                worker.close()
        if stop():
            raise Cancelled()
        completed=(DEVICES.index(device)+1)*(RUNS+1)
        tell(completed,TOTAL,dict(device=device,phase='已完成',**row))
    valid=[d for d in DEVICES if result[d]['seconds'] is not None]
    if valid:
        result['winner']=min(valid,key=lambda d:result[d]['seconds'])
    return result
