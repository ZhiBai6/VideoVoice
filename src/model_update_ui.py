"""Model release information, manual controls and cancellable offline restore."""
import time
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget,QCheckBox,QGridLayout,QMessageBox,QProgressBar,QSizePolicy

from model_install import GROUP_KEYS, current_assets
from model_paths import read_state
from model_updates import LABELS, components, label as version_label, apply, rollback
from widgets import box,button,divider,frame,label


def size(n):
    return f'{n/1e9:.2f} GB' if n>=1e9 else f'{n/1e6:.1f} MB'


class UpdatePanel(QWidget):
    def __init__(self,dialog,monitor):
        super().__init__(dialog)
        self.dialog=dialog
        self.root=dialog.root
        self.monitor=monitor
        self.job=None
        self.stopping=False
        self.dismiss=False
        layout=box(self,True,12)
        header=box()
        self.auto=QCheckBox('自动检查更新')
        self.auto.setToolTip('启动后联网检查，每 24 小时最多一次。下载和切换都需手动点击。')
        self.auto.setChecked(monitor.automatic)
        self.auto.toggled.connect(monitor.enable)
        header.addWidget(self.auto)
        header.addStretch()
        self.last=label('','muted')
        header.addWidget(self.last)
        self.check_btn=button('检查更新','reset','outline',monitor.check)
        header.addWidget(self.check_btn)
        layout.addLayout(header)
        self.card=frame()
        grid=QGridLayout(self.card)
        grid.setContentsMargins(14,12,14,12)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(9)
        for i,text in enumerate(['配音模型','本机版本','发布源版本','状态','操作']):
            grid.addWidget(label(text,'muted'),0,i)
        grid.setColumnMinimumWidth(0,112)
        grid.setColumnStretch(1,1)
        grid.setColumnStretch(2,1)
        self.rows={}
        for i,(group,name) in enumerate(LABELS.items()):
            y=1+3*i
            grid.addWidget(divider(),y,0,1,5)
            grid.addWidget(label(name,'heading'),y+1,0)
            desc=label('','subtle')
            grid.addWidget(desc,y+2,0)
            current=label('','versionText')
            latest=label('','versionText')
            for j,item in enumerate((current,latest),1):
                item.setStyleSheet('font-family:"Segoe UI"; font-size:13px; color:#28424F;')
                grid.addWidget(item,y+1,j,2,1)
            state=label('','accent')
            grid.addWidget(state,y+1,3,2,1)
            undo=button('回退','history','outline',lambda k=group:self.restore(k))
            grid.addWidget(undo,y+1,4,2,1)
            self.rows[group]=(desc,current,latest,state,undo)
        layout.addWidget(self.card)
        self.total=label('','heading')
        layout.addWidget(self.total)
        self.info=label('','muted')
        self.info.setMinimumHeight(42)
        self.info.setWordWrap(True)
        self.info.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred)
        layout.addWidget(self.info)
        self.bar=QProgressBar()
        self.bar.setRange(0,1000)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(7)
        self.bar.hide()
        layout.addWidget(self.bar)
        layout.addStretch()
        action=box()
        action.addWidget(label('仅检查版本，不自动下载。','subtle'))
        action.addStretch()
        self.stop=button('暂停更新',tag='outline',fn=self.cancel)
        self.stop.hide()
        self.close_btn=button('完成',tag='outline',fn=dialog.reject)
        self.apply_btn=button('一键更新','import','primary',self.upgrade)
        for item in (self.stop,self.close_btn,self.apply_btn):
            action.addWidget(item)
        layout.addLayout(action)
        monitor.changed.connect(self.refresh)
        self.refresh()

    def refresh(self):
        if self.job:
            return
        mon=self.monitor
        self.auto.blockSignals(True)
        self.auto.setChecked(mon.automatic)
        self.auto.blockSignals(False)
        self.last.setText(time.strftime('上次检查  %m-%d %H:%M',time.localtime(mon.last)) if mon.last else '尚未检查')
        self.check_btn.setText(' 检查中…' if mon.busy else ' 检查更新')
        self.check_btn.setEnabled(not mon.busy)
        ready=components(self.root)
        changes=mon.pending()
        state=read_state(self.root/'models')
        for group,(desc,current,latest,status,undo) in self.rows.items():
            keys=ready.get(group,())
            if group=='qwen':
                desc.setText('预设 + 克隆' if len(keys)==3 else '预设音色' if 'qwen' in keys else
                             '音色克隆' if 'clone' in keys else '预设 / 克隆')
            else:
                desc.setText('中英双语' if group=='melo' else '中文多音色')
            local=current_assets(self.root,group) if keys else {}
            have=[local[k] for k in keys]
            remote=mon.latest
            show=keys or GROUP_KEYS[group]
            newest=[remote[k] for k in show] if all(k in remote for k in show) else []
            if have and [a.digest for a in have]==[a.digest for a in newest]:
                # An unrelated change on the repository branch isn't a new model.
                newest=have
            for item,items in ((current,have),(latest,newest)):
                item.setText(version_label(items).replace(' · ','\n'))
                item.setToolTip('\n'.join(a.name+'\nSHA-256  '+a.digest for a in items))
            if mon.busy:
                text='检查中'
            elif not newest and mon.last:
                text='未查到'
            elif not keys and group in state:
                text='请回退'
            elif not keys:
                text='未安装'
            elif not newest:
                text='待检查'
            elif group in changes:
                text='可更新'
            elif [a.digest for a in have]==[a.digest for a in newest]:
                text='已是最新'
            else:
                text='本机较新'
            status.setText(text)
            status.setStyleSheet('color:#087F72;' if text in ('可更新','已是最新') else 'color:#718490;')
            undo.setEnabled(group in state and not mon.busy)
            backup=state.get(group,{}).get('previous_label')
            undo.setToolTip('回退到 '+backup if backup else '更新后可从本机备份回退')
        count=sum(map(len,changes.values()))
        total=sum(a.size for files in changes.values() for a in files)
        self.apply_btn.setEnabled(bool(changes) and not mon.busy)
        if mon.busy:
            summary='正在检查模型发布信息…'
        elif changes:
            summary=f'可更新 {len(changes)} 组模型  ·  {count} 个文件  ·  {size(total)}'
        elif not ready:
            summary='可在“安装模型”中添加配音模型'
        elif not mon.last:
            summary='点击“检查更新”获取可用版本'
        elif mon.errors:
            summary='部分版本未查到' if mon.latest else '检查失败，仍可用本机模型配音'
        else:
            summary='已安装的模型暂无可用更新'
        self.total.setText(summary)
        note='版本以发布日期和文件编号标识。新模型试合成通过后才会启用。千问预设与克隆共用组件，一起回退。'
        if mon.errors and not mon.busy:
            note='未能获取 '+'、'.join(sorted(set(mon.errors.values())))+' 的完整版本信息，请检查网络后重试。'
        if mon.save_error:
            note='未能保存设置，请检查 data 目录写入权限。'
        self.info.setText(note)

    def upgrade(self):
        if self.monitor.pending():
            assets=self.monitor.latest.copy()
            self.begin(lambda tell,stop:apply(self.root,assets,tell,stop),False)

    def restore(self,group):
        pair=read_state(self.root/'models').get(group)
        if not pair or self.job or self.monitor.busy:
            return
        note=f'将 {LABELS[group]} 回退到 {pair["previous_label"]}？\n当前版本会被替换，草稿、个人音色和作品会保留。'
        if group=='qwen':
            note+='\n预设和克隆使用同一版本。旧版中未安装的项目需要重新安装。'
        if QMessageBox.question(self,'回退模型',note,QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,
                                QMessageBox.StandardButton.No)==QMessageBox.StandardButton.Yes:
            self.begin(lambda tell,stop:rollback(self.root,group,tell,stop),True)

    def begin(self,worker,restoring):
        if self.job or self.monitor.busy or self.monitor.locked:
            return
        self.restoring=restoring
        self.stopping=False
        self.dialog.release()
        self.monitor.locked=True
        self.dialog.tabs_enabled(False)
        self.card.setEnabled(False)
        self.auto.setEnabled(False)
        self.check_btn.setEnabled(False)
        self.close_btn.hide()
        self.apply_btn.hide()
        self.stop.setText('取消回退' if restoring else '暂停更新')
        self.stop.setEnabled(True)
        self.stop.show()
        self.bar.setValue(0)
        self.bar.show()
        self.total.setText('正在校验备份…' if restoring else '正在准备更新…')
        self.info.setText('试合成通过后再切换，更新期间仍保留当前版本。')
        self.job=self.dialog.task_class(worker)
        self.job.report.connect(self.report)
        self.job.finished.connect(self.finish)
        self.job.start()

    def report(self,n,total,text):
        if self.job and not self.stopping:
            self.bar.setValue(round(1000*n/total))
            self.total.setText(f'{n/total:.0%}  ·  {text}')

    def cancel(self):
        if self.job:
            self.stopping=True
            self.job.requestInterruption()
            self.stop.setEnabled(False)
            self.info.setText('正在安全停止…')

    def finish(self):
        job,self.job=self.job,None
        self.monitor.locked=False
        self.dialog.tabs_enabled(True)
        self.card.setEnabled(True)
        self.auto.setEnabled(True)
        self.close_btn.show()
        self.apply_btn.show()
        self.stop.hide()
        self.bar.hide()
        self.dialog.refresh(self.dialog.selected())
        self.monitor.changed.emit()
        if job.error:
            self.info.setText('操作未完成。'+job.error[:130])
        elif job.cancelled:
            self.info.setText('已安全停止，原版本可继续使用。')
        else:
            names='、'.join(LABELS[g] for g in job.result)
            self.info.setText(names+(' 已回退。' if self.restoring else ' 已更新，下一次配音将使用新版本。'))
        job.deleteLater()
        if self.dismiss:
            self.dialog.reject()
