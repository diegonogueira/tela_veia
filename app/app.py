#!/usr/bin/env python3
"""app — gera um vídeo de review de filme (estilo Tela Véia) a partir do nome do filme.

Uso:
    python app/app.py "Cidade de Deus" --year 2002
    python app/app.py "Matrix" --only thumbnail
    python app/app.py "Duna" --llm anthropic:claude-opus-4-8 --tts azure:pt-BR-AntonioNeural
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import yaml

APP_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(APP_DIR))

from models import Context  # noqa: E402
from pipeline.assemble import assemble  # noqa: E402
from pipeline.factcheck import factcheck  # noqa: E402
from pipeline.gather import gather  # noqa: E402
from pipeline.metadata import build_metadata  # noqa: E402
from pipeline.resolve import resolve  # noqa: E402
from pipeline.script import write_script  # noqa: E402
from pipeline.subtitles import build_subtitles  # noqa: E402
from pipeline.thumbnail import build_thumbnail  # noqa: E402
from pipeline.tts import synthesize  # noqa: E402
from pipeline.visuals import build_visuals  # noqa: E402
from utils import die, have_ffmpeg, load_env, log, read_json  # noqa: E402

STAGES = ["resolve", "gather", "script", "factcheck", "tts", "subtitles",
          "visuals", "assemble", "thumbnail", "metadata"]


def _apply_overrides(cfg: dict, args) -> None:
    def setpair(section, value, key2="model"):
        if not value:
            return
        provider, _, rest = value.partition(":")
        cfg.setdefault(section, {})["provider"] = provider
        if rest:
            cfg[section][key2] = rest

    setpair("llm", args.llm, "model")
    setpair("tts", args.tts, "voice")
    if args.image:
        cfg.setdefault("image", {})["provider"] = args.image.split(":")[0]
    if args.voice:
        cfg.setdefault("tts", {})["voice"] = args.voice
    if args.intensity is not None:
        cfg.setdefault("style", {})["tela_veia_intensity"] = args.intensity


def _load_prereqs(ctx) -> dict:
    """Carrega artefatos já gerados (para rodar um estágio isolado com --only)."""
    data = {}
    if ctx.facts_path.exists():
        data["facts"] = read_json(ctx.facts_path)
    if ctx.roteiro_final_path.exists():
        data["roteiro"] = read_json(ctx.roteiro_final_path)
    elif ctx.roteiro_path.exists():
        data["roteiro"] = read_json(ctx.roteiro_path)
    mani = ctx.audio_dir / "manifest.json"
    if mani.exists():
        data["manifest"] = read_json(mani)
    clips = sorted(ctx.clips_dir.glob("clip_*.mp4"))
    if clips:
        data["clips"] = clips
    return data


def _stopped(ctx, stage: str) -> None:
    log(f"Parei após '{stage}' (--until). Saída parcial em: {ctx.out}", "ok")


def run_all(ctx, until: str | None = None) -> None:
    resolved = resolve(ctx)
    if until == "resolve":
        return _stopped(ctx, "resolve")
    facts = gather(ctx, resolved)
    if until == "gather":
        return _stopped(ctx, "gather")
    roteiro = write_script(ctx, facts)
    if until == "script":
        return _stopped(ctx, "script")
    roteiro = factcheck(ctx, facts, roteiro)
    if until == "factcheck":
        return _stopped(ctx, "factcheck")
    manifest = synthesize(ctx, roteiro)
    if until == "tts":
        return _stopped(ctx, "tts")
    build_subtitles(ctx, manifest)
    if until == "subtitles":
        return _stopped(ctx, "subtitles")
    clips = build_visuals(ctx, manifest, facts)
    if until == "visuals":
        return _stopped(ctx, "visuals")
    assemble(ctx, manifest, roteiro, clips, facts)
    if until == "assemble":
        return _stopped(ctx, "assemble")
    build_thumbnail(ctx, facts, roteiro)
    if until == "thumbnail":
        return _stopped(ctx, "thumbnail")
    build_metadata(ctx, facts, roteiro, manifest)
    log(f"Pronto! Saída em: {ctx.out}", "ok")
    log(f"  • Vídeo:     {ctx.video_path.name}", "info")
    log(f"  • Thumbnail: {ctx.thumb_path.name}", "info")
    log(f"  • YouTube:   {ctx.youtube_path.name}", "info")


def run_one(ctx, stage: str) -> None:
    d = _load_prereqs(ctx)
    if stage == "resolve":
        resolve(ctx)
    elif stage == "gather":
        gather(ctx, resolve(ctx))
    elif stage == "script":
        write_script(ctx, d["facts"])
    elif stage == "factcheck":
        factcheck(ctx, d["facts"], d["roteiro"])
    elif stage == "tts":
        synthesize(ctx, d["roteiro"])
    elif stage == "subtitles":
        build_subtitles(ctx, d["manifest"])
    elif stage == "visuals":
        build_visuals(ctx, d["manifest"], d["facts"])
    elif stage == "assemble":
        assemble(ctx, d["manifest"], d["roteiro"], d["clips"], d["facts"])
    elif stage == "thumbnail":
        build_thumbnail(ctx, d["facts"], d["roteiro"])
    elif stage == "metadata":
        build_metadata(ctx, d["facts"], d["roteiro"], d["manifest"])


def main() -> None:
    ap = argparse.ArgumentParser(description="Gera vídeo de review de filme (estilo Tela Véia).")
    ap.add_argument("filme", nargs="+", help="nome do filme (ex.: \"De Volta para o Futuro\")")
    ap.add_argument("--year", type=int, help="ano p/ desambiguar")
    ap.add_argument("--config", default=str(APP_DIR / "config.yaml"))
    ap.add_argument("--only", choices=STAGES, help="roda só um estágio")
    ap.add_argument("--until", choices=STAGES,
                    help="roda do início até este estágio e para (ex.: --until factcheck "
                         "para gerar só dados+roteiro, sem voz/vídeo)")
    ap.add_argument("--llm", help="override: provider[:model]")
    ap.add_argument("--tts", help="override: provider[:voice]")
    ap.add_argument("--voice", help="override só da voz TTS")
    ap.add_argument("--image", help="override: pollinations|openai-image|none")
    ap.add_argument("--intensity", type=float, help="estética Tela Véia 0.0–1.0")
    args = ap.parse_args()

    if not have_ffmpeg():
        die("ffmpeg/ffprobe não encontrados no PATH. Instale: sudo pacman -S ffmpeg")

    cfg = yaml.safe_load(Path(args.config).read_text(encoding="utf-8")) or {}
    _apply_overrides(cfg, args)
    env = load_env(APP_DIR / ".env")

    ctx = Context(name=" ".join(args.filme), year=args.year, config=cfg, env=env)
    log(f"== {ctx.name}{f' ({ctx.year})' if ctx.year else ''} -> output/{ctx.slug} ==", "step")

    try:
        if args.only:
            run_one(ctx, args.only)
        else:
            run_all(ctx, until=args.until)
    except KeyboardInterrupt:
        die("interrompido pelo usuário")


if __name__ == "__main__":
    main()
