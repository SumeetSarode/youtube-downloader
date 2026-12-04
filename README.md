# YTD

A free video downloader for YouTube and 1000+ other sites, powered by
[yt-dlp](https://github.com/yt-dlp/yt-dlp). Paste a link, pick a quality, download.

- MP4 video (best / 1080p / 720p / 480p / 360p) or MP3 audio
- Playlists: paste a YouTube playlist link (or a video link that has `&list=`) and YTD asks:
  just this video, the entire playlist, or **Choose videos…**, which opens a full-size
  window to tick the ones you want (with a filter box and Select all / none).
  Playlist downloads go into a folder named after the playlist.
  (Playlist detection currently covers YouTube links only.)
- Optional subtitles as a `.srt` file next to the video
- Remembers your folder and options between launches
- Up to 3 downloads at once; each can be cancelled
- **Convert tab:** drop (or choose) video/audio files on your computer and convert them to
  MP4, MKV, MOV, WebM, AVI, GIF, MP3, M4A, WAV, FLAC or OGG. Pick the format first, then add
  files. Converted files are saved next to the originals and never overwrite them
  (`clip (1).mp4`). One file converts at a time, with progress, ETA and cancel.
- **History tab:** everything you downloaded or converted, with its thumbnail, and **where the
  file is now**. Move or rename a file and History follows it:
  - Renamed, moved, or its folder renamed: found instantly, using the file system's own
    file ID (macOS `fsgetpath`, Windows `OpenFileById`).
  - Copied somewhere else and the original deleted: a copy is a new file, so History does a
    one-time background search (by size + content fingerprint) of your home folder, trying
    Desktop, Documents, Downloads, Movies/Videos, Music, Pictures and iCloud Drive first.
    macOS will ask permission the first time. External drives are not searched.
  - Deleted, or not found: the row says so, with **Locate…** and **Search again**.
  History is a small database in your user data folder; nothing is uploaded. Removing items
  from History never deletes your files.

## Windows: install once, then just double-click

The easiest way to run YTD on Windows, and the one that keeps itself current.

1. Download **`windows/Install YTD.bat`** from this repository and double-click it.
   (Windows may show a one-time "unknown publisher" warning: choose *More info* → *Run anyway*.)
2. Wait while it sets itself up. The first run takes a few minutes: it fetches Python, the
   Qt toolkit, ffmpeg and the downloader engine.
3. From then on, use the **YTD** icon on your Desktop.

Every double-click does this, in a few seconds:

- **Checks for a newer version** and installs it. Offline? It simply opens the version you have.
- **Self-checks a new version** (`YTD --self-test`). If it is broken, YTD goes back to the previous
  version and does not retry that one.
- **Keeps the downloader engine (yt-dlp) fresh**, at most once a day, because sites change often.
- **Installs what is missing:** if git or uv is not on the PC it sets up private copies for YTD
  (no administrator rights needed). Everything lives in `%LOCALAPPDATA%\YTD`.

Only versions promoted to the **`release`** branch reach users, so `main` can move freely.
See *Publishing a version* below. The last launch's log is `%LOCALAPPDATA%\YTD\last-launch.log`.

A machine that needs a download mirror or a different package index can set these environment
variables (nothing has to be edited or committed): `YTD_REPO_URL`, `YTD_BRANCH`, `YTD_HOME`,
`YTD_MINGIT_URL`, `YTD_UV_URL`, and uv's own `UV_DEFAULT_INDEX`.

### Publishing a version

```
git push origin main              # day-to-day work
git push origin main:release      # promote: every installed copy picks it up on its next launch
```

Run the tests first (`python -m pytest`). CI also runs them on Windows and macOS for every push to
`main` or `release` and every pull request. Wait for it to be green before promoting. Tagging a
version (`git tag v0.2.0 && git push origin v0.2.0`) additionally builds the packaged apps.

## Run from source

```bash
uv venv --python 3.13
uv pip install -e ".[dev]"
python -m ytd          # or: .venv/bin/python -m ytd
python -m pytest
```

## Build a double-click app

PyInstaller can't cross-compile, so build on the OS you want to target:

```bash
uv pip install -e ".[build]"
python build.py        # -> dist/YTD-<os>-<arch>.zip
```

- **macOS:** unzip, then drag `YTD.app` anywhere and double-click it.
- **Windows:** unzip, then double-click `YTD\YTD.exe` (keep the folder together).

ffmpeg and deno are bundled, so users install nothing. No Mac handy for Windows,
or vice versa? Run the **Build apps** GitHub Action: it builds both.

`YTD --self-test` checks that the bundled tools work, including a real tiny conversion and
a History round-trip (record a file, move it, find it again). Exit code 0 = good.
Add `--url <video link>` to also try a real download.

### First-launch warnings

The apps are unsigned (signing costs money and needs developer accounts), so:

- **macOS:** first time, right-click `YTD.app` -> Open -> Open.
- **Windows:** SmartScreen says "unknown publisher": More info -> Run anyway.

## Layout

```
ytd/core/   yt-dlp wrapper, ffmpeg converter, history database, file tracking; never imports Qt
windows/    the self-updating launcher (ytd.ps1), the installer, and the Desktop icon
ytd/gui/    PySide6 window, tabs, job cards/lists, workers, styles
tests/      engine tests use a fake yt-dlp; GUI tests run offscreen
build.py    PyInstaller build for the current OS
```

Only download videos you have the right to download.
