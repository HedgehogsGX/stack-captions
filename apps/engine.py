"""Run the original skill's downloader, frame sampler and PNG compositor locally."""
import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

import sources
from layout import panel, save_stack
from stack import frame


def configure():
    folder = Path(__file__).resolve().parent / 'tools'
    paths = [str(folder), os.environ.get('PATH', '')]
    if sys.platform == 'darwin':
        paths += ['/opt/homebrew/bin', '/usr/local/bin', str(Path.home() / '.local/bin')]
    os.environ['PATH'] = os.pathsep.join(filter(None, paths))
    # Use a fixed tool path even when launched from a directory with other executables.
    original = sources.run

    def run(command, **kwargs):
        exe = command[0]
        if exe in ('ffmpeg', 'ffprobe', 'yt-dlp') and folder.is_dir():
            exe = str(folder / (exe + ('.exe' if os.name == 'nt' else '')))
        if os.name == 'nt':
            kwargs['creationflags'] = subprocess.CREATE_NO_WINDOW
            if exe == 'curl':
                exe = str(Path(os.environ['SystemRoot']) / 'System32/curl.exe')
        try:
            return original([exe, *command[1:]], timeout=600, **kwargs)
        except subprocess.TimeoutExpired:
            raise ValueError('The video request timed out. Try a shorter clip or another link.') from None
    sources.run = run


def browser_cues(video, start, end):
    raw = []
    for a, b, text in video.cues:
        if b > start and a < end:
            raw.append(f'{clock_vtt(a)} --> {clock_vtt(b)}\n{text}')
    return sources.select(sources.parse('WEBVTT\n\n' + '\n\n'.join(raw)), start, end)


def clock_vtt(t):
    minutes, ms = divmod(round(t * 1000), 60000)
    return f'{minutes // 60:02}:{minutes % 60:02}:{ms / 1000:06.3f}'


def generate(video, bounds, output, status, sidecar=None, speech=False):
    start, end = bounds
    with tempfile.TemporaryDirectory(prefix='stack-captions-') as temp:
        root = Path(temp).resolve()
        status('Getting video…')
        cues = browser_cues(video, start, end) if not sidecar else []
        # Prefer the page extractor for web subtitles; use a direct source when
        # the browser has already provided the overlay or a sidecar was selected.
        urls = [video.page, video.media]
        if cues or sidecar:
            urls.reverse()
        urls = list(dict.fromkeys(filter(None, urls)))
        for i, url in enumerate(urls):
            working = root / str(i)
            working.mkdir()
            try:
                media, origin, web = sources.fetch(url, working, start, end, False,
                                                   not (sidecar or cues), video.language)
                info = sources.probe(media)
                break
            except ValueError:
                if i == len(urls) - 1:
                    raise
        duration = info['format'].get('duration')
        if duration and end > origin + float(duration) + .15:
            raise ValueError('The downloaded video ends before this range. Check both timestamps.')
        status('Reading captions…')
        if not cues:
            raw, _, shift = sources.captions(media, info, sidecar or web, None, video.language, origin)
            cues = sources.select(raw, start, end, shift)
        job = dict(video=str(media), origin=origin, start=start, end=end)
        if not cues and speech:
            status('Transcribing locally…')
            cues = sources.transcribe(job, root, None, None)
        if not cues:
            raise ValueError('No timed captions in this range. Enable subtitles in the player and capture again, or choose an SRT or VTT file.')
        panels = []
        height = 0
        for i, cue in enumerate(cues, 1):
            status(f'Building panel {i} of {len(cues)}…')
            image = frame(job, cue['at'], 1200)
            piece = panel(image, i == 1, cue['lines'], None, (0, 1), .84, .045, None)
            height += piece.height
            if height > 32000:
                raise ValueError('This stack is too tall. Select a shorter interval.')
            panels.append(piece)
        label = re.sub(r'[^\w .-]', '', video.title)[:45].strip(' .') or 'Captions'
        output.mkdir(parents=True, exist_ok=True)
        target = output / f'{datetime.now():%Y%m%d-%H%M%S-%f} {label}.png'
        save_stack(panels, target)
        return target
