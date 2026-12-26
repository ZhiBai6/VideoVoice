"""Software update settings are independent of speech model settings."""
import base64
import json
import logging
import time
from queue import Empty,Queue
from threading import Thread

from PySide6.QtCore import QObject,QTimer,Signal,Qt
from PySide6.QtWidgets import (QCheckBox,QDialog,QLineEdit,QPlainTextEdit,QProgressBar,
                               QSizePolicy)

from app_version import VERSION,DEFAULT_REPO
from model_paths import local,atomic_json
from widgets import box,button,label,divider
import program_update as update


def display_source(source):
    return DEFAULT_REPO if source==update.address(DEFAULT_REPO) else source


def inspect_release(root,source,out):
    try:
        out.put((*update.check(root,source),''))
    except Exception as exc:
        out.put((None,b'',str(exc) if isinstance(exc,ValueError) else '暂时无法检查，请稍后重试。'))


class ProgramMonitor(QObject):
    changed=Signal()

    def __init__(self,owner,root):
        super().__init__(owner)
        self.root=root
        self.path=root/'data'/'software-update.json'
        self.source=''
        self.automatic=True
        self.last=0
        self.release=None
        self.raw=b''
        self.error=''
        self.busy=self.installing=False
        self.inbox=Queue()
        self.poll=QTimer(self)
        self.poll.setInterval(160)
        self.poll.timeout.connect(self.collect)
        self.daily=QTimer(self)
        self.daily.setInterval(30*60*1000)
        self.daily.timeout.connect(self.maybe_check)
        try:
            local(self.path.parent)
            if local(self.path).is_file():
                if self.path.stat().st_size>4*1024*1024:
                    raise ValueError()
                obj=json.loads(self.path.read_text(encoding='utf8'))
                self.source=update.address(obj['source'])
                self.automatic=obj.get('automatic',True) is True
                if self.source:
                    if obj.get('signed'):
                        self.raw=base64.b64decode(obj['signed'],validate=True)
                        self.release=update.verify(root,self.raw)
                    if obj.get('installed')==VERSION:
                        self.last=max(0,min(int(time.time()),int(obj['last'])))
                        if self.last and not self.release:
                            self.error='上次未能取得有效版本，你可以重新检查。'
            else:
                default=local(root/'update-source.txt')
                if default.is_file() and default.stat().st_size<4096:
                    self.source=update.address(default.read_text(encoding='utf-8-sig'))
                elif not default.exists():
                    self.source=update.address(DEFAULT_REPO)
        except Exception:
            self.release=None
            self.raw=b''
            self.last=0
            self.error='未能读取上次检查结果，请核对软件更新地址。'

    @property
    def new_release(self):
        return bool(self.source and self.release and update.newer(self.release['version']))

    def persist(self):
        atomic_json(self.path,dict(automatic=self.automatic,source=self.source,last=self.last,
                    installed=VERSION,signed=base64.b64encode(self.raw).decode('ascii')))

    def configure(self,value,automatic):
        source=update.address(value)
        if source!=self.source:
            self.release,self.raw,self.last=None,b'',0
        self.source,self.automatic,self.error=source,automatic,''
        self.persist()
        self.changed.emit()

    def start(self):
        self.daily.start()
        self.maybe_check()

    def maybe_check(self):
        elapsed=time.time()-self.last
        if self.automatic and self.source and (elapsed>=86400 or elapsed<0):
            self.check()

    def check(self):
        if self.busy or self.installing or not self.source:
            return
        self.busy=True
        self.error=''
        self.changed.emit()
        self.poll.start()
        Thread(target=inspect_release,args=(self.root,self.source,self.inbox),daemon=True).start()

    def collect(self):
        try:
            self.release,self.raw,self.error=self.inbox.get_nowait()
        except Empty:
            return
        self.last=int(time.time())
        self.busy=False
        self.poll.stop()
        try:
            self.persist()
        except (OSError,ValueError):
            self.error='未能保存软件更新设置，请检查 data 目录写入权限。'
        self.changed.emit()


class ProgramDialog(QDialog):
    def __init__(self,studio,monitor,task):
        super().__init__(studio)
        self.setWindowTitle('VideoVoice · 软件更新')
        self.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,
                          studio.testAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen))
        self.setFixedWidth(610)
        self.monitor,self.task=monitor,task
        self.job=None
        self.dismiss=False
        self.restarting=False
        layout=box(self,True,13,23)
        head=box()
        head.addWidget(label('软件更新','title'))
        head.addStretch()
        head.addWidget(label('当前版本  '+VERSION,'badge'))
        layout.addLayout(head)
        self.summary=label('','heading')
        layout.addWidget(self.summary)
        self.notes=QPlainTextEdit()
        self.notes.setReadOnly(True)
        self.notes.setAccessibleName('更新说明')
        self.notes.setFixedHeight(95)
        self.notes.setStyleSheet('background:#F2F7F7;border-radius:9px;padding:8px;font-size:14px;color:#355260;')
        layout.addWidget(self.notes)
        layout.addWidget(divider())
        line=box()
        line.addWidget(label('更新地址','heading'))
        line.addStretch()
        self.auto=QCheckBox('每天自动检查')
        self.auto.setChecked(monitor.automatic)
        self.auto.toggled.connect(self.toggle)
        line.addWidget(self.auto)
        layout.addLayout(line)
        row=box()
        self.source=QLineEdit(display_source(monitor.source))
        self.source.setAccessibleName('软件更新地址')
        self.source.setMaxLength(1500)
        self.source.setPlaceholderText('用户名/仓库名  或  https://你的域名/VideoVoice/')
        self.source.textChanged.connect(self.edit)
        self.source.returnPressed.connect(self.check)
        row.addWidget(self.source,1)
        self.reset_btn=button('恢复默认',tag='ghost',fn=self.restore_source,hint='恢复到 '+DEFAULT_REPO)
        row.addWidget(self.reset_btn)
        self.save_btn=button('保存地址',tag='outline',fn=self.save_address)
        row.addWidget(self.save_btn)
        layout.addLayout(row)
        layout.addWidget(label('支持公开的 GitHub Releases 和自有 HTTPS 地址。清空并保存可停用。','muted'))
        self.info=label('','muted')
        self.info.setMinimumHeight(41)
        self.info.setWordWrap(True)
        self.info.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred)
        layout.addWidget(self.info)
        self.bar=QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setRange(0,1000)
        self.bar.setFixedHeight(7)
        self.bar.hide()
        layout.addWidget(self.bar)
        buttons=box()
        self.check_btn=button('检查更新','reset','outline',self.check)
        buttons.addWidget(self.check_btn)
        buttons.addStretch()
        self.close_btn=button('关闭',tag='outline',fn=self.reject)
        self.install_btn=button('一键更新','download','primary',self.install)
        self.stop_btn=button('取消更新',tag='outline',fn=self.cancel)
        self.stop_btn.hide()
        for b in (self.close_btn,self.install_btn,self.stop_btn):
            buttons.addWidget(b)
        layout.addLayout(buttons)
        monitor.changed.connect(self.refresh)
        self.refresh()

    def refresh(self):
        mon=self.monitor
        if self.job:
            return
        self.source.setEnabled(not mon.busy)
        self.auto.setEnabled(not mon.busy)
        self.close_btn.setVisible(True)
        self.install_btn.setVisible(True)
        self.check_btn.setText(' 正在检查…' if mon.busy else ' 检查更新')
        self.edit()
        last=time.strftime('上次检查  %m-%d %H:%M',time.localtime(mon.last)) if mon.last else ''
        self.info.setText(mon.error or (last+'    更新前会自动保存草稿，验证通过后重新启动。').strip())
        if not mon.source:
            title='尚未设置更新地址'
            details='在下方填入发布地址后，VideoVoice 会检查软件新版本。未设置时仍可离线配音，模型更新不受影响。'
        elif mon.busy:
            title='正在检查软件版本…'
            details='正在读取版本清单并核验发布签名。'
        elif mon.new_release:
            info=mon.release
            pkg=update.choose(info)
            kind='增量包' if pkg.get('from') else '完整本体'
            title=f'发现新版 {info["version"]}   ·   {kind}  {pkg["size"]/1e6:.2f} MB'
            details=info['notes'] or '此版本没有附带更新说明。'
        elif mon.release:
            title='当前已是最新版本' if mon.release['version']==VERSION else '本机版本高于发布版本'
            details=mon.release['notes'] or '无需更新，日常配音可在本机离线完成。'
        else:
            title='暂时无法检查' if mon.error else '更新地址已设置'
            details='点击“检查更新”获取最新版本。只在你点击“一键更新”后下载和安装程序，模型与个人资料会保留。'
        self.summary.setText(title)
        self.notes.setPlainText(details)

    def edit(self):
        idle=not self.monitor.busy and not self.job
        self.check_btn.setEnabled(idle and bool(self.source.text().strip()))
        self.save_btn.setEnabled(idle)
        self.reset_btn.setEnabled(idle and (self.source.text()!=DEFAULT_REPO or self.monitor.source!=update.address(DEFAULT_REPO)))
        self.install_btn.setEnabled(idle and self.monitor.new_release and self.source.text()==display_source(self.monitor.source))

    def toggle(self,on):
        try:
            self.monitor.configure(self.monitor.source,on)
            if on:
                self.monitor.maybe_check()
        except (ValueError,OSError) as exc:
            self.info.setText(str(exc))

    def save(self):
        try:
            self.monitor.configure(self.source.text(),self.auto.isChecked())
            self.source.setText(display_source(self.monitor.source))
            self.source.setCursorPosition(0)
            self.info.setText('更新地址已保存，可点击“检查更新”。' if self.monitor.source else '地址已清空，不会检查软件本体。')
            return True
        except (ValueError,OSError) as exc:
            self.info.setText(str(exc))
            return False

    def restore_source(self):
        self.source.setText(DEFAULT_REPO)
        self.save_address()

    def save_address(self):
        if self.save():
            self.monitor.maybe_check()

    def check(self):
        if self.save():
            self.monitor.check()

    def install(self):
        mon=self.monitor
        if self.job or not self.install_btn.isEnabled() or not mon.new_release:
            return
        source,raw=mon.source,mon.raw
        mon.installing=True
        self.job=self.task(lambda tell,stop:update.prepare(mon.root,source,raw,tell,stop))
        self.job.report.connect(self.progress)
        self.job.finished.connect(self.complete)
        for control in (self.source,self.auto,self.reset_btn,self.save_btn,self.check_btn):
            control.setEnabled(False)
        self.install_btn.hide()
        self.close_btn.hide()
        self.stop_btn.setEnabled(True)
        self.stop_btn.show()
        self.bar.setValue(0)
        self.bar.show()
        self.info.setText('正在准备更新…')
        self.job.start()

    def progress(self,n,total,text):
        if self.job and self.stop_btn.isEnabled():
            self.bar.setValue(round(n/total*1000))
            self.info.setText(text)

    def cancel(self):
        if self.job:
            self.job.requestInterruption()
            self.stop_btn.setEnabled(False)
            self.info.setText('正在取消，当前版本保持不变。')

    def complete(self):
        job,self.job=self.job,None
        self.monitor.installing=False
        job.deleteLater()
        self.stop_btn.hide()
        self.bar.hide()
        self.refresh()
        if job.error:
            self.info.setText(job.error[:125])
        elif job.cancelled or self.dismiss or not self.stop_btn.isEnabled():
            if job.result:
                update.drop_job(self.monitor.root,job.result)
            self.info.setText('更新已取消。')
        else:
            try:
                self.parent().save_draft()
                update.handoff(self.monitor.root,job.result)
                self.restarting=True
                self.accept()
                return
            except Exception as exc:
                logging.exception('Update handoff failed')
                self.info.setText('无法交给更新程序，请重试。'+str(exc)[:85])
        if self.dismiss:
            self.reject()

    def reject(self):
        if self.job:
            self.dismiss=True
            self.cancel()
        else:
            super().reject()
