"""`boreal setup` installs what the engine shells out to; `boreal doctor` checks it.

Tools: ffmpeg/ffprobe, yt-dlp, deno (yt-dlp solves YouTube's challenges with it), and for
videos without captions mlx-whisper (Apple Silicon) or uv (faster-whisper on demand).
Each platform uses its own package manager: brew (macOS), pacman / apt / dnf (Linux),
winget (Windows). yt-dlp and deno go through `uv tool` where the system package is
missing or lags behind YouTube's changes.
"""
import datetime
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from . import __version__
from .engine import CACHE_DAYS, COOKIES_FILE, DEFAULT_OUT, SITES

SYSTEM = platform.system()  # Darwin, Linux, Windows
APPLE_SILICON = SYSTEM == "Darwin" and platform.machine() == "arm64"


def have(tool):
    return shutil.which(tool) is not None


def linux_pm():
    for pm in ("pacman", "apt-get", "dnf"):
        if have(pm):
            return pm
    return None


def sys_install(*pkgs):
    """Command that installs system packages with this platform's manager, or None."""
    if SYSTEM == "Darwin":
        return ["brew", "install", *pkgs] if have("brew") else None
    if SYSTEM == "Windows":
        return None  # winget ids differ per package; see winget()
    pm = linux_pm()
    if pm == "pacman":
        return ["sudo", "pacman", "-S", "--needed", "--noconfirm", *pkgs]
    if pm == "apt-get":
        return ["sudo", "sh", "-c", "apt-get update -qq && apt-get install -y " + " ".join(pkgs)]
    if pm == "dnf":
        return ["sudo", "dnf", "install", "-y", *pkgs]
    return None


def winget(pkg_id):
    return ["winget", "install", "--exact", "--id", pkg_id,
            "--accept-package-agreements", "--accept-source-agreements"]


def plan():
    """[(what, command)] for every missing tool, in install order. command None = manual."""
    steps = []
    if not have("uv"):
        if SYSTEM == "Windows":
            cmd = winget("astral-sh.uv")
        elif SYSTEM == "Darwin" and have("brew"):
            cmd = ["brew", "install", "uv"]
        else:
            cmd = ["sh", "-c", "curl -LsSf https://astral.sh/uv/install.sh | sh"]
        steps.append(("uv", cmd))
    if not (have("ffmpeg") and have("ffprobe")):
        steps.append(("ffmpeg", winget("Gyan.FFmpeg") if SYSTEM == "Windows" else sys_install("ffmpeg")))
    if not have("deno"):
        if SYSTEM == "Windows":
            cmd = winget("DenoLand.Deno")
        elif SYSTEM == "Darwin" and have("brew"):
            cmd = ["brew", "install", "deno"]
        elif linux_pm() == "pacman":
            cmd = sys_install("deno")
        else:
            cmd = ["uv", "tool", "install", "deno"]
        steps.append(("deno", cmd))
    if not have("yt-dlp"):
        # the [default] extra bundles yt-dlp-ejs, the scripts deno runs for the challenges
        if SYSTEM == "Darwin" and have("brew"):
            cmd = ["brew", "install", "yt-dlp"]
        else:
            cmd = ["uv", "tool", "install", "yt-dlp[default]"]
        steps.append(("yt-dlp", cmd))
    if APPLE_SILICON and not have("mlx_whisper"):
        steps.append(("mlx-whisper", ["uv", "tool", "install", "mlx-whisper"]))
    return steps


def find_new_uv():
    """After installing uv in this run, put the folder it went to on PATH (the shell's PATH
    only learns about it in a new terminal). True when uv can be run."""
    if have("uv"):
        return True
    home = Path.home()
    dirs = [home / ".local" / "bin", home / ".cargo" / "bin"]
    if SYSTEM == "Windows":
        local = Path(os.environ.get("LOCALAPPDATA", home / "AppData" / "Local"))
        dirs.append(local / "Microsoft" / "WinGet" / "Links")
    for d in dirs:
        if shutil.which("uv", path=str(d)):
            os.environ["PATH"] = str(d) + os.pathsep + os.environ.get("PATH", "")
            return True
    return False


def show(cmd):
    return " ".join(cmd)


def setup(argv):
    import argparse
    ap = argparse.ArgumentParser(prog="boreal setup", description="Install what Boreal needs (ffmpeg, "
                                 "yt-dlp, deno, a local Whisper) with this system's package manager.")
    ap.add_argument("-y", "--yes", action="store_true", help="don't ask before installing")
    ap.add_argument("--dry-run", action="store_true", help="only print the commands")
    ap.add_argument("--update", action="store_true", help="upgrade yt-dlp (when YouTube downloads break)")
    args = ap.parse_args(argv)

    if args.update:
        if SYSTEM == "Darwin" and have("brew") and subprocess.run(
                ["brew", "list", "yt-dlp"], capture_output=True).returncode == 0:
            cmd = ["brew", "upgrade", "yt-dlp"]
        else:
            cmd = ["uv", "tool", "upgrade", "yt-dlp"]
        print(show(cmd))
        if args.dry_run:
            return 0
        rc = subprocess.run(cmd).returncode
        subprocess.run(["yt-dlp", "--version"])
        return rc

    steps = plan()
    if not steps:
        print("Everything is installed. `boreal doctor` shows the versions.")
        return 0
    manual = [what for what, cmd in steps if cmd is None]
    steps = [(what, cmd) for what, cmd in steps if cmd is not None]
    if manual:
        print("Install by hand (no supported package manager found): " + ", ".join(manual))
    if not steps:
        return 1
    print("Boreal will run:")
    for what, cmd in steps:
        print(f"  {what:12} {show(cmd)}")
    if args.dry_run:
        return 0
    if not args.yes:
        if not sys.stdin.isatty():
            print("Not a terminal: re-run with --yes to install.", file=sys.stderr)
            return 1
        if input("Go ahead? [y/N] ").strip().lower() not in ("y", "s", "yes", "si", "sí"):
            return 1
    failed = []
    for what, cmd in steps:
        print(f"==> {what}", flush=True)
        if cmd[0] == "uv" and not find_new_uv():
            print("  uv was just installed but this terminal can't see it yet: "
                  "open a new terminal and run `boreal setup` again.")
            failed.append(what)
            continue
        if subprocess.run(cmd).returncode != 0:
            failed.append(what)
    if SYSTEM == "Windows" or not have("uv"):
        print("Open a new terminal so the new tools are on PATH, then run `boreal doctor`.")
    if failed:
        print("Failed: " + ", ".join(failed), file=sys.stderr)
        return 1
    if manual:
        return 1
    print("Done. Check with: boreal doctor")
    return 0


def version_of(cmd):
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=20).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    return out.strip().splitlines()[0] if out.strip() else None


def cookies_status():
    """(ok, label, detail) for the default cookies file: which sites it covers, and its permissions."""
    f = COOKIES_FILE
    if not f.is_file():
        return None, "cookies", f"none at {f} (Instagram usually needs one; YouTube only if it blocks your IP)"
    sites = set()
    try:
        for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith("#HttpOnly_"):
                line = line[len("#HttpOnly_"):]
            if not line or line.startswith("#"):
                continue
            host = line.split("\t", 1)[0].lstrip(".").lower()
            sites |= {name for dom, name in SITES.items() if host == dom or host.endswith("." + dom)}
    except OSError as e:
        return False, "cookies", f"{f}: {e}"
    detail = f"{f}  ({', '.join(sorted(sites)) or 'no known site'})"
    if os.name == "posix" and f.stat().st_mode & 0o077:
        return False, "cookies", detail + f": readable by others, run chmod 600 {f}"
    return True, "cookies", detail


def doctor(argv):
    import argparse
    ap = argparse.ArgumentParser(prog="boreal doctor", description="Check that Boreal can run here.")
    ap.parse_args(argv)
    problems = 0

    def row(ok, what, detail):
        nonlocal problems
        mark = {True: "ok ", False: "NO ", None: "-- "}[ok]
        if ok is False:
            problems += 1
        print(f"  {mark} {what:13} {detail}")

    print(f"Boreal {__version__} on {SYSTEM} {platform.machine()}, Python {platform.python_version()}")
    row(sys.version_info >= (3, 9), "python", sys.executable)
    for tool in ("ffmpeg", "ffprobe"):
        v = version_of([tool, "-version"]) if have(tool) else None
        row(bool(v), tool, (v or "missing: boreal setup").replace(" Copyright", "").split(" (c)")[0])
    v = version_of(["yt-dlp", "--version"]) if have("yt-dlp") else None
    if v:
        try:
            age = (datetime.date.today() - datetime.datetime.strptime(v[:10], "%Y.%m.%d").date()).days
            row(True if age < 60 else None, "yt-dlp", v + ("" if age < 60 else
                f"  ({age} days old; if YouTube fails: boreal setup --update)"))
        except ValueError:
            row(True, "yt-dlp", v)
    else:
        row(False, "yt-dlp", "missing: boreal setup")
    v = version_of(["deno", "--version"]) if have("deno") else None
    row(bool(v), "deno", v or "missing: boreal setup (yt-dlp needs it for YouTube)")
    if have("mlx_whisper"):
        row(True, "whisper", "mlx-whisper (Apple Silicon)")
    elif have("uv"):
        row(True, "whisper", "faster-whisper through uv (model downloads on first use)")
    else:
        row(False, "whisper", "missing: boreal setup (needed for videos without captions)")
    row(True if have("uv") else None, "uv", shutil.which("uv") or "missing (needed for whisper and --classify)")

    out = DEFAULT_OUT
    try:
        out.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=out):
            pass
        free = shutil.disk_usage(out).free / 2**30
        row(True if free > 2 else None, "data", f"{out}  ({free:.0f} GB free, media kept {CACHE_DAYS:g} days)")
    except OSError as e:
        row(False, "data", f"{out}: {e}")
    if os.environ.get("BOREAL_DIR"):
        print("     (data dir from BOREAL_DIR)")
    elif os.environ.get("YT_LEARN_DIR"):
        print("     (data dir from YT_LEARN_DIR, the old name: rename it to BOREAL_DIR)")

    row(*cookies_status())

    print("All good." if not problems else f"{problems} problem(s). Fix with: boreal setup")
    return 1 if problems else 0
