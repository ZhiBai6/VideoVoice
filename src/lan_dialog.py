"""Pairing controls owned by the existing VideoVoice main window."""
from io import BytesIO
import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QPixmap
from PySide6.QtNetwork import QNetworkInterface
from PySide6.QtWidgets import QDialog, QComboBox, QCheckBox

from lan import LanService, MobileRenderer, private_ip
from widgets import button, box, divider, label


def addresses():
    # Prefer active physical adapters to host-only VM, tunnel and container networks.
    choices = {}
    for adapter in QNetworkInterface.allInterfaces():
        if not adapter.flags() & QNetworkInterface.InterfaceFlag.IsUp:
            continue
        name = adapter.humanReadableName().lower()
        virtual = any(prefix in name for prefix in ('virtual','vethernet','vmware','vpn','wsl','docker'))
        for entry in adapter.addressEntries():
            addr = entry.ip().toString()
            if ':' not in addr and private_ip(addr):
                choices[addr] = (virtual, adapter.index())
    return sorted(choices, key=choices.get)


class LanDialog(QDialog):
    def __init__(self, studio):
        super().__init__(studio)
        self.studio = studio
        self.setWindowTitle('局域网配音')
        self.setFixedWidth(552)
        layout = box(self, True, 12, 22)
        row = box()
        row.addWidget(label('局域网配音','title'))
        row.addStretch()
        self.toggle = button('开启连接',tag='primary',fn=self.switch)
        row.addWidget(self.toggle)
        layout.addLayout(row)
        layout.addWidget(label('手机和电脑连接同一局域网。手机选择「PC 计算」，扫码或输入配对信息。','muted'))
        row = box()
        self.host = QComboBox()
        self.host.addItems(addresses())
        self.host.setAccessibleName('电脑局域网地址')
        self.device = QComboBox()
        self.device.addItem('千问 · CPU','cpu')
        self.device.addItem('千问 · Vulkan','vulkan')
        self.device.setCurrentIndex(int(studio.preferred_device=='vulkan'))
        self.device.setToolTip('独立于桌面配音设置，Vulkan 合成失败时尝试 CPU。')
        row.addWidget(self.host,1)
        row.addWidget(self.device,1)
        layout.addLayout(row)
        self.share = QCheckBox('允许已配对手机使用电脑个人音色（仅显示名称并合成）')
        layout.addWidget(self.share)
        layout.addWidget(divider())
        self.qr = label()
        self.qr.setFixedSize(186,186)
        self.qr.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.qr.setStyleSheet('background:white; border-radius:12px; color:#536979')
        row = box(gap=16)
        row.addWidget(self.qr)
        detail = box(vertical=True,gap=7)
        self.address = label('','heading')
        self.address.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.pin = label('','muted')
        self.code = label('','title')
        self.expiry = label('','muted')
        self.renew = button('刷新配对码',tag='soft',fn=self.refresh)
        for w in (self.address,self.pin,self.code,self.expiry,self.renew):
            detail.addWidget(w)
        row.addLayout(detail,1)
        layout.addLayout(row)
        self.status = label('','accent')
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        note = label('开启后，手机的文案、选用的个人音色特征或创建音色的录音将加密传至本机处理。'
                     '成品自动回到手机。关闭此窗口后已配对设备可继续使用，关闭连接或退出软件会断开全部设备。','muted')
        note.setWordWrap(True)
        layout.addWidget(note)
        row = box()
        row.addWidget(button('管理电脑模型',tag='outline',fn=self.manage))
        row.addStretch()
        row.addWidget(button('完成',tag='soft',fn=self.accept))
        layout.addLayout(row)
        self.last_code = None
        if studio.lan:
            if self.host.findText(studio.lan.host)<0:
                self.host.addItem(studio.lan.host)
            self.host.setCurrentText(studio.lan.host)
            self.device.setCurrentIndex(int(studio.lan.renderer.device=='vulkan'))
            self.share.setChecked(studio.lan.renderer.shared is studio.library.voices)
            studio.lan.pairing(True)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.update_state)
        self.timer.start(550)
        self.update_state()

    def manage(self):
        self.studio.open_models(owner=self)

    def switch(self):
        if self.studio.lan:
            self.studio.stop_lan()
        else:
            shared = self.studio.library.voices if self.share.isChecked() else None
            renderer = MobileRenderer(self.studio.root,self.device.currentData(),shared)
            try:
                self.studio.lan = LanService(self.host.currentText(),renderer).start()
            except (OSError,ValueError,ImportError):
                self.status.setText('开启失败，请检查电脑网络和 42861 端口是否可用。')
                return
            self.studio.lan_btn.setText('● 已开启')
        self.update_state()

    def refresh(self):
        if self.studio.lan:
            self.studio.lan.pairing(True)
            self.update_state()

    def update_state(self):
        service = self.studio.lan
        for control in (self.host,self.share,self.device):
            control.setEnabled(not service)
        self.toggle.setText('关闭连接' if service else '开启连接')
        self.toggle.setEnabled(bool(service or self.host.count()))
        self.renew.setEnabled(bool(service))
        if not service:
            self.qr.setText('连接未开启')
            self.last_code = None
            self.address.setText('仅本机使用')
            self.pin.clear()
            self.code.clear()
            self.expiry.setText('开启后显示一次性配对码')
            if not self.host.count():
                self.status.setText('未找到局域网 IPv4 地址，请连接 Wi-Fi 或网线后重新打开。')
            elif not self.status.text().startswith('开启失败'):
                self.status.setText('仅在可信任的家庭或办公网络开启。')
            return
        self.address.setText(service.host)
        self.pin.setText('校验码  '+service.pin[:8].upper())
        seconds = max(0,int(service.deadline-time.monotonic()))
        code = service.code if seconds else ''
        self.code.setText(code or '配对码已失效')
        self.expiry.setText(f'一次性配对码 · {seconds} 秒' if code else '连接其他手机请刷新配对码')
        if code!=self.last_code:
            self.last_code = code
            if code:
                import segno
                image = BytesIO()
                segno.make(f'VV1|{service.host}|{service.pin}|{code}',micro=False).save(image,kind='png',scale=4)
                pix = QPixmap()
                pix.loadFromData(image.getvalue())
                self.qr.setPixmap(pix.scaled(184,184,Qt.AspectRatioMode.KeepAspectRatio))
            else:
                self.qr.setText('等待刷新')
        self.status.setText(f'已配对 {len(service.clients)} 台  ·  {service.status}')

    def done(self, result):
        self.timer.stop()
        if self.studio.lan:
            self.studio.lan.pairing(False)
        super().done(result)
