---
name: stack-captions
description: Turn a local video, MP4 attachment or video link and a time range into one tall still image with a full opening frame and tightly stacked subtitle strips. Use for caption collages, stitched dialogue screenshots, 台词拼图 or 字幕拼接.
---

# Stack Captions

Deliver **one PNG**. Show the opening caption on a full-width frame, then one narrow strip from the actual moment of each following caption. Keep the source languages, wording, line order and speaker changes. Preserve bilingual captions together. Add no translation, headings, app controls, timestamps, or decorative borders unless requested.

## Get the interval

Use the provided file or URL and two boundaries. Accept seconds, M:SS and H:MM:SS.sss. Read a time embedded in a link as a start when appropriate. An explicit pasted range takes priority.

- With **one timestamp**, ask for the missing endpoint, e.g. “What end time should I use after 01:24?” Wait for it. Never infer a duration or a number of lines.
- With neither, ask for start and end together. Honor an explicit whole-video request. If the source is missing, request it alongside any missing times.
- With both, proceed. Resolve reversed or out-of-bounds times before rendering. Include cues visible inside the interval, even if the first or last is partly clipped.

## Prepare

Run the bundled Python script. Set `S` to its absolute path inside this skill folder. Use a fresh scratch directory for `J`. The commands below use shell variables for the supplied source and times.

```sh
S="/absolute/path/to/stack-captions/scripts/stack.py"
J="work/captions"
python3 "$S" prepare "$SOURCE" "$START" "$END" --work "$J"
```

Use Python 3.9+, Pillow 9.2+, FFmpeg and ffprobe. Direct media links use curl. Video pages use yt-dlp with the requested interval plus a small seek margin. If a site cannot seek correctly, retry with `--whole` in a fresh directory. If the link remains unavailable, request a playable file or accessible link. Never treat a screenshot of the intended style as the source video.

Inspect `overview.jpg` and `job.json` in the job directory, then follow the matching path below. Use the original video timeline throughout. Do the selection and rendering yourself.

### Captions visible in the picture

Use the existing pixels to preserve typography and all languages. Even if a separate track exists, avoid double captions.

```sh
python3 "$S" scan "$J"
python3 "$S" render "$J" outputs/captions.png --burned 84.6 86.8 89.1 --band .81 .97
```

Replace example values. Examine all `scan-*.jpg` sheets from left to right, then down. Choose one clear timestamp near the middle of each distinct caption, including the first. Skip blank frames, partial reveals and repeated frames of a held line. Keep genuine repetitions. For fast changes, check a shorter interval with `scan "$J" --start 84 --end 87 --fps 10`.

Set `--band TOP BOTTOM` as fractions of the full frame height measured from the top. Crop closely around the highest and lowest text with a little scene visible above. Use a narrower band for a single line. The first panel runs from the picture top through BOTTOM. Later panels show just the band. If captions live elsewhere, use `--band` with both scan and render. Check any moving captions for clipping.

### Timed text

The script checks matching subtitle files and embedded tracks. Pass a supplied sidecar with `--subs path.srt` or `--subs path.vtt` during preparation. Use `--track INDEX` for an absolute embedded stream index or `--language CODE` to prefer a source track. Prefer authored captions matching the source. Keep all languages already in a cue. Treat alternate translations as separate tracks.

Review `cues` in `job.json`. Each has `start`, `end`, `at` in source seconds and a `lines` array. Remove rolling-caption echoes and join fragments where needed. Group simultaneous lines in one cue. Adjust `at` within its cue to avoid fades, closed eyes or a cut. Keep distinct dialogue in chronological order.

```sh
python3 "$S" render "$J" outputs/captions.png
```

The 1200-pixel layout uses compact white text over a black edge. Subsequent scene strips are 4.5% of image width. Use `--strip .03` for an even tighter stack, `--bottom .75` to move the sampled scene area, `--trim .08 .92` for letterbox bars, or `--font PATH` for language coverage.

### No readable captions

Check a scan first if the overview could have missed brief captions. For a bitmap subtitle stream, use FFmpeg to overlay that stream onto a temporary copy and follow the visible-caption path. When only speech is available, transcribe the interval and review the cues before rendering.

```sh
python3 "$S" speech "$J"
python3 "$S" render "$J" outputs/captions.png
```

The speech command uses the selected audio only, with local MLX Whisper or Whisper in transcription mode. Use `--model PATH` for local weights. If needed, transcribe `speech.wav` with another available tool and import clip-relative Whisper JSON via `speech "$J" --json FILE`. Check wording and sentence breaks against the audio. If the range has no dialogue or timed text, ask for the correct range or subtitles. Never invent dialogue.

## Deliver

Open the final PNG. Verify the first and last lines, chronological order, spacing, accents, glyphs, and every crop. Correct any skipped, duplicated or clipped lines. Give the user the image, and mention if the captions were transcribed. Keep working files out of the deliverables.
