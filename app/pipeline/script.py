"""Estágio 3: escreve o roteiro (estilo Tela Véia) SOMENTE a partir do dossiê.

O LLM recebe o facts.json e regras estritas anti-invenção. Saída: roteiro.json segmentado.
"""
from __future__ import annotations

import json

from models import SEGMENT_PLAN
from providers.llm import extract_json, get_llm
from utils import APP_DIR, log, read_json, write_json

WPM = 150  # palavras por minuto faladas (PT-BR, ritmo de narração)


def write_script(ctx, facts: dict) -> dict:
    if ctx.roteiro_path.exists():
        return read_json(ctx.roteiro_path)

    system = (APP_DIR / "prompts" / "roteiro.md").read_text(encoding="utf-8")
    llm = get_llm(ctx, role="script")

    tmin = ctx.cfg("video.target_minutes_min", 8)
    tmax = ctx.cfg("video.target_minutes_max", 12)
    target_words = int(((tmin + tmax) / 2) * WPM)

    plan_txt = "\n".join(f"- {sid}: {desc}" for sid, desc in SEGMENT_PLAN)
    user = (
        "DADOS VERIFICADOS DO FILME (única fonte de fatos permitida):\n"
        "```json\n" + json.dumps(facts, ensure_ascii=False, indent=2) + "\n```\n\n"
        f"Escreva o roteiro com cerca de {target_words} palavras no total "
        f"(vídeo de {tmin}–{tmax} min), distribuídas nestes segmentos:\n"
        f"{plan_txt}\n\n"
        f"Marca do canal: \"{ctx.cfg('style.brand_text', 'TELA VÉIA')}\".\n\n"
        "Responda APENAS com JSON válido neste formato:\n"
        '{\n'
        '  "titulo_video": "título chamativo p/ YouTube (PT-BR, com o nome e ano do filme)",\n'
        '  "segmentos": [\n'
        '    {"id": "abertura", "titulo": "...", "narracao": "texto falado",\n'
        '     "busca_imagem": "descrição visual curta p/ imagem/arte deste trecho"}\n'
        '  ]\n'
        "}\n"
        "Use exatamente os ids da lista. 'narracao' é só o que será FALADO "
        "(sem rubricas, sem markdown, sem emojis)."
    )

    log(f"Escrevendo roteiro com {llm.credit()}...", "step")
    raw = llm.complete(system, user,
                       max_tokens=ctx.cfg("llm.max_tokens", 8000),
                       temperature=ctx.cfg("llm.temperature", 0.7))
    roteiro = extract_json(raw)

    # normaliza/valida
    segs = roteiro.get("segmentos", [])
    segs = [s for s in segs if s.get("narracao", "").strip()]
    if not segs:
        raise RuntimeError("LLM não retornou segmentos válidos.")
    roteiro["segmentos"] = segs
    roteiro.setdefault("titulo_video",
                       f"{facts.get('titulo')} ({facts.get('ano')}) — análise")

    total_words = sum(len(s["narracao"].split()) for s in segs)
    write_json(ctx.roteiro_path, roteiro)
    ctx.credits.add("Roteiro (LLM)", llm.credit())
    ctx.save_credits()
    log(f"Roteiro: {len(segs)} segmentos, ~{total_words} palavras "
        f"(~{total_words // WPM} min)", "ok")
    return roteiro
