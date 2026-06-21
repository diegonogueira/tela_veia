"""Estágio 10: metadados do YouTube (título, descrição com créditos, capítulos, tags)."""
from __future__ import annotations

from utils import log, write_json


def _ts(t: float) -> str:
    h, m, s = int(t // 3600), int((t % 3600) // 60), int(t % 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def _chapters(ctx, manifest) -> list[str]:
    intro = ctx.cfg("video.intro_seconds", 4)
    out, cum = [], 0.0
    for i, seg in enumerate(manifest):
        start = 0.0 if i == 0 else intro + cum
        title = seg.get("titulo") or seg.get("id", "").capitalize()
        out.append(f"{_ts(start)} {title}")
        cum += seg["duration"]
    return out


def build_metadata(ctx, facts: dict, roteiro: dict, manifest: list[dict]):
    ctx.load_credits()
    title = roteiro.get("titulo_video") or f"{facts.get('titulo')} ({facts.get('ano')})"

    tags = []
    tags += facts.get("generos", [])
    tags += facts.get("diretor", [])
    tags += [c["ator"] for c in facts.get("elenco", [])[:5]]
    tags += [facts.get("titulo"), facts.get("titulo_original")]
    tags += ["análise de filme", "review", "cinema", "Tela Véia",
             "curiosidades de filme", "resenha"]
    tags = [t for t in dict.fromkeys(t for t in tags if t)]

    chapters = _chapters(ctx, manifest)
    credit_lines = ctx.credits.render_lines()

    sinopse = (facts.get("sinopse") or "").strip()
    desc = []
    desc.append(title)
    desc.append("")
    if sinopse:
        desc.append(sinopse)
        desc.append("")
    desc.append("⏱️ CAPÍTULOS")
    desc += chapters
    desc.append("")
    desc.append("📚 FONTES E CRÉDITOS")
    desc += credit_lines
    desc.append("")
    desc.append("ℹ️ Este vídeo é uma análise/comentário com fins informativos. "
                "As informações factuais foram checadas nas fontes acima; o que não pôde "
                "ser confirmado foi omitido. Opiniões são do canal.")

    ctx.youtube_path.write_text(
        "TÍTULO:\n" + title + "\n\n"
        + "TAGS:\n" + ", ".join(tags) + "\n\n"
        + "DESCRIÇÃO:\n" + "\n".join(desc) + "\n",
        encoding="utf-8",
    )
    write_json(ctx.out / "youtube_meta.json",
               {"title": title, "tags": tags, "chapters": chapters,
                "description": "\n".join(desc)})

    if ctx.cfg("youtube.upload", False):
        log("youtube.upload=true, mas o upload automático é manual nesta versão "
            "(precisa do google-api-python-client + OAuth). Suba o video.mp4 você mesmo.", "warn")
    log(f"Metadados: {ctx.youtube_path}", "ok")
    return ctx.youtube_path
