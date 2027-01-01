# Stack Captions

Turn a video excerpt into one PNG. The first frame sets the scene. Each caption that follows gets a narrow strip from its own moment, with the original languages intact.

Use the [Chrome extension](#chrome-extension), the [desktop app](#desktop-app) or the [Codex skill](#codex-skill).

<img src="assets/chrome-range.jpg" width="800" alt="Stack Captions in Chrome with a lighthouse video paused at 1.2 seconds and the end set to 11.5 seconds">

## Capture while watching

Press the **mark** shortcut once at the start of a line. Play or seek to the end, then press it again to save the PNG. If you already know the timestamps, open the range editor instead.

| Action | Chrome extension | Desktop app |
| --- | --- | --- |
| Mark start, then end and save | `Alt + Shift + 8` | `Ctrl + Shift + 8` |
| Enter or edit both times | `Alt + Shift + 9` | `Ctrl + Shift + 9` |

On Mac, use **Option** for Alt and **Control** for Ctrl. You can enter seconds (`84`), minutes (`1:24`) or hours with milliseconds (`0:01:24.500`).

## Chrome extension

1. Download and extract this repository, or clone it with Git.
2. Open `chrome://extensions`, enable **Developer mode**, click **Load unpacked** and select [`apps/chrome`](apps/chrome).
3. Play a video, turn on captions and use a shortcut or click the extension icon. You can also attach an SRT or VTT file.

Chrome builds the image in the tab, restores your playback position and saves the PNG to Downloads. No desktop app is required. Some sites block access to video frames. If the player is embedded, try opening the video on its own site.

**Result for the range above** · `00:01.200` to `00:11.500`

<img src="assets/chrome-result.png" width="540" alt="Downloaded PNG showing the lighthouse and four Chinese and English caption pairs from the selected range">

## Desktop app

The app runs in the macOS menu bar or Windows system tray. It saves images to **Pictures / Stack Captions**. You can also paste a public video link into the window or supply a subtitle file.

<img src="assets/desktop.png" width="438" alt="macOS range editor with the same lighthouse clip, an optional subtitle file picker and the Generate PNG button">

| Platform | Browser setup |
| --- | --- |
| macOS · Apple silicon | In Chrome or Safari, enable **Allow JavaScript from Apple Events** and grant the app Automation access. |
| Windows · x64 | In Chrome or Edge, load the **Browser Link** extension from the Windows package's `extension` folder. It sends the current video and time to the running tray app. |

[Build the desktop apps](apps/README.md) · [Set up your browser](apps/SETUP.txt)

The desktop downloader needs a link that works without your browser cookies. If timed captions are missing, you can use a locally installed Whisper CLI. For captions burned into the picture, use the Codex skill's [visual workflow](SKILL.md#captions-visible-in-the-picture).

## Codex skill

```sh
git clone https://github.com/HedgehogsGX/stack-captions.git ~/.codex/skills/stack-captions
```

Requires Python 3.9+, Pillow 9.2+ and FFmpeg. Video links use curl or yt-dlp. Local Whisper can transcribe speech when captions are missing.

Attach a video or paste a link in Codex, then type `$stack-captions 03:00–03:30`. Give just one timestamp and Codex will ask for the other.

<img src="assets/example.png" width="440" alt="A lighthouse at dusk with six tightly stacked Chinese and English caption pairs">
