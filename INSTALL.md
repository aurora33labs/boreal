# Installing Boreal (instructions for the AI agent)

These steps are written for an AI agent that can run commands (Claude Code, Codex, Gemini CLI, Cursor…) to install Boreal on the user's computer. A person can follow them too.

Ground rules:
- Before any command that installs system packages, show it to the user and wait for a yes.
- Do not export browser cookies or use `--cookies-from-browser` on your own initiative: the second reads their real browser session. Both are fine once the user chooses them (step 7).
- If a step fails, show the error, fix what you can, and say plainly what is left.
- At the end, tell the user what was installed and what they still have to do.

## 1. Check where you are

Boreal runs shell commands on this computer, so it needs an agent with shell access (Claude Code, Codex, Gemini CLI, Cursor…). In a plain chat with no shell access, stop and tell the user to open one.

Find the operating system (Windows, macOS or Linux) and the CPU (Apple Silicon or Intel/AMD).

## 2. Install uv

Skip this if `uv --version` works.

- macOS / Linux: `curl -LsSf https://astral.sh/uv/install.sh | sh`
- Windows (PowerShell): `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`
- With Homebrew you can use `brew install uv` instead.

Open a new shell, or add uv's bin folder to PATH as its installer says, then check `uv --version`.

## 3. Install the Boreal command

```bash
uv tool install git+https://github.com/aurora33labs/boreal-ai-eyes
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

## 5. Teach the agent to use it

In Claude Code, install the plugin:

```bash
claude plugin marketplace add aurora33labs/boreal-ai-eyes
claude plugin install boreal@boreal
```

Skip the plugin if the user cloned the repo and ran `./install.sh`, which links the same skill: with both, the skill shows up twice.

In any other agent there is no plugin: the instructions live in [skills/boreal/SKILL.md](skills/boreal/SKILL.md). Read it, and offer to add a short note to the agent's own instructions file (for example `AGENTS.md`) saying that for videos it runs `boreal look` and follows that file. Ask before writing it.

## 6. Try it

```bash
boreal look 'https://www.youtube.com/watch?v=jNQXAC9IVRw'
```

This 19-second video has captions, so it is quick. The output goes to `~/boreal-data/<id>/`. Read `index.md` there and tell the user what the video shows.

Then, in Claude Code, tell the user to restart it so the skill loads. After that they can paste a video link and ask about it, or type `/boreal:boreal <link>`. In other agents they can paste a link and ask right away.

## 7. Instagram (optional, guided)

Instagram almost always asks for a signed-in session, so Boreal needs a cookies file. Offer to walk the user through it. The cookies are a login: they must never pass through the conversation.

Rules for you:
- Never ask the user to paste cookies into the chat, and if they offer, say no. Pasted cookies stay in the session history on disk and travel to the API.
- Never open the file: no `cat`, no `Read`, nothing that prints its contents. Only move it, set its permissions and run `boreal doctor`, which lists the sites it covers and never the values.
- `--cookies-from-browser` is the other way: yt-dlp reads the cookies straight from a browser on this computer. Don't recommend it, since it uses that browser's real session (usually the user's main account). If the user prefers it, explain that once and use it after they say yes, ideally pointing it at a browser or profile signed in with the secondary account.

Steps to give the user, in their language:

1. In a separate browser or browser profile, sign in to Instagram with a **secondary account**. Instagram can block accounts that use downloaders, so not their main one.
2. Install the "Get cookies.txt LOCALLY" extension, which exports on their computer without sending anything anywhere. Avoid the old extension named just "Get cookies.txt".
3. On instagram.com, export only that site (not "all cookies"), in Netscape format, to their Downloads folder.
4. Tell you "done" and the file's name.

Then run only this, with the file name they gave:

macOS / Linux:
```bash
mkdir -p ~/.config/boreal
mv ~/Downloads/<file>.txt ~/.config/boreal/cookies.txt
chmod 600 ~/.config/boreal/cookies.txt
boreal doctor
```

Windows (PowerShell):
```powershell
New-Item -ItemType Directory -Force "$HOME\.config\boreal" | Out-Null
Move-Item "$HOME\Downloads\<file>.txt" "$HOME\.config\boreal\cookies.txt"
boreal doctor
```

`boreal doctor` should list Instagram next to the cookies file. Then tell the user:
- Close that browser window or profile, but don't log out of Instagram there: logging out invalidates the cookies.
- When Instagram downloads start failing, the session expired: export again (steps 3 and 4).
- If the file ever leaks, sign in to that account and use "Log out of all devices"; that kills the cookies.

YouTube only needs cookies if it starts blocking the IP ("Sign in to confirm you're not a bot"). The same file can hold both sites.
