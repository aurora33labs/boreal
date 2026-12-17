# Installing Boreal (instructions for Claude)

These steps are written for Claude (Claude Code, or the Claude desktop app in Code mode) to install Boreal on the user's computer. A person can follow them too.

Ground rules:
- Before any command that installs system packages, show it to the user and wait for a yes.
- Do not export browser cookies or run anything with `--cookies-from-browser` unless the user asks for it: it reads their real browser session.
- If a step fails, show the error, fix what you can, and say plainly what is left.
- At the end, tell the user what was installed and what they still have to do.

## 1. Check where you are

Boreal runs shell commands on this computer, so it needs Claude Code (terminal, desktop app in Code mode, or an IDE extension). In a plain chat with no shell access, stop and tell the user to open Claude Code.

Find the operating system (Windows, macOS or Linux) and the CPU (Apple Silicon or Intel/AMD).

## 2. Install uv

Skip this if `uv --version` works.

- macOS / Linux: `curl -LsSf https://astral.sh/uv/install.sh | sh`
- Windows (PowerShell): `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`
- With Homebrew you can use `brew install uv` instead.

Open a new shell, or add uv's bin folder to PATH as its installer says, then check `uv --version`.

## 3. Install the Boreal command

```bash
uv tool install git+https://github.com/aurora33labs/boreal
boreal --version
```

If `boreal` is not found, run `uv tool update-shell` and open a new shell.

## 4. Install what Boreal uses

```bash
boreal setup --dry-run   # prints the commands without running them
```

Show that list to the user: it installs ffmpeg, yt-dlp, deno and a local Whisper with the system's package manager (winget, Homebrew, pacman, apt or dnf). After they agree:

```bash
boreal setup --yes
boreal doctor
```

`boreal doctor` must end without errors. Fix what it reports and run it again. A missing cookies file is fine: it is only needed for Instagram (step 7).

## 5. Install the Claude Code plugin

```bash
claude plugin marketplace add aurora33labs/boreal
claude plugin install boreal@boreal
```

Skip this step if the user cloned the repo and ran `./install.sh`, which links the same skill: with both, the skill shows up twice.

## 6. Try it

```bash
boreal look 'https://www.youtube.com/watch?v=jNQXAC9IVRw'
```

This 19-second video has captions, so it is quick. The output goes to `~/boreal-data/<id>/`. Read `index.md` there and tell the user what the video shows.

Then tell the user to restart Claude Code so the skill loads. After that they can paste a video link and ask about it, or type `/boreal:boreal <link>`.

## 7. Instagram (optional)

Instagram almost always asks for a signed-in session. Explain this to the user, and leave the cookies to them:

1. Sign in to Instagram with a **secondary account** in a browser.
2. Export its cookies in Netscape format to `~/.config/boreal/cookies.txt`.
3. Run `chmod 600 ~/.config/boreal/cookies.txt` (macOS / Linux).
4. Run `boreal doctor`: it lists the sites the file covers.

The steps are in [docs/server.md](docs/server.md#3-cookies-instagram-and-youtube-when-it-blocks-the-ip).
