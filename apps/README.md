# Desktop and browser apps

See [SETUP.txt](SETUP.txt) for installation and shortcuts. Local packages are in `review/`.

- `chrome/` is the standalone MV3 extension. It also works directly via **Load unpacked**. It uses the active tab on demand, seeks to each caption, draws the PNG in a canvas, and restores playback. There is no companion server. The HTML-caption fallback samples at 0.5 s intervals on supported players and can miss short lines. Captions baked into the video pixels require a separate timed track.
- `desktop.py` hosts the menu bar/tray, two shortcuts and the range editor. `capture.py` handles the macOS Apple Events query, per-video marks and Windows loopback listener. The Windows-only **Browser Link** in `extension/` sends the active video snapshot to `127.0.0.1:47638` on a shortcut or click. Its fixed manifest key must match the allowed origin in `capture.py`.
- `engine.py` uses the [skill scripts](../scripts/) for fetching, caption parsing, timing, frame extraction and layout. The desktop app uses the chosen sidecar, browser text track, extracted web/embedded subtitles, then optional Whisper in that order. A public link must be accessible to the downloader without the browser session. Site-specific requirements such as a JS runtime for yt-dlp may apply.

## Rebuild on Apple silicon

Run these commands from the repository root with `uv`, an authenticated `gh` and the Xcode command-line tools installed. The macOS app is ad-hoc signed. The Windows package uses the embedded Python runtime, a distlib GUI launcher and Windows x64 wheels.

```sh
cd apps
uv venv --python 3.12 .venv
uv pip install -r requirements-build.txt
.venv/bin/python build.py
```

Pass `mac`, `windows` or `chrome` to build one target. The build caches pinned binary dependencies under `build/cache/`. Open the `.app` in `review/` or extract the Windows ZIP on the target machine. See [browser setup](SETUP.txt) for the one-time permissions and connector installation.

## Verification

After building the Mac app, run these from `apps/`:

```sh
PLAYWRIGHT_BROWSERS_PATH="$PWD/build/browsers" .venv/bin/playwright install chromium --no-shell
.venv/bin/python smoke.py
```

The smoke check serves a generated three-color video and bilingual captions locally. It loads disposable copies of both extensions in Chromium with permission for the local fixture, invokes their worker actions, checks both download paths, the restored playhead and Windows connector messages, then runs the desktop renderer using the bundled Mac media tools. It checks the actual scene order and all four text rows. Native key dispatch, Safari automation permission prompts and Windows runtime behavior require interactive device checks.
