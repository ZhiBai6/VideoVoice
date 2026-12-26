"""Package only the redistributable runtime. Never include drafts, cache, tests or exports."""
from pathlib import Path
import argparse
import zipfile


def package(root, destination, lite=False):
    root = root.resolve()
    folders = ['backends','runtime','models/kokoro-multi-lang-v1_1',
               'models/vits-melo-tts-zh_en','models/qwen3-tts-0.6b']
    files = [root/'VideoVoice.exe',root/'使用说明.txt']
    if lite:
        folders = ['backends','runtime']
        files.append(root/'models'/'qwen3-tts-0.6b'/'LICENSE')
    for folder in folders:
        p = root / folder
        if not p.is_dir() or not p.resolve().is_relative_to(root):
            raise ValueError(f'Missing or unexpected directory {folder}')
        files.extend(sorted(f for f in p.rglob('*') if f.is_file()))
    with zipfile.ZipFile(destination, 'x', compression=zipfile.ZIP_DEFLATED,
                         compresslevel=1, allowZip64=True) as archive:
        for item in files:
            if not item.resolve().is_relative_to(root) or item.is_symlink():
                raise ValueError(f'Unexpected link at {item}')
            name = item.relative_to(root).as_posix()
            if item.suffix.lower() in ('.sqlite','.wav','.srt','.mp3','.pcm','.log','.bak','.pyc','.vvpack','.flac'):
                raise ValueError(f'Unexpected local data file {name}')
            archive.write(item, 'VideoVoice/'+name)
    print(f'{len(files)} files, {destination.stat().st_size:,} bytes',flush=True)


if __name__=='__main__':
    p = argparse.ArgumentParser()
    p.add_argument('destination',type=Path)
    p.add_argument('--root',type=Path,default=Path(__file__).resolve().parents[1])
    p.add_argument('--lite',action='store_true',help='Skip all model weights. Install them via the app.')
    args=p.parse_args()
    package(args.root, args.destination, args.lite)
