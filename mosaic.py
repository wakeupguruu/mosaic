"""mosaic.py - turn a photo into a hexagon kaleidoscope mosaic.

Setup (once):   pip install numpy opencv-python-headless Pillow
Use:            python mosaic.py photo.jpg                 -> photo_mosaic.jpg
                python mosaic.py photo.jpg --both          -> photo on top, mosaic below
                python mosaic.py photo.jpg --seed 5        -> a different look (try 1, 2, 3 ...)
                python mosaic.py photo.jpg --hex-size 30   -> bigger tiles

Options: -o OUT   --seed N   --hex-size PX   --zoom 0.5-1.2 (lower = bigger shapes)   --both
"""
import argparse
import math
import os

import cv2
import numpy as np
from PIL import Image, ImageOps


def hex_labels(h, w, r):
    """Label every pixel with the hexagon (radius r) it falls in."""
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    x = (math.sqrt(3) / 3 * xx - yy / 3) / r
    z = (2 / 3 * yy) / r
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


def hexify(img, lab):
    """Fill every hexagon with the average colour under it."""
    n = lab.max() + 1
    flat, L = img.reshape(-1, 3), lab.ravel()
    cnt = np.bincount(L, minlength=n).astype(np.float32) + 1e-6
    means = np.stack([np.bincount(L, flat[:, k], minlength=n) / cnt for k in range(3)], -1)
    return means[lab]


def kaleidoscope(img, cx, cy, zoom, rot):
    """6-fold mirror kaleidoscope of img, centred in a frame the same size."""
    h, w = img.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    dx, dy = xx - w / 2, yy - h / 2
    r = np.sqrt(dx ** 2 + dy ** 2)
    th = np.mod(np.arctan2(dy, dx), math.pi / 3)
    th = np.where(th > math.pi / 6, math.pi / 3 - th, th)  # mirror inside each 60 degree wedge
    sx = (cx + r * zoom * np.cos(th + rot)).astype(np.float32)
    sy = (cy + r * zoom * np.sin(th + rot)).astype(np.float32)
    return cv2.remap(img, sx, sy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)


def main():
    p = argparse.ArgumentParser(description="Turn a photo into a hexagon kaleidoscope mosaic.")
    p.add_argument("photo")
    p.add_argument("-o", "--out", help="output file (default: <photo>_mosaic.jpg)")
    p.add_argument("--seed", type=int, default=1, help="different number = different look")
    p.add_argument("--hex-size", type=float, help="tile size in pixels (default: scales with the photo)")
    p.add_argument("--zoom", type=float, help="0.5-1.2: lower = bigger shapes (default: random per seed)")
    p.add_argument("--both", action="store_true", help="show the photo on top and the mosaic below")
    a = p.parse_args()

    im = ImageOps.exif_transpose(Image.open(a.photo)).convert("RGB")
    im.thumbnail((1600, 1600))
    src = np.asarray(im).astype(np.float32)
    h, w = src.shape[:2]
    rng = np.random.default_rng(a.seed)
    zoom = a.zoom or rng.uniform(0.55, 1.05)
    cx, cy = w * rng.uniform(0.35, 0.65), h * rng.uniform(0.35, 0.65)
    rot = rng.uniform(0, math.pi / 3)

    r = a.hex_size or max(6, min(h, w) * 0.017)
    mosaic = hexify(kaleidoscope(src, cx, cy, zoom, rot), hex_labels(h, w, r))
    out = np.vstack([src, mosaic]) if a.both else mosaic

    path = a.out or os.path.splitext(a.photo)[0] + "_mosaic.jpg"
    Image.fromarray(np.clip(out, 0, 255).astype(np.uint8)).save(path, quality=95)
    print("saved", path)


if __name__ == "__main__":
    main()
