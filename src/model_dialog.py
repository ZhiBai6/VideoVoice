"""User-initiated downloads for the model-free Windows distribution."""
from pathlib import Path
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QApplication,QCheckBox,QDialog,QFileDialog,QProgressBar,
                               QSizePolicy,QWidget,QStackedWidget)
from model_install import available,required,install,current_assets,GROUP_KEYS,installed,LARGE_MODELS
from model_monitor import ModelMonitor
from model_update_ui import UpdatePanel
from widgets import box,label,button,divider,frame

OPTIONS={
    'melo':('MeloTTS','中英女声  ·  适合日常口播，下载量最小'),
    'kokoro':('Kokoro','100 种中文音色  ·  男女声可选'),
    'qwen':('千问预设音色','9 种音色  ·  支持 CPU 和 Vulkan 测速'),
    'clone':('千问音色克隆','0.6B Base  ·  用自己的录音创建个人音色'),
    'qwen17':('千问 1.7B 预设','9 种音色  ·  CPU / Vulkan'),
    'clone17':('千问 1.7B 克隆','1.7B Base  ·  与 0.6B 分别创建音色')
}


def size(n):
    return f'{n/1e9:.2f} GB' if n>=1e9 else f'{n/1e6:.1f} MB'


class ModelDialog(QDialog):
    def __init__(self,parent,root,task_class,keys=(),monitor=None,release=None):
        super().__init__(parent)
        self.root,self.task_class=root,task_class
        self.job=None
        self.stopping=self.dismiss=False
        self.setWindowTitle('模型管理')
        self.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,
                          parent.testAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen))
        self.setFixedWidth(680)
        self.monitor=monitor or getattr(parent,'update_monitor',None) or ModelMonitor(self,root)
        self.release=release or getattr(parent,'release_models',lambda:None)
        outer=box(self,True,13,22)
        header=box()
        header.addWidget(label('模型管理','title'))
        self.install_tab=button('安装模型',tag='chip',fn=lambda:self.tab(0))
        self.update_tab=button('版本更新',tag='chip',fn=lambda:self.tab(1))
        for tab in (self.install_tab,self.update_tab):
            tab.setCheckable(True)
            header.addWidget(tab)
        header.addStretch()
        self.count=label('','badge',True)
        header.addWidget(self.count)
        outer.addLayout(header)
        self.pages=QStackedWidget()
        page=QWidget()
        layout=box(page,True,12)
        self.pages.addWidget(page)
        outer.addWidget(self.pages)
        layout.addWidget(label('只需下载想用的模型。安装后可离线配音，之后也能从右侧「模型」添加。','muted'))
        self.rows=frame()
        group=box(self.rows,True,3,(14,8,14,8))
        self.checks={}
        self.amounts={}
        for key,(name,note) in OPTIONS.items():
            if self.checks:
                group.addWidget(divider())
            row=box(gap=5)
            cb=QCheckBox(name)
            cb.setStyleSheet('font-weight:600; color:#264651; spacing:9px')
            cb.setCursor(Qt.CursorShape.PointingHandCursor)
            cb.setFixedWidth(182)
            cb.toggled.connect(self.update_total)
            self.checks[key]=cb
            row.addWidget(cb)
            amount=label('','accent')
            self.amounts[key]=amount
            row.addStretch()
            row.addWidget(amount)
            group.addLayout(row)
            caption=label(note,'muted')
            caption.setContentsMargins(23,0,0,0)
            group.addWidget(caption)
        layout.addWidget(self.rows)
        self.total=label('','heading')
        layout.addWidget(self.total)
        self.info=label('千问共用 291 MB 语音组件。1.7B 也可直接导入安卓端的同版 GGUF 文件。','subtle')
        self.info.setWordWrap(True)
        self.info.setMinimumHeight(35)
        self.info.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred)
        layout.addWidget(self.info)
        self.bar=QProgressBar()
        self.bar.setFixedHeight(6)
        self.bar.setTextVisible(False)
        self.bar.hide()
        layout.addWidget(self.bar)
        actions=box()
        self.manual=button('本地导入','folder','outline',self.import_files,'选择已下载的 .tar.bz2 或 .gguf 模型文件')
        self.links=button('复制下载链接',tag='ghost',fn=self.copy_urls)
        self.close_btn=button('稍后',tag='outline',fn=self.reject)
        self.get_btn=button('下载并安装','import','primary',self.download)
        self.stop_btn=button('暂停下载',tag='outline',fn=self.cancel)
        self.stop_btn.hide()
        actions.addWidget(self.manual)
        actions.addWidget(self.links)
        actions.addStretch()
        actions.addWidget(self.close_btn)
        actions.addWidget(self.get_btn)
        actions.addWidget(self.stop_btn)
        layout.addLayout(actions)
        self.updates=UpdatePanel(self,self.monitor)
        self.pages.addWidget(self.updates)
        self.monitor.changed.connect(self.notice)
        ready=available(root)
        self.refresh(keys or (['melo'] if not ready else []))
        self.tab(int(not keys and (bool(self.monitor.pending()) or len(ready)==len(OPTIONS))))

    def tab(self,index):
        self.pages.setCurrentIndex(index)
        self.install_tab.setChecked(index==0)
        self.update_tab.setChecked(index==1)
        if index:
            self.updates.refresh()

    def tabs_enabled(self,on):
        self.install_tab.setEnabled(on)
        self.update_tab.setEnabled(on)

    def notice(self):
        count=len(self.monitor.pending())
        self.update_tab.setText('版本更新'+(f' · {count}' if count else ''))

    def refresh(self,selected=()):
        ready=available(self.root)
        self.count.setText(f'已安装 {len(ready)} / {len(OPTIONS)}')
        self.close_btn.setText('完成' if ready else '稍后')
        for key,c in self.checks.items():
            valid=True
            try:
                amount='已安装' if key in ready else size(sum(a.size for a in required(self.root,[key])))
            except (ValueError,TypeError,KeyError,OSError):
                valid=False
                amount='版本记录异常，请回退'
            c.blockSignals(True)
            c.setEnabled(key not in ready and valid)
            c.setChecked(key in ready or (key in selected and c.isEnabled()))
            c.blockSignals(False)
            self.amounts[key].setText(amount)
        self.update_total()
        self.notice()

    def selected(self):
        return [k for k,c in self.checks.items() if c.isEnabled() and c.isChecked()]

    def update_total(self):
        if self.job:
            return
        assets=required(self.root,self.selected())
        self.get_btn.setEnabled(bool(assets))
        self.links.setEnabled(bool(assets))
        need=0
        for a in assets:
            part=self.root/'data'/'model-downloads'/(a.name+'.part')
            have=part.stat().st_size if part.is_file() else 0
            need+=a.size-have if have<=a.size else a.size
        self.total.setText('预计还需下载  '+size(need) if assets else
                           '已安装全部模型' if len(available(self.root))==len(OPTIONS) else '勾选需要安装的模型')

    def copy_urls(self):
        items=required(self.root,self.selected())
        QApplication.clipboard().setText('\n'.join(a.url for a in items))
        self.info.setText('已复制所选模型的链接。请用浏览器下载后点「本地导入」，压缩包无需解压。')

    def import_files(self):
        paths,_=QFileDialog.getOpenFileNames(self,'选择原始模型文件，可多选','','模型文件 (*.gguf *.tar.bz2)')
        if not paths:
            return
        try:
            by_size={a.size:a for group in GROUP_KEYS for a in current_assets(self.root,group).values()}
            by_size.update({a.size:a for a in LARGE_MODELS.values()})
            local={}
            for file in paths:
                p=Path(file)
                a=by_size.get(p.stat().st_size)
                if not a:
                    self.info.setText('无法识别所选文件，请使用「复制下载链接」对应的完整模型文件。')
                    return
                if not installed(self.root,a):
                    local[a]=p
        except (KeyError,TypeError,ValueError):
            self.info.setText('请先回退有问题的模型版本，再导入。')
            return
        except OSError:
            self.info.setText('无法读取所选文件。')
            return
        if not local:
            self.info.setText('这些文件均已安装。')
            return
        self.start(list(local),local)

    def download(self):
        self.start(required(self.root,self.selected()))

    def start(self,assets,local=None):
        if not assets or self.job:
            return
        self.wanted=self.selected()
        self.tabs_enabled(False)
        self.before=available(self.root)
        self.stopping=False
        self.rows.setEnabled(False)
        self.manual.hide()
        self.links.hide()
        self.close_btn.hide()
        self.get_btn.hide()
        self.stop_btn.setText('取消导入' if local else '暂停下载')
        self.stop_btn.setEnabled(True)
        self.stop_btn.show()
        self.bar.setRange(0,1000)
        self.bar.setValue(0)
        self.bar.show()
        self.total.setText('正在准备模型…')
        self.info.setText('请稍候，下载完成后会在本机校验文件。')
        self.job=self.task_class(lambda tell,stop:install(self.root,assets,tell,stop,local))
        self.job.report.connect(self.report)
        self.job.finished.connect(self.complete)
        self.job.start()

    def report(self,n,count,text):
        if self.stopping or not self.job:
            return
        self.bar.setValue(round(n/count*1000))
        self.total.setText(f'{n/count:.1%}    ·    {size(n*1024)} / {size(count*1024)}')
        self.info.setText(text)

    def cancel(self):
        if self.job:
            self.stopping=True
            self.job.requestInterruption()
            self.stop_btn.setEnabled(False)
            self.info.setText('正在停止，已下载的部分可以继续使用。')

    def complete(self):
        job,self.job=self.job,None
        self.tabs_enabled(True)
        self.monitor.changed.emit()
        if self.monitor.daily.isActive() and not job.error and not job.cancelled:
            self.monitor.maybe_check()
        job.deleteLater()
        if self.dismiss:
            self.reject()
            return
        self.bar.hide()
        self.stop_btn.hide()
        for w in (self.manual,self.links,self.close_btn,self.get_btn):
            w.show()
        self.rows.setEnabled(True)
        self.refresh(self.wanted)
        if job.error:
            self.info.setText(job.error)
        elif job.cancelled:
            self.info.setText('已停止。再次点击「下载并安装」可继续下载。')
        else:
            names=[OPTIONS[k][0] for k in OPTIONS if k in available(self.root)-self.before]
            self.info.setText(('已安装 '+'、'.join(names)+'。点击「完成」即可使用。') if names else
                              '文件已导入。千问功能还需要对应的语音模型和共用组件，请补齐剩余文件。')

    def reject(self):
        if self.updates.job:
            self.updates.dismiss=True
            self.updates.cancel()
        elif self.job:
            self.dismiss=True
            self.cancel()
        else:
            super().reject()
