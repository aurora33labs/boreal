#!/usr/bin/env bash
# Install Boreal: dependencies, the boreal CLI and the Claude Code skills.
# For a checkout of the repo on macOS or Linux (needs python3). Elsewhere: uv tool install + boreal setup.
#   ./install.sh            install or repair
#   ./install.sh --update   upgrade yt-dlp (do this when YouTube downloads break)
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BIN_DIR="${HOME}/.local/bin"
SKILLS_DIR="${CLAUDE_CONFIG_DIR:-$HOME/.claude}/skills"

say() { printf '\033[1;36m==>\033[0m %s\n' "$*"; }

export PATH="$BIN_DIR:$HOME/.cargo/bin:$PATH"

if [[ "${1:-}" == "--update" ]]; then
  exec python3 "$REPO/bin/boreal" setup --update
fi

# 1. Tools (uv, ffmpeg, deno, yt-dlp, a local Whisper), with this system's package manager
say "Installing what Boreal needs"
python3 "$REPO/bin/boreal" setup --yes

# 2. CLI on PATH
mkdir -p "$BIN_DIR"
chmod +x "$REPO/bin/boreal"
ln -sfn "$REPO/bin/boreal" "$BIN_DIR/boreal"
say "Linked boreal -> $BIN_DIR"
# Old names, and boreal-inbox (now in the private library): remove links that point into this repo
for old in yt-fetch yt-inbox boreal-inbox; do
  if [[ -L "$BIN_DIR/$old" ]]; then
    case "$(readlink "$BIN_DIR/$old")" in "$REPO"/bin/*) rm "$BIN_DIR/$old"; say "Removed old command $old";; esac
  fi
done
case ":$PATH:" in *":$BIN_DIR:"*) ;; *) echo "  Add to your shell profile: export PATH=\"$BIN_DIR:\$PATH\"";; esac

# 3. Skills: the core skills
mkdir -p "$SKILLS_DIR"
for dir in "$REPO"/skills/*/; do
  [[ -f "$dir/SKILL.md" ]] || continue
  name="$(basename "$dir")"
  ln -sfn "${dir%/}" "$SKILLS_DIR/$name"
  say "Linked skill $name -> $SKILLS_DIR/$name"
done
# Drop links to skills that were deleted from this repo (only ours, only broken ones)
for link in "$SKILLS_DIR"/*; do
  [[ -L "$link" && ! -e "$link" ]] || continue
  case "$(readlink "$link")" in "$REPO"/skills/*)
    rm "$link"; say "Removed stale skill link $(basename "$link")";;
  esac
done

say "Check"
python3 "$REPO/bin/boreal" doctor || true
say "Done. Test: boreal look 'https://www.youtube.com/watch?v=jNQXAC9IVRw'"
