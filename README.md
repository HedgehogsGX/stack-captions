# Stack Captions

A Codex skill that turns a video excerpt into one PNG. The first frame sets the scene. Each caption that follows gets a narrow strip from its own moment, with the original languages intact.

<img src="assets/example.png" width="440" alt="A lighthouse at dusk with six tightly stacked Chinese and English caption pairs">

## Install

```sh
git clone https://github.com/HedgehogsGX/stack-captions.git ~/.codex/skills/stack-captions
```

Requires Python 3.9+, Pillow 9.2+ and FFmpeg. Video links use curl or yt-dlp. Local Whisper can transcribe speech when captions are missing.

## Use

Attach a video or paste a link in Codex, then type `$stack-captions 03:00–03:30`. Give just one timestamp and Codex will ask for the other.
