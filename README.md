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
ytd/gui/    PySide6 window, tabs, job cards/lists, workers, styles
tests/      engine tests use a fake yt-dlp; GUI tests run offscreen
build.py    PyInstaller build for the current OS
```

Only download videos you have the right to download.
