![Boreal: Claude's eyes for videos](docs/img/boreal-hero.gif)

<p align="center"><b>English</b> · <a href="README.es.md">Español</a></p>

# Boreal

Claude's eyes for videos. Paste a link from YouTube, Instagram, TikTok, X, Vimeo or Pinterest, or point it at a video file, and Claude can watch it: it reads the transcript, looks at the key frames and sees where things move on screen. Then it summarizes it, answers your questions or pulls out the steps of a tutorial.

Everything runs on your computer. There are no paid APIs and no accounts to create.

![From a video to Claude's answer: transcript, keyframes and motion map](docs/img/boreal-pipeline.png)

> **Where it works:** in [Claude Code](https://claude.com/claude-code), whether in the terminal, the desktop app in Code mode or an IDE. Boreal runs commands on your computer, so it does not work in the regular claude.ai chat or the phone app.

## Install it with a prompt

Paste this into Claude Code and it installs everything, asking you before it touches your system:

```text
Install Boreal for me by following https://github.com/aurora33labs/boreal/blob/main/INSTALL.md. Show me each command before running anything that installs system packages.
```

Claude installs `uv`, the `boreal` command, ffmpeg, yt-dlp, a local Whisper and the Claude Code plugin, then tests it on a short video. Restart Claude Code when it is done.

## Install it by hand

1. Install [uv](https://docs.astral.sh/uv/getting-started/installation/):
   - macOS / Linux: `curl -LsSf https://astral.sh/uv/install.sh | sh`
   - Windows: `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`
2. Install Boreal and what it uses:
   ```bash
   uv tool install git+https://github.com/aurora33labs/boreal
   boreal setup     # installs ffmpeg, yt-dlp, deno and Whisper; shows the commands and asks first
   boreal doctor    # checks that everything is in place
   ```
3. Add the skill to Claude Code:
   ```bash
   claude plugin marketplace add aurora33labs/boreal
   claude plugin install boreal@boreal
   ```

`boreal setup` uses winget on Windows, Homebrew on macOS and pacman, apt or dnf on Linux. Boreal is tested on Linux; on macOS and Windows the setup is written but not yet tested on real machines. If you try it there, [tell us how it went](https://github.com/aurora33labs/boreal/issues).

## Use it

Paste a link in Claude Code and ask:

```text
watch https://youtu.be/VIDEO and tell me how they set up X
summarize this reel in steps: https://www.instagram.com/reel/…
check my render for glitches: ~/renders/my-video.mp4
```

The skill loads on its own when you share a video. You can also call it by name: `/boreal:boreal <link>`.

### Instagram

Instagram almost always asks for a signed-in session. Export the cookies of a **secondary account** in Netscape format to `~/.config/boreal/cookies.txt` and run `chmod 600` on it. Boreal uses that file on its own, and `boreal doctor` tells you which sites it covers. The steps are in [docs/server.md](docs/server.md#3-cookies-instagram-and-youtube-when-it-blocks-the-ip).

## How it works

```
URL ─► yt-dlp ─┬─► captions (manual or automatic) ─────────────┐
               ├─► audio ─► local Whisper (when no captions) ──┤─► transcript.md
               └─► video ─► ffmpeg (scene changes) ─► frames/*.jpg + frames.md
                                                     │
                              Claude reads it all ─► answers / summarizes / reviews
```

Claude itself does the watching: Boreal only prepares the material. It uses the site's captions when there are any, and Whisper on your computer when there are none. Output goes to `~/boreal-data/<id>/` (change it with `BOREAL_DIR`): `index.md`, `transcript.md`, `frames.md`, `frames/`, `activity.md` and `focus.md`.

- **Where to look:** `activity.md` maps second by second how much the picture moves and what is heard (voice, music, silence), plus the lines where the speaker points at the screen ("as you can see"). The 3 hottest moments are extracted at 4 fps as **contact sheets** (4x3 grids with timestamps) that Claude opens to see the motion.
- **Storyboard and segments:** Boreal builds a **storyboard** of the whole video (about 100 frames in 5x4 sheets) that Claude looks at first to tell a lesson from b-roll, news clips or a sales pitch. It also skips the empty frames of fades.
- **Cache:** the video (720p, AV1 when available) and the audio stay in `<id>/media/` until they go 15 days unused (`BOREAL_CACHE_DAYS`). `--no-cache` deletes them right away.

### Running it yourself

```bash
boreal look URL                               # transcript + keyframes
boreal look URL --no-frames                   # transcript only (fast)
boreal look URL --max-frames 60 --interval 15 # tutorials with a lot of code on screen
boreal look URL --whisper                     # ignore the site's captions
boreal look URL --focus 1:20-1:35             # dense frames + contact sheets of a range
boreal look URL --burst 0:12-0:16             # single full-resolution frames for fine detail
boreal look ~/renders/my-video.mp4            # a local file
boreal look -h                                # every option
```

`boreal ver` is the same as `boreal look`. `--cookies FILE` uses another cookies file and `--no-cookies` none at all.

## Maintenance

- Sites change and break yt-dlp now and then. If downloads fail, run `boreal setup --update`.
- To update Boreal: `uv tool upgrade boreal33`. The plugin updates itself.

## For developers

```bash
git clone https://github.com/aurora33labs/boreal.git && cd boreal
./install.sh
```

This runs `boreal setup`, puts `boreal` in `~/.local/bin` and links the skill into `${CLAUDE_CONFIG_DIR:-~/.claude}/skills`. It works with the system `python3`, with nothing else to install. Don't also install the plugin on that computer, or the skill shows up twice.

**Advanced:** to keep Boreal on a home server and use it from your other computers over Tailscale, see [docs/server.md](docs/server.md).

## Notice

Downloading content may go against the terms of service of YouTube, Instagram and other sites. Boreal is meant for personal study: don't redistribute what you download.

## License

Copyright (C) 2026 Aurora33

Boreal is free software: you can redistribute it and modify it under the terms of the [GNU Affero General Public License v3.0](LICENSE). If you offer it as a network service, you must publish the source code of your version.
