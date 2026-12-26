"""Run a small, silent CPU inference in a disposable process before activation."""
from pathlib import Path
import subprocess
import sys
import time

import numpy as np

from model_paths import FOLDERS, local, slot_dir
from model_install import BASE, CUSTOM, check_stop
from engines import Kokoro, Melo, QwenWorker, RATE
from voices import Voice


def run_probe(root,group,slot):
    models=slot_dir(root/'models',slot)
    folder=local(models/FOLDERS[group])
    text='你好。'
    try:
        if group=='melo':
            audio=Melo(models).engine.generate(text=text,sid=0,speed=1.0)
            samples=np.asarray(audio.samples)
            if audio.sample_rate<8000:
                return 1
        elif group=='kokoro':
            engine=Kokoro(models)
            engine._load()
            if engine.engine.num_speakers<103:
                return 1
            samples=engine(text,3,1.0)
        else:
            samples=[]
            for release,clone in ((CUSTOM,False),(BASE,True)):
                if not local(folder/release.name).is_file():
                    continue
                worker=QwenWorker(root,'cpu',clone=clone,probe_folder=folder)
                try:
                    sid=110
                    if clone:
                        # A generated waveform exercises the speaker encoder. Never read a user recording.
                        t=np.arange(RATE*4)/RATE
                        ref=(.2*np.sin(2*np.pi*190*t)*np.sin(3*np.pi*t)).astype('<f4')
                        sid=Voice.create('自检','',worker.extract(ref,lambda:False,False))
                    samples=worker.generate(text,sid,lambda:False)
                finally:
                    worker.close()
        return 0 if len(samples)>1000 and np.isfinite(samples).all() and np.max(np.abs(samples))>.002 else 1
    except Exception:
        return 1


def probe(root,group,slot,stop):
    check_stop(stop)
    args=[sys.executable]
    if getattr(sys,'frozen',False):
        args+=['--probe-model']
    else:
        args+=['-B',str(Path(__file__).resolve()),str(root.resolve())]
    with subprocess.Popen(args+[group,slot],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW) as child:
        try:
            until=time.monotonic()+260
            while child.poll() is None:
                check_stop(stop)
                if time.monotonic()>until:
                    raise ValueError('模型试运行超时，已保留当前版本。')
                time.sleep(.12)
            if child.returncode!=0:
                raise ValueError('模型试合成未通过，可能不兼容或内存不足。未切换版本。')
        finally:
            if child.poll() is None:
                child.kill()


if __name__=='__main__':
    sys.exit(run_probe(Path(sys.argv[1]),*sys.argv[2:]))
