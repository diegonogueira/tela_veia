"""Estágio 5: narração. Sintetiza cada segmento em WAV e registra a duração."""
from __future__ import annotations

from providers.tts import get_tts
from utils import log, read_json, write_json


def synthesize(ctx, roteiro: dict) -> list[dict]:
    manifest_path = ctx.audio_dir / "manifest.json"
    if manifest_path.exists():
        manifest = read_json(manifest_path)
        if all((ctx.audio_dir / m["file"]).exists() for m in manifest):
            return manifest

    tts = get_tts(ctx)
    log(f"Gerando narração com {tts.credit()}...", "step")
    manifest: list[dict] = []
    for i, seg in enumerate(roteiro["segmentos"]):
        fname = f"seg_{i:02d}.wav"
        out = ctx.audio_dir / fname
        text = seg["narracao"].strip()
        dur = tts.synthesize(text, out)
        manifest.append({"idx": i, "id": seg.get("id", f"s{i}"),
                         "file": fname, "duration": round(dur, 3), "text": text,
                         "busca_imagem": seg.get("busca_imagem", ""),
                         "titulo": seg.get("titulo", "")})
        log(f"  [{i+1}/{len(roteiro['segmentos'])}] {seg.get('id')}: {dur:.1f}s", "info")

    write_json(manifest_path, manifest)
    total = sum(m["duration"] for m in manifest)
    ctx.credits.add("Voz (TTS)", tts.credit())
    ctx.save_credits()
    log(f"Narração pronta: {total/60:.1f} min em {len(manifest)} faixas", "ok")
    return manifest
