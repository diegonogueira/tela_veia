"""Geração de imagem plugável (arte IA p/ capa e transições).

Default: Pollinations.ai (grátis, sem chave). Alternativa: OpenAI gpt-image-1 (pago).
'none' desliga a arte IA e usa só fotos oficiais do TMDb.
"""
from __future__ import annotations

import base64
import urllib.parse
from pathlib import Path

import requests

from utils import http_get_bytes, log


class ImageProvider:
    name = "base"

    def __init__(self, ctx):
        self.ctx = ctx
        self.env = ctx.env

    def generate(self, prompt: str, out_path: Path, width: int, height: int) -> Path | None:
        raise NotImplementedError

    def credit(self) -> str:
        return self.name


class PollinationsImage(ImageProvider):
    name = "Pollinations.ai"

    def generate(self, prompt, out_path, width, height):
        model = self.ctx.cfg("image.model", "flux")
        enc = urllib.parse.quote(prompt)
        url = f"https://image.pollinations.ai/prompt/{enc}"
        try:
            return http_get_bytes(url, out_path, params={
                "width": width, "height": height, "model": model, "nologo": "true",
            })
        except Exception as e:  # noqa: BLE001
            log(f"Pollinations falhou ({e}); seguindo sem essa arte", "warn")
            return None


class OpenAIImage(ImageProvider):
    name = "OpenAI gpt-image-1"

    def generate(self, prompt, out_path, width, height):
        key = self.env.get("OPENAI_API_KEY")
        if not key:
            raise RuntimeError("OPENAI_API_KEY ausente no .env")
        size = "1792x1024" if width >= height else "1024x1792"
        r = requests.post(
            "https://api.openai.com/v1/images/generations",
            headers={"Authorization": f"Bearer {key}", "content-type": "application/json"},
            json={"model": "gpt-image-1", "prompt": prompt, "size": size, "n": 1},
            timeout=180,
        )
        r.raise_for_status()
        b64 = r.json()["data"][0]["b64_json"]
        out_path.write_bytes(base64.b64decode(b64))
        return out_path


class NoImage(ImageProvider):
    name = "sem arte IA"

    def generate(self, prompt, out_path, width, height):
        return None


_REGISTRY = {"pollinations": PollinationsImage, "openai-image": OpenAIImage, "none": NoImage}


def get_image(ctx) -> ImageProvider:
    provider = ctx.cfg("image.provider", "pollinations")
    cls = _REGISTRY.get(provider)
    if not cls:
        raise RuntimeError(f"image.provider desconhecido: {provider} (use {list(_REGISTRY)})")
    return cls(ctx)
