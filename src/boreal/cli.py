"""boreal: Claude's eyes for videos.

  boreal look URL|FILE [flags]   watch a video (same as: boreal ver)
  boreal ver  URL|FILE [flags]   ver un video (igual que: boreal look)
  boreal setup [--yes]           install ffmpeg, yt-dlp, deno and a local Whisper
  boreal setup --update          upgrade yt-dlp when YouTube downloads break
  boreal doctor                  check that everything is in place
  boreal --version

`boreal look -h` lists every flag.
"""
import sys

from . import __version__



def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in ("-h", "--help", "help"):
        print(__doc__.strip())
        return 0
    cmd, rest = args[0], args[1:]
    if cmd in ("--version", "-V", "version"):
        print(f"boreal {__version__}")
        return 0
    if cmd in ("look", "ver"):
        from .engine import cli_main
        return cli_main(rest, prog=f"boreal {cmd}")
    if cmd == "setup":
        from .deps import setup
        return setup(rest)
    if cmd == "doctor":
        from .deps import doctor
        return doctor(rest)
    print(f"boreal: unknown command '{cmd}'. Try: boreal look URL  (or: boreal ver URL)", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
