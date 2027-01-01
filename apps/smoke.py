"""Capture a generated, silent three-scene fixture through both browser paths."""
import json
import os
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import queue
import shutil
import subprocess
import tempfile
import threading

from PIL import Image
from playwright.sync_api import sync_playwright

from desktop import capture, engine

ROOT = Path(__file__).resolve().parent
os.environ.setdefault('PLAYWRIGHT_BROWSERS_PATH', str(ROOT / 'build/browsers'))
TOOLS = ROOT / 'review/Stack Captions.app/Contents/Frameworks/tools'
VTT = '''WEBVTT

00:00.000 --> 00:01.000
第一幕
First scene

00:01.000 --> 00:02.000
Next scene

00:02.000 --> 00:03.000
Last scene
'''


def fixture(root):
    (root / 'captions.vtt').write_text(VTT)
    (root / 'index.html').write_text('''<title>Three scenes</title><video muted controls src="clip.webm">
    <track kind="captions" default src="captions.vtt" srclang="en"></video>''')
    subprocess.run([TOOLS / 'ffmpeg', '-v', 'error',
                    *[arg for c in ('red', 'green', 'blue') for arg in ('-f', 'lavfi', '-i', f'color={c}:size=640x360:d=1')],
                    '-filter_complex', 'concat=n=3:v=1:a=0', '-c:v', 'libvpx-vp9', root / 'clip.webm'], check=True)


def validate(path):
    with Image.open(path) as image:
        print(path.name, image.size)
        # Pillow uses tight ink bounds whereas the browser uses font metrics.
        assert image.width == 1200 and 675 < image.height < 1000
        pixels = [image.getpixel((10, y))[:3] for y in range(image.height)]
        scenes = [max(range(3), key=row.__getitem__) for row in pixels if max(row) > 70]
        assert set(scenes) == {0, 1, 2} and scenes == sorted(scenes)
        ink = image.convert('L').crop((350, 625, 850, image.height))
        rows = [y for y in range(ink.height) if ink.crop((0, y, ink.width, y + 1)).getextrema()[1] > 215]
        assert 1 + sum(b - a > 5 for a, b in zip(rows, rows[1:])) == 4


class Seekable(SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path != '/clip.webm':
            return super().do_GET()
        data = Path(self.directory, 'clip.webm').read_bytes()
        start = int(self.headers.get('Range', 'bytes=0-').split('=')[1].split('-')[0])
        self.send_response(206 if 'Range' in self.headers else 200)
        self.send_header('Content-Type', 'video/webm')
        self.send_header('Accept-Ranges', 'bytes')
        self.send_header('Content-Length', str(len(data) - start))
        if 'Range' in self.headers:
            self.send_header('Content-Range', f'bytes {start}-{len(data)-1}/{len(data)}')
        self.end_headers()
        self.wfile.write(data[start:])


def browser(p, temp, url, events):
    # Grant only the fixture host in disposable copies to simulate the activeTab
    # permission that a physical keyboard or toolbar gesture would provide.
    folders = []
    for name in ['chrome', 'extension']:
        folder = temp / name
        shutil.copytree(ROOT / name, folder)
        path = folder / 'manifest.json'
        manifest = json.loads(path.read_text())
        manifest['host_permissions'] = ['http://127.0.0.1/*']
        path.write_text(json.dumps(manifest))
        folders.append(str(folder))
    exts = ','.join(folders)
    context = p.chromium.launch_persistent_context(str(temp / 'browser'), channel='chromium', headless=True,
        args=[f'--disable-extensions-except={exts}', f'--load-extension={exts}'], accept_downloads=True)
    page = context.pages[0]
    page.on('pageerror', lambda e: print('page error', e))
    page.goto(url)
    page.wait_for_function('document.querySelector("video").textTracks[0].cues?.length === 3')
    page.evaluate('document.querySelector("video").currentTime=.2')
    page.wait_for_function('!document.querySelector("video").seeking')
    for _ in range(50):
        if len(context.service_workers) >= 2:
            break
        page.wait_for_timeout(100)
    workers = {w.evaluate('chrome.runtime.getManifest().name'): w for w in context.service_workers}
    print('Workers:', list(workers))
    standalone = workers['Stack Captions']
    connector = workers['Stack Captions · Browser Link']
    connector.evaluate('capture("mark")')
    action, data = events.get(timeout=3)
    assert action == 'mark' and len(data['cues']) == 3
    video = capture.Video(**data)
    marks = capture.Marks()
    assert marks.press(video) is None
    standalone.evaluate('invoke("mark")')
    page.evaluate('document.querySelector("video").currentTime=2.8')
    page.wait_for_function('!document.querySelector("video").seeking')
    connector.evaluate('capture("mark")')
    last = capture.Video(**events.get(timeout=3)[1])
    print('Browser marks:', video.time, last.time)
    bounds = marks.press(last)
    assert bounds == (.2, 2.8)
    with page.expect_download(timeout=10000) as download:
        standalone.evaluate('invoke("mark")')
    file = temp / 'Chrome.png'
    download.value.save_as(file)
    validate(file)
    assert abs(page.evaluate('document.querySelector("video").currentTime') - 2.8) < .005
    page.evaluate('document.querySelector("video").currentTime=.2')
    standalone.evaluate('invoke("range")')
    page.keyboard.type('0:02.800')
    with page.expect_download(timeout=10000) as manual:
        page.keyboard.press('Enter')
    manual.value.save_as(temp / 'Manual.png')
    validate(temp / 'Manual.png')
    context.close()
    return last, bounds


def main():
    with tempfile.TemporaryDirectory() as tmp:
        temp = Path(tmp)
        media = temp / 'media'
        media.mkdir()
        fixture(media)
        events = queue.Queue()
        host = capture.serve(lambda a, v: events.put((a, v)))
        http = ThreadingHTTPServer(('127.0.0.1', 0), partial(Seekable, directory=str(media)))
        threading.Thread(target=http.serve_forever, daemon=True).start()
        try:
            with sync_playwright() as p:
                video, bounds = browser(p, temp, f'http://127.0.0.1:{http.server_port}/', events)
            os.environ['PATH'] = str(TOOLS) + os.pathsep + os.environ['PATH']
            engine.configure()
            validate(engine.generate(video, bounds, temp, print))
        finally:
            for server in (host, http):
                server.shutdown()
                server.server_close()


if __name__ == '__main__':
    main()
