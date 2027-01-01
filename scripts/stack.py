#!/usr/bin/env python3
"""Prepare a video interval, inspect caption sources, and make a single long PNG."""
import argparse
import io
import json
import math
from pathlib import Path
import subprocess
import sys
from urllib.parse import urlsplit

sys.dont_write_bytecode = True
from PIL import Image, ImageDraw
from layout import font, panel, save_stack
from sources import captions, fetch, ff, probe, seconds, select, speech_cues, transcribe


def frame(job, at, width):
    # Square pixels, with FFmpeg's default autorotation for phone footage.
    t = at - job["origin"]
    for pos in (t, max(0, t - .12)):
        raw = ff("-ss", f"{pos:.6f}", "-i", job["video"], "-map", "0:V:0",
                 "-frames:v", "1", "-vf", f"scale={width}:round(ow/dar):flags=lanczos,setsar=1",
                 "-f", "image2pipe", "-vcodec", "png", "-")
        if raw:
            with Image.open(io.BytesIO(raw)) as im:
                return im.convert("RGB")
    raise ValueError(f"No video frame at {at:.3f}s. Check the time range and source.")


def write_job(root, job):
    (root / "job.json").write_text(json.dumps(job, ensure_ascii=False, indent=2) + "\n",
                                   encoding="utf-8")
    print(f'{len(job["cues"])} cues from {job["captions"]}. Review {root / "job.json"}')


def interval(values):
    lo, hi = values
    if not 0 <= lo < hi <= 1:
        raise ValueError("Use two increasing vertical fractions between 0 and 1.")
    return lo, hi


def sheet(frames, path, cols):
    w, h = frames[0][1].size
    pad = 24
    out = Image.new("RGB", (cols * w, math.ceil(len(frames) / cols) * (h + pad)), "#202127")
    d = ImageDraw.Draw(out)
    for i, (t, img) in enumerate(frames):
        x, y = i % cols * w, i // cols * (h + pad)
        out.paste(img, (x, y + pad))
        d.text((x + 8, y + 2), f"{t:.3f} s", font=font(15), fill="#ffdc95")
    out.save(path, quality=93)
    print(path)


def prepare(args):
    start, end = seconds(args.start), seconds(args.end)
    if start >= end:
        raise ValueError("Supply an end time later than the start.")
    root = args.work.resolve()
    if root.exists() and any(root.iterdir()):
        raise ValueError("Choose an empty work directory for this time range.")
    root.mkdir(parents=True, exist_ok=True)
    side = args.subs
    origin = 0
    if urlsplit(args.source).scheme.lower() in {"http", "https"}:
        video, origin, web = fetch(args.source, root, start, end, args.whole,
                                   not (side or args.track is not None or args.visual), args.language)
        side = side or web
    else:
        video = Path(args.source).expanduser().resolve(strict=True)
    info = probe(video)
    duration = info["format"].get("duration")
    if duration:
        last = origin + float(duration)
        if start >= last or end > last + .15:
            raise ValueError(f"Video ends at {last:.3f}s. Check bounds or retry a web clip with --whole.")
        end = min(end, last)
    cues, label = [], "none"
    if not args.visual:
        try:
            raw, label, shift = captions(video, info, side, args.track, args.language, origin)
            cues = select(raw, start, end, shift + args.offset)
        except (UnicodeError, ValueError) as exc:
            if args.subs or args.track is not None:
                raise
            print("Could not read automatic subtitle source:", exc)
    job = dict(video=str(video), origin=origin, start=start, end=end, captions=label, cues=cues)
    write_job(root, job)
    count = min(6, max(1, math.ceil((end - start) * 2)))
    times = [start + (end - start) * (i + .5) / count for i in range(count)]
    images = [(t, frame(job, t, 400)) for t in times]
    sheet(images, root / "overview.jpg", min(3, count))
    if not cues:
        print("Check for visible captions with scan. Use speech only if no captions are available.")


def scan(args, job):
    """Produce a timestamped visual index for hardcoded subtitles, including non-Latin text."""
    lo, hi = interval(args.band)
    fps = args.fps
    if not 0 < fps <= 60:
        raise ValueError("Choose a sampling rate above zero and at most 60 fps.")
    a = job["start"] if args.start is None else seconds(args.start)
    b = job["end"] if args.end is None else seconds(args.end)
    if not job["start"] <= a < b <= job["end"]:
        raise ValueError("Scan inside the prepared range.")
    w = 520
    h = frame(job, (a + b) / 2, w).height
    y0, y1 = round(h * lo), round(h * hi)
    size = w * (y1 - y0) * 3
    if not size:
        raise ValueError("The selected subtitle area is too narrow.")
    filt = f"fps={fps}:round=near,scale={w}:{h},format=rgb24,crop={w}:{y1-y0}:0:{y0}"
    command = ["ffmpeg", "-nostdin", "-v", "error", "-ss", str(a-job["origin"]),
               "-t", str(b-a), "-i", job["video"], "-map", "0:V:0",
               "-vf", filt, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    page, items = 1, []
    page_size = max(2, 2 * (1650 // (24 + y1 - y0)))
    with subprocess.Popen(command, stdout=subprocess.PIPE) as process:
        i = 0
        while True:
            buf = process.stdout.read(size)
            if not buf:
                break
            if len(buf) < size:
                raise ValueError("Incomplete frame in subtitle scan.")
            t = min(a + (i+.5)/fps, b-.0001)
            if t < a:
                break
            items.append((t, Image.frombytes("RGB", (w, y1-y0), buf)))
            if len(items) >= page_size:
                sheet(items, args.work / f"scan-{a:.3f}-{page:03d}.jpg", 2)
                items, page = [], page + 1
            i += 1
        if process.wait() or not i:
            raise ValueError("No scan frames. Check timing or increase --fps.")
    if items:
        sheet(items, args.work / f"scan-{a:.3f}-{page:03d}.jpg", 2)


def render(args, job):
    if not 320 <= args.width <= 8192:
        raise ValueError("Set --width between 320 and 8192 pixels.")
    if args.output.suffix.lower() != ".png" or args.output.resolve() == Path(job["video"]):
        raise ValueError("Choose a separate .png output.")
    band, trim = interval(args.band), interval(args.trim)
    burned = bool(args.burned)
    if burned and trim[0] >= band[0]:
        raise ValueError("The first frame should start above the caption band.")
    if not 0 < args.bottom <= 1:
        raise ValueError("Set --bottom between zero and one.")
    if not .025 <= args.strip <= .5:
        raise ValueError("Set --strip between .025 and .5 times the image width.")
    if burned:
        cues = [dict(at=seconds(t), lines=None) for t in args.burned]
    else:
        cues = job["cues"]
        if not cues:
            raise ValueError("No timed lines. Inspect scan, supply subtitles, or transcribe the interval.")
    panels = []
    last = -1
    for c in cues:
        at = c["at"]
        if not job["start"] <= at < job["end"] or at <= last:
            raise ValueError(f"Use increasing timestamps inside the selected interval. Check {at}s.")
        if not burned and not (c["start"] <= at < c["end"] and c["lines"]):
            raise ValueError(f"Check cue content and time at {at}s.")
        img = frame(job, at, args.width)
        panels.append(panel(img, not panels, c["lines"], band, trim, args.bottom, args.strip, args.font))
        last = at
    save_stack(panels, args.output)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("prepare", help="inspect a local path or URL and collect timed captions")
    p.add_argument("source")
    p.add_argument("start", help="seconds, M:SS, or H:MM:SS.sss")
    p.add_argument("end")
    p.add_argument("--work", type=Path, required=True, help="empty job directory")
    opts = p.add_mutually_exclusive_group()
    opts.add_argument("--subs", type=Path, help="subtitle file on the source timeline")
    opts.add_argument("--track", type=int, help="absolute ffprobe stream index")
    opts.add_argument("--visual", action="store_true", help="skip text subtitle extraction")
    p.add_argument("--offset", type=float, default=0, help="added seconds for early subtitles")
    p.add_argument("--language", help="choose an existing track by language code")
    p.add_argument("--whole", action="store_true", help="use full web video for non-seekable sites")
    s = sub.add_parser("scan", help="make timestamped contact sheets of hardcoded caption changes")
    s.add_argument("work", type=Path)
    s.add_argument("--band", type=float, nargs=2, default=(.65, 1), metavar=("TOP", "BOTTOM"))
    s.add_argument("--fps", type=float, default=4)
    s.add_argument("--start")
    s.add_argument("--end")
    t = sub.add_parser("speech", help="transcribe only the prepared interval")
    t.add_argument("work", type=Path)
    t.add_argument("--model")
    t.add_argument("--language", help="spoken language, detected if omitted")
    t.add_argument("--json", type=Path, help="existing Whisper JSON relative to this interval")
    r = sub.add_parser("render", help="stack one frame per cue in chronological order")
    r.add_argument("work", type=Path)
    r.add_argument("output", type=Path)
    r.add_argument("--burned", nargs="+", help="one source timestamp per distinct visible caption")
    r.add_argument("--band", type=float, nargs=2, default=(.81, 1), metavar=("TOP", "BOTTOM"))
    r.add_argument("--trim", type=float, nargs=2, default=(0, 1), metavar=("TOP", "BOTTOM"))
    r.add_argument("--bottom", type=float, default=.84, help="bottom edge of the scene strip")
    r.add_argument("--strip", type=float, default=.045, help="height of later scene strips as a fraction of image width")
    r.add_argument("--width", type=int, default=1200)
    r.add_argument("--font", help="custom font file for text captions")
    args = ap.parse_args()
    if args.cmd == "prepare":
        return prepare(args)
    job = json.loads((args.work / "job.json").read_text(encoding="utf-8"))
    if args.cmd == "scan":
        return scan(args, job)
    if args.cmd == "speech":
        cues = (speech_cues(job, args.json) if args.json else
                transcribe(job, args.work.resolve(), args.language, args.model))
        if not cues:
            raise ValueError("No speech detected in this time range.")
        job.update(cues=cues, captions="speech")
        return write_job(args.work, job)
    return render(args, job)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError) as exc:
        sys.exit(f"Stack Captions: {exc}")
