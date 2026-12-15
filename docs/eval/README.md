# Evaluating where boreal looks

Benchmark: [The Ultimate Apple Style Animation Guide](https://www.youtube.com/watch?v=5j4HmfgPCDI) (6:35). About a third of it is noise that moves a lot: a news and TikTok montage, ads for a mentorship and a preset pack. The teaching is After Effects screen recordings that barely move.

```bash
boreal look 'https://www.youtube.com/watch?v=5j4HmfgPCDI' --force
python3 docs/eval/score_attention.py
```

| version | change | hot zones that teach | auto focus that teach | empty keyframes |
|---|---|---|---|---|
| v0 | pixel motion + cues | 48% | 43% (2 of 3 on the news montage) | 9/40 |
| v1 | + narration roles (steps, montage, promo), settled keyframes, storyboard | 91% | 100% | 0/40 |
| v2 | + `--zoom`: tutorial stretches at 4K, crops where the screen changes | 91% | 100% | 0/40 |
| v3 | + `--classify`: CLIP labels the stretches on its own | 91% | 100% | 0/40 |

**v2, reading the UI.** Range selector of the portrait "bonus tutorial" (03:44-04:10): v0/v1 could read 0 of 7 values on screen (Based On, Shape, Ease High, Ease Low, Position, Opacity, Offset); v2 reads 7 of 7. On screen the Offset keyframe starts negative while the auto captions say "from 100 to 100". Glassmorphism (04:40-05:05): Blur Radius 16, Iterations 3, border opacity 30% readable. Cost: about 2.9 MB per 30 s of screen recording at 4K, more for camera footage (the whole tutorial set was 52 MB).

**v3, CLIP without Claude.** Against Claude's segments from the storyboard (`5j4HmfgPCDI_segments.json`): 68% of seconds get the same kind, 82% of noise (contexto, promo, relleno) and 66% of tutorial seconds found (measured again after fixing the storyboard, whose frames were one interval late: before the fix the numbers were 69%, 68% and 79%). Typical misses: text cards of an ad read as `ejemplo`, a 3D showcase read as `promo` because the narration asks to subscribe there. Hot zones did not move: v1's narration roles had already fixed them. CLIP's value is having segments (UI lane, `--zoom tutorial`) before Claude looks at the storyboard. Cost: about 11 GB in the uv cache (PyTorch with CUDA 13 libraries) plus the model, and a few seconds of GPU per video.

```bash
python3 docs/eval/score_attention.py      # also prints the CLIP agreement when _work/segments_auto.json exists
```
