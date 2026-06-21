"""Estágio 2: monta o dossiê de FATOS (facts.json) de fontes autoritativas.

É o coração do anti-alucinação: o roteiro só pode usar o que estiver aqui,
e cada dado guarda sua procedência. Nada aqui é inventado por LLM.
"""
from __future__ import annotations

from utils import http_get_json, log, read_json, write_json

TMDB = "https://api.themoviedb.org/3"
IMG_BASE = "https://image.tmdb.org/t/p/original"


def _money(v) -> int | None:
    return int(v) if v and int(v) > 0 else None


def gather(ctx, resolved: dict) -> dict:
    if ctx.facts_path.exists():
        facts = read_json(ctx.facts_path)
        _register_credits(ctx, facts)
        return facts

    key = ctx.env.get("TMDB_API_KEY")
    lang = ctx.cfg("data.language", "pt-BR")
    tmdb_id = resolved["tmdb_id"]

    details = http_get_json(f"{TMDB}/movie/{tmdb_id}", params={
        "api_key": key, "language": lang,
        "append_to_response": "credits,keywords,release_dates,external_ids,images,videos",
        "include_image_language": "pt,en,null",
    })

    proc: dict[str, str] = {}
    credits_block = details.get("credits", {})
    crew = credits_block.get("crew", [])
    cast = credits_block.get("cast", [])

    directors = [c["name"] for c in crew if c.get("job") == "Director"]
    writers = [c["name"] for c in crew
               if c.get("job") in ("Screenplay", "Writer", "Story")]
    top_cast = [{"ator": c["name"], "personagem": c.get("character", "")}
                for c in cast[:12]]

    facts: dict = {
        "tmdb_id": tmdb_id,
        "imdb_id": details.get("external_ids", {}).get("imdb_id"),
        "titulo": details.get("title") or resolved.get("titulo"),
        "titulo_original": details.get("original_title"),
        "ano": (details.get("release_date") or "")[:4] or resolved.get("ano"),
        "data_lancamento": details.get("release_date"),
        "duracao_min": details.get("runtime"),
        "generos": [g["name"] for g in details.get("genres", [])],
        "diretor": directors,
        "roteiristas": sorted(set(writers)),
        "elenco": top_cast,
        "sinopse": details.get("overview"),
        "tagline": details.get("tagline"),
        "orcamento_usd": _money(details.get("budget")),
        "bilheteria_usd": _money(details.get("revenue")),
        "produtoras": [c["name"] for c in details.get("production_companies", [])],
        "paises": [c["name"] for c in details.get("production_countries", [])],
        "idiomas": [l.get("english_name") for l in details.get("spoken_languages", [])],
        "palavras_chave": [k["name"] for k in details.get("keywords", {}).get("keywords", [])],
        "notas": {"tmdb": details.get("vote_average"),
                  "tmdb_votos": details.get("vote_count")},
        "fontes": ["TMDb"],
    }
    for k in ("titulo", "sinopse", "elenco", "diretor", "duracao_min", "orcamento_usd",
              "bilheteria_usd", "generos", "notas"):
        proc[k] = "TMDb"

    # imagens (URLs oficiais)
    images = details.get("images", {})
    facts["imagens"] = {
        "poster": IMG_BASE + details["poster_path"] if details.get("poster_path") else None,
        "backdrops": [IMG_BASE + b["file_path"] for b in images.get("backdrops", [])[:10]],
        "elenco_fotos": [{"ator": c["name"], "url": IMG_BASE + c["profile_path"]}
                         for c in cast[:8] if c.get("profile_path")],
    }

    # trailer (só link, não baixamos o vídeo por direitos)
    for v in details.get("videos", {}).get("results", []):
        if v.get("site") == "YouTube" and v.get("type") == "Trailer":
            facts["trailer_youtube"] = f"https://youtu.be/{v['key']}"
            break

    # --- OMDb (IMDb/RT/Metacritic, prêmios, classificação) ---
    if ctx.cfg("data.include_omdb", True) and facts["imdb_id"] and ctx.env.get("OMDB_API_KEY"):
        try:
            omdb = http_get_json("https://www.omdbapi.com/", params={
                "apikey": ctx.env["OMDB_API_KEY"], "i": facts["imdb_id"], "plot": "full"})
            if omdb.get("Response") == "True":
                ratings = {r["Source"]: r["Value"] for r in omdb.get("Ratings", [])}
                facts["notas"].update({
                    "imdb": omdb.get("imdbRating"),
                    "imdb_votos": omdb.get("imdbVotes"),
                    "rotten_tomatoes": ratings.get("Rotten Tomatoes"),
                    "metacritic": ratings.get("Metascore"),
                })
                facts["premios"] = omdb.get("Awards") if omdb.get("Awards") not in ("N/A",) else None
                facts["classificacao"] = omdb.get("Rated") if omdb.get("Rated") not in ("N/A",) else None
                facts["fontes"].append("OMDb/IMDb")
                for k in ("premios", "classificacao"):
                    proc[k] = "OMDb/IMDb"
                proc["notas.imdb"] = "OMDb/IMDb"
        except Exception as e:  # noqa: BLE001
            log(f"OMDb indisponível: {e}", "warn")

    # --- Wikipedia (produção, recepção, curiosidades) — CC BY-SA ---
    if ctx.cfg("data.include_wikipedia", True):
        wiki = _fetch_wikipedia(facts["titulo"], facts.get("ano"),
                                facts.get("titulo_original"))
        if wiki:
            facts["wikipedia"] = wiki
            facts["fontes"].append(f"Wikipedia ({wiki['lang']})")
            proc["wikipedia.resumo"] = f"Wikipedia ({wiki['lang']})"

    facts["_procedencia"] = proc
    write_json(ctx.facts_path, facts)
    _register_credits(ctx, facts)
    log(f"Dossiê salvo: {ctx.facts_path.name} "
        f"({len(facts['elenco'])} atores, fontes: {', '.join(facts['fontes'])})", "ok")
    return facts


def _fetch_wikipedia(title: str, year, original_title=None) -> dict | None:
    for lang in ("pt", "en"):
        api = f"https://{lang}.wikipedia.org/w/api.php"
        query = f"{title} {year} filme" if lang == "pt" else f"{title} {year} film"
        try:
            search = http_get_json(api, params={
                "action": "query", "list": "search", "srsearch": query,
                "format": "json", "srlimit": 1})
            hits = search.get("query", {}).get("search", [])
            if not hits and original_title:
                search = http_get_json(api, params={
                    "action": "query", "list": "search",
                    "srsearch": f"{original_title} film", "format": "json", "srlimit": 1})
                hits = search.get("query", {}).get("search", [])
            if not hits:
                continue
            page_title = hits[0]["title"]
            extract = http_get_json(api, params={
                "action": "query", "prop": "extracts|info", "explaintext": "1",
                "inprop": "url", "titles": page_title, "format": "json"})
            pages = extract.get("query", {}).get("pages", {})
            page = next(iter(pages.values()))
            text = page.get("extract", "")
            if not text or len(text) < 200:
                continue
            return {
                "lang": lang,
                "titulo": page_title,
                "url": page.get("fullurl") or f"https://{lang}.wikipedia.org/wiki/{page_title}",
                "resumo": text[:9000],  # limita p/ caber no prompt
                "licenca": "CC BY-SA 4.0",
            }
        except Exception:  # noqa: BLE001
            continue
    return None


def _register_credits(ctx, facts: dict) -> None:
    """Registra nos créditos tudo que veio das fontes (com atribuições obrigatórias)."""
    c = ctx.credits
    c.add("Dados", "TMDb (themoviedb.org)")
    c.add("Avisos",
          "This product uses the TMDb API but is not endorsed or certified by TMDb.")
    if "OMDb/IMDb" in facts.get("fontes", []):
        c.add("Dados", "OMDb API / IMDb (omdbapi.com)")
    wiki = facts.get("wikipedia")
    if wiki:
        c.add("Dados", f"Wikipédia: {wiki['titulo']} — {wiki['url']}")
        c.add("Licenças", f"Texto da Wikipédia sob {wiki['licenca']}")
    if facts.get("imagens", {}).get("poster") or facts.get("imagens", {}).get("backdrops"):
        c.add("Imagens", "Pôsteres e imagens: TMDb")
    if facts.get("trailer_youtube"):
        pass  # só usado como referência, não embutido
    ctx.save_credits()
