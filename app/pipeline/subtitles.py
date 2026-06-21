"""Estágio 6: legendas .srt a partir do timing por segmento (sem dependência extra).

Distribui a duração de cada faixa entre blocos de legenda proporcional ao nº de caracteres.
(Opcional: faster-whisper daria alinhamento por palavra — não é necessário p/ funcionar.)
"""
from __future__ import annotations

import re

from utils import log

MAX_CHARS = 84  # ~2 linhas de legenda


def _chunks(text: str) -> list[str]:
    # quebra por sentença e reagrupa em blocos legíveis
    sentences = re.split(r"(?<=[.!?…])\s+", text.strip())
    blocks, cur = [], ""
    for s in sentences:
        if not s:
            continue
        if len(cur) + len(s) + 1 <= MAX_CHARS:
            cur = (cur + " " + s).strip()
        else:
            if cur:
                blocks.append(cur)
            # sentença longa: quebra por palavras
            if len(s) > MAX_CHARS:
                words, line = s.split(), ""
                for w in words:
                    if len(line) + len(w) + 1 <= MAX_CHARS:
                        line = (line + " " + w).strip()
                    else:
                        blocks.append(line)
                        line = w
                cur = line
            else:
                cur = s
    if cur:
        blocks.append(cur)
    return blocks or [text.strip()]


def _ts(t: float) -> str:
    h = int(t // 3600)
    m = int((t % 3600) // 60)
    s = int(t % 60)
    ms = int(round((t - int(t)) * 1000))
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def build_subtitles(ctx, manifest: list[dict]) -> None:
    if ctx.srt_path.exists():
        return
    entries = []
    offset = 0.0
    for seg in manifest:
        blocks = _chunks(seg["text"])
        total_chars = sum(len(b) for b in blocks) or 1
        t = offset
        for b in blocks:
            share = (len(b) / total_chars) * seg["duration"]
            entries.append((t, t + share, b))
            t += share
        offset += seg["duration"]

    lines = []
    for i, (start, end, text) in enumerate(entries, 1):
        lines.append(str(i))
        lines.append(f"{_ts(start)} --> {_ts(end)}")
        lines.append(text)
        lines.append("")
    ctx.srt_path.write_text("\n".join(lines), encoding="utf-8")
    log(f"Legendas: {ctx.srt_path.name} ({len(entries)} blocos)", "ok")
