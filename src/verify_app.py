"""Manual packaged smoke test. Exercises real model, UI events, player and encoders in isolation."""
import json
import sys
import time
import traceback
from pathlib import Path
from tempfile import mkdtemp

from PySide6.QtCore import QEventLoop, QTimer, Qt
from PySide6.QtMultimedia import QMediaPlayer
from PySide6.QtWidgets import QMessageBox, QFileDialog
from engine import export_files, Line, timestamp


def verify(app, root, studio):
    folder = root / '.build'
    folder.mkdir(exist_ok=True)
    output = Path(mkdtemp(dir=folder, prefix='verify-'))
    result = {}
    errors = []
    window = None

    def process(ms):
        loop = QEventLoop()
        QTimer.singleShot(ms, loop.quit)
        loop.exec()

    def wait(timeout=180):
        limit = time.monotonic()+timeout
        while window.busy:
            process(30)
            if time.monotonic() > limit:
                raise TimeoutError('Could not finish operation')
        if errors:
            raise RuntimeError(errors[-1])

    try:
        check_models='--model-check' in sys.argv
        window = studio(root, output/'private',manage_models=check_models)
        def message(parent,title,body,*args):
            errors.append(str(body))
        QMessageBox.warning = message
        window.audio.setMuted(True)
        window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
        window.resize(1100,740)
        window.show()
        process(140)
        window.grab().save(str(output/'empty.png'))
        if '--local-release' in sys.argv:
            from app_version import VERSION,DEFAULT_REPO
            from program_update import verify as check_signature, newer, address
            manifest=Path(sys.argv[sys.argv.index('--local-release')+1])
            info=check_signature(root,manifest.read_bytes())
            assert info['version']==VERSION and not newer(info['version'])
            def check_software_dialog():
                dlg=window.program_dialog
                try:
                    assert dlg is not None and not dlg.job
                    dlg.grab().save(str(output/'software.png'))
                    if not (root/'data/software-update.json').exists() and not (root/'update-source.txt').exists():
                        assert dlg.source.text()==DEFAULT_REPO and dlg.monitor.source==address(DEFAULT_REPO)
                    result['software']={'version':VERSION,'files':len(info['files']),'verified':True,'default':DEFAULT_REPO}
                except Exception:
                    errors.append(traceback.format_exc())
                finally:
                    if dlg:
                        dlg.reject()
            QTimer.singleShot(120,check_software_dialog)
            window.software_btn.click()
            assert not errors and 'software' in result,errors
        if '--updates-check' in sys.argv:
            # Use the live feeds and the shipped GUI, but keep all preferences in the test folder.
            from model_install import available
            monitor=window.update_monitor
            monitor.path=output/'version-test.json'
            monitor.automatic=True
            monitor.last=0
            before=available(root)
            monitor.start()
            if not before:
                monitor.check()
            deadline=time.monotonic()+75
            while monitor.busy:
                if time.monotonic()>deadline:
                    raise TimeoutError('Metadata request timeout')
                process(80)
            assert monitor.last and monitor.path.is_file()
            def inspect_versions():
                d=window.model_dialog
                try:
                    d.update_tab.click()
                    process(150)
                    d.grab().save(str(output/'updates.png'))
                    assert d.updates.apply_btn.isEnabled()==bool(monitor.pending())
                    result['updates']={'assets':len(monitor.latest),'errors':monitor.errors,
                                       'candidates':list(monitor.pending()),'text':d.updates.total.text()}
                except Exception:
                    errors.append(traceback.format_exc())
                finally:
                    d.reject()
            QTimer.singleShot(130,inspect_versions)
            window.open_models()
            assert not errors and available(root)==before,errors
            if '--updates-only' in sys.argv:
                result['ok']=True
                return 0
        if check_models:
            from model_install import available
            assert not available(root)
            def simulate():
                dialog=window.model_dialog
                try:
                    dialog.grab().save(str(output/'models.png'))
                    assert dialog.selected()==['melo']
                    dialog.get_btn.click()
                    deadline=time.monotonic()+400
                    while dialog.job:
                        process(100)
                        if time.monotonic()>deadline:
                            raise TimeoutError()
                    process(200)
                    dialog.grab().save(str(output/'ready.png'))
                    assert available(root)=={'melo'},dialog.info.text()
                except Exception:
                    errors.append(traceback.format_exc())
                finally:
                    dialog.reject()
            QTimer.singleShot(200,simulate)
            window.setup_models()
            assert not errors,errors
            assert window.engine_combo.currentText()=='MeloTTS'
            window.editor.setPlainText('欢迎使用视频配音助手。')
            window.generate_btn.click()
            wait()
            assert window.take and window.take.ms>500,window.status.text()
            result.update(ok=True,download='MeloTTS',duration_ms=window.take.ms)
            process(100)
            window.grab().save(str(output/'first-voice.png'))
            return 0
        if '--speed-check' in sys.argv:
            window.engine_combo.setCurrentText('Qwen3-TTS')
            window.benchmark_btn.click()
            wait(500)
            process(150)
            report = window.db.get('speed_result')
            result['speed'] = report
            assert report, window.speed_dialog.detail.text()
            valid = [key for key in ('cpu','vulkan') if report[key]['seconds'] is not None]
            assert all(len(report[key]['runs'])==3 for key in valid)
            assert report['winner']==min(valid,key=lambda key:report[key]['seconds'])
            assert window.settings().device==report['winner']
            assert not window.db.history() and not window.editor.toPlainText()
            window.speed_dialog.grab().save(str(output/'speed.png'))
            window.speed_dialog.accept()
            process(100)
            window.grab().save(str(output/'header.png'))
        window.editor.setPlainText('清晨六点，渡轮划开了江面的薄雾。\n街角的早餐店刚刚开门。\n我们从一碗热气腾腾的小面开始吧。')
        window.engine_combo.setCurrentText('MeloTTS')
        assert window.settings().sid==103
        window.engine_combo.setCurrentText('Qwen3-TTS')
        window.voice_panel.select(111)
        window.lines[0] = Line(window.lines[0].text, 3)
        window.lines[1] = Line(window.lines[1].text, 103)
        if '--vulkan' in sys.argv:
            window.device_combo.setCurrentIndex(1)
        window.speed.setValue(105)
        now = time.monotonic()
        window.generate_btn.click()
        wait()
        result['render_seconds'] = round(time.monotonic()-now,3)
        result['duration_ms'] = window.take.ms
        result['qwen_device'] = window.settings().device
        result['fallback'] = window.renderer.bank.warning
        assert window.export_btn.isEnabled() and window.take.ms > 1000
        window.sentence_tab.click()
        process(150)
        window.grab().save(str(output/'mix.png'))
        files = export_files(window.take, output/'示例配音', ['wav','mp3','srt'])
        result['sizes'] = {p.suffix: p.stat().st_size for p in files}
        assert timestamp(window.take.ms) in files[2].read_text('utf-8-sig')
        window.play_btn.click()
        process(650)
        result['qt_position_ms'] = window.player.position()
        result['qt_error'] = window.player.errorString()
        result['qt_duration_ms'] = window.player.duration()
        if window.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            window.play_btn.click()
        assert not result['qt_error'] and result['qt_duration_ms'] > 1000
        window.seek(.5)
        process(140)
        result['seek_ms'] = window.player.position()
        window.generate(force=1)
        wait()
        assert window.take.reused == len(window.lines)-1
        result['reused'] = window.take.reused
        window.preview_voice(3)
        wait()
        process(400)
        assert window.player.error() == QMediaPlayer.Error.NoError
        assert len(window.db.history())==2
        if '--clone-check' in sys.argv:
            verify_clone(studio,window,output,result,process)
        result['ok'] = True
    except Exception:
        result.update(ok=False, error=traceback.format_exc())
    finally:
        if window is not None:
            window.close()
            process(150)
        (output/'result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
    return 0 if result['ok'] else 1


def verify_clone(studio,window,output,result,process):
    """Build a synthetic single-speaker reference. Import into an independent clean library."""
    window.player.stop()
    window.renderer.close()
    text='清晨六点，第一班渡轮划开了江面的薄雾。'
    from engine import Settings
    ref=window.renderer.render([Line(text)],Settings(3),preview=True)
    wav,mp3=export_files(ref,output/'参考录音',['wav','mp3'])
    pack=output/'示例旁白.vvpack'
    report=result['clone']={}
    errors=[]
    QMessageBox.question=lambda *_:QMessageBox.StandardButton.Yes
    QFileDialog.getSaveFileName=lambda *_:(str(pack),'')
    QFileDialog.getOpenFileName=lambda *_:(str(pack),'')
    def wait_for(owner,flag):
        until=time.monotonic()+220
        while getattr(owner,flag):
            process(35)
            if time.monotonic()>until:
                raise TimeoutError(flag)
    def create():
        d=window.voice_dialog
        try:
            d.new_btn.click()
            d.set_file(mp3)
            d.name.setText('频道旁白')
            d.transcript.setPlainText(text)
            d.sample.setText('欢迎收听今天的解说。')
            d.clone_btn.click()
            wait_for(d,'job')
            process(600)
            assert d.pending and d.save_btn.isEnabled(),d.message.text()
            report['audition_ms']=d.player.duration()
            assert d.player.duration()>500 and not d.player.errorString(),d.player.errorString()
            report['sid']=d.pending.sid
            d.grab().save(str(output/'clone.png'))
            d.save_btn.click()
            process(150)
            d.grab().save(str(output/'library.png'))
            d.export_btn.click()
            report['bytes']=pack.stat().st_size
            d.use_btn.click()
        except Exception:
            errors.append(traceback.format_exc())
            d.reject()
    QTimer.singleShot(120,create)
    window.voice_panel.library_btn.click()
    assert not errors,errors
    assert window.settings().sid==report['sid'] and len(window.db.history())==2
    other=studio(window.root,output/'other')
    other.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen,True)
    other.audio.setMuted(True)
    other.resize(1100,740)
    other.show()
    try:
        assert not other.library.voices
        def restore():
            d=other.voice_dialog
            try:
                d.import_btn.click()
                assert d.current().sid==report['sid'],d.message.text()
                d.use_btn.click()
            except Exception:
                errors.append(traceback.format_exc())
                d.reject()
        QTimer.singleShot(120,restore)
        other.voice_panel.library_btn.click()
        assert not errors,errors
        assert other.settings().sid==report['sid']
        other.editor.setPlainText('午后的阳光洒在湖面上，远处传来清脆的鸟鸣。')
        other.generate_btn.click()
        wait_for(other,'busy')
        assert other.take and other.take.ms>1200,other.status.text()
        report['regenerated_ms']=other.take.ms
        export_files(other.take,output/'克隆新文案',['wav','srt'])
        process(120)
        other.grab().save(str(output/'personal.png'))
    finally:
        other.close()
