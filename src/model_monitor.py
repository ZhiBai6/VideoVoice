"""Shared by the studio and its model window. Background work reads only public metadata."""
import json
import logging
from queue import Empty, Queue
from threading import Thread
import time

from PySide6.QtCore import QObject, QTimer, Signal

from model_install import COMPONENTS, available
from model_paths import atomic_json, local
from model_sources import check_sources, decode, encode
from model_updates import plan

DAY=24*60*60


def _inspect(out):
    try:
        out.put(check_sources())
    except Exception:
        out.put(({},dict.fromkeys(COMPONENTS,'网络')))


class ModelMonitor(QObject):
    changed=Signal()

    def __init__(self,owner,root):
        super().__init__(owner)
        self.root=root
        self.path=root/'data'/'model-check.json'
        self.automatic=True
        self.last=0
        self.latest={}
        self.errors={}
        self.save_error=False
        self.inbox=Queue()
        self.timer=QTimer(self)
        self.timer.setInterval(180)
        self.timer.timeout.connect(self.collect)
        self.daily=QTimer(self)
        self.daily.setInterval(30*60*1000)
        self.daily.timeout.connect(self.maybe_check)
        self.busy=False
        self.locked=False
        self._load()

    def _load(self):
        try:
            local(self.path.parent)
            data=json.loads(local(self.path).read_text(encoding='utf8'))
            self.automatic=data.get('automatic',True) is True
            last=data['time']
            if not isinstance(last,int) or not 0<last<=time.time()+120:
                return
            self.latest={k:decode(k,v) for k,v in data['assets'].items() if k in COMPONENTS}
            self.errors={k:v for k,v in data['errors'].items() if k in COMPONENTS and
                         v in ('GitHub','Hugging Face','网络')}
            self.last=last
        except (OSError,KeyError,TypeError,AttributeError,ValueError):
            self.latest={}
            self.errors={}

    def _save(self):
        try:
            atomic_json(self.path,dict(automatic=self.automatic,time=self.last,
                assets={k:encode(a) for k,a in self.latest.items()},errors=self.errors))
            self.save_error=False
        except (OSError,ValueError):
            self.save_error=True
            logging.warning('Cannot persist model update settings',exc_info=True)

    def enable(self,on):
        self.automatic=on
        self._save()
        self.changed.emit()
        if on:
            self.maybe_check()

    def start(self):
        self.daily.start()
        self.maybe_check()

    def maybe_check(self):
        if self.automatic and time.time()-self.last>=DAY and available(self.root):
            self.check()

    def check(self):
        if self.busy or self.locked:
            return
        self.busy=True
        self.changed.emit()
        self.timer.start()
        # This thread holds no widgets. A slow DNS request cannot block closing the app.
        Thread(target=_inspect,args=(self.inbox,),daemon=True).start()

    def collect(self):
        try:
            self.latest,self.errors=self.inbox.get_nowait()
        except Empty:
            return
        self.timer.stop()
        self.busy=False
        self.last=int(time.time())
        self._save()
        self.changed.emit()

    def pending(self):
        try:
            return plan(self.root,self.latest)
        except (ValueError,OSError,KeyError,TypeError):
            return {}
