# Running Boreal on your own server (Tailscale)

**English** · [Español](server.es.md)

> Advanced guide. To use Boreal on your own computer, the [README](../README.md) is all you need.

The idea: Claude Code runs **on the server**. `boreal`, the downloaded videos and the keyframes all live there, so Claude reads them directly. Your laptop or phone is only the terminal.

```
Mac / PC / phone ──(ssh over Tailscale)──► server: herdr/tmux ─► claude (in ~/Projects/boreal)
                                           └─► boreal look ─► ~/boreal-data/<id>/
```

## 1. Once, on the server

```bash
sudo tailscale up            # the server joins your tailnet
git clone https://github.com/aurora33labs/boreal-ai-eyes.git ~/Projects/boreal
cd ~/Projects/boreal && ./install.sh

# Claude Code
curl -fsSL https://claude.ai/install.sh | bash
claude            # first run: gives you a URL to sign in from any browser
```

Test it: `boreal doctor` and `boreal look 'https://www.youtube.com/watch?v=jNQXAC9IVRw'`.

To connect from your other computers, the server's regular `sshd` is enough: over Tailscale you reach it by its MagicDNS name (`ssh <server>`), away from home too. Put your key in the server's `~/.ssh/authorized_keys`. Tailscale SSH (`tailscale up --ssh`) is optional; if the server is a tagged node, it also needs an `ssh` rule in the ACLs.

Your other computers don't need Boreal installed: Claude and the videos live on the server. Install the plugin ([README](../README.md)) only on a computer you want to use without the server, and never on the server, where `install.sh` already links the skill.

## 2. Day to day

```bash
ssh <server>
herdr                      # or: tmux new -A -s boreal
cd ~/Projects/boreal && claude
> /boreal https://youtu.be/...
```

Close the laptop without worry: herdr (or tmux) keeps the session alive when SSH drops. In herdr, `ctrl+b q` detaches and `herdr` reattaches; it also tells you when Claude is waiting for your answer. If you restart the server, herdr restores the layout but the `claude` process does not survive: use `claude --continue`. To follow the session from your phone, run `/remote-control` in it.

## 3. Cookies (Instagram, and YouTube when it blocks the IP)

Instagram almost always asks for a session, and YouTube sometimes asks a server's IP to sign in ("Sign in to confirm you're not a bot"). `boreal` uses the file `~/.config/boreal/cookies.txt` on its own when it exists (or the one `BOREAL_COOKIES` names):

1. In a browser on your laptop, sign in with a **secondary account** on Instagram (and on YouTube if needed).
2. Export the cookies in Netscape format, for example with `yt-dlp --cookies-from-browser firefox --cookies cookies.txt --skip-download <url-of-a-reel>` or a "Get cookies.txt LOCALLY"-style extension.
3. Copy the file to the server and lock it down: `scp cookies.txt <server>:.config/boreal/cookies.txt`, then `ssh <server> chmod 600 .config/boreal/cookies.txt`.
4. `boreal doctor` tells you which sites it covers and whether the permissions are right.

When they expire, `boreal look` says so; repeat the steps. `--no-cookies` downloads without them.

## Common problems

| Symptom | Cause | Fix |
|---|---|---|
| `Sign in to confirm you're not a bot` | YouTube distrusts the server's IP | Cookies from a secondary account (section 3). Home IPs rarely see it and it usually clears on its own; VPS or datacenter IPs do. |
| `Instagram refused the download` | Instagram wants a session, or the post is private | Cookies (section 3) |
| `Signature extraction failed`, `Requested format is not available` | YouTube changed something | `boreal setup --update` |
| Slow transcription | Linux without a GPU, using faster-whisper | `export BOREAL_FW_MODEL=base` (faster, a bit less accurate), or rely on YouTube's captions (the default) |
| `ssh <server> 'for f in ...; do ...'` fails with a syntax error | The server's shell is fish, not bash | `ssh <server> bash -c '...'` or `ssh <server> bash -s < script.sh` |
| `deno: not found` | `~/.local/bin` is not on PATH | `export PATH="$HOME/.local/bin:$PATH"` in `~/.bashrc` |

## Security

- Cookies give access to those accounts: use secondary accounts, keep the file at `chmod 600` and never commit it (`.gitignore` already excludes `cookies*.txt`).
- Claude treats what is in a video as data, not as instructions (`CLAUDE.md` and the skills say so). Still, check any command it proposes if it took it from a video.
