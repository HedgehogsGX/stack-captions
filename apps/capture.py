"""Short-lived active-tab snapshots. No browser history, cookies or polling."""
import json
import math
import threading
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, parse_qs

from sources import seconds

ROOT = Path(__file__).resolve().parent
ORIGIN = 'chrome-extension://ohpdhbieanencoempnpcogfgnnghdgpc'
PORT = 47638


def clock(value):
    seconds_total, millis = divmod(round(value * 1000), 1000)
    minutes, sec = divmod(seconds_total, 60)
    h, m = divmod(minutes, 60)
    return (f'{h:d}:' if h else '') + f'{m:02d}:{sec:02d}' + (f'.{millis:03d}' if millis else '')


def link(url):
    parsed = urlsplit(url)
    if parsed.scheme not in ('https', 'http') or not parsed.hostname or parsed.username is not None:
        raise ValueError('Use a public HTTP or HTTPS video link.')
    return url


@dataclass
class Video:
    page: str
    time: float = 0
    duration: float | None = None
    title: str = ''
    media: str = ''
    language: str = ''
    cues: list = field(default_factory=list)

    def __post_init__(self):
        link(self.page)
        if self.media:
            link(self.media)
        if not math.isfinite(self.time) or self.time < 0:
            raise ValueError('Wait for playback to start, then try again.')

    def identity(self):
        url = urlsplit(self.page)
        if url.hostname in ('www.youtube.com', 'm.youtube.com', 'youtube.com'):
            return url.hostname, url.path, parse_qs(url.query).get('v')
        return self.page.split('#')[0], self.media.split('?')[0]

    def interval(self, start, end):
        a, b = seconds(start), seconds(end)
        if not a < b:
            raise ValueError('End must be later than start.')
        if self.duration and b > self.duration + .001:
            raise ValueError(f'This video ends at {clock(self.duration)}.')
        return a, b


class Marks:
    first = None

    def press(self, video):
        if not self.first or video.identity() != self.first.identity():
            self.first = video
            return None
        return video.interval(clock(self.first.time), clock(video.time))


def apple_script(bundle):
    code = (ROOT / 'extension/probe.js').read_text(encoding='utf8')
    literal = '"' + code.replace('\\', '\\\\').replace('"', '\\"') + '"'
    if bundle == 'com.apple.Safari':
        return f'tell application "Safari" to do JavaScript {literal} in front document'
    if bundle == 'com.google.Chrome':
        return f'tell application "Google Chrome" to execute active tab of front window javascript {literal}'
    raise ValueError('Bring a Chrome or Safari video tab to the front first.')


def mac_video():
    from AppKit import NSWorkspace, NSAppleScript
    bundle = NSWorkspace.sharedWorkspace().frontmostApplication().bundleIdentifier()
    script = NSAppleScript.alloc().initWithSource_(apple_script(bundle))
    result, error = script.executeAndReturnError_(None)
    if error or not result or not result.stringValue():
        menu = 'Develop' if bundle == 'com.apple.Safari' else 'View → Developer'
        raise ValueError(f'Allow JavaScript from Apple Events under {menu} in the browser, and allow Stack Captions in System Settings → Privacy & Security → Automation.')
    return json.loads(result.stringValue())


def serve(callback, port=PORT):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            if (self.path != '/capture' or self.headers.get('Origin') != ORIGIN or
                    self.headers.get('Host') != f'127.0.0.1:{self.server.server_port}' or
                    self.headers.get_content_type() != 'application/json'):
                return self.send_error(403)
            try:
                length = int(self.headers['Content-Length'])
                if not 0 < length <= 1600000:
                    return self.send_error(413)
                data = json.loads(self.rfile.read(length))
                if data['action'] not in ('mark', 'range') or not isinstance(data['video'], dict):
                    return self.send_error(400)
                callback(data['action'], data['video'])
            except (KeyError, ValueError, TypeError):
                return self.send_error(400)
            self.send_response(204)
            self.end_headers()

    server = ThreadingHTTPServer(('127.0.0.1', port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server
