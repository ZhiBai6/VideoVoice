"""Build the Windows directory distribution, leaving models, exports and history in place."""
from pathlib import Path
import argparse
import os
import shutil
import struct
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT/'.build'


def build_icon():
    from PySide6.QtCore import QBuffer, QIODevice
    from PySide6.QtWidgets import QApplication
    sys.path.insert(0, str(ROOT/'src'))
    from widgets import logo

    app = QApplication.instance() or QApplication([])
    sizes = [16,24,32,48,64,128,256]
    header = struct.pack('<HHH',0,1,len(sizes))
    payload = b''
    for n in sizes:
        buf = QBuffer()
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        logo(n).save(buf,'PNG')
        data = bytes(buf.data())
        header += struct.pack('<BBBBHHII',n%256,n%256,0,0,1,32,len(data),6+16*len(sizes)+len(payload))
        payload += data
    (BUILD/'VideoVoice.ico').write_bytes(header+payload)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=ROOT,
                        help='Build into a separate installation containing the native backends.')
    dest=parser.parse_args().output.resolve()
    os.chdir(ROOT)
    if dest!=ROOT:
        BUILD=dest.parent/'.build-videovoice'
        dest.mkdir(parents=True,exist_ok=True)
        shutil.copy2(ROOT/'使用说明.txt',dest/'使用说明.txt')
        license_path=Path('models/qwen3-tts-0.6b/LICENSE')
        (dest/license_path).parent.mkdir(parents=True,exist_ok=True)
        if not (dest/license_path).exists():
            shutil.copy2(ROOT/license_path,dest/license_path)
    BUILD.mkdir(parents=True,exist_ok=True)
    os.environ['PYINSTALLER_CONFIG_DIR'] = str(BUILD/'pyinstaller-cache')
    os.environ['QT_QPA_PLATFORM'] = 'offscreen'
    build_icon()
    from app_version import VERSION
    (dest/'backends').mkdir(exist_ok=True)
    subprocess.run([shutil.which('pwsh') or 'powershell.exe','-NoProfile','-File',
                    str(ROOT/'tools'/'app_update'/'build.ps1'),'-Destination',str(dest),
                    '-Icon',str(BUILD/'VideoVoice.ico')],check=True,
                   creationflags=subprocess.CREATE_NO_WINDOW)
    (dest/'backends'/'version.txt').write_text(VERSION+'\n',encoding='ascii')
    switches = ['--noconfirm','--onedir','--windowed','--noupx','--name','VideoVoice',
                '--contents-directory','runtime','--icon',str(BUILD/'VideoVoice.ico'),
                '--specpath',str(BUILD),'--workpath',str(BUILD/'pack'),
                '--distpath',str(BUILD/'dist'),'--collect-binaries','sherpa_onnx',
                '--exclude-module','pytest','--exclude-module','tkinter']
    for module in ['sherpa-onnx','sherpa-onnx-core','lameenc','numpy','PySide6-Essentials',
                   'PySide6-Addons','shiboken6']:
        switches += ['--copy-metadata',module]
    subprocess.run([sys.executable,'-m','PyInstaller',*switches,str(ROOT/'src'/'app.py')],check=True)
    dist = BUILD/'dist'/'VideoVoice'
    shutil.copytree(dist/'runtime',dest/'runtime',dirs_exist_ok=True)
    shutil.copy2(dist/'VideoVoice.exe',dest/'VideoVoice.exe')
    (dest/'exports').mkdir(exist_ok=True)
    print('Ready:',dest/'VideoVoice.exe')
