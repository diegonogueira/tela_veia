"""Estágio 1: nome do filme -> TMDb ID (a âncora de todos os dados)."""
from __future__ import annotations

from utils import die, http_get_json, log, read_json, write_json

TMDB = "https://api.themoviedb.org/3"


def resolve(ctx) -> dict:
    cache = ctx.cache_dir / "resolved.json"
    if cache.exists():
        return read_json(cache)

    key = ctx.env.get("TMDB_API_KEY")
    if not key:
        die("TMDB_API_KEY ausente no .env (pegue grátis em themoviedb.org/settings/api)")

    params = {"api_key": key, "query": ctx.name,
              "language": ctx.cfg("data.language", "pt-BR"),
              "include_adult": "false"}
    if ctx.year:
        params["year"] = ctx.year
    data = http_get_json(f"{TMDB}/search/movie", params=params)
    results = data.get("results", [])
    if not results:
        # tenta em inglês como fallback
        params["language"] = "en-US"
        results = http_get_json(f"{TMDB}/search/movie", params=params).get("results", [])
    if not results:
        die(f"Nenhum filme encontrado para '{ctx.name}'"
            + (f" ({ctx.year})" if ctx.year else "") + ". Tente --year ou outro título.")

    # se ano dado, prioriza match exato de ano; senão, maior popularidade
    def year_of(r):
        return (r.get("release_date") or "0000")[:4]

    if ctx.year:
        exact = [r for r in results if year_of(r) == str(ctx.year)]
        results = exact or results
    pick = max(results, key=lambda r: r.get("popularity", 0))

    resolved = {
        "tmdb_id": pick["id"],
        "titulo": pick.get("title") or pick.get("original_title"),
        "titulo_original": pick.get("original_title"),
        "ano": int(year_of(pick)) if year_of(pick).isdigit() else None,
    }
    if len(results) > 1:
        log(f"{len(results)} resultados; escolhido: "
            f"{resolved['titulo']} ({resolved['ano']}). Use --year p/ forçar outro.", "warn")
    write_json(cache, resolved)
    log(f"Filme: {resolved['titulo']} ({resolved['ano']}) — TMDb {resolved['tmdb_id']}", "ok")
    return resolved
