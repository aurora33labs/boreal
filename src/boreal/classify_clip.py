"""Label storyboard frames by what kind of shot they are, with CLIP (zero-shot, local).

Usage: uv run --with torch --with open_clip_torch --with pillow python3 classify_clip.py FRAMES.json OUT.json
FRAMES.json: [[seconds, "path.jpg"], ...]. OUT.json: [{"t", "kind", "score", "scores"}].
Called by engine.py for --classify. Runs on CUDA when available, else CPU.
"""
import json
import os
import sys
from pathlib import Path

# Once the weights are cached, load them without asking the Hugging Face Hub on every run.
# Must be set before huggingface_hub is imported; the first run still downloads.
HF_REPO = "models--laion--CLIP-ViT-B-32-laion2B-s34B-b79K"
hf_home = Path(os.environ.get("HF_HOME", Path.home() / ".cache" / "huggingface"))
if any((hf_home / "hub" / HF_REPO / "snapshots").glob("*/open_clip_model.safetensors")):
    os.environ.setdefault("HF_HUB_OFFLINE", "1")

import open_clip
import torch
from PIL import Image

# Several descriptions per kind; a kind scores as its best-matching description.
PROMPTS = {
    "tutorial": [
        "a screenshot of video editing software with panels and a timeline",
        "a screen recording of Adobe After Effects",
        "a software user interface with menus, settings and small buttons",
        "a code editor or design tool on a computer screen",
    ],
    "ejemplo": [
        "a clean minimal motion graphic on a plain background",
        "a polished 3d product render of a phone or a watch",
        "a modern app interface animation on a light background",
        "an app icon or a widget on a plain background",
    ],
    "explicacion": [
        "a person talking to the camera in a studio",
        "large bold text on a plain background",
        "a presentation slide with a short sentence",
    ],
    "contexto": [
        "news footage with a news ticker",
        "a crowd of people in the street",
        "a vertical social media video of a person talking",
        "aerial footage of a city",
        "stock footage of everyday life",
    ],
    "relleno": [
        "a completely black screen",
        "an empty plain white screen",
    ],
}


def main():
    frames = json.load(open(sys.argv[1]))
    out_path = sys.argv[2]
    device = "cuda" if torch.cuda.is_available() else "cpu"
    model, _, preprocess = open_clip.create_model_and_transforms("ViT-B-32", pretrained="laion2b_s34b_b79k", device=device)
    tokenizer = open_clip.get_tokenizer("ViT-B-32")
    labels = [(kind, p) for kind, ps in PROMPTS.items() for p in ps]
    with torch.no_grad():
        text = model.encode_text(tokenizer([p for _, p in labels]).to(device))
        text /= text.norm(dim=-1, keepdim=True)
        out = []
        for i in range(0, len(frames), 32):
            batch = frames[i:i + 32]
            images = torch.stack([preprocess(Image.open(p).convert("RGB")) for _, p in batch]).to(device)
            img = model.encode_image(images)
            img /= img.norm(dim=-1, keepdim=True)
            probs = (100 * img @ text.T).softmax(dim=-1).cpu()
            for (t, _), row in zip(batch, probs):
                scores = {}
                for (kind, _), p in zip(labels, row.tolist()):
                    scores[kind] = max(scores.get(kind, 0), p)
                kind = max(scores, key=scores.get)
                out.append({"t": t, "kind": kind, "score": round(scores[kind], 3),
                            "scores": {k: round(v, 3) for k, v in scores.items()}})
    json.dump(out, open(out_path, "w"))
    print(f"classified {len(out)} frames on {device}", file=sys.stderr)


if __name__ == "__main__":
    main()
