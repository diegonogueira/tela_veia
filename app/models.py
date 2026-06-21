"""Estruturas de dados e o objeto Context que circula pelo pipeline."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from utils import OUTPUT_DIR, read_json, slugify, write_json

# Ordem canônica dos segmentos do roteiro (o LLM preenche a narração de cada um).
SEGMENT_PLAN = [
    ("abertura",    "Abertura / gancho"),
    ("contexto",    "Contexto e época"),
    ("sinopse",     "Do que se trata (sem spoiler pesado)"),
    ("diretor",     "O diretor"),
    ("elenco",      "Elenco e personagens"),
    ("producao",    "Bastidores e produção"),
    ("curiosidades", "Curiosidades"),
    ("recepcao",    "Recepção, prêmios e bilheteria"),
    ("analise",     "Análise / review (opinião)"),
    ("nota",        "Nota final e veredito"),
    ("encerramento", "Encerramento e CTA"),
]


class Credits:
    """Acumula TUDO que for usado, para a tela de créditos e a descrição."""

    def __init__(self) -> None:
        self.items: dict[str, list[str]] = {}

    def add(self, category: str, text: str) -> None:
        bucket = self.items.setdefault(category, [])
        if text and text not in bucket:
            bucket.append(text)

    def to_dict(self) -> dict:
        return self.items

    def render_lines(self) -> list[str]:
        order = ["Dados", "Imagens", "Música", "Voz (TTS)", "Roteiro (LLM)",
                 "Fontes", "Licenças", "Avisos"]
        lines: list[str] = []
        for cat in order + [c for c in self.items if c not in order]:
            for item in self.items.get(cat, []):
                lines.append(f"{cat}: {item}")
        return lines


@dataclass
class Context:
    name: str
    year: int | None
    config: dict
    env: dict
    slug: str = ""
    credits: Credits = field(default_factory=Credits)

    def __post_init__(self) -> None:
        if not self.slug:
            self.slug = slugify(f"{self.name}-{self.year}" if self.year else self.name)
        self.out.mkdir(parents=True, exist_ok=True)

    # --- diretórios/arquivos do projeto para este filme ---
    @property
    def out(self) -> Path:
        return OUTPUT_DIR / self.slug

    @property
    def cache_dir(self) -> Path:
        d = self.out / "cache"
        d.mkdir(parents=True, exist_ok=True)
        return d

    @property
    def images_dir(self) -> Path:
        d = self.out / "images"
        d.mkdir(parents=True, exist_ok=True)
        return d

    @property
    def audio_dir(self) -> Path:
        d = self.out / "audio"
        d.mkdir(parents=True, exist_ok=True)
        return d

    @property
    def clips_dir(self) -> Path:
        d = self.out / "clips"
        d.mkdir(parents=True, exist_ok=True)
        return d

    @property
    def facts_path(self) -> Path:
        return self.out / "facts.json"

    @property
    def roteiro_path(self) -> Path:
        return self.out / "roteiro.json"

    @property
    def roteiro_final_path(self) -> Path:
        return self.out / "roteiro_final.json"

    @property
    def factcheck_report_path(self) -> Path:
        return self.out / "factcheck_report.json"

    @property
    def credits_path(self) -> Path:
        return self.out / "credits.json"

    @property
    def srt_path(self) -> Path:
        return self.out / "legendas.srt"

    @property
    def video_path(self) -> Path:
        return self.out / "video.mp4"

    @property
    def thumb_path(self) -> Path:
        return self.out / "thumb.jpg"

    @property
    def youtube_path(self) -> Path:
        return self.out / "youtube.txt"

    # --- helpers de config aninhada: cfg("video.width", 1920) ---
    def cfg(self, dotted: str, default=None):
        node = self.config
        for part in dotted.split("."):
            if isinstance(node, dict) and part in node:
                node = node[part]
            else:
                return default
        return node if node is not None else default

    # --- persistência de créditos ---
    def save_credits(self) -> None:
        write_json(self.credits_path, self.credits.to_dict())

    def load_credits(self) -> None:
        if self.credits_path.exists():
            self.credits.items = read_json(self.credits_path)
