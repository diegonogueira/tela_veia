"""Estágio 9: thumbnail chamativa (1280x720) com Pillow."""
from __future__ import annotations

from imaging import make_thumbnail
from utils import http_get_bytes, log


def _pick_images(ctx, facts):
    official = getattr(ctx, "_official_images", None)
    if official:
        bg = official["backdrops"][0] if official["backdrops"] else official["poster"]
        face = official["cast"][0][1] if official["cast"] else None
        return bg, face
    # rodando isolado (--only thumbnail): baixa o necessário
    imgs = facts.get("imagens", {})
    bg = None
    if imgs.get("backdrops"):
        try:
            bg = http_get_bytes(imgs["backdrops"][0], ctx.images_dir / "thumb_bg.jpg")
        except Exception:  # noqa: BLE001
            pass
    if not bg and imgs.get("poster"):
        try:
            bg = http_get_bytes(imgs["poster"], ctx.images_dir / "poster.jpg")
        except Exception:  # noqa: BLE001
            pass
    face = None
    if imgs.get("elenco_fotos"):
        try:
            face = http_get_bytes(imgs["elenco_fotos"][0]["url"], ctx.images_dir / "thumb_face.jpg")
        except Exception:  # noqa: BLE001
            pass
    return bg, face


def build_thumbnail(ctx, facts: dict, roteiro: dict):
    if ctx.thumb_path.exists():
        return ctx.thumb_path
    bg, face = _pick_images(ctx, facts)
    title = facts.get("titulo") or roteiro.get("titulo_video", "")
    make_thumbnail(ctx.thumb_path, facts, title,
                   ctx.cfg("style.brand_text", "TELA VÉIA"), ctx, bg, face)
    log(f"Thumbnail: {ctx.thumb_path}", "ok")
    return ctx.thumb_path
