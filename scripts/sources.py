"""Video access, time parsing and caption sources for stack.py."""
import html
import json
import math
import os
import re
import shutil
import subprocess
from pathlib import Path
from urllib.parse import urlsplit


def run(args, **kwargs):
    proc = subprocess.run([str(x) for x in args], stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, **kwargs)
    if proc.returncode:
        detail = proc.stderr.decode(errors="replace").strip()[-1200:]
        detail = re.sub(r'https?://\S+', '[URL]', detail)
        raise ValueError(f"{args[0]} failed. {detail}")
    return proc.stdout


def seconds(value):
    s = str(value).strip().replace(",", ".")
    if not re.fullmatch(r'(?:\d+:){0,2}\d+(?:\.\d+)?', s):
        raise ValueError(f"Invalid timestamp {value!r}. Use seconds, M:SS or H:MM:SS.sss.")
    parts = [float(p) for p in s.split(":")]
    if any(v >= 60 for v in parts[1:]) or not all(map(math.isfinite, parts)):
        raise ValueError(f"Invalid timestamp {value!r}.")
    return sum(n * 60 ** i for i, n in enumerate(reversed(parts)))


def ff(*args):
    return run(["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", *args])


def probe(path):
    data = json.loads(run(["ffprobe", "-v", "error", "-show_streams", "-show_format",
                           "-of", "json", path]))
    if not any(s["codec_type"] == "video" and not s.get("disposition", {}).get("attached_pic")
               for s in data["streams"]):
        raise ValueError("The source has no video stream.")
    return data


def choose(tracks, language=None):
    """Prefer a matching language, then the default or first authored track."""
    if not tracks:
        return None
    if language:
        lang = language.lower().split("-")[0]
        for key in tracks:
            if key.lower() == language.lower():
                return key
        for key in tracks:
            if key.lower().split("-")[0] == lang:
                return key
    return tracks[0]


def fetch(url, root, start, end, whole, need_subs, lang):
    """Return a local media file, its time origin, and optional full-timeline subtitles."""
    suffix = Path(urlsplit(url).path).suffix.lower()
    if suffix in (".mp4", ".mov", ".mkv", ".webm", ".m4v", ".avi", ".mpg", ".mpeg"):
        target = root / ("source" + suffix)
        run(["curl", "-fsSL", "--proto", "=http,https", "--retry", "1",
             "-o", target, "--", url])
        return target, 0, None
    base = ["yt-dlp", "--ignore-config", "--no-playlist", "--playlist-end", "1",
            "--no-progress", "--no-warnings", "--no-cache-dir", "--no-simulate"]
    origin = 0 if whole else max(0, start - 3)
    section = [] if whole else ["--download-sections", f"*{origin:.3f}-{end+3:.3f}",
                                "--force-keyframes-at-cuts"]
    # Ask for only the fields we need. Do not store raw downloader metadata or URLs.
    data = run([*base, "-S", "res:1080", "-P", root, "-o", "source.%(ext)s",
                "--print", "before_dl:%(.{language,subtitles,automatic_captions})j",
                "--print", "after_move:filepath", *section, "--", url]).decode().splitlines()
    if len(data) < 2:
        raise ValueError("Provide the link to a single playable video.")
    media = Path(data[-1]).resolve()
    if media.parent != root or not media.is_file():
        raise ValueError("The video download did not produce a local source file.")
    if not need_subs:
        return media, origin, None
    meta = json.loads(data[-2])
    manual = [k for k in (meta.get("subtitles") or {}) if k != "live_chat"]
    auto = list(meta.get("automatic_captions") or {})
    original = lang or meta.get("language")
    orig_keys = [k for k in auto if k.endswith("-orig")]
    if not original and len(orig_keys) == 1:
        original = orig_keys[0][:-5]
    print("Web subtitle choices:", manual, "Original audio:", original or "unspecified")
    key = choose(manual, original)
    if original and (not key or key.split("-")[0] != original.split("-")[0]):
        key = next((k for k in (original + "-orig", original) if k in auto), key)
    if not key and orig_keys:
        key = orig_keys[0]
    if not key and len(auto) == 1:
        key = auto[0]
    if key:
        try:
            run([*base, "--skip-download", "--write-subs" if key in manual else "--write-auto-subs",
                 "--sub-langs", re.escape(key), "--sub-format", "vtt/srt/ass/ttml/best",
                 "-P", root, "-o", "caption.%(ext)s", "--", url])
        except ValueError as error:
            print("Subtitle download unavailable.", error)
        else:
            sub = next((p for p in root.glob("caption.*")
                        if p.suffix.lower() in TEXT_TYPES), None)
            if sub:
                return media, origin, sub
    return media, origin, None


TEXT_TYPES = {".srt", ".vtt", ".ass", ".ssa", ".ttml", ".smi"}
BITMAP = {"dvd_subtitle", "hdmv_pgs_subtitle", "dvb_subtitle", "xsub"}
TIMING = re.compile(r'((?:\d+:)?\d+:\d+[.,]\d+)\s+-->\s+((?:\d+:)?\d+:\d+[.,]\d+)')


def parse(data):
    """Read SRT and WebVTT. Preserve line order, repeated dialogue and inline languages."""
    cues = []
    rolling = data.lstrip('\ufeff').startswith("WEBVTT") and re.search(
        r'<(?:\d+:)?\d+:\d+\.\d+>|<c[.>]|align:start position:', data)
    raw_previous, prev_end = [], -1
    blocks = re.split(r'\n[ \t]*\n+', data.lstrip('\ufeff').replace('\r\n', '\n').replace('\r', '\n'))
    for block in blocks:
        rows = block.strip().splitlines()
        if not rows or rows[0].startswith(("NOTE ", "STYLE", "REGION")):
            continue
        i = next((i for i, r in enumerate(rows[:2]) if TIMING.match(r)), None)
        if i is None:
            continue
        start, end = map(seconds, TIMING.match(rows[i]).groups())
        body = "\n".join(rows[i+1:])
        body = re.sub(r'<br\s*/?>', '\n', body, flags=re.I)
        body = re.sub(r'<[^>\n]+>|\{\\[^}]+\}', '', body)
        full = [" ".join(html.unescape(s).split()) for s in body.splitlines()]
        full = [s for s in full if s]
        if not full or end <= start:
            continue
        if cues and start == cues[-1]["start"] and end == cues[-1]["end"]:
            # ASS and some timed-text tracks store two languages as simultaneous events.
            if full != cues[-1]["lines"]:
                cues[-1]["lines"].extend(full)
            continue
        lines = full[:]
        # Live WebVTT often echoes the last line above the incoming line.
        if rolling and cues and start - prev_end <= .12:
            if full == raw_previous:
                cues[-1]["end"] = max(cues[-1]["end"], end)
                prev_end = end
                continue
            if len(full) > 1 and raw_previous and raw_previous[-1] == full[0]:
                lines = full[1:]
            elif len(full) == 1 and len(raw_previous) > 1 and raw_previous[-1] == full[0]:
                prev_end, raw_previous = end, full
                continue
            elif (len(full) == len(raw_previous) == 1 and start < prev_end
                  and full[0].startswith(raw_previous[0] + " ")):
                start = cues.pop()["start"]
        cues.append(dict(start=start, end=end, lines=lines))
        prev_end, raw_previous = end, full
    return sorted(cues, key=lambda cue: cue["start"])


def select(cues, start, end, offset=0):
    result = []
    for c in cues:
        a, b = max(start, c["start"] + offset), min(end, c["end"] + offset)
        if b > a and c["lines"]:
            result.append(dict(start=round(a, 4), end=round(b, 4),
                               at=round((a + b) / 2, 4), lines=c["lines"]))
    return result


def captions(video, info, sidecar, track, language, origin):
    streams = info["streams"]
    audio = next((s.get("tags", {}).get("language") for s in streams
                  if s["codec_type"] == "audio"), None)
    preferred = language or audio
    subs = [s for s in streams if s["codec_type"] == "subtitle"]
    for s in subs:
        print("Subtitle stream", s["index"], s["codec_name"], s.get("tags", {}).get("language", ""))
    if sidecar is None and track is None:
        variants = [p for p in video.parent.glob("*") if p.is_file()
                    and p.name.startswith(video.stem + ".") and p.suffix.lower() in TEXT_TYPES]
        if variants:
            variants.sort(key=lambda p: (p.stem != video.stem, p.name))
            print("Nearby subtitles:", [p.name for p in variants])
            by_lang = {p.stem[len(video.stem)+1:].split(".")[0]: p for p in reversed(variants)}
            sidecar = (variants[0] if variants[0].stem == video.stem
                       else by_lang[choose(list(reversed(by_lang)), preferred)])
    if sidecar is not None:
        path = Path(sidecar).expanduser().resolve(strict=True)
        if path.suffix.lower() in {".srt", ".vtt"}:
            data = path.read_text(encoding="utf-8-sig")
        else:
            data = ff("-i", path, "-map", "0:s:0", "-f", "srt", "-").decode()
        return parse(data), str(path), 0
    if track is not None:
        chosen = next((s for s in subs if s["index"] == track), None)
        if not chosen:
            raise ValueError(f"No subtitle stream at index {track}.")
    else:
        options = [s for s in subs if s["codec_name"] not in BITMAP]
        def rank(s):
            match = preferred and preferred != "und" and s.get("tags", {}).get("language") == preferred
            return (bool(match), s.get("disposition", {}).get("default", 0),
                    not s.get("disposition", {}).get("forced", 0))
        chosen = max(options, key=rank, default=None)
    if chosen is None:
        return [], "none", 0
    if chosen["codec_name"] in BITMAP:
        raise ValueError("This stream contains subtitle images. Use the bitmap overlay workflow.")
    idx = chosen["index"]
    data = ff("-i", video, "-map", f"0:{idx}", "-f", "srt", "-")
    return parse(data.decode()), f"stream {idx}", origin


def transcribe(job, root, language, model):
    """Use a local transcription CLI and retain the original audio language."""
    wav = root / "speech.wav"
    ff("-y", "-ss", str(job["start"] - job["origin"]), "-i", job["video"],
       "-t", str(job["end"] - job["start"]), "-vn", "-map", "0:a:0",
       "-ac", "1", "-ar", "16000", wav)
    args = ["--language", language] if language else []
    if shutil.which("mlx_whisper"):
        if not model:
            hub = Path(os.environ.get("HF_HUB_CACHE", Path.home() / ".cache/huggingface/hub"))
            models = ("large-v3-turbo", "large-v3-turbo-q4", "large-v3", "medium", "small", "base", "tiny")
            model = next((str(p.parent) for size in models
                          for p in hub.glob(f"models--mlx-community--whisper-{size}/snapshots/*/weights.*")
                          if p.is_file() and (p.parent / "config.json").is_file()), None)
        if not model:
            raise ValueError("No cached MLX weights. Specify a local Whisper model with --model.")
        run(["mlx_whisper", wav, "--model", model, "--task", "transcribe", "--verbose", "False",
             "--word-timestamps", "True", "--output-dir", root, "--output-format", "json", *args])
    elif shutil.which("whisper"):
        run(["whisper", wav, "--task", "transcribe", "--model", model or "small", "--verbose", "False",
             "--word_timestamps", "True", "--output_dir", root, "--output_format", "json", *args])
    else:
        raise ValueError(f"No local Whisper CLI. Transcribe {wav} with an available timed speech tool.")
    return speech_cues(job, root / "speech.json")


def speech_cues(job, path):
    """Separate complete thoughts inside a single long Whisper segment."""
    result = json.loads(path.read_text())
    parts = []
    for seg in result["segments"]:
        words = seg.get("words", [])
        if not words:
            if seg["text"].strip():
                parts.append(dict(start=seg["start"], end=seg["end"], lines=[seg["text"].strip()]))
            continue
        group = []
        for i, word in enumerate(words):
            group.append(word)
            text = "".join(w["word"] for w in group).strip()
            last = i + 1 == len(words)
            pause = not last and words[i+1]["start"] - word["end"] > .65
            stop = re.search(r'[.!?。！？…][”"’」]*$', text) and not re.search(
                r'\b(?:Mr|Mrs|Dr|Ms|St|Prof|Sr|Jr)\.$', text, re.I)
            if last or pause or stop or (word["end"] - group[0]["start"] >= 5.0):
                if text:
                    parts.append(dict(start=group[0]["start"], end=word["end"], lines=[text]))
                group = []
    return select(parts, job["start"], job["end"], job["start"])
