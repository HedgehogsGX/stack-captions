"""Build both portable review packages from an Apple silicon Mac."""
import hashlib
import io
import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import zipfile

import distlib
import imageio_ffmpeg
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent
CACHE = ROOT / 'build/cache'
OUT = ROOT / 'review'
NAME = 'Stack Captions'


def run(*cmd):
    subprocess.run(cmd, cwd=ROOT, check=True)


def download(name, sha, url=None):
    path = CACHE / name
    if not path.exists():
        if url:
            urllib.request.urlretrieve(url, path)
        else:
            run('gh', 'release', 'download', '2026.12.12', '-R', 'yt-dlp/yt-dlp',
                '--pattern', name, '--dir', CACHE)
    if hashlib.sha256(path.read_bytes()).hexdigest() != sha:
        raise ValueError(f'Unexpected digest for {name}')
    return path


def icons():
    dest = ROOT / 'icons'
    dest.mkdir(exist_ok=True)
    for state, color in [('idle', '#186453'), ('marked', '#c95a12'), ('busy', '#345dc7')]:
        icon = Image.new('RGBA', (1024, 1024))
        draw = ImageDraw.Draw(icon)
        draw.rounded_rectangle((28, 28, 996, 996), 220, fill=color, outline='#ffffffcc', width=36)
        draw.rounded_rectangle((203, 202, 821, 514), 54, fill='white')
        draw.polygon([(470, 261), (470, 455), (614, 358)], fill=color)
        for y in (600, 759):
            draw.rounded_rectangle((203, y, 821, y + 78), 37, fill='white')
        if state == 'idle':
            icon.save(dest / 'app.icns')
            icon.resize((128, 128), Image.Resampling.LANCZOS).save(ROOT / 'chrome/icon.png')
        icon.resize((36, 36), Image.Resampling.LANCZOS).save(dest / f'{state}.png')


def mac():
    probe = download('ffprobe-installer-darwin-arm64-5.0.1.tgz',
        '27069fc32879761968823c3ce5353d3c6573f5df7d83d40b60bc2d878e886d39',
        'https://registry.npmjs.org/@ffprobe-installer/darwin-arm64/-/darwin-arm64-5.0.1.tgz')
    yt = download('yt-dlp_macos', '1f5896e8d8f6a29c97ce1b9831923284cbe852d086a52b9d7286065e5bbed619')
    run(sys.executable, '-m', 'PyInstaller', '--noconfirm', '--windowed', '--onedir',
        '--name', NAME, '--icon', ROOT / 'icons/app.icns', '--log-level', 'WARN',
        '--osx-bundle-identifier', 'io.hedgehogsgx.stackcaptions', '--paths', ROOT.parent / 'scripts',
        '--distpath', 'build/dist', '--specpath', 'build', '--workpath', 'build/work',
        '--add-data', f'{ROOT}/extension/probe.js:extension', '--add-data', f'{ROOT}/SETUP.txt:.',
        '--add-data', f'{ROOT}/icons/*.png:icons', 'desktop.py')
    with tempfile.TemporaryDirectory(prefix='stack-sign-') as staging:
        app = Path(staging) / f'{NAME}.app'
        shutil.copytree(ROOT / 'build/dist' / app.name, app, symlinks=True, copy_function=shutil.copy)
        sign(app, yt, probe)
        run('ditto', '-c', '-k', '--keepParent', app, OUT / f'{NAME}-Mac-arm64.zip')
        dest = OUT / app.name
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(app, dest, symlinks=True)


def sign(app, yt, probe):
    info = app / 'Contents/Info.plist'
    data = plistlib.loads(info.read_bytes())
    data.update(LSUIElement=True, CFBundleShortVersionString='0.1.0',
                NSAppleEventsUsageDescription='Read the current video and playback time when you press a shortcut.')
    info.write_bytes(plistlib.dumps(data))
    tools = app / 'Contents/Frameworks/tools'
    tools.mkdir()
    shutil.copyfile(imageio_ffmpeg.get_ffmpeg_exe(), tools / 'ffmpeg')
    shutil.copyfile(yt, tools / 'yt-dlp')
    with tarfile.open(probe) as tar:
        (tools / 'ffprobe').write_bytes(tar.extractfile('package/ffprobe').read())
    for tool in tools.iterdir():
        tool.chmod(0o755)
        run('codesign', '--force', '--sign', '-', tool)
        subprocess.run([tool, '--version' if tool.name == 'yt-dlp' else '-version'], stdout=subprocess.DEVNULL, check=True)
    run('codesign', '--force', '--deep', '--sign', '-', app)
    run('codesign', '--verify', '--deep', '--strict', app)


def windows():
    if not list(CACHE.glob('wxpython*whl')):
        run('uvx', '--from', 'pip', 'pip', 'download', '--only-binary=:all:', '--no-deps',
            '--python-version', '312', '--platform', 'win_amd64', '--dest', CACHE,
            'wxPython==4.2.5', 'pillow==11.3.0', 'ffmpeg-binaries==1.1.0')
    python = download('python-3.12.10-embed-amd64.zip',
        '4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3',
        'https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip')
    yt = download('yt-dlp.exe', '4ecf269cf8d492df9a1e5c8b52658a2b531bb18cb7739045229707fa3d8c76b6')
    folder = ROOT / 'build/windows' / NAME
    if folder.exists():
        shutil.rmtree(folder)
    runtime = folder / 'runtime'
    tools = runtime / 'tools'
    tools.mkdir(parents=True)
    with zipfile.ZipFile(python) as archive:
        archive.extractall(runtime)
    for wheel, sha in [('pillow-11.3.0-cp312-cp312-win_amd64.whl', 'a6444696fce635783440b7f7a9fc24b3ad10a9ea3f0ab66c5905be1c19ccf17d'),
                       ('wxpython-4.2.5-cp312-cp312-win_amd64.whl', 'c54962f0524662d16591a03c786cd4d71bc43c70ede8244e0a5a59aa3979d124')]:
        with zipfile.ZipFile(download(wheel, sha)) as archive:
            archive.extractall(runtime)
    ff = download('ffmpeg_binaries-1.1.0-py3-none-win_amd64.whl', '8d5fbaf2d28fcc72e8d2c22628977cf8863641592c9ec15358290490f9195b9e')
    with zipfile.ZipFile(ff) as archive:
        for name in ['ffmpeg.exe', 'ffprobe.exe']:
            (tools / name).write_bytes(archive.read('ffmpeg/binaries/bin/' + name))
    shutil.copyfile(yt, tools / 'yt-dlp.exe')
    for name in ['desktop.py', 'engine.py', 'capture.py', 'SETUP.txt']:
        shutil.copy(ROOT / name, runtime)
    shutil.copy(ROOT / 'SETUP.txt', folder)
    for src in [ROOT / 'icons', ROOT.parent / 'scripts']:
        shutil.copytree(src, runtime / src.name, ignore=shutil.ignore_patterns('__pycache__', '*.icns'))
    shutil.copytree(ROOT / 'extension', folder / 'extension')
    launcher = (Path(distlib.__file__).parent / 'w64.exe').read_bytes()
    payload = io.BytesIO()
    with zipfile.ZipFile(payload, 'w') as archive:
        archive.writestr('__main__.py', 'from desktop import main\nmain()\n')
    (folder / f'{NAME}.exe').write_bytes(launcher + b'#!<launcher_dir>\\runtime\\pythonw.exe\n' + payload.getvalue())
    shutil.make_archive(str(OUT / 'Stack Captions-Windows-x64'), 'zip', folder.parent, folder.name)


if __name__ == '__main__':
    os.chdir(ROOT)
    if sys.argv[1:] == ['clean']:
        for folder in ('build', '__pycache__'):
            if (ROOT / folder).is_dir():
                shutil.rmtree(ROOT / folder)
        sys.exit(0)
    CACHE.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(exist_ok=True)
    icons()
    shutil.copy(ROOT / 'SETUP.txt', OUT)
    if 'mac' in sys.argv or len(sys.argv) == 1:
        mac()
    if 'windows' in sys.argv or len(sys.argv) == 1:
        windows()
    if 'chrome' in sys.argv or len(sys.argv) == 1:
        shutil.make_archive(str(OUT / 'Stack Captions-Chrome'), 'zip', ROOT / 'chrome')
