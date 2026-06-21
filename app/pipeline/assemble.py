"""Estágio 8: montagem final do vídeo.

narração -> mistura com música (ducking) -> clipes + Tela Véia + legendas
-> intro + conteúdo + créditos -> video.mp4
"""
from __future__ import annotations

from pathlib import Path

from effects import tela_veia_filter
from imaging import make_credits_card, make_title_card
from utils import ASSETS_DIR, log, run

MUSIC_EXT = (".mp3", ".m4a", ".wav", ".ogg", ".flac", ".aac")


def _write_concat_list(paths: list[Path], listfile: Path) -> None:
    listfile.write_text(
        "".join(f"file '{p.resolve()}'\n" for p in paths), encoding="utf-8")


def _concat_narration(ctx, manifest) -> Path:
    out = ctx.audio_dir / "narration.wav"
    if out.exists():
        return out
    listfile = ctx.audio_dir / "narration_list.txt"
    _write_concat_list([ctx.audio_dir / m["file"] for m in manifest], listfile)
    run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(listfile),
         "-c:a", "pcm_s16le", "-ar", "48000", "-ac", "2", str(out)])
    return out


def _find_music(ctx) -> Path | None:
    if not ctx.cfg("music.enabled", True):
        return None
    for f in sorted((ASSETS_DIR / "music").iterdir()) if (ASSETS_DIR / "music").exists() else []:
        if f.suffix.lower() in MUSIC_EXT:
            return f
    return None


def _build_content_audio(ctx, narration: Path) -> Path:
    music = _find_music(ctx)
    out = ctx.audio_dir / "content_audio.wav"
    if out.exists():
        return out
    if not music:
        return narration

    vol = ctx.cfg("music.volume_db", -22)
    if ctx.cfg("music.ducking", True):
        fc = (f"[1:a]volume={vol}dB[m];"
              f"[m][0:a]sidechaincompress=threshold=0.05:ratio=6:attack=5:release=250[md];"
              f"[md][0:a]amix=inputs=2:duration=first:dropout_transition=0[a]")
    else:
        fc = (f"[1:a]volume={vol}dB[m];"
              f"[m][0:a]amix=inputs=2:duration=first:dropout_transition=0[a]")
    run(["ffmpeg", "-y", "-i", str(narration), "-stream_loop", "-1", "-i", str(music),
         "-filter_complex", fc, "-map", "[a]", "-ar", "48000", "-ac", "2",
         "-c:a", "pcm_s16le", str(out)])

    # créditos da música (atribuição obrigatória se não for CC0)
    sidecar = music.with_suffix(".txt")
    attr = sidecar.read_text(encoding="utf-8").strip() if sidecar.exists() else music.stem
    ctx.credits.add("Música", attr)
    ctx.save_credits()
    return out


def _content_filter(ctx) -> str:
    tv = tela_veia_filter(ctx)
    vf = f"[0:v]{tv}" if tv != "null" else "[0:v]null"
    if ctx.cfg("video.subtitles_burn", True) and ctx.srt_path.exists():
        style = ("FontSize=20,PrimaryColour=&H00FFFFFF,OutlineColour=&H00101010,"
                 "BorderStyle=1,Outline=2,Shadow=1,Alignment=2,MarginV=46")
        srt = str(ctx.srt_path.resolve()).replace("\\", "/").replace(":", r"\:")
        vf += f",subtitles='{srt}':force_style='{style}'"
    return vf + "[v]"


def _build_content(ctx, clips: list[Path], content_audio: Path) -> Path:
    out = ctx.out / "content.mp4"
    if out.exists():
        return out
    listfile = ctx.clips_dir / "content_list.txt"
    _write_concat_list(clips, listfile)
    log("Renderizando conteúdo (Tela Véia + legendas)...", "step")
    run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(listfile),
         "-i", str(content_audio), "-filter_complex", _content_filter(ctx),
         "-map", "[v]", "-map", "1:a", "-c:v", "libx264", "-preset", "medium",
         "-crf", "20", "-r", str(ctx.cfg("video.fps", 30)),
         "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
         "-shortest", str(out)])
    return out


def _build_card_clip(ctx, card: Path, dur: float, dest: Path) -> None:
    W, H, fps = ctx.cfg("video.width", 1920), ctx.cfg("video.height", 1080), ctx.cfg("video.fps", 30)
    tv = tela_veia_filter(ctx)
    base = f"scale={W}:{H}" + ("" if tv == "null" else f",{tv}")
    fade = f"fade=t=in:st=0:d=0.4,fade=t=out:st={max(dur-0.5,0):.2f}:d=0.5"
    run(["ffmpeg", "-y", "-loop", "1", "-i", str(card),
         "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
         "-filter_complex", f"[0:v]{base},{fade},setsar=1,format=yuv420p[v]",
         "-map", "[v]", "-map", "1:a", "-t", f"{dur:.2f}",
         "-c:v", "libx264", "-preset", "medium", "-pix_fmt", "yuv420p",
         "-r", str(fps), "-c:a", "aac", "-b:a", "192k", str(dest)])


def _build_intro(ctx, roteiro, facts) -> Path:
    out = ctx.out / "intro.mp4"
    if out.exists():
        return out
    poster = getattr(ctx, "_official_images", {}).get("poster")
    diretor = ", ".join(facts.get("diretor", [])[:2])
    sub = " • ".join(x for x in [f"Dir. {diretor}" if diretor else "", str(facts.get("ano") or "")] if x)
    card = ctx.images_dir / "card_intro.jpg"
    make_title_card(card, ctx.cfg("video.width", 1920), ctx.cfg("video.height", 1080),
                    roteiro.get("titulo_video", facts.get("titulo", "")), sub,
                    ctx.cfg("style.brand_text", "TELA VÉIA"), ctx, bg_image=poster)
    _build_card_clip(ctx, card, ctx.cfg("video.intro_seconds", 4), out)
    return out


def _build_credits(ctx, facts) -> Path:
    out = ctx.out / "credits.mp4"
    if out.exists():
        return out
    ctx.load_credits()
    lines = ctx.credits.render_lines() or ["Dados: TMDb, Wikipédia"]
    card = ctx.images_dir / "card_credits.jpg"
    make_credits_card(card, ctx.cfg("video.width", 1920), ctx.cfg("video.height", 1080),
                      lines, ctx)
    _build_card_clip(ctx, card, ctx.cfg("video.credits_seconds", 8), out)
    return out


def _final_concat(ctx, parts: list[Path]) -> None:
    listfile = ctx.out / "final_list.txt"
    _write_concat_list(parts, listfile)
    try:
        run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(listfile),
             "-c", "copy", str(ctx.video_path)])
    except Exception:  # noqa: BLE001 -- params diferentes: reencoda
        log("Concat com copy falhou; reencodando...", "warn")
        run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(listfile),
             "-c:v", "libx264", "-preset", "medium", "-crf", "20",
             "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", str(ctx.video_path)])


def assemble(ctx, manifest, roteiro, clips: list[Path], facts: dict) -> Path:
    narration = _concat_narration(ctx, manifest)
    content_audio = _build_content_audio(ctx, narration)
    content = _build_content(ctx, clips, content_audio)
    intro = _build_intro(ctx, roteiro, facts)
    credits = _build_credits(ctx, facts)
    _final_concat(ctx, [intro, content, credits])
    log(f"🎬 Vídeo final: {ctx.video_path}", "ok")
    return ctx.video_path
