#!/usr/bin/env python3
"""ASTRAL AGE — procedural 60-second vertical pilot for an 80s New Age
space-magic fantasy series.

Everything in the video is generated from scratch by this program:
no footage, no sampled music, no borrowed art, no real people.
Rendering is numpy/PIL only (no per-pixel Python loops): each shot's
background is precomputed once as a float32 array, and per-frame
animation is a handful of cheap whole-array ops (np.roll, alpha
blends, small sprite pastes). Audio is synthesized with numpy.

Output: video.mp4 — H.264 + AAC, 1080x1920, 60 s, 24 fps.
"""
import math
import os
import subprocess
import sys
import wave

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 720, 1280            # internal render resolution (upscaled by ffmpeg)
OW, OH = 1080, 1920         # final output resolution
FPS = 24
DUR = 60.0
N_SHOTS = 8
SHOT_LEN = DUR / N_SHOTS
N_FRAMES = int(FPS * DUR)

HERE = os.path.dirname(os.path.abspath(__file__))
VIDEO_OUT = os.path.join(HERE, "video.mp4")
AUDIO_WAV = os.path.join(HERE, "_audio.wav")
FONT_PATH = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


# ---------------------------------------------------------------- helpers
def rgb(hexstr):
    """'#RRGGBB' -> float32 (r, g, b) in 0..255."""
    h = hexstr.lstrip("#")
    return np.array([int(h[i:i + 2], 16) for i in (0, 2, 4)], dtype=np.float32)


def vgrad(stops, w=W, h=H):
    """Vertical gradient through a list of (pos, color) stops -> (h, w, 3)."""
    ys = np.linspace(0.0, 1.0, h, dtype=np.float32)
    cols = np.zeros((h, 3), dtype=np.float32)
    pos = np.array([s[0] for s in stops], dtype=np.float32)
    arr = np.stack([s[1] for s in stops]).astype(np.float32)
    for c in range(3):
        cols[:, c] = np.interp(ys, pos, arr[:, c])
    return np.repeat(cols[:, None, :], w, axis=1)


def screen(base, layer):
    """Screen blend of two float32 arrays (values 0..255)."""
    return 255.0 - (255.0 - base) * (255.0 - layer) / 255.0


def pil_to_arr(img):
    return np.asarray(img.convert("RGB"), dtype=np.float32)


def arr_to_pil(arr):
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")


def rgba_to_arr(img):
    a = np.asarray(img, dtype=np.float32)
    return a[..., :3], a[..., 3:4] / 255.0


def nebula(base, rng, colors, n=16, blur=70, strength=0.85):
    """Soft coloured gas clouds: random ellipses on a small canvas,
    blurred and screen-blended onto the sky."""
    small = Image.new("RGB", (W // 6, H // 6), (0, 0, 0))
    d = ImageDraw.Draw(small)
    for _ in range(n):
        cx = rng.uniform(0, W // 6)
        cy = rng.uniform(0, H // 8)          # clouds live in the upper sky
        rx = rng.uniform(18, 55)
        ry = rng.uniform(8, 26)
        col = colors[rng.integers(len(colors))]
        d.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=tuple(int(v) for v in col))
    small = small.filter(ImageFilter.GaussianBlur(blur // 6))
    layer = np.asarray(small.resize((W, H), Image.BICUBIC), dtype=np.float32)
    return screen(base, layer * strength)


def starfield(rng, n=260, bright=14):
    """Sparse star layer (float32) plus a few bright hero stars."""
    layer = np.zeros((H, W, 3), dtype=np.float32)
    xs = rng.integers(0, W, n)
    ys = rng.integers(0, int(H * 0.75), n)
    vals = rng.uniform(90, 230, n).astype(np.float32)
    layer[ys, xs] = vals[:, None]
    # a few hero stars with a tiny cross sparkle
    for _ in range(bright):
        x = int(rng.integers(20, W - 20))
        y = int(rng.integers(20, int(H * 0.6)))
        layer[y - 2:y + 3, x] = 255.0
        layer[y, x - 2:x + 3] = 255.0
        layer[y - 1:y + 2, x - 1:x + 2] = 255.0
    return layer


def draw_planet(img, cx, cy, r, base_col, band_cols, ring=True):
    """Ringed planet with horizontal bands, drawn with PIL."""
    d = ImageDraw.Draw(img, "RGBA")
    # glow halo
    halo = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    hd = ImageDraw.Draw(halo)
    hd.ellipse([cx - r * 1.7, cy - r * 1.7, cx + r * 1.7, cy + r * 1.7],
               fill=(150, 90, 200, 60))
    halo = halo.filter(ImageFilter.GaussianBlur(30))
    img.alpha_composite(halo)
    # disc with bands (clip to circle via mask)
    disc = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dd = ImageDraw.Draw(disc)
    dd.ellipse([cx - r, cy - r, cx + r, cy + r], fill=tuple(int(v) for v in base_col) + (255,))
    for k, bc in enumerate(band_cols):
        by = cy - r + (k + 0.7) * (2 * r) / (len(band_cols) + 0.6)
        bh = r * 0.16
        dd.ellipse([cx - r, by - bh, cx + r, by + bh],
                   fill=tuple(int(v) for v in bc) + (170,))
    mask = Image.new("L", (W, H), 0)
    md = ImageDraw.Draw(mask)
    md.ellipse([cx - r, cy - r, cx + r, cy + r], fill=255)
    disc.putalpha(Image.composite(disc.split()[3], Image.new("L", (W, H), 0), mask))
    img.alpha_composite(disc)
    if ring:
        ring_img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        rd = ImageDraw.Draw(ring_img)
        rd.ellipse([cx - r * 1.9, cy - r * 0.42, cx + r * 1.9, cy + r * 0.42],
                   outline=(225, 200, 255, 220), width=10)
        rd.ellipse([cx - r * 1.55, cy - r * 0.32, cx + r * 1.55, cy + r * 0.32],
                   outline=(190, 160, 235, 160), width=6)
        ring_img = ring_img.rotate(-18, center=(cx, cy), resample=Image.BICUBIC)
        img.alpha_composite(ring_img)
    # terminator shading: soft dark crescent on the lower-left
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(sh)
    sd.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(10, 8, 30, 90))
    sh = sh.filter(ImageFilter.GaussianBlur(18))
    img.alpha_composite(sh)


def draw_pyramid(img, cx, base_y, hw, hh):
    """Chrome pyramid: two facets + bright edge."""
    d = ImageDraw.Draw(img, "RGBA")
    apex = (cx, base_y - hh)
    d.polygon([apex, (cx - hw, base_y), (cx, base_y)], fill=(150, 158, 180, 255))
    d.polygon([apex, (cx, base_y), (cx + hw, base_y)], fill=(225, 230, 245, 255))
    d.line([apex, (cx, base_y)], fill=(255, 255, 255, 255), width=4)
    d.line([(cx - hw, base_y), (cx + hw, base_y)], fill=(240, 244, 252, 255), width=3)


def draw_sigil(img, cx, cy, r, color=(255, 120, 220)):
    """Concentric glowing sigil rings with rune ticks."""
    d = ImageDraw.Draw(img, "RGBA")
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    for rr, wdt, alpha in ((r, 6, 255), (r * 0.72, 4, 220), (r * 0.45, 8, 200)):
        gd.ellipse([cx - rr, cy - rr, cx + rr, cy + rr],
                   outline=color + (alpha,), width=wdt)
    for k in range(24):
        a = 2 * math.pi * k / 24
        x1 = cx + (r * 0.80) * math.cos(a)
        y1 = cy + (r * 0.80) * math.sin(a)
        x2 = cx + (r * 0.94) * math.cos(a)
        y2 = cy + (r * 0.94) * math.sin(a)
        gd.line([(x1, y1), (x2, y2)], fill=color + (230,), width=5)
    glow = glow.filter(ImageFilter.GaussianBlur(4))
    img.alpha_composite(glow)
    # inner star polygon
    pts = []
    for k in range(10):
        rr = r * 0.42 if k % 2 == 0 else r * 0.18
        a = -math.pi / 2 + k * math.pi / 5
        pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
    d.polygon(pts, outline=(255, 220, 245, 255), width=4)


def draw_crystals(img, rng, ground_y, n=14):
    """Cluster of faceted crystal shards rising from ground_y."""
    d = ImageDraw.Draw(img, "RGBA")
    for _ in range(n):
        cx = rng.uniform(10, W - 10)
        wdt = rng.uniform(18, 55)
        hgt = rng.uniform(120, 420)
        lean = rng.uniform(-30, 30)
        top = (cx + lean, ground_y - hgt)
        base_l = (cx - wdt, ground_y + rng.uniform(0, 30))
        base_r = (cx + wdt, ground_y + rng.uniform(0, 30))
        hue = rng.uniform(0.0, 1.0)
        if hue < 0.5:
            c1, c2 = (140, 120, 220, 235), (210, 180, 255, 235)
        else:
            c1, c2 = (90, 200, 220, 235), (170, 240, 250, 235)
        d.polygon([top, base_l, (cx, ground_y + 10)], fill=c1)
        d.polygon([top, (cx, ground_y + 10), base_r], fill=c2)
        d.line([top, (cx, ground_y + 10)], fill=(255, 255, 255, 255), width=3)


def draw_obelisk(img, cx, base_y, wdt=70, hgt=520):
    d = ImageDraw.Draw(img, "RGBA")
    d.polygon([(cx - wdt, base_y), (cx - wdt * 0.55, base_y - hgt),
               (cx, base_y - hgt - 46), (cx + wdt * 0.55, base_y - hgt),
               (cx + wdt, base_y)],
              fill=(200, 206, 224, 255))
    d.polygon([(cx, base_y - hgt - 46), (cx + wdt * 0.55, base_y - hgt),
               (cx + wdt, base_y), (cx, base_y)],
              fill=(235, 238, 250, 255))
    d.line([(cx, base_y - hgt - 46), (cx, base_y)], fill=(255, 255, 255, 255), width=3)


def draw_aurora(base, rng, colors, y_band=(180, 620)):
    """Wavy aurora ribbons, blurred and screen-blended."""
    rib = Image.new("RGB", (W, H), (0, 0, 0))
    d = ImageDraw.Draw(rib)
    y0, y1 = y_band
    for ci, col in enumerate(colors):
        amp = rng.uniform(28, 60)
        wl = rng.uniform(180, 320)
        ph = rng.uniform(0, 6.28)
        amp2 = rng.uniform(14, 30)
        wl2 = rng.uniform(150, 300)
        ph2 = rng.uniform(0, 6.28)
        yc = y0 + ci * (y1 - y0) / max(1, len(colors) - 1)
        pts_top, pts_bot = [], []
        for x in range(0, W + 8, 8):
            y = yc + amp * math.sin(2 * math.pi * x / wl + ph)
            pts_top.append((x, y))
            # smooth lower edge: a second slow sine, not per-step noise
            # (per-step randomness made the ribbons look jagged)
            pts_bot.append((x, y + 36 + amp2 * math.sin(2 * math.pi * x / wl2 + ph2)))
        d.polygon(pts_top + pts_bot[::-1], fill=tuple(int(v) for v in col))
    rib = rib.filter(ImageFilter.GaussianBlur(16))
    layer = np.asarray(rib, dtype=np.float32)
    return screen(base, layer * 0.9)


def radial_glow_sprite(size, color, peak=255.0):
    """Small radial-gradient glow sprite (rgb, alpha) for additive pasting."""
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
    r = np.sqrt((xx - size / 2) ** 2 + (yy - size / 2) ** 2) / (size / 2)
    a = np.clip(1.0 - r, 0, 1) ** 2 * peak / 255.0
    rgb_arr = np.zeros((size, size, 3), dtype=np.float32)
    rgb_arr[:] = np.asarray(color, dtype=np.float32)
    return rgb_arr, a


_GLOW_CACHE = {}


def paste_glow(frame, sprite_rgb, sprite_a, cx, cy, scale=1.0, strength=1.0):
    """Additively paste a glow sprite centred at (cx, cy).
    The resized sprite is cached per (sprite id, scale) so the per-frame
    cost is only the small region blend."""
    s = sprite_a.shape[0]
    wdt = int(s * scale)
    if wdt < 4:
        return
    key = (id(sprite_rgb), wdt)
    cached = _GLOW_CACHE.get(key)
    if cached is None:
        rgb_s = np.asarray(Image.fromarray(np.clip(sprite_rgb, 0, 255).astype(np.uint8)).resize((wdt, wdt), Image.BICUBIC), dtype=np.float32)
        a_s = np.asarray(Image.fromarray((np.clip(sprite_a, 0, 1) * 255).astype(np.uint8)).resize((wdt, wdt), Image.BICUBIC), dtype=np.float32) / 255.0
        cached = (rgb_s, a_s)
        _GLOW_CACHE[key] = cached
    rgb_s, a_s = cached
    x0 = int(cx - wdt / 2)
    y0 = int(cy - wdt / 2)
    fx0, fy0 = max(0, x0), max(0, y0)
    fx1, fy1 = min(W, x0 + wdt), min(H, y0 + wdt)
    if fx1 <= fx0 or fy1 <= fy0:
        return
    sx0, sy0 = fx0 - x0, fy0 - y0
    sx1, sy1 = sx0 + (fx1 - fx0), sy0 + (fy1 - fy0)
    frame[fy0:fy1, fx0:fx1] += (rgb_s[sy0:sy1, sx0:sx1] * (a_s[sy0:sy1, sx0:sx1] * strength)[..., None])


# ---------------------------------------------------------------- traveller & title
def make_traveller(pose="stand", height=520, rim=(120, 220, 255)):
    """Hooded traveller silhouette as (alpha mask, rim mask), full-canvas
    float32 arrays. Poses: stand, walk, reach."""
    tw, th = 320, 620
    img = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    cx = tw // 2
    # cloak: wide at the hem, narrow at the shoulders
    hem_y = th - 12
    sh_y = 190
    d.polygon([(cx - 52, sh_y), (cx + 52, sh_y), (cx + 118, hem_y),
               (cx - 118, hem_y)], fill=(255, 255, 255, 255))
    # hood + head shadow
    d.ellipse([cx - 58, 52, cx + 58, 168], fill=(255, 255, 255, 255))
    d.polygon([(cx - 58, 120), (cx + 58, 120), (cx + 40, sh_y + 6),
               (cx - 40, sh_y + 6)], fill=(255, 255, 255, 255))
    d.ellipse([cx - 26, 96, cx + 26, 152], fill=(0, 0, 0, 0))  # face void
    # arms
    if pose == "reach":
        d.line([(cx - 46, sh_y + 30), (cx - 118, 40)], fill=(255, 255, 255, 255), width=26)
        d.line([(cx + 46, sh_y + 30), (cx + 118, 40)], fill=(255, 255, 255, 255), width=26)
    elif pose == "walk":
        d.line([(cx - 46, sh_y + 30), (cx - 96, sh_y + 150)], fill=(255, 255, 255, 255), width=24)
        d.line([(cx + 46, sh_y + 30), (cx + 92, sh_y + 120)], fill=(255, 255, 255, 255), width=24)
        # walking hem split (erase a triangle so the stride reads)
        d.polygon([(cx - 118, hem_y), (cx - 20, hem_y), (cx - 46, hem_y - 90)],
                  fill=(0, 0, 0, 0))
    else:  # stand: arms at sides, one hand holds a small staff
        d.line([(cx - 48, sh_y + 30), (cx - 66, sh_y + 170)], fill=(255, 255, 255, 255), width=22)
        d.line([(cx + 48, sh_y + 30), (cx + 66, sh_y + 170)], fill=(255, 255, 255, 255), width=22)
        d.line([(cx + 96, 120), (cx + 96, hem_y - 40)], fill=(255, 255, 255, 255), width=8)
        d.ellipse([cx + 80, 96, cx + 112, 128], fill=(255, 255, 255, 255))
    img = img.resize((int(tw * height / th), height), Image.LANCZOS)
    alpha = np.asarray(img.split()[3], dtype=np.float32) / 255.0
    # rim light: edge of the silhouette
    eroded = np.asarray(img.filter(ImageFilter.MinFilter(7)).split()[3], dtype=np.float32) / 255.0
    rim_mask = np.clip(alpha - eroded, 0, 1)
    return alpha, rim_mask, np.asarray(rim, dtype=np.float32)


def place_mask(mask, cx, bottom_y):
    """Place a small mask array onto a full-canvas float32 array."""
    full = np.zeros((H, W), dtype=np.float32)
    mh, mw = mask.shape
    x0 = int(cx - mw / 2)
    y0 = int(bottom_y - mh)
    fx0, fy0 = max(0, x0), max(0, y0)
    fx1, fy1 = min(W, x0 + mw), min(H, y0 + mh)
    if fx1 <= fx0 or fy1 <= fy0:
        return full
    full[fy0:fy1, fx0:fx1] = mask[fy0 - y0:fy1 - y0, fx0 - x0:fx1 - x0]
    return full


def make_title(text, y, size=74, color=(255, 240, 250), glow=(255, 80, 200)):
    """Glowing title -> (rgb float32 (H,W,3), alpha float32 (H,W))."""
    font = ImageFont.truetype(FONT_PATH, size)
    # letter-spaced text on its own canvas
    tmp = Image.new("RGBA", (W, 160), (0, 0, 0, 0))
    td = ImageDraw.Draw(tmp)
    x = 0
    widths = []
    for ch in text:
        bbox = td.textbbox((0, 0), ch, font=font)
        widths.append(bbox[2] - bbox[0])
    total = sum(widths) + 14 * (len(text) - 1)
    x = (W - total) // 2
    for ch, wdt in zip(text, widths):
        td.text((x, 10), ch, font=font, fill=color + (255,))
        x += wdt + 14
    # glow layer: same text in glow colour, heavily blurred
    g = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(g)
    x = (W - total) // 2
    for ch, wdt in zip(text, widths):
        gd.text((x, y + 10), ch, font=font, fill=glow + (255,))
        x += wdt + 14
    g = g.filter(ImageFilter.GaussianBlur(12))
    # core text layer
    core = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    core.paste(tmp, (0, y), tmp)
    # composite glow first, then the sharp core on top (alpha_composite
    # keeps transparent pixels transparent; plain paste would erase glow)
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    layer.alpha_composite(g)
    layer.alpha_composite(core)
    rgb_arr, alpha = rgba_to_arr(layer)
    return rgb_arr, alpha[..., 0]


# ---------------------------------------------------------------- shot builder
def build_shot(i, rng):
    """Precompute everything shot i needs. Returns a dict of layers."""
    shot = {"drift": 0, "twinkle_phase": float(rng.uniform(0, 6.28)),
            "traveller": None, "title": None, "glow": [], "bob": 0.0}
    if i == 0:
        # 1 — chrome hill, ringed planet, nebula sky, traveller, title
        base = vgrad([(0.0, rgb("#0b0626")), (0.45, rgb("#3a1160")),
                      (0.75, rgb("#a8327d")), (1.0, rgb("#1c0b33"))])
        base = nebula(base, rng, [rgb("#ff5da2"), rgb("#7a4dff"), rgb("#2fd4ff")], n=18)
        overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        draw_planet(overlay, 500, 300, 150, rgb("#c98ae0"),
                    [rgb("#8a5fc0"), rgb("#e0a0d8"), rgb("#6a4a9e")])
        # chrome hill
        hill = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        hd = ImageDraw.Draw(hill)
        hd.polygon([(0, 1080), (180, 980), (420, 1030), (720, 960), (720, 1280), (0, 1280)],
                   fill=(120, 128, 150, 255))
        hd.polygon([(0, 1080), (180, 980), (420, 1030), (720, 960), (720, 1000),
                    (420, 1070), (180, 1020), (0, 1120)], fill=(205, 212, 230, 255))
        hd.line([(0, 1080), (180, 980), (420, 1030), (720, 960)],
                fill=(245, 248, 255, 255), width=4)
        overlay.alpha_composite(hill)
        o_rgb, o_a = rgba_to_arr(overlay)
        base = base * (1 - o_a) + o_rgb * o_a
        shot["stars"] = starfield(rng, 300, 16)
        a, rim_m, rim_c = make_traveller("stand", height=560)
        shot["traveller"] = (place_mask(a, 360, 1180), place_mask(rim_m, 360, 1180), rim_c)
        shot["title"] = make_title("ASTRAL AGE", 250)
        shot["drift"] = 10
        shot["glow"] = [(radial_glow_sprite(220, (255, 120, 210)), 360, 620, 1.6, 0.5)]
    elif i == 1:
        # 2 — nebula clouds + chrome pyramid
        base = vgrad([(0.0, rgb("#041a2e")), (0.5, rgb("#0a3a5c")),
                      (0.8, rgb("#123a6e")), (1.0, rgb("#050a18"))])
        base = nebula(base, rng, [rgb("#2fd4ff"), rgb("#4d7dff"), rgb("#ff7ad9")], n=22, strength=1.0)
        overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        draw_pyramid(overlay, 360, 1080, 260, 430)
        draw_pyramid(overlay, 130, 1120, 130, 210)
        draw_pyramid(overlay, 600, 1120, 120, 190)
        o_rgb, o_a = rgba_to_arr(overlay)
        base = base * (1 - o_a) + o_rgb * o_a
        shot["stars"] = starfield(rng, 340, 18)
        shot["drift"] = -8
        shot["glow"] = [(radial_glow_sprite(220, (120, 220, 255)), 360, 640, 1.4, 0.45)]
    elif i == 2:
        # 3 — glowing sigil portal
        base = vgrad([(0.0, rgb("#070313")), (0.55, rgb("#1a0b3d")),
                      (1.0, rgb("#050208"))])
        base = nebula(base, rng, [rgb("#8a4dff"), rgb("#ff5da2")], n=10, strength=0.7)
        overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        draw_sigil(overlay, 360, 560, 260, color=(255, 110, 220))
        # light beam below the portal
        beam = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        bd = ImageDraw.Draw(beam)
        bd.polygon([(300, 560), (420, 560), (560, 1280), (160, 1280)],
                   fill=(255, 110, 220, 70))
        beam = beam.filter(ImageFilter.GaussianBlur(18))
        overlay.alpha_composite(beam)
        o_rgb, o_a = rgba_to_arr(overlay)
        base = base * (1 - o_a) + o_rgb * o_a
        shot["stars"] = starfield(rng, 240, 12)
        shot["drift"] = 6
        shot["glow"] = [(radial_glow_sprite(260, (255, 110, 220)), 360, 560, 1.8, 0.55)]
    elif i == 3:
        # 4 — crystal forest + chrome obelisk, traveller walking
        base = vgrad([(0.0, rgb("#0d0524")), (0.5, rgb("#2a1150")),
                      (0.85, rgb("#12082e")), (1.0, rgb("#08041a"))])
        base = nebula(base, rng, [rgb("#7a4dff"), rgb("#2fd4ff")], n=12, strength=0.7)
        overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        draw_crystals(overlay, rng, 1180, n=16)
        draw_obelisk(overlay, 360, 1180, wdt=64, hgt=560)
        o_rgb, o_a = rgba_to_arr(overlay)
        base = base * (1 - o_a) + o_rgb * o_a
        shot["stars"] = starfield(rng, 220, 10)
        a, rim_m, rim_c = make_traveller("walk", height=430, rim=(150, 230, 255))
        shot["traveller"] = (place_mask(a, 250, 1180), place_mask(rim_m, 250, 1180), rim_c)
        shot["drift"] = -10
        shot["glow"] = [(radial_glow_sprite(200, (140, 200, 255)), 360, 700, 1.3, 0.4)]
    elif i == 4:
        # 5 — floating chrome orb + aurora
        base = vgrad([(0.0, rgb("#03182a")), (0.5, rgb("#07324a")),
                      (0.8, rgb("#0a4a3a")), (1.0, rgb("#020a12"))])
        base = draw_aurora(base, rng, [rgb("#2fffb0"), rgb("#2fd4ff"), rgb("#b06bff")])
        overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        # chrome sphere: radial highlight disc
        sph = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        sd = ImageDraw.Draw(sph)
        sd.ellipse([240, 420, 480, 660], fill=(225, 232, 245, 255))
        sd.ellipse([268, 448, 400, 560], fill=(255, 255, 255, 255))
        sd.ellipse([330, 540, 470, 650], fill=(90, 100, 130, 200))
        sph = sph.filter(ImageFilter.GaussianBlur(2))
        overlay.alpha_composite(sph)
        # reflective ground line
        od = ImageDraw.Draw(overlay)
        od.rectangle([0, 1060, W, 1280], fill=(10, 30, 44, 255))
        od.line([(0, 1060), (W, 1060)], fill=(120, 240, 220, 255), width=3)
        od.ellipse([300, 1080, 420, 1160], fill=(160, 200, 220, 90))
        o_rgb, o_a = rgba_to_arr(overlay)
        base = base * (1 - o_a) + o_rgb * o_a
        shot["stars"] = starfield(rng, 280, 14)
        shot["drift"] = 8
        shot["glow"] = [(radial_glow_sprite(240, (90, 255, 200)), 360, 540, 1.5, 0.5)]
        shot["bob"] = 26.0
    elif i == 5:
        # 6 — starbirth: bright burst, traveller reaching for the light
        base = vgrad([(0.0, rgb("#12042a")), (0.5, rgb("#3d1160")),
                      (0.8, rgb("#7a2a6e")), (1.0, rgb("#160a24"))])
        base = nebula(base, rng, [rgb("#ff9ad5"), rgb("#ffd76b"), rgb("#8a4dff")], n=16)
        overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        od = ImageDraw.Draw(overlay)
        # light rays from the burst
        for k in range(12):
            a = 2 * math.pi * k / 12
            x2 = 360 + 520 * math.cos(a)
            y2 = 520 + 520 * math.sin(a)
            od.line([(360, 520), (x2, y2)], fill=(255, 220, 150, 60), width=10)
        o_rgb, o_a = rgba_to_arr(overlay)
        base = base * (1 - o_a) + o_rgb * o_a
        shot["stars"] = starfield(rng, 300, 16)
        a, rim_m, rim_c = make_traveller("reach", height=560, rim=(255, 220, 140))
        shot["traveller"] = (place_mask(a, 360, 1180), place_mask(rim_m, 360, 1180), rim_c)
        shot["drift"] = 0
        shot["glow"] = [(radial_glow_sprite(300, (255, 214, 110)), 360, 520, 2.2, 0.7)]
    elif i == 6:
        # 7 — reflective plain under two moons
        base = vgrad([(0.0, rgb("#04081c")), (0.5, rgb("#0e1a44")),
                      (0.78, rgb("#274b7a")), (1.0, rgb("#03060f"))])
        base = nebula(base, rng, [rgb("#4d7dff"), rgb("#9a6bff")], n=10, strength=0.6)
        overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        od = ImageDraw.Draw(overlay)
        # moons with crater speckle
        for (mx, my, mr, tint) in ((200, 300, 92, (235, 232, 245)),
                                   (520, 210, 62, (220, 225, 245))):
            od.ellipse([mx - mr, my - mr, mx + mr, my + mr], fill=tint + (255,))
            for _ in range(9):
                crx = mx + rng.uniform(-mr * 0.6, mr * 0.6)
                cry = my + rng.uniform(-mr * 0.6, mr * 0.6)
                crr = rng.uniform(4, mr * 0.22)
                od.ellipse([crx - crr, cry - crr, crx + crr, cry + crr],
                           fill=(180, 182, 205, 255))
        # mirror plain: pale horizon band + moon reflections
        od.rectangle([0, 980, W, 1280], fill=(16, 28, 56, 255))
        od.rectangle([0, 980, W, 990], fill=(150, 190, 240, 255))
        od.ellipse([150, 1000, 250, 1180], fill=(200, 200, 220, 60))
        od.ellipse([490, 1000, 550, 1130], fill=(190, 195, 220, 60))
        o_rgb, o_a = rgba_to_arr(overlay)
        base = base * (1 - o_a) + o_rgb * o_a
        shot["stars"] = starfield(rng, 320, 16)
        shot["drift"] = -6
        shot["glow"] = [(radial_glow_sprite(220, (170, 200, 255)), 200, 300, 1.2, 0.35),
                        (radial_glow_sprite(180, (170, 200, 255)), 520, 210, 1.0, 0.3)]
    else:
        # 8 — traveller returns holding a glowing star, title returns
        base = vgrad([(0.0, rgb("#16042e")), (0.45, rgb("#4a1268")),
                      (0.75, rgb("#a8327d")), (1.0, rgb("#1c0b33"))])
        base = nebula(base, rng, [rgb("#ff5da2"), rgb("#ffd76b"), rgb("#7a4dff")], n=18)
        overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        draw_planet(overlay, 560, 260, 110, rgb("#c98ae0"),
                    [rgb("#8a5fc0"), rgb("#e0a0d8")])
        hill = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        hd = ImageDraw.Draw(hill)
        hd.polygon([(0, 1100), (240, 1000), (480, 1060), (720, 990), (720, 1280), (0, 1280)],
                   fill=(120, 128, 150, 255))
        hd.polygon([(0, 1100), (240, 1000), (480, 1060), (720, 990), (720, 1020),
                    (480, 1090), (240, 1030), (0, 1130)], fill=(205, 212, 230, 255))
        hd.line([(0, 1100), (240, 1000), (480, 1060), (720, 990)],
                fill=(245, 248, 255, 255), width=4)
        overlay.alpha_composite(hill)
        o_rgb, o_a = rgba_to_arr(overlay)
        base = base * (1 - o_a) + o_rgb * o_a
        shot["stars"] = starfield(rng, 300, 16)
        a, rim_m, rim_c = make_traveller("stand", height=560, rim=(255, 200, 120))
        shot["traveller"] = (place_mask(a, 360, 1180), place_mask(rim_m, 360, 1180), rim_c)
        shot["title"] = make_title("ASTRAL AGE", 1010)
        shot["drift"] = 10
        # the held star: bright glow above the traveller's staff hand
        shot["glow"] = [(radial_glow_sprite(260, (255, 214, 110)), 452, 700, 1.9, 0.75),
                        (radial_glow_sprite(220, (255, 120, 210)), 360, 620, 1.4, 0.4)]
    shot["base"] = np.clip(base, 0, 255)
    return shot


# ---------------------------------------------------------------- audio
NOTE_FREQ = {
    "C3": 130.81, "D3": 146.83, "E3": 164.81, "F3": 174.61, "G3": 196.00,
    "A3": 220.00, "B3": 246.94, "C4": 261.63, "D4": 293.66, "E4": 329.63,
    "F4": 349.23, "G4": 392.00, "A4": 440.00, "B4": 493.88, "C5": 523.25,
    "D5": 587.33, "E5": 659.25, "F5": 698.46, "G5": 783.99, "A5": 880.00,
    "B5": 987.77, "C6": 1046.50, "D6": 1174.66, "E6": 1318.51,
}
# slow 80s New Age pad progression, one chord per 15 s
CHORDS = [["C4", "E4", "G4", "B4", "D5"],
          ["A3", "C4", "E4", "G4", "B4"],
          ["F3", "A3", "C4", "E4", "G4"],
          ["G3", "B3", "D4", "E4", "G4"]]
PENTA = ["C5", "D5", "E5", "G5", "A5", "C6", "D6", "E6"]


def synth_audio(path, sr=44100):
    """Original 60 s stereo score: slow pad chords + pentatonic chimes
    + soft wind. Written as 16-bit PCM WAV."""
    rng = np.random.default_rng(20261207)
    n = int(sr * DUR)
    t = np.arange(n, dtype=np.float32) / sr
    mix = np.zeros(n, dtype=np.float32)

    # --- pad: stacked sines per chord, 2 s crossfades, gentle tremolo
    chord_len = int(sr * 15.0)
    fade = int(sr * 2.0)
    for ci, chord in enumerate(CHORDS):
        seg = np.zeros(chord_len, dtype=np.float32)
        tt = np.arange(chord_len, dtype=np.float32) / sr
        for note in chord:
            f = NOTE_FREQ[note]
            for det in (0.998, 1.0, 1.002):
                seg += np.sin(2 * np.pi * f * det * tt) * 0.16
                seg += np.sin(2 * np.pi * f * 2 * det * tt) * 0.04
        env = np.ones(chord_len, dtype=np.float32)
        env[:fade] = np.linspace(0, 1, fade) ** 2
        env[-fade:] = np.linspace(1, 0, fade) ** 2
        trem = 0.9 + 0.1 * np.sin(2 * np.pi * 0.11 * tt + ci)
        s0 = ci * chord_len
        mix[s0:s0 + chord_len] += seg * env * trem

    # --- chime arpeggio: pentatonic walk, one note every 0.45 s
    idx = 3
    note_t = 0.0
    while note_t < DUR:
        idx = int(np.clip(idx + rng.integers(-2, 3), 0, len(PENTA) - 1))
        f = NOTE_FREQ[PENTA[idx]]
        start = int(note_t * sr)
        ln = int(sr * 1.6)
        tt = np.arange(ln, dtype=np.float32) / sr
        decay = np.exp(-tt * 3.2)
        chime = (np.sin(2 * np.pi * f * tt) * 0.5
                 + np.sin(2 * np.pi * f * 2 * tt) * 0.18
                 + np.sin(2 * np.pi * f * 3 * tt) * 0.06) * decay
        end = min(n, start + ln)
        mix[start:end] += chime[:end - start] * 0.5
        note_t += 0.45

    # --- wind: white noise, FFT low-pass, slow swell
    noise = rng.standard_normal(n).astype(np.float32)
    spec = np.fft.rfft(noise)
    freqs = np.fft.rfftfreq(n, 1 / sr)
    spec *= 1.0 / (1.0 + (freqs / 320.0) ** 2)
    wind = np.fft.irfft(spec, n).astype(np.float32)
    wind /= np.max(np.abs(wind)) + 1e-9
    swell = 0.55 + 0.45 * np.sin(2 * np.pi * t / 23.0 + 0.8)
    mix += wind * 0.10 * swell

    # --- stereo: pad centre, chimes alternate L/R, wind wide
    peak = np.max(np.abs(mix)) + 1e-9
    mix = mix / peak * 0.85
    left = mix.copy()
    right = mix.copy()
    # gentle stereo widening on the chime band via a delayed copy
    delay = int(sr * 0.012)
    right[delay:] += mix[:-delay] * 0.12
    right /= np.max(np.abs(right)) + 1e-9
    right *= 0.85
    stereo = np.stack([left, right], axis=1)
    pcm = (np.clip(stereo, -1, 1) * 32767).astype(np.int16)
    with wave.open(path, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    print(f"audio: {path} ({os.path.getsize(path) / 1e6:.2f} MB)")


# ---------------------------------------------------------------- render
def shift_x(frame, dx):
    """Shift a frame horizontally by dx pixels, replicating the edge
    columns (np.roll would wrap the far edge around and leave a
    visible seam band)."""
    if dx == 0:
        return frame
    if dx > 0:
        pad = np.repeat(frame[:, :1, :], dx, axis=1)
        return np.concatenate([pad, frame[:, :-dx, :]], axis=1)
    pad = np.repeat(frame[:, -1:, :], -dx, axis=1)
    return np.concatenate([frame[:, -dx:, :], pad], axis=1)


def render_frame(shot, t_local, t_global):
    """Compose one frame (720x1280 float32 -> uint8 RGB)."""
    frame = shot["base"].copy()
    # slow horizontal drift of the whole scene
    dx = int(shot["drift"] * t_local)
    if dx:
        frame = shift_x(frame, dx)
    # twinkling stars
    tw = 0.75 + 0.25 * math.sin(2 * math.pi * 0.45 * t_global + shot["twinkle_phase"])
    frame += shot["stars"] * tw
    # floating glow sprites (bobbing)
    for ((sprite_rgb, sprite_a), gx, gy, scale, strength) in shot["glow"]:
        bob = math.sin(2 * math.pi * 0.18 * t_global) * shot.get("bob", 0.0)
        paste_glow(frame, sprite_rgb, sprite_a, gx, gy + bob, scale,
                   strength * (0.85 + 0.15 * math.sin(2 * math.pi * 0.3 * t_global)))
    # traveller silhouette (gentle vertical bob) with rim light
    if shot["traveller"] is not None:
        mask, rim_m, rim_c = shot["traveller"]
        bob_y = int(3 * math.sin(2 * math.pi * 0.25 * t_global))
        if bob_y:
            mask = np.roll(mask, bob_y, axis=0)
            rim_m = np.roll(rim_m, bob_y, axis=0)
        sil = np.array([14.0, 10.0, 28.0], dtype=np.float32)
        frame = frame * (1.0 - mask[..., None]) + sil * mask[..., None]
        frame += rim_c * (rim_m * 0.85)[..., None]
    # title with a slow fade in/out at the shot edges
    if shot["title"] is not None:
        rgb_t, a_t = shot["title"]
        k = min(1.0, t_local / 1.2, (SHOT_LEN - t_local) / 1.2)
        k = max(0.0, k)
        frame = frame * (1.0 - a_t[..., None] * k) + rgb_t * (a_t[..., None] * k)
    return np.clip(frame, 0, 255).astype(np.uint8)


def main():
    rng = np.random.default_rng(777)
    print("synthesising audio ...", flush=True)
    synth_audio(AUDIO_WAV)
    print("rendering frames ...", flush=True)
    cmd = ["ffmpeg", "-y", "-v", "error",
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
           "-r", str(FPS), "-i", "-",
           "-i", AUDIO_WAV,
           "-vf", f"scale={OW}:{OH}",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20",
           "-preset", "medium",
           "-c:a", "aac", "-b:a", "192k",
           "-t", str(DUR), "-movflags", "+faststart", VIDEO_OUT]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    try:
        # Build one shot at a time and free it before the next, so peak
        # memory stays near a single shot's layers instead of all eight.
        shot = None
        cur = -1
        for f in range(N_FRAMES):
            t_global = f / FPS
            si = min(N_SHOTS - 1, int(t_global // SHOT_LEN))
            if si != cur:
                shot = build_shot(si, rng)
                cur = si
                print(f"  shot {si + 1}/{N_SHOTS} built", flush=True)
            t_local = t_global - si * SHOT_LEN
            frame = render_frame(shot, t_local, t_global)
            proc.stdin.write(frame.tobytes())
            if f % 240 == 0:
                print(f"  frame {f}/{N_FRAMES} ({t_global:.1f}s)", flush=True)
    finally:
        proc.stdin.close()
        proc.wait()
    if proc.returncode != 0:
        sys.exit(f"ffmpeg failed with code {proc.returncode}")
    size = os.path.getsize(VIDEO_OUT)
    print(f"video: {VIDEO_OUT} ({size / 1e6:.2f} MB)")
    if os.path.exists(AUDIO_WAV):
        os.remove(AUDIO_WAV)


if __name__ == "__main__":
    main()
