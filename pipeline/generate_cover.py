#!/usr/bin/env python3
"""Generate clean 900x383 WeChat article cover images:
1) Request a text-free abstract/architectural background via ComfyUI Flux.1-schnell (with GPU flock),
2) Composite crisp Chinese/English title & subtitle with Pillow (zero AI glyph hallucination).
"""
from __future__ import annotations

import argparse
try:
    import fcntl
except ImportError:
    fcntl = None  # type: ignore[assignment]
import json
import os
import time
import urllib.request
from pathlib import Path

COMFY_URL = os.environ.get("COMFY_URL", "http://127.0.0.1:8188")
COMFY_OUT = Path(os.environ.get("COMFY_OUT", "/opt/comfyui/data/output"))
LOCK_PATH = Path(os.environ.get("GPU_LOCK_PATH", "/tmp/gpu_render.lock"))
CKPT_NAME = os.environ.get("COMFY_FLUX_CKPT", "flux1-schnell-fp8.safetensors")

DEFAULT_BADGE = "Campus Guide"

DEFAULT_BG_PROMPT = (
    "minimalist modern university architecture and sunlit glass atrium in warm editorial lighting, "
    "soft depth of field, clean dark navy blue atmospheric gradient on the left for typography, "
    "high-end magazine photography, no text, no letters, no logo, no watermark"
)

FONT_CANDIDATES = [
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/noto-cjk/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/System/Library/Fonts/PingFang.ttc",
]


def build_flux_workflow(prompt: str, prefix: str, width: int = 1152, height: int = 512, steps: int = 4, seed: int = 42) -> dict:
    return {
        "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": CKPT_NAME}},
        "2": {"class_type": "CLIPTextEncode", "inputs": {"text": prompt, "clip": ["1", 1]}},
        "3": {"class_type": "CLIPTextEncode", "inputs": {"text": "text, letters, watermark, logo, cartoon, blurry, cluttered", "clip": ["1", 1]}},
        "4": {"class_type": "EmptyLatentImage", "inputs": {"width": width, "height": height, "batch_size": 1}},
        "5": {
            "class_type": "KSampler",
            "inputs": {
                "seed": seed,
                "steps": steps,
                "cfg": 1.0,
                "sampler_name": "euler",
                "scheduler": "simple",
                "denoise": 1.0,
                "model": ["1", 0],
                "positive": ["2", 0],
                "negative": ["3", 0],
                "latent_image": ["4", 0],
            },
        },
        "6": {"class_type": "VAEDecode", "inputs": {"samples": ["5", 0], "vae": ["1", 2]}},
        "7": {"class_type": "SaveImage", "inputs": {"filename_prefix": prefix, "images": ["6", 0]}},
    }


def _queue_and_wait(wf: dict, comfy_url: str, timeout: int = 180) -> Path:
    req = urllib.request.Request(
        f"{comfy_url.rstrip('/')}/prompt",
        data=json.dumps({"prompt": wf}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        pid = json.loads(r.read().decode("utf-8"))["prompt_id"]

    t0 = time.time()
    while time.time() - t0 < timeout:
        with urllib.request.urlopen(f"{comfy_url.rstrip('/')}/history/{pid}", timeout=15) as r:
            hist = json.loads(r.read().decode("utf-8"))
        if pid in hist:
            outputs = hist[pid].get("outputs", {})
            for node_out in outputs.values():
                imgs = node_out.get("images") or []
                if imgs:
                    sub = imgs[0].get("subfolder", "")
                    fname = imgs[0]["filename"]
                    return COMFY_OUT / sub / fname if sub else COMFY_OUT / fname
            raise RuntimeError("ComfyUI finished with no images")
        time.sleep(1.5)
    raise TimeoutError(f"ComfyUI job {pid} timed out after {timeout}s")


def _load_font(size: int):
    from PIL import ImageFont

    for path in FONT_CANDIDATES:
        if Path(path).exists():
            return ImageFont.truetype(path, size=size)
    return ImageFont.load_default()


def composite_cover(bg_path: Path, out_path: Path, title: str, subtitle: str = "", badge: str = DEFAULT_BADGE) -> Path:
    from PIL import Image, ImageDraw

    target_w, target_h = 900, 383
    img = Image.open(bg_path).convert("RGBA")
    # Center-crop to exact 900:383 aspect ratio
    src_ratio = img.width / img.height
    dst_ratio = target_w / target_h
    if src_ratio > dst_ratio:
        new_w = int(img.height * dst_ratio)
        left = (img.width - new_w) // 2
        img = img.crop((left, 0, left + new_w, img.height))
    else:
        new_h = int(img.width / dst_ratio)
        top = (img.height - new_h) // 2
        img = img.crop((0, top, img.width, top + new_h))
    img = img.resize((target_w, target_h), Image.Resampling.LANCZOS)

    # Dark left-to-right gradient scrim for crisp text readability
    overlay = Image.new("RGBA", (target_w, target_h), (0, 0, 0, 0))
    draw_ov = ImageDraw.Draw(overlay)
    for x in range(target_w):
        alpha = int(215 * max(0.28, 1.0 - (x / target_w) * 0.78))
        draw_ov.line([(x, 0), (x, target_h)], fill=(12, 27, 42, alpha))
    img = Image.alpha_composite(img, overlay)

    draw = ImageDraw.Draw(img)
    f_badge = _load_font(20)
    f_title = _load_font(48 if len(title) <= 14 else 40)
    f_sub = _load_font(24)

    # Brand pill badge
    if badge:
        bbox = draw.textbbox((0, 0), badge, font=f_badge)
        text_w = bbox[2] - bbox[0]
        text_h = bbox[3] - bbox[1]
        pad_x, pad_y = 20, 8
        pill_x0, pill_y0 = 56, 48
        pill_x1 = pill_x0 + text_w + pad_x * 2
        pill_y1 = max(88, pill_y0 + text_h + pad_y * 2)
        draw.rounded_rectangle([(pill_x0, pill_y0), (pill_x1, pill_y1)], radius=20, fill=(0, 109, 174, 235))
        text_x = pill_x0 + pad_x - bbox[0]
        text_y = pill_y0 + (pill_y1 - pill_y0 - text_h) // 2 - bbox[1]
        draw.text((text_x, text_y), badge, font=f_badge, fill=(255, 255, 255, 255))

    # Title & subtitle
    draw.text((56, 128), title, font=f_title, fill=(255, 255, 255, 255))
    if subtitle:
        draw.text((56, 206), subtitle, font=f_sub, fill=(219, 234, 254, 240))

    # Bottom subtle accent rule
    draw.rectangle([(56, 326), (176, 332)], fill=(56, 189, 248, 255))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(out_path, quality=95)
    return out_path


def _free_comfy_vram(comfy_url: str) -> None:
    """Release cached Flux weights from GPU VRAM after generation so shared GPU jobs stay unblocked."""
    try:
        req = urllib.request.Request(
            f"{comfy_url.rstrip('/')}/free",
            data=json.dumps({"unload_models": True, "free_memory": True}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10):
            pass
    except Exception:
        pass


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate a 900x383 WeChat cover via ComfyUI Flux + PIL typography.")
    parser.add_argument("--title", required=True, help="Main Chinese/English title")
    parser.add_argument("--subtitle", default="", help="Secondary subtitle line")
    parser.add_argument("--badge", default=DEFAULT_BADGE)
    parser.add_argument("--prompt", default=DEFAULT_BG_PROMPT)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()

    LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(LOCK_PATH, "w") as lf:
        if fcntl is not None:
            fcntl.flock(lf, fcntl.LOCK_EX)
        wf = build_flux_workflow(args.prompt, prefix=f"cover_{int(time.time())}", seed=args.seed)
        try:
            raw_bg = _queue_and_wait(wf, COMFY_URL)
        finally:
            _free_comfy_vram(COMFY_URL)

    composite_cover(raw_bg, args.out, title=args.title, subtitle=args.subtitle, badge=args.badge)
    print(f"Generated cover: {args.out}")


if __name__ == "__main__":
    main()
