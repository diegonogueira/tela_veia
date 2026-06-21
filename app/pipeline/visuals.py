"""Estágio 7: imagens + clipes com Ken Burns (um clipe por segmento).

Baixa imagens oficiais do TMDb, gera arte IA opcional e monta clipes WxH (sem áudio).
A estética 'Tela Véia' é aplicada depois, na montagem (uma passada só).
"""
from __future__ import annotations

from pathlib import Path

from imaging import make_title_card
from providers.image import get_image
from utils import http_get_bytes, log, run


def _download_official(ctx, facts: dict) -> dict:
    imgs = facts.get("imagens", {})
    out = {"poster": None, "backdrops": [], "cast": []}
    if imgs.get("poster"):
        try:
            out["poster"] = http_get_bytes(imgs["poster"], ctx.images_dir / "poster.jpg")
        except Exception as e:  # noqa: BLE001
            log(f"poster falhou: {e}", "warn")
    for i, url in enumerate(imgs.get("backdrops", [])):
        try:
            out["backdrops"].append(
                http_get_bytes(url, ctx.images_dir / f"backdrop_{i:02d}.jpg"))
        except Exception:  # noqa: BLE001
            pass
    for i, item in enumerate(imgs.get("elenco_fotos", [])):
        try:
            p = http_get_bytes(item["url"], ctx.images_dir / f"cast_{i:02d}.jpg")
            out["cast"].append((item["ator"], p))
        except Exception:  # noqa: BLE001
            pass
    return out


def _generate_ai_art(ctx, manifest: list[dict], facts: dict) -> list[Path]:
    count = int(ctx.cfg("image.ai_art_count", 3))
    if count <= 0:
        return []
    provider = get_image(ctx)
    if provider.name == "sem arte IA":
        return []
    titulo = facts.get("titulo", "")
    style = ("cinematic, vintage film grain, warm retro color grade, "
             "dramatic lighting, no text, no watermark")
    prompts = [s.get("busca_imagem") for s in manifest if s.get("busca_imagem")]
    prompts = prompts[:count] or [f"{titulo} mood, {', '.join(facts.get('generos', []))}"]
    out: list[Path] = []
    for i, base in enumerate(prompts):
        prompt = f"{base}. {style}"
        dest = ctx.images_dir / f"ai_{i:02d}.jpg"
        if dest.exists():
            out.append(dest)
            continue
        res = provider.generate(prompt, dest, ctx.cfg("video.width", 1920),
                                ctx.cfg("video.height", 1080))
        if res:
            out.append(res)
    if out:
        ctx.credits.add("Imagens", f"Arte gerada por IA — {provider.credit()}")
        ctx.save_credits()
        log(f"Arte IA: {len(out)} imagem(ns) via {provider.credit()}", "ok")
    return out


def _assign(ctx, manifest, official, ai_art, facts) -> list[Path]:
    poster = official["poster"]
    backdrops = official["backdrops"]
    cast = [p for _, p in official["cast"]]
    general = []
    # intercala backdrops e arte IA p/ variedade
    for i in range(max(len(backdrops), len(ai_art))):
        if i < len(backdrops):
            general.append(backdrops[i])
        if i < len(ai_art):
            general.append(ai_art[i])
    general = general or ([poster] if poster else [])

    fallback = ctx.images_dir / "fallback.jpg"
    if not fallback.exists():
        make_title_card(fallback, ctx.cfg("video.width", 1920),
                        ctx.cfg("video.height", 1080),
                        facts.get("titulo", ""), f"{facts.get('ano', '')}",
                        ctx.cfg("style.brand_text", "TELA VÉIA"), ctx,
                        bg_image=poster)

    assigned: list[Path] = []
    gi = ci = 0
    for seg in manifest:
        sid = seg.get("id", "")
        if sid in ("abertura", "encerramento") and poster:
            assigned.append(poster)
        elif sid == "elenco" and cast:
            assigned.append(cast[ci % len(cast)]); ci += 1
        elif general:
            assigned.append(general[gi % len(general)]); gi += 1
        elif poster:
            assigned.append(poster)
        else:
            assigned.append(fallback)
    return assigned


def _ken_burns_clip(ctx, image: Path, dur: float, idx: int, dest: Path) -> None:
    W = ctx.cfg("video.width", 1920)
    H = ctx.cfg("video.height", 1080)
    fps = ctx.cfg("video.fps", 30)
    frames = max(2, int(round(dur * fps)))
    if not ctx.cfg("video.ken_burns", True):
        zoom = f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H}"
        vf = f"{zoom},setsar=1,format=yuv420p"
    else:
        pre = (f"scale={2*W}:{2*H}:force_original_aspect_ratio=increase,crop={2*W}:{2*H}")
        if idx % 2 == 0:  # zoom-in centralizado
            z, x, y = ("min(zoom+0.0009,1.18)", "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)")
        else:             # pan horizontal com zoom fixo
            z, x, y = ("1.12", f"(iw-iw/zoom)*on/{max(frames-1,1)}", "ih/2-(ih/zoom/2)")
        zp = (f"zoompan=z='{z}':d={frames}:x='{x}':y='{y}':s={W}x{H}:fps={fps}")
        vf = f"{pre},{zp},setsar=1,format=yuv420p"
    cmd = ["ffmpeg", "-y", "-loop", "1", "-i", str(image), "-t", f"{dur:.3f}",
           "-vf", vf, "-r", str(fps), "-an", "-c:v", "libx264", "-preset", "medium",
           "-pix_fmt", "yuv420p", str(dest)]
    run(cmd)


def build_visuals(ctx, manifest: list[dict], facts: dict) -> list[Path]:
    official = _download_official(ctx, facts)
    ai_art = _generate_ai_art(ctx, manifest, facts)
    assigned = _assign(ctx, manifest, official, ai_art, facts)

    log("Montando clipes (Ken Burns)...", "step")
    clips: list[Path] = []
    for seg, image in zip(manifest, assigned):
        dest = ctx.clips_dir / f"clip_{seg['idx']:02d}.mp4"
        if not dest.exists():
            try:
                _ken_burns_clip(ctx, image, seg["duration"], seg["idx"], dest)
            except Exception as e:  # noqa: BLE001
                log(f"clip {seg['idx']} falhou ({e}); usando fallback", "warn")
                _ken_burns_clip(ctx, ctx.images_dir / "fallback.jpg",
                                seg["duration"], seg["idx"], dest)
        clips.append(dest)
    log(f"{len(clips)} clipes prontos", "ok")
    # guarda info p/ a thumbnail escolher fundo/rosto
    ctx._official_images = official  # type: ignore[attr-defined]
    return clips
