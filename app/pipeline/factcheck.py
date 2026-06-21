"""Estágio 4: verificação factual. Confere cada afirmação do roteiro contra o dossiê.

Afirmações sem respaldo são removidas ou suavizadas. Gera o roteiro_final.json e um relatório.
"""
from __future__ import annotations

import json

from providers.llm import extract_json, get_llm
from utils import APP_DIR, log, read_json, write_json


def factcheck(ctx, facts: dict, roteiro: dict) -> dict:
    if ctx.roteiro_final_path.exists():
        return read_json(ctx.roteiro_final_path)

    system = (APP_DIR / "prompts" / "factcheck.md").read_text(encoding="utf-8")
    llm = get_llm(ctx, role="factcheck")

    user = (
        "DOSSIÊ (única verdade permitida):\n```json\n"
        + json.dumps(facts, ensure_ascii=False, indent=2)
        + "\n```\n\nROTEIRO A VERIFICAR:\n```json\n"
        + json.dumps(roteiro, ensure_ascii=False, indent=2)
        + "\n```\n\n"
        "Verifique cada afirmação factual do roteiro contra o dossiê. "
        "Remova ou suavize o que não tiver respaldo (opinião explícita na 'analise' é permitida). "
        "Mantenha o tom e o tamanho. Responda APENAS com JSON:\n"
        '{\n'
        '  "roteiro": { "titulo_video": "...", "segmentos": [ {"id","titulo","narracao","busca_imagem"} ] },\n'
        '  "relatorio": [ {"afirmacao":"...","status":"suportado|removido|suavizado","fonte":"...","nota":"..."} ]\n'
        "}"
    )

    log(f"Verificando fatos com {llm.credit()}...", "step")
    raw = llm.complete(system, user,
                       max_tokens=ctx.cfg("llm.max_tokens", 8000),
                       temperature=ctx.cfg("llm.factcheck_temperature", 0.0))
    result = extract_json(raw)

    final = result.get("roteiro") or roteiro
    final["segmentos"] = [s for s in final.get("segmentos", []) if s.get("narracao", "").strip()]
    if not final["segmentos"]:
        log("Factcheck retornou roteiro vazio; mantendo o original.", "warn")
        final = roteiro

    report = result.get("relatorio", [])
    write_json(ctx.roteiro_final_path, final)
    write_json(ctx.factcheck_report_path, report)

    removed = sum(1 for r in report if r.get("status") in ("removido", "suavizado"))
    log(f"Factcheck: {len(report)} afirmações checadas, {removed} ajustadas. "
        f"Relatório: {ctx.factcheck_report_path.name}", "ok")
    return final
