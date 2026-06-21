"""TTS plugável: narração natural.

Default: Azure Speech Neural (free tier ~0,5M chars/mês), via REST.
Alternativas: OpenAI (gpt-4o-mini-tts), Coqui XTTS (local/grátis), Piper (local/grátis).
Cada provider escreve um WAV e devolve a duração em segundos.
"""
from __future__ import annotations

import subprocess
import time
from pathlib import Path
from xml.sax.saxutils import escape

import requests

from utils import ffprobe_duration, log


class TTSProvider:
    name = "base"

    def __init__(self, ctx):
        self.ctx = ctx
        self.env = ctx.env
        self.voice = ctx.cfg("tts.voice", "")
        self.rate = ctx.cfg("tts.rate", "+0%")
        self.pitch = ctx.cfg("tts.pitch", "+0%")
        self.style = ctx.cfg("tts.style")

    def synthesize(self, text: str, out_path: Path) -> float:
        raise NotImplementedError

    def credit(self) -> str:
        return f"{self.name} — {self.voice}".strip(" —")


class AzureTTS(TTSProvider):
    name = "Azure Neural TTS"

    def _ssml(self, text: str) -> str:
        inner = escape(text)
        prosody = f'<prosody rate="{self.rate}" pitch="{self.pitch}">{inner}</prosody>'
        if self.style:
            prosody = f'<mstts:express-as style="{self.style}">{prosody}</mstts:express-as>'
        return (
            '<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" '
            'xmlns:mstts="https://www.w3.org/2001/mstts" xml:lang="pt-BR">'
            f'<voice name="{self.voice or "pt-BR-ThalitaNeural"}">{prosody}</voice></speak>'
        )

    def synthesize(self, text, out_path):
        key = self.env.get("AZURE_SPEECH_KEY")
        region = self.env.get("AZURE_SPEECH_REGION")
        if not key or not region:
            raise RuntimeError("AZURE_SPEECH_KEY/AZURE_SPEECH_REGION ausentes no .env")
        url = f"https://{region}.tts.speech.microsoft.com/cognitiveservices/v1"
        headers = {
            "Ocp-Apim-Subscription-Key": key,
            "Content-Type": "application/ssml+xml",
            "X-Microsoft-OutputFormat": "riff-24khz-16bit-mono-pcm",
            "User-Agent": "tela-veia-app",
        }
        last = None
        for attempt in range(4):
            try:
                r = requests.post(url, data=self._ssml(text).encode("utf-8"),
                                  headers=headers, timeout=120)
                if r.status_code == 429:
                    time.sleep(3 * (attempt + 1))
                    continue
                r.raise_for_status()
                out_path.write_bytes(r.content)
                return ffprobe_duration(out_path)
            except Exception as e:  # noqa: BLE001
                last = e
                time.sleep(2 * (attempt + 1))
        raise RuntimeError(f"Azure TTS falhou: {last}")


class OpenAITTS(TTSProvider):
    name = "OpenAI TTS"

    def synthesize(self, text, out_path):
        key = self.env.get("OPENAI_API_KEY")
        if not key:
            raise RuntimeError("OPENAI_API_KEY ausente no .env")
        model = self.ctx.cfg("tts.model", "gpt-4o-mini-tts")
        r = requests.post(
            "https://api.openai.com/v1/audio/speech",
            headers={"Authorization": f"Bearer {key}", "content-type": "application/json"},
            json={"model": model, "voice": self.voice or "onyx",
                  "input": text, "response_format": "wav"},
            timeout=120,
        )
        r.raise_for_status()
        out_path.write_bytes(r.content)
        return ffprobe_duration(out_path)


class CoquiTTS(TTSProvider):
    name = "Coqui XTTS-v2 (local)"
    _engine = None

    def synthesize(self, text, out_path):
        if CoquiTTS._engine is None:
            try:
                from TTS.api import TTS as _TTS  # type: ignore
            except ImportError as e:  # noqa: BLE001
                raise RuntimeError("Instale `pip install TTS` para usar coqui") from e
            log("Carregando XTTS-v2 (primeira vez baixa o modelo)...", "info")
            CoquiTTS._engine = _TTS("tts_models/multilingual/multi-dataset/xtts_v2")
        speaker_wav = self.ctx.cfg("tts.speaker_wav")
        CoquiTTS._engine.tts_to_file(
            text=text, language="pt", file_path=str(out_path),
            speaker_wav=speaker_wav, speaker=None if speaker_wav else "Ana Florence",
        )
        return ffprobe_duration(out_path)


class PiperTTS(TTSProvider):
    name = "Piper (local)"

    def synthesize(self, text, out_path):
        model = self.ctx.cfg("tts.piper_model")
        if not model:
            raise RuntimeError("defina tts.piper_model (.onnx) no config.yaml")
        proc = subprocess.run(["piper", "--model", model, "--output_file", str(out_path)],
                              input=text, text=True, capture_output=True)
        if proc.returncode != 0:
            raise RuntimeError(f"piper falhou: {proc.stderr[-500:]}")
        return ffprobe_duration(out_path)


_REGISTRY = {"azure": AzureTTS, "openai": OpenAITTS, "coqui": CoquiTTS, "piper": PiperTTS}


def get_tts(ctx) -> TTSProvider:
    provider = ctx.cfg("tts.provider", "azure")
    cls = _REGISTRY.get(provider)
    if not cls:
        raise RuntimeError(f"tts.provider desconhecido: {provider} (use {list(_REGISTRY)})")
    return cls(ctx)
