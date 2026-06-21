"""Cadeia de filtros ffmpeg que cria a estética 'Tela Véia' (CRT/VHS/grão/sépia)."""
from __future__ import annotations


def tela_veia_filter(ctx) -> str:
    """Devolve uma cadeia de filtros (separados por vírgula) p/ aplicar no vídeo inteiro.

    Retorna 'null' se a intensidade for 0 (vídeo limpo).
    """
    inten = float(ctx.cfg("style.tela_veia_intensity", 0.6))
    if inten <= 0:
        return "null"

    parts: list[str] = []
    grade = ctx.cfg("style.color_grade", "warm")
    if grade == "warm":
        parts.append(f"colorbalance=rs={0.12*inten:.3f}:bs={-0.12*inten:.3f}")
        parts.append(f"eq=saturation={1+0.06*inten:.3f}:contrast={1+0.06*inten:.3f}")
    elif grade == "sepia":
        parts.append("colorchannelmixer=.393:.769:.189:0:.349:.686:.168:0:.272:.534:.131")

    if ctx.cfg("style.chroma_shift", True):
        sh = max(1, int(round(2 * inten)))
        parts.append(f"rgbashift=rh={sh}:bh=-{sh}")

    if ctx.cfg("style.film_grain", True):
        parts.append(f"noise=alls={int(8 + 24 * inten)}:allf=t+u")

    if ctx.cfg("style.scanlines", True):
        # escurece linhas ímpares -> scanlines de CRT (geq é a parte mais pesada)
        dim = 0.18 * inten
        parts.append(
            f"geq=lum='lum(X,Y)*(1-{dim:.3f}*mod(Y,2))':cb='cb(X,Y)':cr='cr(X,Y)'"
        )

    if ctx.cfg("style.vignette", True):
        parts.append("vignette=PI/4")

    if ctx.cfg("style.flicker", True):
        amt = 0.02 * inten
        parts.append(f"eq=brightness='{amt:.3f}*sin(2*PI*t*8)':eval=frame")

    parts.append("format=yuv420p")
    return ",".join(parts)
