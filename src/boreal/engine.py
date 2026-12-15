#!/usr/bin/env python3
"""The engine behind `boreal look`: turn a YouTube video (or any yt-dlp
URL, or a local video file) into material Claude can study.

Output (in $BOREAL_DIR/<video_id>/, default ~/boreal-data/<video_id>/):
  index.md        title, channel, chapters, description, what was produced
  transcript.md   timestamped transcript, grouped into ~30 s paragraphs
  frames.md       keyframe index: timestamp + what is said around it
  frames/*.jpg    keyframes (scene changes + one every --interval seconds)
  activity.md     second-by-second map of motion, voice/music/silence, audio peaks and
                  on-screen cues, with the hot zones worth a closer look
  focus.md        dense frames + contact sheets of hot zones (frames/focus_*/)
  burst.md        single frames at full resolution for fine detail (--burst, frames/burst_*/)
  meta.json       trimmed metadata
  media/          cached video/audio, deleted after BOREAL_CACHE_DAYS (15) without use

Dependencies: yt-dlp (+ deno), ffmpeg/ffprobe, and for videos without
subtitles either mlx_whisper (Apple Silicon) or uv (faster-whisper on Linux).
Stdlib only; works on Python 3.9+.
"""
import argparse
import hashlib
import html
import json
import math
import os
import re
import shlex
import shutil
import statistics
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

HERE = Path(__file__).resolve().parent
def env(name, default=None):
    """BOREAL_<name>, or the old YT_LEARN_<name> that earlier installs set."""
    return os.environ.get(f"BOREAL_{name}") or os.environ.get(f"YT_LEARN_{name}") or default


def _default_out():
    if env("DIR"):
        return Path(env("DIR")).expanduser()
    new, old = Path.home() / "boreal-data", Path.home() / "yt-learn-data"
    return old if old.is_dir() and not new.exists() else new  # keep using an existing old dir


DEFAULT_OUT = _default_out()
MLX_MODEL = env("MLX_MODEL", "mlx-community/whisper-large-v3-turbo")
FW_MODEL = env("FW_MODEL", "small")
CACHE_DAYS = float(env("CACHE_DAYS", "15"))
# A cookies.txt (Netscape format) used for every download when present: Instagram usually
# needs a login, and YouTube sometimes asks a server's IP to sign in. yt-dlp only sends each
# site its own cookies, so one file can hold several sites.
COOKIES_FILE = Path(env("COOKIES") or Path.home() / ".config" / "boreal" / "cookies.txt").expanduser()

SITES = {"youtube.com": "YouTube", "youtu.be": "YouTube", "instagram.com": "Instagram",
         "tiktok.com": "TikTok", "x.com": "X", "twitter.com": "X", "vimeo.com": "Vimeo",
         "pinterest.com": "Pinterest", "pin.it": "Pinterest"}


def site_of(url):
    """'Instagram' for an instagram.com link, the host for unknown sites, None for a local file."""
    if "://" not in (url or ""):
        return None
    host = (urlparse(url).hostname or "").lower()
    for dom, name in SITES.items():
        if host == dom or host.endswith("." + dom):
            return name
    return host or None

# Phrases where the speaker points at the screen: the frames there matter.
CUE_RE = re.compile(
    r"\b(as (?:you|we) can see|you can see|take a look|look (?:at|how)|right here|over here|"
    r"this (?:code|line|function|file|button|panel|setting|menu|option|screen|part|layer|node)|"
    r"click(?:ing)?(?: on)?|on (?:the|my|your) screen|in this example|for example|"
    r"watch (?:this|these|how|the)|see (?:the|how|these|this)|notice|here(?:'s| is| we have| we've got)|"
    r"por ejemplo|observa(?:n)?|veamos|"
    r"como (?:pueden|puedes|ven|ves) (?:ver)?|aqu[ií] (?:ves|ven|tenemos|est[aá])|f[ií]ja(?:te|nse)|"
    r"mira(?:d|n)? (?:esto|aqu[ií])|este (?:c[oó]digo|bot[oó]n|panel|men[uú]|nodo)|"
    r"en (?:la )?pantalla|(?:hago|haz|dale|damos) clic)\b", re.I)

# Words of someone doing something in a program: the steps a skill needs.
TEACH_RE = re.compile(
    r"\b(key ?frames?|layers?|effects? controls?|opacity|position|scale|rotation|anchor point|masks?|"
    r"eas(?:e|ing)(?: in| out)?|graph editor|range selector|blend(?:ing)? mode|pre-?comp\w*|null(?: object)?|"
    r"expressions?|presets?|timeline|composition|adjustment layer|shape layers?|solid layer|stroke|fill|"
    r"drop shadow|blur radius|radius|stagger|offset|"
    r"click(?:ing)?|right[- ]click|select|go to|drag|set (?:it|the|position|opacity|\w+) to|"
    r"add (?:a|an|the|your|some)|create (?:a|an|the)|duplicate|enable|disable|toggle|"
    r"after effects|premiere|photoshop|illustrator|figma|blender|davinci|cinema 4d|"
    r"fotogramas? clave|capas?|opacidad|posici[oó]n|escala|m[aá]scaras?|suavizado|"
    r"l[ií]nea de tiempo|composici[oó]n|selecciona|arrastra|agrega|crea (?:un|una)|duplica)\b", re.I)
# Somebody selling something: a course, a pack, the channel.
PROMO_RE = re.compile(
    r"\b(link in (?:the )?(?:bio|description)|first link|subscribe|thumbs up|mentorship|one-on-one|1-1|"
    r"apply (?:to|now)|patreon|sponsor\w*|use code|discount|my course|my pack|"
    r"suscr[ií]bete|enlace en la descripci[oó]n|mi curso|patrocin\w*)\b", re.I)
# Auto captions mark a new voice with >> and inserts with [music]: clips, news, montage.
MONTAGE_RE = re.compile(r">>|\[(?:music|m[uú]sica|applause|aplausos|laughter|risas)\]", re.I)

# What Whisper writes when there is only music: not speech.
HALLUCINATIONS = {"you", "thank you", "thanks for watching", "thank you for watching", "bye",
                  "music", "subtitles by the amara.org community",
                  "subtítulos realizados por la comunidad de amara.org", "gracias", "gracias por ver"}


def log(msg):
    print(f"[boreal] {msg}", file=sys.stderr, flush=True)


def run(cmd, capture=False, check=True):
    res = subprocess.run(cmd, text=True, capture_output=capture)
    if check and res.returncode != 0:
        err = (res.stderr or "").strip().splitlines()[-15:] if capture else []
        raise RuntimeError(f"command failed ({res.returncode}): {' '.join(cmd[:3])} ...\n" + "\n".join(err))
    return res


def fmt_ts(sec):
    sec = int(sec)
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def parse_clock(s):
    """'90', '1:30', '01:02:03', '4.5' -> seconds."""
    parts = [float(p) for p in s.strip().split(":")]
    sec = 0.0
    for p in parts:
        sec = sec * 60 + p
    return sec


def parse_ranges(spec):
    out = []
    for chunk in spec.split(","):
        a, sep, b = chunk.strip().partition("-")
        if not sep:
            raise SystemExit(f"bad --focus range {chunk!r}: use start-end, e.g. 1:20-1:35")
        start, end = parse_clock(a), parse_clock(b)
        if end <= start:
            raise SystemExit(f"bad --focus range {chunk!r}: end must be after start")
        out.append((start, end))
    return out


# ---------------------------------------------------------------- media cache

def media_dir(outdir):
    return outdir / "media"


def gc_media(base, keep_id):
    """Delete cached media not used for CACHE_DAYS. Each run on a video touches
    its stamp, so a video in use keeps getting more time."""
    if not base.exists():
        return
    cutoff = time.time() - CACHE_DAYS * 86400
    removed = 0
    for m in base.glob("*/media"):
        if m.parent.name == keep_id:
            continue
        stamp = m / ".last_used"
        last = (stamp if stamp.exists() else m).stat().st_mtime
        if last < cutoff:
            shutil.rmtree(m, ignore_errors=True)
            removed += 1
    if removed:
        log(f"cache: deleted media of {removed} video(s) unused for {CACHE_DAYS:g} days")


def cached(outdir, stem):
    return next(iter(sorted(media_dir(outdir).glob(stem + ".*"))), None)


def ytdlp_base(args):
    cmd = ["yt-dlp", "--no-playlist", "--no-warnings", "--quiet"]
    if args.cookies_from_browser:
        cmd += ["--cookies-from-browser", args.cookies_from_browser]
    if args.cookies:
        cmd += ["--cookies", args.cookies]
    elif not args.cookies_from_browser and not args.no_cookies and COOKIES_FILE.is_file():
        cmd += ["--cookies", str(COOKIES_FILE)]
    extra = os.environ.get("YT_DLP_ARGS")
    if extra:
        cmd += extra.split()
    return cmd


# ---------------------------------------------------------------- metadata

VIDEO_ID_RE = re.compile(r"(?:v=|youtu\.be/|shorts/|live/|embed/)([A-Za-z0-9_-]{11})")


def is_local(args):
    return getattr(args, "local", None) is not None


def has_audio(path):
    res = run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=index",
               "-of", "csv=p=0", str(path)], capture=True, check=False)
    return bool(res.stdout.strip())


def local_meta(path):
    """Metadata of a local video. The id is the file name plus a hash of its path, size and mtime:
    a new render of the same file gets its own folder, so before and after can be compared."""
    st = path.stat()
    digest = hashlib.sha1(f"{path}|{st.st_size}|{st.st_mtime_ns}".encode()).hexdigest()[:8]
    slug = re.sub(r"[^A-Za-z0-9_-]+", "-", path.stem).strip("-")[:40] or "video"
    res = run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
              capture=True, check=False)
    try:
        duration = float(res.stdout.strip())
    except ValueError:
        raise RuntimeError(f"not a video ffprobe can read: {path}")
    return {"id": f"local-{slug}-{digest}", "title": path.name, "uploader": "local file",
            "duration": duration, "webpage_url": str(path),
            "upload_date": time.strftime("%Y%m%d", time.localtime(st.st_mtime))}


def fetch_meta(args):
    """yt-dlp metadata, cached in _work/info.json: later runs on the same video (--focus,
    --segments, --zoom) do not ask YouTube again, which keeps requests low. --force refetches."""
    if is_local(args):
        return local_meta(args.local)
    m = VIDEO_ID_RE.search(args.url)
    cache = args.out / m.group(1) / "_work" / "info.json" if m else None
    if cache and cache.exists() and not args.force:
        return json.loads(cache.read_text())
    res = run(ytdlp_base(args) + ["-J", "--skip-download", args.url], capture=True)
    info = json.loads(res.stdout)
    if cache:
        keep = {k: info.get(k) for k in ("id", "title", "channel", "uploader", "upload_date", "duration",
                                          "webpage_url", "description", "chapters", "language", "tags",
                                          "view_count", "subtitles", "automatic_captions", "width", "height")}
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(keep, ensure_ascii=False))
    return info


def trim_meta(info):
    keys = ["id", "title", "channel", "uploader", "upload_date", "duration",
            "webpage_url", "description", "chapters", "language", "tags", "view_count"]
    return {k: info.get(k) for k in keys if info.get(k) is not None}


# ---------------------------------------------------------------- subtitles

def pick_subtitle(info, langs):
    """Return (lang_key, is_auto) or None. Manual subs in preferred langs win;
    then the auto-caption in the video's original language; then any
    preferred auto-caption (machine-translated)."""
    manual = info.get("subtitles") or {}
    auto = info.get("automatic_captions") or {}
    manual = {k: v for k, v in manual.items() if k != "live_chat"}

    def match(pool, lang):
        for key in pool:
            if key == lang or key.startswith(lang + "-"):
                return key
        return None

    for lang in langs:
        key = match(manual, lang)
        if key:
            return key, False
    # Auto-dubbed videos carry one "-orig" track per dub; the spoken one matches the video language
    vlang = info.get("language")
    orig = [k for k in auto if k.endswith("-orig")]
    if vlang and len(orig) > 1:
        base = vlang.split("-")[0]
        spoken = [k for k in orig if k.split("-")[0] == base]
        orig = spoken or orig
    if orig:
        return orig[0], True
    if vlang and vlang in auto:
        return vlang, True
    for lang in langs:
        key = match(auto, lang)
        if key:
            return key, True
    if manual:
        return next(iter(manual)), False
    return None


def download_subs(args, info, workdir):
    choice = pick_subtitle(info, args.langs)
    if not choice:
        return None, None
    key, is_auto = choice
    flag = "--write-auto-subs" if is_auto else "--write-subs"
    run(ytdlp_base(args) + ["--skip-download", flag, "--sub-langs", key, "--sub-format", "vtt/best",
                            "--convert-subs", "vtt", "-o", str(workdir / "subs"), args.url], capture=True)
    files = sorted(workdir.glob("subs*.vtt"))
    if not files:
        return None, None
    return files[0], f"{'auto' if is_auto else 'manual'} captions ({key})"


TS_RE = re.compile(r"(\d+):(\d{2}):(\d{2})[.,](\d{3})|(\d{2}):(\d{2})[.,](\d{3})")


def parse_ts(s):
    m = TS_RE.search(s)
    if not m:
        return None
    if m.group(1):
        return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3)) + int(m.group(4)) / 1000
    return int(m.group(5)) * 60 + int(m.group(6)) + int(m.group(7)) / 1000


def parse_vtt(path):
    """Return [(start_seconds, text)] with YouTube's rolling duplicates removed."""
    lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    out, recent = [], []
    i = 0
    while i < len(lines):
        line = lines[i]
        if "-->" in line:
            start = parse_ts(line.split("-->")[0])
            i += 1
            while i < len(lines) and lines[i].strip():
                text = re.sub(r"<[^>]+>", "", lines[i])
                text = html.unescape(text).replace("​", "").strip()
                text = re.sub(r"\s+", " ", text)
                if text and text not in recent:
                    out.append((start or 0.0, text))
                    recent = (recent + [text])[-3:]
                i += 1
        i += 1
    return out


def group_paragraphs(entries, every=30.0):
    paras, cur, cur_t = [], [], None
    for t, text in entries:
        if cur_t is None:
            cur_t = t
        if t - cur_t >= every and cur:
            paras.append((cur_t, " ".join(cur)))
            cur, cur_t = [], t
        cur.append(text)
    if cur:
        paras.append((cur_t, " ".join(cur)))
    return paras


# ---------------------------------------------------------------- whisper

def get_audio(args, outdir):
    audio = cached(outdir, "audio")
    if audio:
        return audio
    if is_local(args):
        if not has_audio(args.local):
            raise RuntimeError("the file has no audio track")
        log("extracting audio")
        media_dir(outdir).mkdir(exist_ok=True)
        run(["ffmpeg", "-hide_banner", "-nostdin", "-y", "-i", str(args.local), "-vn", "-ac", "1",
             "-ar", "16000", "-c:a", "libopus", "-b:a", "32k", str(media_dir(outdir) / "audio.ogg")],
            capture=True)
        return media_dir(outdir) / "audio.ogg"
    log("downloading audio")
    media_dir(outdir).mkdir(exist_ok=True)
    run(ytdlp_base(args) + ["-f", "ba[acodec^=opus]/ba/b", "-o", str(media_dir(outdir) / "audio.%(ext)s"),
                            args.url], capture=True)
    audio = cached(outdir, "audio")
    if not audio:
        raise RuntimeError("audio download produced no file")
    return audio


def is_no_speech(entries, duration):
    """True when a Whisper transcript is only music: empty, a known hallucination,
    or far too few words for the length of the video."""
    text = " ".join(t for _, t in entries)
    norm = re.sub(r"[^\w\s.']", "", text.lower()).strip(" .")
    words = len(text.split())
    if words == 0 or norm in HALLUCINATIONS:
        return True
    return duration > 0 and words / (duration / 60) < 12


def transcribe_audio(args, outdir, workdir):
    audio = get_audio(args, outdir)
    vtt = workdir / "whisper.vtt"
    if shutil.which("mlx_whisper"):
        log(f"transcribing with mlx_whisper ({MLX_MODEL})")
        run(["mlx_whisper", str(audio), "--model", MLX_MODEL, "--output-format", "vtt",
             "--output-dir", str(workdir), "--output-name", "whisper"], capture=True)
        source = f"whisper local (mlx, {MLX_MODEL})"
    elif shutil.which("uv"):
        log(f"transcribing with faster-whisper ({FW_MODEL}); first run downloads the model")
        run(["uv", "run", "--quiet", "--with", "faster-whisper", "python",
             str(HERE / "transcribe_fw.py"), str(audio), str(vtt), FW_MODEL], capture=True)
        source = f"whisper local (faster-whisper, {FW_MODEL})"
    else:
        raise RuntimeError("no transcription backend: install mlx-whisper (macOS) or uv (Linux)")
    return vtt, source


# ---------------------------------------------------------------- frames

def get_video(args, outdir):
    if is_local(args):
        return args.local  # read in place, never copied
    video = cached(outdir, "video")
    if video:
        return video
    log("downloading video")
    media_dir(outdir).mkdir(exist_ok=True)
    h = args.height
    # AV1, then VP9: same quality as H.264 at about half the size
    fmt = (f"bv*[height<={h}][vcodec^=av01]/bv*[height<={h}][vcodec^=vp]/bv*[height<={h}][ext=mp4]"
           f"/bv*[height<={h}]/b[height<={h}]/w")
    run(ytdlp_base(args) + ["-f", fmt, "-o", str(media_dir(outdir) / "video.%(ext)s"), args.url], capture=True)
    video = cached(outdir, "video")
    if not video:
        raise RuntimeError("video download produced no file")
    return video


def extract_frames(args, video, frames_dir):
    tmp = frames_dir / "_raw"
    tmp.mkdir(parents=True, exist_ok=True)
    expr = (f"eq(n\\,0)+gt(scene\\,{args.scene})"
            f"+gte(t-prev_selected_t\\,{args.interval})")
    vf = f"select='{expr}',showinfo,scale={args.width}:-2"
    res = subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-i", str(video), "-vf", vf,
                          "-fps_mode", "vfr", "-q:v", "4", str(tmp / "raw_%05d.jpg")],
                         text=True, capture_output=True)
    if res.returncode != 0:
        raise RuntimeError("ffmpeg failed:\n" + "\n".join(res.stderr.splitlines()[-10:]))
    times = [float(m.group(1)) for m in re.finditer(r"Parsed_showinfo.*?pts_time:\s*([\d.]+)", res.stderr)]
    raws = sorted(tmp.glob("raw_*.jpg"))
    pairs = list(zip(times, raws))

    # drop frames closer than min_gap to the previous kept one (scene-cut bursts)
    kept = []
    for t, p in pairs:
        if not kept or t - kept[-1][0] >= args.min_gap:
            kept.append((t, p))
    # cap: even subsample, always keeping first and last
    if len(kept) > args.max_frames:
        n = args.max_frames
        idx = sorted({round(i * (len(kept) - 1) / (n - 1)) for i in range(n)})
        kept = [kept[i] for i in idx]

    # a cut often lands mid-fade: try a little later, when the shot has settled; drop it if still empty
    settled = []
    for t, p in kept:
        for later in (1.0, 2.0):
            if not is_blank(p):
                break
            run(["ffmpeg", "-hide_banner", "-nostdin", "-y", "-ss", f"{t + later:.3f}", "-i", str(video),
                 "-frames:v", "1", "-vf", f"scale={args.width}:-2", "-q:v", "4", str(p)], capture=True, check=False)
            if not is_blank(p):
                t += later
        if is_blank(p):
            log(f"dropped an empty keyframe at {fmt_ts(t)} (fade or blank card)")
            continue
        settled.append((t, p))
    kept = settled

    final = []
    for i, (t, p) in enumerate(kept, 1):
        name = f"f{i:03d}_{fmt_ts(t).replace(':', 'm', 1).replace(':', 'm')}s.jpg"
        dest = frames_dir / name
        p.rename(dest)
        final.append((t, dest))
    shutil.rmtree(tmp, ignore_errors=True)
    return final


def is_blank(image):
    """A frame with no content: every pixel within 24 luminance levels (fade, empty card).
    Darkest-to-brightest, not percentiles: a white slide with one small word is not blank."""
    res = subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-i", str(image), "-vf", "signalstats,metadata=print",
                          "-f", "null", "-"], text=True, capture_output=True)
    lo, hi = re.search(r"YMIN=([\d.]+)", res.stderr), re.search(r"YMAX=([\d.]+)", res.stderr)
    return bool(lo and hi) and float(hi.group(1)) - float(lo.group(1)) < 24


def nearby_text(entries, t, before=3.0, after=12.0, limit=220):
    txt = " ".join(x for s, x in entries if t - before <= s <= t + after)
    return (txt[:limit] + "…") if len(txt) > limit else txt


def video_size(video):
    res = run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
               "-of", "csv=p=0", str(video)], capture=True)
    w, h = res.stdout.strip().split(",")[:2]
    return int(w), int(h)


# ---------------------------------------------------------------- activity map

def visual_activity(video, duration):
    """Per second: (mean, max) % of pixels that change between frames sampled at 5 fps.
    Calibrated: talking head 0.5-4, small animation on a still frame 1-3,
    full animation 10-60, a cut is one second at 20+."""
    # gray is limited range: an unchanged pixel diffs to 16, so 26 means a change of 10+
    res = subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-i", str(video), "-an", "-vf",
                          "fps=5,scale=160:-2,format=gray,tblend=all_mode=difference,"
                          "blackframe=amount=0:threshold=26", "-f", "null", "-"],
                         text=True, capture_output=True)
    if res.returncode != 0:
        raise RuntimeError("ffmpeg failed:\n" + "\n".join(res.stderr.splitlines()[-10:]))
    n = int(math.ceil(duration)) or 1
    buckets = [[] for _ in range(n)]
    for m in re.finditer(r"Parsed_blackframe.*?pblack:(\d+).*?\bt:([\d.]+)", res.stderr):
        buckets[min(int(float(m.group(2))), n - 1)].append(100 - int(m.group(1)))
    return [(sum(b) / len(b), max(b)) if b else (0.0, 0.0) for b in buckets]


def audio_activity(audio, duration):
    """Per second: (momentary loudness LUFS or None, silent?)."""
    res = subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-i", str(audio), "-vn", "-af",
                          "silencedetect=n=-45dB:d=0.4,ebur128", "-f", "null", "-"],
                         text=True, capture_output=True)
    if res.returncode != 0:
        raise RuntimeError("ffmpeg failed:\n" + "\n".join(res.stderr.splitlines()[-10:]))
    n = int(math.ceil(duration)) or 1
    loud = [None] * n
    silent = [False] * n
    start = None
    for line in res.stderr.splitlines():
        m = re.search(r"\bt:\s*([\d.]+)\s+TARGET.*?\bM:\s*(-?[\d.]+|-inf)", line)
        if m:
            i = min(int(float(m.group(1))), n - 1)
            val = -120.0 if m.group(2) == "-inf" else float(m.group(2))
            loud[i] = val if loud[i] is None else max(loud[i], val)
            continue
        m = re.search(r"silence_start:\s*(-?[\d.]+)", line)
        if m:
            start = max(0.0, float(m.group(1)))
            continue
        m = re.search(r"silence_end:\s*([\d.]+)", line)
        if m and start is not None:
            for i in range(int(start), min(int(math.ceil(float(m.group(1)))), n)):
                silent[i] = True
            start = None
    if start is not None:
        for i in range(int(start), n):
            silent[i] = True
    return loud, silent


def speech_seconds(entries, duration):
    n = int(math.ceil(duration)) or 1
    voiced = [False] * n
    for k, (t, _) in enumerate(entries):
        end = min(entries[k + 1][0] if k + 1 < len(entries) else t + 6, t + 7)
        for i in range(int(t), min(int(math.ceil(end)), n)):
            voiced[i] = True
    return voiced


def find_cues(entries):
    """[(second, phrase)] where the transcript points at the screen."""
    out = []
    for t, text in entries:
        for m in CUE_RE.finditer(text):
            out.append((int(t), m.group(0).lower()))
    return out


def speech_roles(entries, duration):
    """What the narration is doing around each second, from the transcript alone:
    teach = program steps said nearby (count in ±6 s), montage = other voices or music
    inserts (3+ in ±10 s: news clips, b-roll), promo = selling a course, pack or the channel."""
    n = int(math.ceil(duration)) or 1
    terms = [[] for _ in range(n)]
    marks = [0] * n
    promo_at = [False] * n
    for t, text in entries:
        i = min(int(t), n - 1)
        terms[i] += [m.group(0).lower() for m in TEACH_RE.finditer(text)]
        marks[i] += len(MONTAGE_RE.findall(text))
        promo_at[i] = promo_at[i] or bool(PROMO_RE.search(text))
    win = lambda arr, i, r: arr[max(0, i - r):i + r + 1]
    teach = [sum(len(x) for x in win(terms, i, 6)) for i in range(n)]
    montage = [sum(win(marks, i, 10)) >= 3 for i in range(n)]
    promo = [any(win(promo_at, i, 8)) for i in range(n)]
    return {"teach": teach, "terms": terms, "montage": montage, "promo": promo}


TEACH_MIN = 3  # program words within ±6 s that make a quiet screen recording worth a look
MOVING, STRONG = 1.0, 8.0  # % of pixels changing per frame, see visual_activity


def hot_zones(vis, voiced, peaks, cues, duration, roles=None, max_len=20, segments=()):
    """Merge seconds worth a closer look into zones, best first. Without voice any
    motion is content; with voice only strong motion counts (a talking head moves
    too). A lone strong second is a cut, already covered by the keyframes.
    Pixels cannot tell a lesson from b-roll, so the narration weighs in: program steps
    said nearby make a quiet screen recording hot, and stretches of other voices,
    music inserts or self-promotion sink to the bottom however much they move."""
    means = [m for m, _ in vis]
    n = len(means)
    roles = roles or {"teach": [0] * n, "terms": [[] for _ in range(n)], "montage": [False] * n, "promo": [False] * n}
    teach = (roles["teach"] + [0] * n)[:n]
    # the demo usually starts right after "for example": keep the next seconds too
    cue_secs = {s + k for s, _ in cues for k in range(6)}
    # handheld or noisy footage moves all the time: judge voiced seconds against the video's own baseline
    talking = [m for m, v in zip(means, voiced) if v]
    strong = max(STRONG, 1.5 * statistics.median(talking)) if talking else STRONG
    hot = [i in cue_secs or m >= strong or (m >= MOVING and not voiced[i]) or (teach[i] >= TEACH_MIN and m >= .3)
           for i, m in enumerate(means)]
    zones, i, n = [], 0, len(hot)
    while i < n:
        if not hot[i]:
            i += 1
            continue
        j = i
        while j + 1 < n and (hot[j + 1] or (j + 2 < n and hot[j + 2])) and j + 1 - i < max_len:
            j += 1
        rng = range(i, j + 1)
        zc = sorted({p for s, p in cues if i <= s <= j})
        if len([k for k in rng if hot[k]]) < 2 and not zc:
            i = j + 1
            continue
        reasons = []
        if any(means[k] >= strong for k in rng):
            reasons.append("mucho movimiento (animación, cambios de pantalla)")
        elif any(means[k] >= MOVING for k in rng):
            reasons.append("movimiento")
        if not any(voiced[k] for k in rng):
            reasons.append("sin voz: lo visual carga el contenido")
        if zc:
            reasons.append("señal en el audio: " + ", ".join(f"«{p}»" for p in zc[:3]))
        zp = [k for k in rng if k in peaks]
        if zp:
            reasons.append("pico de sonido en " + ", ".join(fmt_ts(k) for k in zp[:3]))
        said = []
        for k in rng:
            said += [w for w in roles["terms"][k] if w not in said]
        if len(said) >= 2:
            reasons.insert(0, "pasos en un programa: " + ", ".join(f"«{w}»" for w in said[:4]))
        mf = sum(roles["montage"][k] for k in rng) / len(rng)
        pf = sum(roles["promo"][k] for k in rng) / len(rng)
        if mf > .5:
            reasons.append("montaje o contexto: otras voces y música de fondo")
        if pf > .5:
            reasons.append("promoción (curso, pack, canal)")
        # a cue says where the demo is; raw motion also rewards title cards and logo stings
        score = sum(means[i:j + 1]) / strong + 6 * len(zc) + len(zp) + 1.5 * len(said)
        score *= 1 - .85 * max(mf, pf)
        # what the stretch is (Claude's segments or CLIP's) outranks how much it moves
        kinds = [x["kind"] for k in rng for x in segments if x["start"] <= k < x["end"]]
        if kinds:
            kind = max(set(kinds), key=kinds.count)
            if kind in ("contexto", "promo", "relleno"):
                score *= .15
                reasons.append(f"tramo de {kind}")
            elif kind == "tutorial":
                score *= 1.5
        zones.append({"start": max(0, i - 1), "end": min(duration, j + 2), "score": score, "reasons": reasons})
        i = j + 1
    return sorted(zones, key=lambda z: -z["score"])


def build_activity(args, outdir, entries, duration, no_speech, segments=()):
    video = get_video(args, outdir)
    log("mapping motion and sound")
    vis = visual_activity(video, duration)
    try:
        loud, silent = audio_activity(get_audio(args, outdir), duration)
    except RuntimeError as e:
        log(f"audio analysis skipped: {e}")
        loud, silent = [None] * len(vis), [False] * len(vis)
    voiced = speech_seconds([] if no_speech else entries, duration)
    # a sound peak: momentary loudness jumps 6 dB over the previous 3 s
    peaks = set()
    for i in range(1, len(loud)):
        prev = [x for x in loud[max(0, i - 3):i] if x is not None]
        if loud[i] is not None and prev and loud[i] > -35 and loud[i] - statistics.median(prev) >= 6:
            peaks.add(i)
    cues = find_cues(entries)
    roles = speech_roles([] if no_speech else entries, duration)
    zones = hot_zones(vis, voiced, peaks, cues, duration, roles, segments=segments)

    step = max(1, math.ceil(duration / 90))
    top = max((m for m, _ in vis), default=0) or 1
    rows = []
    for a in range(0, len(vis), step):
        rng = range(a, min(a + step, len(vis)))
        m = max(vis[k][0] for k in rng)
        cut = max(vis[k][1] for k in rng) >= 50
        bar = "█" * round(8 * m / top)
        if any(voiced[k] for k in rng):
            snd = "voz"
        elif all(silent[k] for k in rng):
            snd = "silencio"
        else:
            snd = "música/sonido"
        notes = []
        if cut:
            notes.append("corte")
        if any(k in peaks for k in rng):
            notes.append("pico")
        notes += [f"«{p}»" for s, p in cues if s in rng]
        # what the narration is doing here (see speech_roles)
        if any(roles["promo"][k] for k in rng):
            notes.append("promo")
        elif any(roles["montage"][k] for k in rng):
            notes.append("montaje")
        elif max(roles["teach"][k] for k in rng) >= TEACH_MIN:
            notes.append("pasos")
        rows.append(f"| {fmt_ts(a)} | {bar or '·'} | {snd} | {' '.join(notes)} |")

    zl = []
    for z in sorted(zones[:8], key=lambda z: z["start"]):
        rng = f"{fmt_ts(z['start'])}-{fmt_ts(z['end'])}"
        zl.append(f"- **{rng}**: {'; '.join(z['reasons'])}  \n  `boreal look {shlex.quote(str(args.local or args.url))} --focus {rng}`")
    voice_pct = round(100 * sum(voiced) / max(1, len(voiced)))
    moving_pct = round(100 * sum(m >= MOVING for m, _ in vis) / max(1, len(vis)))
    if moving_pct >= 60:
        overall = (f"\n**Visual throughout: the image moves {moving_pct}% of the time.** Hot zones are only "
                   "the strongest moments; for a skill or detailed answer, --focus each chapter's demo.\n")
    else:
        overall = ""
    text = f"""# Activity map

Motion = % of pixels changing between frames at 5 fps (bar relative to this video's peak).
Hot: any motion ≥ {MOVING:g}% without voice, or ≥ {STRONG:g}% for 2+ s, or an on-screen cue.
Sound: voz (transcript has speech) / música-sonido / silencio. Pico = loudness jump ≥ 6 dB,
often a sound effect marking a transition. «…» = the speaker points at the screen.
From the narration: pasos = program steps said nearby (tutorial), montaje = other voices or
music inserts (news, b-roll, context), promo = selling a course, pack or the channel.
Zones in montaje or promo rank last even when the image moves a lot.
Speech covers {voice_pct}% of the video{' (no speech detected)' if no_speech else ''}.
{overall}
## Hot zones (look closer here)
{chr(10).join(zl) if zl else '_none: motion is low and nobody points at the screen_'}

## Timeline ({step} s per row)
| time | motion | sound | notes |
|---|---|---|---|
{chr(10).join(rows)}
"""
    (outdir / "activity.md").write_text(text, encoding="utf-8")
    log(f"activity map ready: {len(zones)} hot zone(s)")
    return zones


# ---------------------------------------------------------------- zoom (read the UI)

def get_hires_sections(args, outdir, ranges):
    """Only the stretches we need to read, at up to --zoom-height, in a single yt-dlp call
    (one extraction per video, like a viewer seeking). Falls back to the cached video."""
    if is_local(args):  # the file is already at full resolution
        return [(args.local, 0) for _ in ranges]
    want = [(max(0, int(a) - 2), int(math.ceil(b)) + 2) for a, b in ranges]
    path = lambda a, b: next(iter(sorted(media_dir(outdir).glob(f"hires_{a}-{b}.*"))), None)
    missing = [(a, b) for a, b in want if not path(a, b)]
    if missing:
        log(f"downloading {len(missing)} stretch(es) at up to {args.zoom_height}p")
        media_dir(outdir).mkdir(exist_ok=True)
        h = args.zoom_height
        cmd = ytdlp_base(args) + ["-f", f"bv*[height<={h}][vcodec^=av01]/bv*[height<={h}][vcodec^=vp]/bv*[height<={h}]"]
        for a, b in missing:
            cmd += ["--download-sections", f"*{a}-{b}"]
        cmd += ["-o", str(media_dir(outdir) / "hires_%(section_start)s-%(section_end)s.%(ext)s"), args.url]
        res = run(cmd, capture=True, check=False)
        if res.returncode != 0:
            log("stretch download failed; reading from the cached video instead")
    out = []
    for (a, b), (wa, wb) in zip(ranges, want):
        p = path(wa, wb)
        out.append((p, wa) if p else (get_video(args, outdir), 0))
    return out


def gray_frames(video, fps, width, start=None, end=None):
    """Small grayscale frames straight from ffmpeg into Python: (w, h, [bytes per frame])."""
    vw, vh = video_size(video)
    height = max(2, round(width * vh / vw / 2) * 2)
    cmd = ["ffmpeg", "-v", "error", "-nostdin"]
    if start is not None:
        cmd += ["-ss", f"{start:.3f}", "-to", f"{end:.3f}"]
    cmd += ["-i", str(video), "-an", "-vf", f"fps={fps},scale={width}:{height}:flags=area,format=gray",
            "-f", "rawvideo", "-"]
    raw = subprocess.run(cmd, capture_output=True).stdout
    size = width * height
    return width, height, [raw[i:i + size] for i in range(0, len(raw) - size + 1, size)]


def change_boxes(w, h, frames, every, cell=8):
    """Where the screen changes, window by window: in a screen recording that is the cursor,
    the menu that opened and the value being edited. Returns [(frame index, [(x0, y0, x1, y1)])]
    in 0..1 coordinates, up to two separate spots per window. A frame pair where most of the
    screen changes is a cut and does not count."""
    cw, ch = w // cell, h // cell
    out = []
    for end in range(every, len(frames), every):
        hits = [[0] * cw for _ in range(ch)]
        for k in range(end - every + 1, end + 1):
            a, b = frames[k - 1], frames[k]
            grid = [[0] * cw for _ in range(ch)]
            for y in range(ch * cell):
                row = y * w
                gy = grid[y // cell]
                for x in range(cw * cell):
                    if abs(a[row + x] - b[row + x]) > 20:
                        gy[x // cell] += 1
            cells = [(gx, gy) for gy in range(ch) for gx in range(cw) if grid[gy][gx] >= 3]
            if len(cells) > .45 * cw * ch:
                continue  # a cut or a full-screen transition
            for gx, gy in cells:
                hits[gy][gx] += 1
        cells = {(x, y) for y in range(ch) for x in range(cw) if hits[y][x]}
        if not cells:
            continue
        # group changed cells that touch (or nearly: up to a two-cell gap)
        seen, groups = set(), []
        for c in cells:
            if c in seen:
                continue
            stack, group = [c], []
            seen.add(c)
            while stack:
                x, y = stack.pop()
                group.append((x, y))
                for dx in (-2, -1, 0, 1, 2):
                    for dy in (-2, -1, 0, 1, 2):
                        nb = (x + dx, y + dy)
                        if nb in cells and nb not in seen:
                            seen.add(nb)
                            stack.append(nb)
            groups.append(group)
        groups.sort(key=len, reverse=True)
        keep = [g for g in groups[:2] if len(g) >= max(2, .3 * len(groups[0]))]
        boxes = []
        for g in keep:
            xs, ys = [x for x, _ in g], [y for _, y in g]
            boxes.append((min(xs) / cw, min(ys) / ch, (max(xs) + 1) / cw, (max(ys) + 1) / ch))
        out.append((end, boxes))
    return out


def extract_zoom(args, outdir, video, offset, start, end, entries):
    """Read a screen recording: crops of the full-resolution frames around what changes."""
    name = f"zoom_{fmt_ts(start)}-{fmt_ts(end)}".replace(":", "m")
    d = outdir / "frames" / name
    shutil.rmtree(d, ignore_errors=True)
    d.mkdir(parents=True)
    fps, every = 2, 4  # look at changes over 2 s windows
    w, h, frames = gray_frames(video, fps, 192, start - offset, end - offset)
    vw, vh = video_size(video)
    crops, recent = [], []
    for idx, boxes in change_boxes(w, h, frames, every):
        t = start + idx / fps
        for x0, y0, x1, y1 in boxes:
            # pad, and keep enough around the change to know where on screen it is
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            bw, bh = min(1, max(x1 - x0 + .08, .28)), min(1, max(y1 - y0 + .08, .28))
            bx, by = min(max(0, cx - bw / 2), 1 - bw), min(max(0, cy - bh / 2), 1 - bh)
            box = (round(bx * vw) // 2 * 2, round(by * vh) // 2 * 2, round(bw * vw) // 2 * 2, round(bh * vh) // 2 * 2)
            if any(b == box and t - tb < 6 for tb, b in recent):
                continue  # same spot again: the earlier crop already shows it
            recent.append((t, box))
            x, y, cw_, ch_ = box
            dest = d / f"z{len(crops) + 1:03d}_{fmt_ts(t).replace(':', 'm')}s.jpg"
            run(["ffmpeg", "-hide_banner", "-nostdin", "-y", "-ss", f"{t - offset:.3f}", "-i", str(video),
                 "-frames:v", "1", "-vf", f"crop={cw_}:{ch_}:{x}:{y},scale='min(1600,iw)':-2", "-q:v", "3", str(dest)],
                capture=True)
            crops.append({"t": t, "file": dest.name, "box": [round(v, 3) for v in (bx, by, bw, bh)]})
        if len(crops) >= 40:
            break
    return {"start": start, "end": end, "dir": name, "source": f"{vh}p", "crops": crops,
            "said": nearby_text(entries, start, before=1, after=end - start, limit=300) if entries else ""}


def write_zoom_md(outdir, meta, records):
    parts = [f"# Zoom: {meta.get('title')}\n\nCrops of the full-resolution video around what changes on screen "
             "(cursor, menus, values being edited), to read the UI of screen recordings. Each crop "
             "keeps some surroundings; `box` is where it sits in the frame (x, y, width, height as a fraction).\n"]
    for r in sorted(records, key=lambda r: r["start"]):
        parts.append(f"\n## {fmt_ts(r['start'])}-{fmt_ts(r['end'])} ({len(r['crops'])} crops from {r['source']})")
        if r.get("said"):
            parts.append(f"- Said: {r['said']}")
        parts += [f"- `frames/{r['dir']}/{c['file']}` **[{fmt_ts(c['t'])}]** box {c['box']}" for c in r["crops"]]
    (outdir / "zoom.md").write_text("\n".join(parts) + "\n", encoding="utf-8")


# ---------------------------------------------------------------- storyboard

SEGMENT_KINDS = {
    "tutorial": "pasos en un programa (grabación de pantalla)",
    "ejemplo": "una animación o resultado terminado que se muestra",
    "explicacion": "alguien explica: a cámara, diapositivas, tarjetas de texto",
    "contexto": "b-roll, noticias, clips de otros: ambienta, no enseña",
    "promo": "venta de curso, pack, patrocinio o pedir suscripción",
    "relleno": "intro, outro, transiciones",
}


def build_storyboard(args, outdir, video, duration):
    """The whole video at a glance: about 100 small frames, 20 per sheet (5x4), so Claude
    can tell b-roll from a screen recording before deciding where to look closely."""
    d = outdir / "storyboard"
    shutil.rmtree(d, ignore_errors=True)
    d.mkdir(parents=True)
    every = max(2, math.ceil(duration / 100))
    w, h = video_size(video)
    cell = 320 if w >= h else 180
    single = d / "frames"
    single.mkdir()
    # single frames first (the shot classifier reads them), then the labelled 5x4 sheets.
    # Frame k must be the one at k*every s: the labels and the CLIP segments assume it
    # (fps=1/N returned the frame at (k+1)*N, one interval late).
    run(["ffmpeg", "-hide_banner", "-nostdin", "-y", "-i", str(video), "-an", "-vf",
         f"select='isnan(prev_selected_t)+gte(t-prev_selected_t\\,{every}-0.01)',scale={cell}:-2",
         "-fps_mode", "vfr", "-q:v", "3", str(single / "s%03d.jpg")], capture=True)
    label = ("drawtext=text='%{pts\\:hms}':x=6:y=6:fontsize=h/9:fontcolor=white"
             ":box=1:boxcolor=black@0.6:boxborderw=4,")
    for lab in (label, ""):  # ffmpeg without freetype: no timestamps
        res = subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-y", "-framerate", f"1/{every}",
                              "-i", str(single / "s%03d.jpg"), "-vf",
                              f"{lab}tile=5x4:padding=4:margin=4:color=gray", "-q:v", "3", str(d / "sheet_%02d.jpg")],
                             text=True, capture_output=True)
        if res.returncode == 0:
            break
    (d / "every.txt").write_text(str(every))
    sheets = sorted(d.glob("sheet_*.jpg"))
    span = 20 * every
    rows = [f"- `storyboard/{p.name}`: {fmt_ts(k * span)}-{fmt_ts(min(duration, (k + 1) * span))}"
            for k, p in enumerate(sheets)]
    kinds = "\n".join(f"- `{k}`: {v}" for k, v in SEGMENT_KINDS.items())
    (outdir / "storyboard.md").write_text(f"""# Storyboard

The whole video, one frame every {every} s, 20 per sheet (5x4, left to right, top to bottom,
time in each corner). Open every sheet before trusting the hot zones: motion alone cannot
tell a lesson from b-roll. Then record what each stretch is:

`boreal look <url> --segments "0:00-1:09 contexto; 1:09-3:13 tutorial; ..."`

Kinds:
{kinds}

{chr(10).join(rows)}
""", encoding="utf-8")
    log(f"storyboard: {len(sheets)} sheet(s), one frame every {every} s")
    return sheets


def classify_shots(outdir, duration, roles):
    """Automatic segments: CLIP labels each storyboard frame (classify_clip.py via uv,
    on the GPU when there is one), then frames merge into stretches. CLIP cannot hear a
    sales pitch, so stretches where the narration sells something become promo."""
    single = sorted((outdir / "storyboard" / "frames").glob("s*.jpg"))
    if not single or not shutil.which("uv"):
        log("classify skipped: no storyboard frames or no uv")
        return []
    every = int((outdir / "storyboard" / "every.txt").read_text())
    work = outdir / "_work"
    (work / "board.json").write_text(json.dumps([[i * every, str(p)] for i, p in enumerate(single)]))
    log(f"classifying {len(single)} storyboard frames with CLIP")
    run(["uv", "run", "--quiet", "--with", "torch", "--with", "open_clip_torch", "--with", "pillow", "python",
         str(HERE / "classify_clip.py"), str(work / "board.json"), str(work / "clip.json")], capture=True)
    labels = json.loads((work / "clip.json").read_text())
    kinds = [x["kind"] for x in labels]
    # majority of each frame and its neighbours: one odd frame is not a new stretch
    smooth = []
    for i in range(len(kinds)):
        win = kinds[max(0, i - 1):i + 2]
        smooth.append(max(set(win), key=lambda k: (win.count(k), k == kinds[i])))
    segs = []
    for i, k in enumerate(smooth):
        a = i * every
        if segs and segs[-1]["kind"] == k:
            segs[-1]["end"] = min(duration, a + every)
        else:
            segs.append({"start": a, "end": min(duration, a + every), "kind": k, "auto": True})
    for x in segs:
        rng = range(int(x["start"]), min(int(x["end"]), len(roles["promo"])))
        if rng and sum(roles["promo"][k] for k in rng) / len(rng) > .5:
            x["kind"] = "promo"
    merged = []
    for x in segs:
        if merged and merged[-1]["kind"] == x["kind"]:
            merged[-1]["end"] = x["end"]
        else:
            merged.append(dict(x))
    (work / "segments_auto.json").write_text(json.dumps(merged))
    return merged


def load_segments(outdir):
    """Claude's segments when recorded, else the automatic ones."""
    for name in ("segments.json", "segments_auto.json"):
        p = outdir / "_work" / name
        if p.exists():
            return json.loads(p.read_text())
    return []


def parse_segments(spec, duration):
    """'0:00-1:09 contexto; 1:09-3:13 tutorial' -> [{start, end, kind}]"""
    out = []
    for chunk in re.split(r"[;\n]", spec):
        chunk = chunk.strip()
        if not chunk:
            continue
        m = re.fullmatch(r"([\d:.]+)\s*-\s*([\d:.]+)\s+(\w+)", chunk)
        if not m or m.group(3).lower() not in SEGMENT_KINDS:
            raise SystemExit(f"bad segment {chunk!r}: use 'start-end kind', kind one of {', '.join(SEGMENT_KINDS)}")
        a, b = parse_clock(m.group(1)), parse_clock(m.group(2))
        out.append({"start": a, "end": min(b, duration) if duration else b, "kind": m.group(3).lower()})
    return sorted(out, key=lambda x: x["start"])


def write_segments(outdir, segments):
    auto = any(x.get("auto") for x in segments)
    (outdir / "_work" / ("segments_auto.json" if auto else "segments.json")).write_text(json.dumps(segments))
    rows = [f"- {fmt_ts(x['start'])}-{fmt_ts(x['end'])} **{x['kind']}**: {SEGMENT_KINDS[x['kind']]}" for x in segments]
    total = {}
    for x in segments:
        total[x["kind"]] = total.get(x["kind"], 0) + x["end"] - x["start"]
    summary = ", ".join(f"{k} {fmt_ts(v)}" for k, v in sorted(total.items(), key=lambda kv: -kv[1]))
    (outdir / "segments.md").write_text(
        f"# Segments\n\nWhat each stretch of the video is, judged "
        f"{'automatically by CLIP from the storyboard frames: check them against the storyboard and record your own with --segments' if any(x.get('auto') for x in segments) else 'by Claude from the storyboard'}.\n"
        f"Time per kind: {summary}\n\n" + "\n".join(rows) + "\n", encoding="utf-8")


# ---------------------------------------------------------------- focus

def extract_focus(args, outdir, video, start, end, entries):
    """Dense frames of one range plus contact sheets (4x3 grids, read in order)."""
    fps = min(args.fps, 48 / (end - start))
    name = f"focus_{fmt_ts(start)}-{fmt_ts(end)}".replace(":", "m")
    d = outdir / "frames" / name
    shutil.rmtree(d, ignore_errors=True)
    d.mkdir(parents=True)
    w, h = video_size(video)
    vf = f"fps={fps:.3f},scale={args.width}:-2"
    label = (",drawtext=text='%{pts\\:hms}':x=10:y=10:fontsize=h/18:fontcolor=white"
             ":box=1:boxcolor=black@0.6:boxborderw=6")
    cmd = ["ffmpeg", "-hide_banner", "-nostdin", "-ss", f"{start:.3f}", "-to", f"{end:.3f}", "-copyts",
           "-i", str(video), "-an", "-q:v", "4"]
    res = subprocess.run(cmd + ["-vf", vf + label, str(d / "f%03d.jpg")], text=True, capture_output=True)
    if res.returncode != 0:  # ffmpeg without freetype: no timestamp labels
        res = subprocess.run(cmd + ["-vf", vf, str(d / "f%03d.jpg")], text=True, capture_output=True)
    if res.returncode != 0:
        raise RuntimeError("ffmpeg failed:\n" + "\n".join(res.stderr.splitlines()[-10:]))
    frames = sorted(d.glob("f*.jpg"))
    cell = 480 if w >= h else 270
    run(["ffmpeg", "-hide_banner", "-nostdin", "-y", "-framerate", "1", "-i", str(d / "f%03d.jpg"),
         "-vf", f"scale={cell}:-2,tile=4x3:padding=4:margin=4:color=gray", "-q:v", "3",
         str(d / "sheet_%02d.jpg")], capture=True)
    sheets = sorted(d.glob("sheet_*.jpg"))
    return {"start": start, "end": end, "fps": round(fps, 2), "dir": name,
            "frames": len(frames), "sheets": [p.name for p in sheets],
            "said": nearby_text(entries, start, before=1, after=end - start, limit=300) if entries else ""}


BURST_MAX = 1568  # Claude downsizes longer edges anyway: more pixels cost tokens and add nothing


def extract_burst(args, outdir, video, start, end):
    """A few single frames of one range at the video's own resolution (long edge up to BURST_MAX),
    for details a contact sheet shows too small: text, thin strokes, the exact pose in an easing."""
    n = max(1, min(args.burst_count, 30))
    step = (end - start) / n
    name = f"burst_{fmt_ts(start)}-{fmt_ts(end)}".replace(":", "m")
    d = outdir / "frames" / name
    shutil.rmtree(d, ignore_errors=True)
    d.mkdir(parents=True)
    w, h = video_size(video)
    scale = f"scale='min({BURST_MAX},iw)':-2" if w >= h else f"scale=-2:'min({BURST_MAX},ih)'"
    times = []
    for i in range(n):
        t = start + step * (i + 0.5)
        out = d / f"b{i + 1:02d}.jpg"
        run(["ffmpeg", "-hide_banner", "-nostdin", "-y", "-ss", f"{t:.3f}", "-i", str(video), "-frames:v", "1",
             "-vf", scale, "-q:v", "2", str(out)], capture=True)
        if out.exists():
            times.append((t, out.name))
    fw, fh = video_size(d / times[0][1]) if times else (0, 0)
    k = min(1.0, 1568 / max(fw, fh, 1), math.sqrt(1.15e6 / max(fw * fh, 1)))
    tokens = int(fw * k * fh * k / 750)
    return {"start": start, "end": end, "dir": name, "size": f"{fw}x{fh}", "tokens": tokens,
            "frames": [{"t": round(t, 3), "file": f} for t, f in times]}


def write_burst_md(outdir, meta, records):
    parts = [f"# Burst: {meta.get('title')}\n\nSingle frames at full resolution. Each costs far more "
             "context than a contact sheet: open only the ones you need for a detail.\n"]
    for r in sorted(records, key=lambda r: r["start"]):
        parts.append(f"## {fmt_ts(r['start'])}-{fmt_ts(r['end'])} ({len(r['frames'])} frames, {r['size']}, "
                     f"~{r['tokens']} tokens each)\n"
                     + "\n".join(f"- `frames/{r['dir']}/{f['file']}` **[{f['t']:.2f} s]**" for f in r["frames"]))
    (outdir / "burst.md").write_text("\n".join(parts) + "\n", encoding="utf-8")


def write_focus_md(outdir, meta, records):
    parts = [f"# Focus: {meta.get('title')}\n\nDense frames of selected ranges. Open the contact sheets first: "
             "each is a 4x3 grid read left to right, top to bottom, timestamp in the corner of each frame. "
             "Open single frames only when a detail is too small in the grid.\n"]
    for r in sorted(records, key=lambda r: r["start"]):
        sheets = ", ".join(f"`frames/{r['dir']}/{s}`" for s in r["sheets"])
        parts.append(f"## {fmt_ts(r['start'])}-{fmt_ts(r['end'])} ({r['frames']} frames at {r['fps']:g} fps)\n"
                     f"- Sheets: {sheets}\n- Frames: `frames/{r['dir']}/f*.jpg`\n"
                     + (f"- Said: {r['said']}\n" if r["said"] else ""))
    (outdir / "focus.md").write_text("\n".join(parts), encoding="utf-8")


# ---------------------------------------------------------------- main

def main(argv=None, prog=None):
    ap = argparse.ArgumentParser(prog=prog, description="Fetch transcript + keyframes of a video for Claude: "
                                 "a YouTube (or other yt-dlp) URL, or a local video file.")
    ap.add_argument("url", help="video URL or path to a local video file")
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT, help="base output dir (env BOREAL_DIR)")
    ap.add_argument("--lang", default="es,en", help="preferred subtitle languages, comma separated")
    ap.add_argument("--no-frames", action="store_true", help="transcript only")
    ap.add_argument("--no-transcript", action="store_true", help="frames only")
    ap.add_argument("--whisper", action="store_true", help="ignore YouTube captions, transcribe locally")
    ap.add_argument("--max-frames", type=int, default=40)
    ap.add_argument("--interval", type=float, help="take a frame at least every N s (default: 30, less for short videos)")
    ap.add_argument("--scene", type=float, default=0.25, help="scene-change threshold 0..1 (lower = more frames)")
    ap.add_argument("--min-gap", type=float, help="min seconds between kept frames (default: 4, less for short videos)")
    ap.add_argument("--height", type=int, default=720, help="max video height to download")
    ap.add_argument("--width", type=int, default=1024, help="keyframe width in px")
    ap.add_argument("--focus", help="dense frames + contact sheets for ranges, e.g. 1:20-1:35,4:00-4:10")
    ap.add_argument("--fps", type=float, default=4.0, help="frames per second inside --focus ranges (max 48 per range)")
    ap.add_argument("--burst", help="single frames at full resolution for ranges, e.g. 0:12-0:16 "
                    "(fine detail the contact sheets show too small; costs much more context)")
    ap.add_argument("--burst-count", type=int, default=8, help="frames per --burst range (max 30)")
    ap.add_argument("--auto-focus", type=int, default=3, help="hot zones to zoom into automatically (0 = none)")
    ap.add_argument("--classify", action="store_true",
                    help="label each stretch automatically with CLIP (PyTorch via uv, ~3 GB on first use; GPU if present)")
    ap.add_argument("--zoom", help="read the UI of screen recordings: crops at full resolution around what "
                    "changes, for ranges ('3:44-4:10') or 'tutorial' (every tutorial segment)")
    ap.add_argument("--zoom-height", type=int, default=2160, help="resolution downloaded for --zoom stretches (default 2160)")
    ap.add_argument("--segments", help="record what each stretch is, from the storyboard: "
                    "'0:00-1:09 contexto; 1:09-3:13 tutorial' (kinds: " + ", ".join(SEGMENT_KINDS) + ")")
    ap.add_argument("--no-cache", action="store_true",
                    help=f"delete video/audio after processing (default: keep until unused for {CACHE_DAYS:g} days)")
    ap.add_argument("--force", action="store_true", help="redo even if output exists (keeps cached media)")
    ap.add_argument("--cookies-from-browser", help="e.g. chrome, firefox: reads your real browser session")
    ap.add_argument("--cookies", help=f"cookies.txt in Netscape format (default: {COOKIES_FILE} when it exists)")
    ap.add_argument("--no-cookies", action="store_true", help="do not use the default cookies file")
    args = ap.parse_args(argv)
    args.langs = [x.strip() for x in args.lang.split(",") if x.strip()]
    local = Path(args.url).expanduser()
    args.local = local.resolve() if "://" not in args.url and local.is_file() else None

    for tool in (["ffmpeg", "ffprobe"] if args.local else ["yt-dlp", "ffmpeg"]):
        if not shutil.which(tool):
            sys.exit(f"missing dependency: {tool}. Run: boreal setup")

    log("reading metadata")
    info = fetch_meta(args)
    meta = trim_meta(info)
    vid = meta["id"]
    dur = meta.get("duration") or 0
    gc_media(args.out, vid)
    outdir = args.out / vid
    if outdir.exists() and args.force:
        for p in outdir.iterdir():
            if p.name != "media":
                shutil.rmtree(p) if p.is_dir() else p.unlink()
    outdir.mkdir(parents=True, exist_ok=True)
    work = outdir / "_work"
    work.mkdir(exist_ok=True)
    (outdir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    # short videos need frames much closer together than a 20-minute talk
    if args.interval is None:
        args.interval = min(30.0, max(1.0, dur / 10)) if dur else 30.0
    if args.min_gap is None:
        args.min_gap = min(4.0, max(0.5, dur / 15)) if dur else 4.0

    entries, source, no_speech = [], None, False
    if args.local and not args.no_transcript and not has_audio(args.local):
        log("no audio track: skipping the transcript")
        args.no_transcript = True
    if not args.no_transcript:
        state = work / "transcript.json"
        if (outdir / "transcript.md").exists() and (work / "entries.json").exists():
            entries = json.loads((work / "entries.json").read_text())
            st = json.loads(state.read_text()) if state.exists() else {}
            source, no_speech = st.get("source", "cached"), st.get("no_speech", False)
        else:
            vtt = None
            if not args.whisper and not args.local:
                vtt, source = download_subs(args, info, work)
            if not vtt:
                vtt, source = transcribe_audio(args, outdir, work)
            entries = parse_vtt(vtt)
            if all(re.fullmatch(r"\[[^\]]*\]", t) for _, t in entries):
                entries = []  # captions with only [Music] / [Applause]
            heard = " ".join(t for _, t in entries)
            if source.startswith("whisper") and is_no_speech(entries, dur):
                no_speech, entries = True, []
            if not entries:
                no_speech = True
            (work / "entries.json").write_text(json.dumps(entries, ensure_ascii=False))
            state.write_text(json.dumps({"source": source, "no_speech": no_speech}))
            if no_speech:
                body = "_No speech detected: only music or sound. The visuals carry the content (see activity.md)._"
                if heard:
                    body += f"\n\nDiscarded transcription (typical on music, not real speech): «{heard[:200]}»"
                words = 0
            else:
                paras = group_paragraphs(entries)
                body = "\n\n".join(f"**[{fmt_ts(t)}]** {txt}" for t, txt in paras)
                words = sum(len(t.split()) for _, t in entries)
            (outdir / "transcript.md").write_text(
                f"# Transcript: {meta.get('title')}\n\nSource: {source} · {words} words\n\n{body}\n",
                encoding="utf-8")
        log(f"transcript ready ({source}{', no speech' if no_speech else ''})")

    frames = []
    frames_dir = outdir / "frames"
    focus_state = work / "focus.json"
    records = json.loads(focus_state.read_text()) if focus_state.exists() else []
    if not args.no_frames:
        if frames_dir.exists() and any(frames_dir.glob("f*.jpg")):
            frames = [(None, p) for p in sorted(frames_dir.glob("f*.jpg"))]
            log("frames cached")
        else:
            video = get_video(args, outdir)
            frames_dir.mkdir(exist_ok=True)
            frames = extract_frames(args, video, frames_dir)
            rows = []
            for t, p in frames:
                said = nearby_text(entries, t) if entries else ""
                rows.append(f"- `frames/{p.name}` **[{fmt_ts(t)}]** {said}")
            (outdir / "frames.md").write_text(
                f"# Keyframes: {meta.get('title')}\n\n{len(frames)} frames (scene changes, at least one "
                f"every {args.interval:g} s). Text = what is said around that moment.\n\n"
                + "\n".join(rows) + "\n", encoding="utf-8")
            log(f"{len(frames)} keyframes extracted")

        if not (outdir / "storyboard").exists() and dur:
            build_storyboard(args, outdir, get_video(args, outdir), dur)
        if args.segments:
            write_segments(outdir, parse_segments(args.segments, dur))
            log("segments saved (segments.md)")
        if args.classify and dur and not (work / "segments_auto.json").exists():
            auto = classify_shots(outdir, dur, speech_roles([] if no_speech else entries, dur))
            if auto and not (work / "segments.json").exists():
                write_segments(outdir, auto)
                log(f"automatic segments: {len(auto)} stretch(es) (segments.md)")

        if args.zoom:
            if args.zoom.strip().lower() == "tutorial":
                zr = [(x["start"], x["end"]) for x in load_segments(outdir) if x["kind"] == "tutorial"]
                if not zr:
                    log("--zoom tutorial: no tutorial segments yet (look at the storyboard, then --segments or --classify)")
            else:
                zr = parse_ranges(args.zoom)
            zoom_state = work / "zoom.json"
            zrec = json.loads(zoom_state.read_text()) if zoom_state.exists() else []
            for (a, b), (src, offset) in zip(zr, get_hires_sections(args, outdir, zr) if zr else []):
                rec = extract_zoom(args, outdir, src, offset, a, min(b, dur) if dur else b, entries)
                zrec = [r for r in zrec if r["dir"] != rec["dir"]] + [rec]
                log(f"zoom {fmt_ts(a)}-{fmt_ts(b)}: {len(rec['crops'])} crops from {rec['source']}")
            if zr:
                zoom_state.write_text(json.dumps(zrec))
                write_zoom_md(outdir, meta, zrec)

        ranges = []
        if not (outdir / "activity.md").exists() and dur:
            zones = build_activity(args, outdir, entries, dur, no_speech, load_segments(outdir))
            ranges += [(z["start"], z["end"]) for z in zones[:args.auto_focus]]
        if args.focus:
            ranges += parse_ranges(args.focus)
        if ranges:
            video = get_video(args, outdir)
            for a, b in ranges:
                b = min(b, dur) if dur else b
                rec = extract_focus(args, outdir, video, a, b, entries)
                records = [r for r in records if r["dir"] != rec["dir"]] + [rec]
                log(f"focus {fmt_ts(a)}-{fmt_ts(b)}: {rec['frames']} frames, {len(rec['sheets'])} sheet(s)")
            focus_state.write_text(json.dumps(records))
            write_focus_md(outdir, meta, records)

        if args.burst:
            burst_state = work / "burst.json"
            brec = json.loads(burst_state.read_text()) if burst_state.exists() else []
            video = get_video(args, outdir)
            for a, b in parse_ranges(args.burst):
                b = min(b, dur) if dur else b
                rec = extract_burst(args, outdir, video, a, b)
                brec = [r for r in brec if r["dir"] != rec["dir"]] + [rec]
                log(f"burst {fmt_ts(a)}-{fmt_ts(b)}: {len(rec['frames'])} frames at {rec['size']}, "
                    f"~{rec['tokens']} tokens each")
            burst_state.write_text(json.dumps(brec))
            write_burst_md(outdir, meta, brec)

    chapters = meta.get("chapters") or []
    chap = "\n".join(f"- [{fmt_ts(c['start_time'])}] {c.get('title', '')}" for c in chapters) or "_none_"
    desc = (meta.get("description") or "").strip()
    if len(desc) > 1500:
        desc = desc[:1500] + "…"
    has_activity = (outdir / "activity.md").exists()
    index = f"""# {meta.get('title')}

- Channel: {meta.get('channel') or meta.get('uploader')}
- URL: {meta.get('webpage_url')}
- Duration: {fmt_ts(dur)} · Uploaded: {meta.get('upload_date', '?')}
- Transcript: {'transcript.md (' + source + (', no speech' if no_speech else '') + ')' if source else 'not generated'}
- Keyframes: {str(len(frames)) + ' in frames/ (index: frames.md)' if frames else 'not generated'}
- Activity map: {'activity.md (motion, sound, hot zones)' if has_activity else 'not generated'}
- Storyboard: {'storyboard.md (the whole video in a few sheets: open it first)' if (outdir / 'storyboard.md').exists() else 'not generated'}
- Segments: {'segments.md (what each stretch is)' if (outdir / 'segments.md').exists() else 'not yet: look at the storyboard, then --segments'}
- Zoom: {'zoom.md (UI crops at full resolution)' if (outdir / 'zoom.md').exists() else 'none (--zoom tutorial to read screen recordings)'}
- Focus: {str(len(records)) + ' range(s), contact sheets in focus.md' if records else 'none'}
- Burst: {'burst.md (full-resolution frames)' if (outdir / 'burst.md').exists() else 'none (--burst RANGE for fine detail)'}

## Chapters
{chap}

## Description
{desc}
"""
    (outdir / "index.md").write_text(index, encoding="utf-8")
    media = media_dir(outdir)
    if args.no_cache:
        shutil.rmtree(media, ignore_errors=True)
    elif media.exists():
        (media / ".last_used").touch()
    print(str(outdir))


LOGIN_SIGNS = ("sign in to confirm", "not a bot", "login required", "log in", "logged-in", "login_required",
               "cookies", "rate-limit", "rate limit", "private")


def login_hint(msg, argv):
    """What to do when a site refuses the download: usually a login, through a cookies file."""
    low = msg.lower()
    if not any(s in low for s in LOGIN_SIGNS):
        return None
    url = next((a for a in argv if "://" in a), "")
    site = site_of(url) or "The site"
    if site == "YouTube":
        what = "YouTube is blocking this IP (it wants a signed-in session)."
    else:
        what = f"{site} refused the download: it usually needs a login, or the post is private."
    if COOKIES_FILE.is_file():
        how = (f"The cookies in {COOKIES_FILE} were sent: they may have expired. Export them again "
               "from a browser signed in to that site (a secondary account), then retry.")
    else:
        how = (f"Export cookies.txt from a browser signed in to {site if site != 'The site' else 'it'} "
               f"(a secondary account) to {COOKIES_FILE} (chmod 600), then retry. "
               "Or pass --cookies FILE. 'boreal doctor' checks the file.")
    return f"{what} {how}"


def cli_main(argv=None, prog=None):
    """main() with the error handling the command line wants; returns the exit code."""
    try:
        main(argv, prog)
    except RuntimeError as e:
        log(f"ERROR: {e}")
        hint = login_hint(str(e), argv if argv is not None else sys.argv[1:])
        if hint:
            log(hint)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(cli_main())
