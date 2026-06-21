"""Helpers de imagem (Pillow): fontes, cartões de intro/créditos e thumbnail."""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

from utils import find_font


def load_font(size: int, ctx=None):
    pref = ctx.cfg("style.font") if ctx else None
    path = find_font(pref, bold=True)
    if path:
        try:
            return ImageFont.truetype(path, size)
        except Exception:  # noqa: BLE001
            pass
    return ImageFont.load_default()


def wrap_text(draw, text, font, max_width) -> list[str]:
    words, lines, cur = text.split(), [], ""
    for w in words:
        trial = (cur + " " + w).strip()
        if draw.textlength(trial, font=font) <= max_width:
            cur = trial
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def text_outlined(draw, xy, text, font, fill=(255, 255, 255), outline=(0, 0, 0), ow=4,
                  anchor=None):
    x, y = xy
    for dx in range(-ow, ow + 1):
        for dy in range(-ow, ow + 1):
            if dx or dy:
                draw.text((x + dx, y + dy), text, font=font, fill=outline, anchor=anchor)
    draw.text((x, y), text, font=font, fill=fill, anchor=anchor)


def _gradient_bg(w, h, top=(20, 14, 8), bottom=(50, 30, 12)) -> Image.Image:
    base = Image.new("RGB", (w, h), top)
    grad = Image.new("L", (1, h))
    for y in range(h):
        grad.putpixel((0, y), int(255 * y / h))
    alpha = grad.resize((w, h))
    return Image.composite(Image.new("RGB", (w, h), bottom), base, alpha)


def _cover(img: Image.Image, w: int, h: int) -> Image.Image:
    img = img.convert("RGB")
    r = max(w / img.width, h / img.height)
    img = img.resize((int(img.width * r) + 1, int(img.height * r) + 1))
    left = (img.width - w) // 2
    top = (img.height - h) // 2
    return img.crop((left, top, left + w, top + h))


def make_title_card(path: Path, w, h, title: str, subtitle: str, brand: str, ctx=None,
                    bg_image: Path | None = None) -> Path:
    if bg_image and Path(bg_image).exists():
        img = _cover(Image.open(bg_image), w, h)
        img = ImageEnhance.Brightness(img).enhance(0.45)
    else:
        img = _gradient_bg(w, h)
    d = ImageDraw.Draw(img)
    f_brand = load_font(int(h * 0.05), ctx)
    f_title = load_font(int(h * 0.12), ctx)
    f_sub = load_font(int(h * 0.05), ctx)
    text_outlined(d, (w // 2, int(h * 0.12)), brand, f_brand, fill=(255, 210, 90),
                  anchor="mm", ow=3)
    # título quebrado
    lines = wrap_text(d, title, f_title, int(w * 0.85))
    y = h // 2 - len(lines) * int(h * 0.07)
    for ln in lines:
        text_outlined(d, (w // 2, y), ln, f_title, anchor="mm", ow=5)
        y += int(h * 0.14)
    if subtitle:
        text_outlined(d, (w // 2, int(h * 0.82)), subtitle, f_sub, fill=(230, 230, 230),
                      anchor="mm", ow=3)
    img.save(path, quality=92)
    return path


def make_credits_card(path: Path, w, h, lines: list[str], ctx=None) -> Path:
    img = _gradient_bg(w, h, (8, 8, 10), (24, 20, 16))
    d = ImageDraw.Draw(img)
    f_title = load_font(int(h * 0.08), ctx)
    f_line = load_font(int(h * 0.030), ctx)
    text_outlined(d, (w // 2, int(h * 0.12)), "CRÉDITOS", f_title, fill=(255, 210, 90),
                  anchor="mm", ow=3)
    y = int(h * 0.24)
    lh = int(h * 0.040)
    for ln in lines:
        for wrapped in wrap_text(d, ln, f_line, int(w * 0.8)):
            d.text((w * 0.1, y), wrapped, font=f_line, fill=(225, 225, 225))
            y += lh
            if y > h * 0.95:
                break
        if y > h * 0.95:
            break
    img.save(path, quality=92)
    return path


def make_thumbnail(path: Path, facts: dict, title_text: str, brand: str, ctx,
                   bg_image: Path | None, face_image: Path | None = None) -> Path:
    W, H = 1280, 720
    if bg_image and Path(bg_image).exists():
        img = _cover(Image.open(bg_image), W, H)
    else:
        img = _gradient_bg(W, H)
    img = ImageEnhance.Contrast(img).enhance(1.15)
    # escurece lado esquerdo p/ leitura do texto
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    od.rectangle([0, 0, int(W * 0.62), H], fill=(0, 0, 0, 150))
    img = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")

    # rosto em destaque à direita (opcional)
    if face_image and Path(face_image).exists():
        face = _cover(Image.open(face_image), int(W * 0.42), H)
        img.paste(face, (W - face.width, 0))

    d = ImageDraw.Draw(img)
    f_brand = load_font(46, ctx)
    text_outlined(d, (40, 36), brand, f_brand, fill=(255, 210, 90), ow=3)

    # título grande
    f_title = load_font(96, ctx)
    lines = wrap_text(d, title_text.upper(), f_title, int(W * 0.56))
    while len(lines) > 4 and f_title.size > 40:
        f_title = load_font(f_title.size - 8, ctx)
        lines = wrap_text(d, title_text.upper(), f_title, int(W * 0.56))
    y = 130
    for ln in lines:
        text_outlined(d, (40, y), ln, f_title, ow=6)
        y += int(f_title.size * 1.12)

    # selo de nota
    nota = (facts.get("notas") or {}).get("imdb") or (facts.get("notas") or {}).get("tmdb")
    if nota:
        f_n = load_font(64, ctx)
        badge = f"★ {nota}"
        bw = d.textlength(badge, font=f_n)
        d.rounded_rectangle([40, H - 110, 40 + bw + 60, H - 20], radius=18,
                            fill=(200, 30, 30))
        text_outlined(d, (70, H - 100), badge, f_n, ow=3)
    img.save(path, quality=90)
    return path
