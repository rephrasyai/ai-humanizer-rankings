"""Share images (Open Graph, 1200x630) for every page, drawn at build time with Pillow and the bundled Inter font."""
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from .common import ROOT

W, H = 1200, 630
BG, FG, MUTED, ACCENT, CARD = (20, 20, 22), (236, 236, 240), (163, 163, 173), (240, 128, 64), (32, 32, 37)


@lru_cache(maxsize=None)
def font(size, bold=False):
    return ImageFont.truetype(str(ROOT / "static/fonts" / ("Inter-800.ttf" if bold else "Inter-500.ttf")), size)


@lru_cache(maxsize=1)
def background():
    img = Image.new("RGB", (W, H), BG)
    glow = Image.new("RGB", (W, H), BG)
    ImageDraw.Draw(glow).ellipse((760, -260, 1440, 380), fill=(92, 48, 26))
    img = Image.blend(img, glow.filter(ImageFilter.GaussianBlur(120)), 1.0)
    ImageDraw.Draw(img).rectangle((0, H - 10, W, H), fill=ACCENT)
    return img


@lru_cache(maxsize=None)
def logo(tool_id, size):
    p = ROOT / "static/logos" / f"{tool_id}.png"
    if not p.exists():
        return None
    tile = Image.new("RGBA", (size, size), (255, 255, 255, 255))
    im = Image.open(p).convert("RGBA").resize((size - 6, size - 6), Image.LANCZOS)
    tile.alpha_composite(im, (3, 3))
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, size - 1, size - 1), radius=size // 5, fill=255)
    tile.putalpha(mask)
    return tile


def wrap(draw, text, f, width, max_lines):
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if draw.textlength(t, font=f) <= width:
            cur = t
        else:
            lines.append(cur)
            cur = w
    lines.append(cur)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = lines[-1].rstrip(".,") + "…"
    return lines


def render(path, title, subtitle=None, rows=(), month=None, hero_logo=None):
    """rows: [(tool id or None, label, value)] shown as a small leaderboard."""
    img = background().copy().convert("RGBA")
    d = ImageDraw.Draw(img)
    d.text((64, 52), "AI Humanizer Rankings", font=font(26, True), fill=ACCENT)
    if month:
        d.text((W - 64, 56), month, font=font(22), fill=MUTED, anchor="ra")
    x = 64
    if hero_logo and logo(hero_logo, 96):
        img.alpha_composite(logo(hero_logo, 96), (64, 112))
        x = 64
    top = 230 if hero_logo else 120
    size = 68 if len(title) < 34 else 58 if len(title) < 60 else 50
    lines = wrap(d, title, font(size, True), W - 128, 3 if not rows else 2)
    y = top
    for ln in lines:
        d.text((x, y), ln, font=font(size, True), fill=FG)
        y += int(size * 1.12)
    if subtitle:
        for ln in wrap(d, subtitle, font(28), W - 128, 2):
            d.text((x, y + 10), ln, font=font(28), fill=MUTED)
            y += 38
        y += 10
    y += 20
    for i, (tid, label, value) in enumerate(rows[:3]):
        if y + 64 > H - 40:
            break
        d.rounded_rectangle((64, y, W - 64, y + 60), radius=14, fill=CARD)
        lx = 84
        lg = logo(tid, 40) if tid else None
        if lg:
            img.alpha_composite(lg, (lx, y + 10))
            lx += 56
        d.text((lx, y + 30), label, font=font(28, True), fill=FG, anchor="lm")
        if value:
            d.text((W - 88, y + 30), value, font=font(28, True), fill=ACCENT, anchor="rm")
        y += 72
    d.text((W - 64, H - 46), "aihumanizerrankings.com", font=font(22), fill=MUTED, anchor="rs")
    path.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(path, "PNG", optimize=True)
