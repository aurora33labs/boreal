#!/usr/bin/env python3
"""Score where boreal looks on the benchmark video 5j4HmfgPCDI (Apple style guide).

  python3 docs/eval/score_attention.py [data dir]   default ~/boreal-data/5j4HmfgPCDI

Teaching stretches were labelled by hand from the storyboard (5j4HmfgPCDI_segments.json); the rest is a news montage,
ads and outro. Reports how many hot-zone and auto-focus seconds land on teaching, and how
many keyframes are empty. Auto focus = the first three ranges in _work/focus.json order of
creation, so run it right after a fresh `boreal look <url> --force`.
"""
import json
import re
import subprocess
import sys
from pathlib import Path

TEACH = [(69, 120), (143, 252), (265, 318)]  # 01:09-02:00, 02:23-04:12, 04:25-05:18


def sec(s):
    return sum(int(p) * 60 ** i for i, p in enumerate(reversed(s.split(":"))))


def teach_pct(ranges):
    total = sum(b - a for a, b in ranges) or 1
    inside = sum(max(0, min(b, y) - max(a, x)) for a, b in ranges for x, y in TEACH)
    return 100 * inside / total


def blank(image):
    out = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(image), "-vf", "signalstats,metadata=print",
                          "-f", "null", "-"], capture_output=True, text=True).stderr
    lo, hi = re.search(r"YMIN=([\d.]+)", out), re.search(r"YMAX=([\d.]+)", out)
    return bool(lo and hi) and float(hi.group(1)) - float(lo.group(1)) < 24


d = Path(sys.argv[1] if len(sys.argv) > 1 else Path.home() / "boreal-data" / "5j4HmfgPCDI")
zones = [(sec(a), sec(b)) for a, b in re.findall(r"^- \*\*([\d:]+)-([\d:]+)\*\*", (d / "activity.md").read_text(), re.M)]
focus = json.loads((d / "_work" / "focus.json").read_text())[:3]
auto = [(r["start"], r["end"]) for r in focus]
frames = sorted((d / "frames").glob("f*.jpg"))
print(f"hot zones teach: {teach_pct(zones):.0f}% ({len(zones)} zones)")
print(f"auto focus teach: {teach_pct(auto):.0f}% {[f'{int(a)//60:02d}:{int(a)%60:02d}-{int(b)//60:02d}:{int(b)%60:02d}' for a, b in auto]}")
print(f"empty keyframes: {sum(blank(f) for f in frames)}/{len(frames)}")

# automatic segments (--classify) against the hand-labelled ones in this folder
auto_file = d / "_work" / "segments_auto.json"
truth_file = Path(__file__).with_name("5j4HmfgPCDI_segments.json")
if auto_file.exists() and truth_file.exists():
    def per_second(segs):
        out = {}
        for x in segs:
            for k in range(int(x["start"]), int(x["end"])):
                out[k] = x["kind"]
        return out
    auto, truth = per_second(json.loads(auto_file.read_text())), per_second(json.loads(truth_file.read_text()))
    common = [k for k in truth if k in auto]
    same = sum(auto[k] == truth[k] for k in common)
    noise = {"contexto", "promo", "relleno"}
    is_noise = [k for k in common if truth[k] in noise]
    caught = sum(auto[k] in noise for k in is_noise)
    teach = [k for k in common if truth[k] == "tutorial"]
    kept = sum(auto[k] == "tutorial" for k in teach)
    print(f"CLIP segments: {100 * same / len(common):.0f}% of seconds same kind as Claude's; "
          f"noise caught {100 * caught / max(1, len(is_noise)):.0f}%; tutorial found {100 * kept / max(1, len(teach)):.0f}%")
