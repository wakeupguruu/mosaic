"""mosaic_reel.py - turn a folder of photos into a mosaic reel.

One half of the frame is the photo, the other half is a 6-fold kaleidoscope of the same photo rendered as
hexagon tiles. A new photo flashes in every few frames, and a line of text types itself letter by letter, each
letter coloured as a soft inverse of whatever is behind it. The clip ends right after the text is deleted, so it
loops cleanly.

Setup (once):
    pip install numpy opencv-python-headless Pillow imageio-ffmpeg
    (optional, for iPhone .heic photos: pip install pillow-heif)

Use:
    python mosaic_reel.py my_photos/
    python mosaic_reel.py my_photos/ -t "your line\\nsecond line" -f square --hero me.jpg -o reel.mp4
    python mosaic_reel.py --help        # all options

Formats: vertical 1080x1920 (Reels/TikTok/Shorts), square 1080x1080, wide 1920x1080.
"""
from __future__ import annotations

import argparse
import math
import os
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional, Sequence

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

try:  # iPhone photos (.heic) work out of the box when pillow-heif is present
    from pillow_heif import register_heif_opener

    register_heif_opener()
except Exception:  # pragma: no cover - optional
    pass

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff", ".heic", ".heif"}
__version__ = "0.1.0"
DEFAULT_TEXT = "am I a mosaic of\nall i have loved?"

FORMATS = {
    # name: (width, height, split)  split "v" = photo on top, mosaic below; "h" = photo left, mosaic right
    "vertical": (1080, 1920, "v"),
    "square": (1080, 1080, "h"),
    "wide": (1920, 1080, "h"),
}


@dataclass
class Settings:
    text: str = DEFAULT_TEXT
    format: str = "vertical"
    fps: int = 24
    cut: int = 3                      # frames per photo (it varies a little around this, like a real hand edit)
    hex_size: Optional[float] = None  # hexagon radius in px; default scales with the frame
    hero: Optional[str] = None        # photo that lands exactly as the last letter is typed
    seconds: float = 6.0              # clip length when there is no text
    focus_y: float = 0.45             # vertical crop focus for the photo half (0 top .. 1 bottom)
    grain: float = 3.5
    font: Optional[str] = None
    font_size: Optional[int] = None
    scale: float = 1.0                # 0.5 = quick half-resolution preview
    seed: int = 904
    audio: Optional[str] = None
    crf: int = 23                     # video quality: lower = better but bigger file (18 = near lossless)


# ---------------------------------------------------------------------------------------------------- photos
def find_photos(inputs: Sequence[str]) -> list[str]:
    """Expand files and folders into a sorted list of image paths."""
    out: list[str] = []
    for item in inputs:
        p = Path(item)
        if p.is_dir():
            out += sorted(str(f) for f in p.iterdir() if f.suffix.lower() in IMAGE_EXTS and not f.name.startswith("."))
        elif p.is_file():
            out.append(str(p))
        else:
            raise FileNotFoundError(f"not found: {item}")
    if not out:
        raise ValueError("no photos found - give a folder of .jpg/.png/.webp/.heic images")
    return out


def load(path: str) -> np.ndarray:
    im = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    im.thumbnail((2400, 2400))  # huge phone photos: no need to carry 50 MP around
    return np.asarray(im).astype(np.float32)


def cover(a: np.ndarray, w: int, h: int, fx: float = 0.5, fy: float = 0.5) -> np.ndarray:
    """Scale to fill w x h and crop, keeping the point (fx, fy) in view."""
    s = max(w / a.shape[1], h / a.shape[0])
    a = cv2.resize(a, (math.ceil(a.shape[1] * s) + 1, math.ceil(a.shape[0] * s) + 1), interpolation=cv2.INTER_AREA)
    x, y = int((a.shape[1] - w) * fx), int((a.shape[0] - h) * fy)
    return a[y:y + h, x:x + w].copy()


# ---------------------------------------------------------------------------------------------------- hexagons
def hex_labels(h: int, w: int, r: float) -> np.ndarray:
    """Label every pixel with the pointy-top hexagon (radius r) it falls in."""
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    q = (math.sqrt(3) / 3 * xx - yy / 3) / r
    rr = (2 / 3 * yy) / r
    x, z = q, rr
    y = -x - z
    rx, ry, rz = np.round(x), np.round(y), np.round(z)
    dx, dy, dz = np.abs(rx - x), np.abs(ry - y), np.abs(rz - z)
    m1 = (dx > dy) & (dx > dz)
    m2 = ~m1 & (dy > dz)
    rx = np.where(m1, -ry - rz, rx)
    rz = np.where(~m1 & ~m2, -rx - ry, rz)
    lab = (rz.astype(np.int64) + 10000) * 40000 + (rx.astype(np.int64) + 10000)
    _, lab = np.unique(lab.ravel(), return_inverse=True)
    return lab.reshape(h, w)


def hexify(img: np.ndarray, lab: np.ndarray, n: int) -> np.ndarray:
    """Fill every hexagon with the mean colour under it."""
    flat = img.reshape(-1, 3)
    L = lab.ravel()
    cnt = np.bincount(L, minlength=n).astype(np.float32) + 1e-6
    means = np.stack([np.bincount(L, flat[:, k], minlength=n) / cnt for k in range(3)], -1)
    return means[lab]


class Kaleido:
    """6-fold mirror kaleidoscope centred in an h x w frame."""

    def __init__(self, h: int, w: int):
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        dx, dy = xx - w / 2, yy - h / 2
        self.r = np.sqrt(dx ** 2 + dy ** 2)
        th = np.mod(np.arctan2(dy, dx), math.pi / 3)
        self.th = np.where(th > math.pi / 6, math.pi / 3 - th, th)  # mirror inside each 60 degree wedge

    def __call__(self, src: np.ndarray, cx: float, cy: float, s: float, rot: float) -> np.ndarray:
        sx = (cx + self.r * s * np.cos(self.th + rot)).astype(np.float32)
        sy = (cy + self.r * s * np.sin(self.th + rot)).astype(np.float32)
        return cv2.remap(src, sx, sy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)


# ---------------------------------------------------------------------------------------------------- typing
def typing_schedule(text: str, fps: int, seed: int = 7) -> tuple[np.ndarray, int]:
    """Characters on screen for every frame: uneven keystrokes, a pause after spaces and before a new line, the
    finished text held for a beat, then fast backspacing (one character per frame) back to empty.
    Returns (counts, frame where typing finishes)."""
    r = np.random.default_rng(seed)
    k_fps = fps / 24
    steps: list[int] = []
    for i, ch in enumerate(text):
        step = int(r.choice([2, 3, 3, 3, 4, 4, 5, 6]))
        if ch == " ":
            step += int(r.integers(2, 5))
        if ch == "\n":
            step = 1
        if i + 1 < len(text) and text[i + 1] == "\n":
            step += 14  # thinking before the next line
        steps.append(max(1, round(step * k_fps)))
    start = max(1, round(3 * k_fps))
    done = start + sum(steps)
    hold = round(0.55 * fps)
    total = done + hold + len(text) + 2
    n = np.zeros(total, int)
    f = start
    for k, st in enumerate(steps, 1):
        n[f:] = k
        f += st
    for i in range(len(text) + 1):
        fi = done + hold + i
        n[fi:] = len(text) - i
    return n, done


class TextLayer:
    """Draws the visible part of the text as a white mask. The first line re-centres while it is typed; once a
    second line starts every line sits at its final place: lines are justified across the widest line."""

    def __init__(self, text: str, w: int, h: int, cy: float, font_path: str, size: Optional[int]):
        self.text, self.w, self.h = text, w, h
        lines = text.split("\n")
        size = size or int(min(w, h) * 0.104)
        while True:  # shrink until the widest line fits
            font = ImageFont.truetype(font_path, size)
            widest = max(font.getlength(l) for l in lines)
            if widest <= w * 0.88 or size <= 12:
                break
            size -= 2
        self.font, self.size = font, size
        self.block_w = widest
        self.left = (w - widest) / 2
        lh = size * 1.16
        top = cy - lh * (len(lines) - 1) / 2  # baseline of line 1, block centred on cy
        self.baselines = [top + size * 0.36 + i * lh for i in range(len(lines))]
        self.full_lines = lines
        self._cache: dict = {}

    def __call__(self, n: int, deleting: bool):
        """(mask crop, y0, x0) for the area that holds text, or None when nothing is on screen."""
        key = (n, deleting)
        if key not in self._cache:
            if len(self._cache) > 8:
                self._cache.clear()
            m = self._draw(n, deleting)
            ys, xs = np.nonzero(m > 0)
            if len(ys) == 0:
                self._cache[key] = None
            else:
                pad = 48
                y0, y1 = max(0, ys.min() - pad), min(self.h, ys.max() + pad)
                x0, x1 = max(0, xs.min() - pad), min(self.w, xs.max() + pad)
                self._cache[key] = (m[y0:y1, x0:x1], y0, x0)
        return self._cache[key]

    def _draw(self, n: int, deleting: bool) -> np.ndarray:
        m = Image.new("L", (self.w, self.h), 0)
        d = ImageDraw.Draw(m)
        f = self.font
        lines = self.text[:n].split("\n")
        multi = deleting or len(lines) > 1
        for li, line in enumerate(lines):
            if not line:
                continue
            y = self.baselines[li]
            full = self.full_lines[li]
            if not multi:  # still typing the only line on screen: keep it centred
                d.text(((self.w - f.getlength(line)) / 2, y), line, font=f, fill=255, anchor="ls")
                continue
            full_words = [x for x in full.split(" ") if x]
            words = [x for x in line.split(" ") if x]
            justify = len(full_words) > 1 and f.getlength(full) >= self.block_w * 0.6
            if not justify:
                x0 = (self.w - f.getlength(full)) / 2
                d.text((x0, y), line, font=f, fill=255, anchor="ls")
                continue
            # justified: each word sits where it will be in the finished line
            gap = (self.block_w - sum(f.getlength(x) for x in full_words)) / (len(full_words) - 1)
            x = self.left
            for wi, word in enumerate(words):
                d.text((x, y), word, font=f, fill=255, anchor="ls")
                x += f.getlength(full_words[wi]) + gap
        return np.asarray(m).astype(np.float32) / 255


def ink(frame: np.ndarray) -> np.ndarray:
    """Letter colour = a softened inverse of what is behind it, like a difference blend."""
    h, w = frame.shape[:2]
    sm = cv2.resize(frame, (max(1, w // 4), max(1, h // 4)), interpolation=cv2.INTER_AREA)
    sm = cv2.GaussianBlur(sm, (0, 0), 5)
    soft = cv2.resize(sm, (w, h), interpolation=cv2.INTER_LINEAR)
    inv = 255 - (0.8 * soft + 0.2 * frame)
    lb = soft.mean(-1, keepdims=True)
    li = inv.mean(-1, keepdims=True)
    push = np.where(np.abs(li - lb) < 80, np.where(lb < 128, 80, -80), 0)  # mid greys: push apart for contrast
    return np.clip(inv + push, 0, 255)


# ---------------------------------------------------------------------------------------------------- font
BOLD_FONTS = [  # first one found is used; pass --font to choose your own
    "C:/Windows/Fonts/segoeuib.ttf", "C:/Windows/Fonts/arialbd.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf", "/Library/Fonts/Arial Bold.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
]


def default_font() -> str:
    for f in BOLD_FONTS:
        if os.path.exists(f):
            return f
    try:  # matplotlib ships DejaVu Sans Bold
        import matplotlib

        f = Path(matplotlib.get_data_path()) / "fonts" / "ttf" / "DejaVuSans-Bold.ttf"
        if f.exists():
            return str(f)
    except Exception:
        pass
    raise RuntimeError("no bold font found - pass one with --font path/to/font.ttf")


# ---------------------------------------------------------------------------------------------------- ffmpeg
def ffmpeg_exe() -> str:
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        exe = shutil.which("ffmpeg")
        if not exe:
            raise RuntimeError("ffmpeg not found - run: pip install imageio-ffmpeg")
        return exe


# ---------------------------------------------------------------------------------------------------- render
def render(photos: Sequence[str], out: str, s: Settings = Settings(),
           progress: Optional[Callable[[int, int], None]] = None) -> str:
    if s.format not in FORMATS:
        raise ValueError(f"format must be one of {', '.join(FORMATS)}")
    W, H, split = FORMATS[s.format]
    W, H = int(W * s.scale) // 2 * 2, int(H * s.scale) // 2 * 2
    pw, ph = (W, H // 2) if split == "v" else (W // 2, H)
    rng = np.random.default_rng(s.seed)

    paths = list(photos)
    rng.shuffle(paths)
    hero = s.hero
    if hero and hero not in paths:
        paths.append(hero)
    rest = [p for p in paths if p != hero] or paths

    text = s.text.replace("\\n", "\n").strip("\n")
    fps = s.fps
    if text:
        counts, done = typing_schedule(text, fps)
        total = len(counts)
    else:
        total = max(1, round(s.seconds * fps))
        counts, done = np.zeros(total, int), total // 2

    # cut lengths: mostly `cut` frames, sometimes one more or one less
    cut = max(1, s.cut)
    choices = [cut, cut, cut, cut, max(1, cut - 1), cut + 1]
    starts, f = [], 0
    while f < total + cut + 2:
        starts.append(f)
        f += int(rng.choice(choices))
    slot_of = np.searchsorted(starts, np.arange(total + 2), side="right") - 1
    order = [rest[i % len(rest)] for i in range(len(starts))]
    if hero:
        order[slot_of[min(done, total - 1)]] = hero

    r = s.hex_size or 17 * min(pw, ph) / 960
    lab = hex_labels(ph, pw, r)
    nlab = int(lab.max()) + 1
    kal = Kaleido(ph, pw)
    cy = H / 2 if split == "v" else H * 0.46
    layer = TextLayer(text, W, H, cy, s.font or default_font(), s.font_size and int(s.font_size * s.scale)) if text else None

    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    cmd = [ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
           "-r", str(fps), "-i", "-"]
    if s.audio:
        cmd += ["-i", s.audio, "-map", "0:v", "-map", "1:a", "-c:a", "aac", "-b:a", "192k", "-shortest"]
    cmd += ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", str(s.crf), "-preset", "slow",
            "-movflags", "+faststart", out]
    ff = subprocess.Popen(cmd, stdin=subprocess.PIPE)

    cache: dict[int, tuple[np.ndarray, np.ndarray]] = {}

    grains = [rng.standard_normal((H, W), dtype=np.float32) * s.grain for _ in range(6)] if s.grain else None

    def get(slot: int):
        if slot not in cache:
            if len(cache) > 3:
                cache.pop(min(cache))
            src = load(order[slot])
            photo = cover(src, pw, ph, 0.5, s.focus_y)
            big = cover(src, int(pw * 1.3), int(ph * 1.3))
            cx = big.shape[1] * rng.uniform(0.35, 0.65)
            cy0 = big.shape[0] * rng.uniform(0.35, 0.65)
            k = kal(big, cx, cy0, rng.uniform(0.55, 1.05), rng.uniform(0, math.pi / 3) + slot * 0.04)
            cache[slot] = (photo, hexify(k, lab, nlab))
        return cache[slot]

    try:
        for fi in range(total):
            photo, _ = get(slot_of[fi])
            _, mos = get(slot_of[fi + 1])  # the mosaic half cuts one frame early - feels snappier
            fr = np.empty((H, W, 3), np.float32)
            if split == "v":
                fr[:ph] = photo
                fr[ph:ph * 2] = mos
                fr[ph * 2:] = mos[-1:]
            else:
                fr[:, :pw] = photo
                fr[:, pw:pw * 2] = mos
                fr[:, pw * 2:] = mos[:, -1:]
            if grains:
                fr += grains[fi % len(grains)][..., None]
            t = layer(int(counts[fi]), fi > done) if layer is not None and counts[fi] else None
            if t is not None:
                m, y0, x0 = t
                y1, x1 = y0 + m.shape[0], x0 + m.shape[1]
                m = m[..., None] * 0.96
                crop = fr[y0:y1, x0:x1]
                fr[y0:y1, x0:x1] = crop * (1 - m) + ink(crop) * m
            ff.stdin.write(np.clip(fr, 0, 255).astype(np.uint8).tobytes())
            if progress:
                progress(fi + 1, total)
    finally:
        ff.stdin.close()
        ff.wait()
    if ff.returncode != 0:
        raise RuntimeError("ffmpeg failed to write the video")
    return out


# ---------------------------------------------------------------------------------------------------- command line
def main(argv=None) -> int:
    p = argparse.ArgumentParser(
        prog="mosaic_reel.py",
        description="Turn a folder of photos into a mosaic reel: photo on one half, hexagon kaleidoscope on the "
                    "other, with a line of text that types itself.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    p.add_argument("photos", nargs="+", help="folder(s) and/or image files")
    p.add_argument("-o", "--out", default="mosaic_reel.mp4", help="output .mp4")
    p.add_argument("-t", "--text", default=DEFAULT_TEXT.replace("\n", "\\n"),
                   help='text to type; use \\n for a new line, "" for no text')
    p.add_argument("-f", "--format", choices=list(FORMATS), default="vertical",
                   help="vertical 1080x1920 (Reels/TikTok), square 1080x1080, wide 1920x1080")
    p.add_argument("--hero", help="photo that lands exactly when the last letter is typed (e.g. a selfie)")
    p.add_argument("--fps", type=int, default=24)
    p.add_argument("--cut", type=int, default=3, help="frames each photo stays on screen (higher = slower)")
    p.add_argument("--hex-size", type=float, help="hexagon radius in px (default scales with the frame)")
    p.add_argument("--seconds", type=float, default=6.0, help="clip length when --text is empty")
    p.add_argument("--focus-y", type=float, default=0.45, help="crop focus for the photo half, 0=top 1=bottom")
    p.add_argument("--grain", type=float, default=3.5, help="film grain strength, 0 = off")
    p.add_argument("--font", help="path to a .ttf/.otf font (default: Inter Bold, bundled)")
    p.add_argument("--font-size", type=int, help="text size in px (default: auto-fit)")
    p.add_argument("--audio", help="audio file to add (cut to the video length)")
    p.add_argument("--quality", type=int, default=23, help="video quality 15-30: lower = sharper but bigger file")
    p.add_argument("--seed", type=int, default=904, help="change it for a different shuffle")
    p.add_argument("--preview", action="store_true", help="fast half-resolution render to check timing")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    a = p.parse_args(argv)

    try:
        photos = find_photos(a.photos)
    except (FileNotFoundError, ValueError) as e:
        p.error(str(e))
    if a.hero:
        photos = [x for x in photos if x != a.hero]
    s = Settings(text=a.text, format=a.format, fps=a.fps, cut=a.cut, hex_size=a.hex_size, hero=a.hero,
                 seconds=a.seconds, focus_y=a.focus_y, grain=a.grain, font=a.font, font_size=a.font_size,
                 scale=0.5 if a.preview else 1.0, seed=a.seed, audio=a.audio, crf=a.quality)
    print(f"{len(photos)} photos -> {a.out} ({a.format}{', preview' if a.preview else ''})")
    t0 = time.time()

    def bar(i, n):
        if i == n or i % 5 == 0:
            done = int(30 * i / n)
            sys.stdout.write(f"\r[{'#' * done}{'.' * (30 - done)}] {i}/{n} frames")
            sys.stdout.flush()

    render(photos, a.out, s, progress=bar)
    print(f"\nsaved {a.out} in {time.time() - t0:.0f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
