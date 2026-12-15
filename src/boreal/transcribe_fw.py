"""Transcribe an audio file to WebVTT with faster-whisper (CPU or CUDA).

Usage: uv run --with faster-whisper python3 transcribe_fw.py AUDIO OUT.vtt [MODEL]
Called by engine.py when mlx_whisper is not available (Linux servers).
"""
import sys

from faster_whisper import WhisperModel


def ts(sec):
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{int(h):02d}:{int(m):02d}:{s:06.3f}"


def main():
    audio, out = sys.argv[1], sys.argv[2]
    model_name = sys.argv[3] if len(sys.argv) > 3 else "small"
    try:
        import ctranslate2
        device = "cuda" if ctranslate2.get_cuda_device_count() > 0 else "cpu"
    except Exception:
        device = "cpu"
    if device == "cuda":
        # A GPU can be visible while the CUDA libraries ctranslate2 was built
        # against (e.g. libcublas.so.12) are missing; fall back to CPU then.
        try:
            lines = transcribe(audio, model_name, "cuda", "float16")
        except RuntimeError as e:
            print(f"CUDA failed ({e}); falling back to CPU", file=sys.stderr)
            lines = transcribe(audio, model_name, "cpu", "int8")
    else:
        lines = transcribe(audio, model_name, "cpu", "int8")
    with open(out, "w", encoding="utf-8") as f:
        f.write("WEBVTT\n\n")
        f.writelines(lines)


def transcribe(audio, model_name, device, compute):
    model = WhisperModel(model_name, device=device, compute_type=compute)
    segments, _ = model.transcribe(audio, vad_filter=True)
    # segments is lazy: consume it here so CUDA errors surface inside the caller's try
    return [f"{ts(s.start)} --> {ts(s.end)}\n{s.text.strip()}\n\n" for s in segments]


if __name__ == "__main__":
    main()
