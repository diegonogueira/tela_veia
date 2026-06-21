"""LLM plugável: roteiro e verificação factual.

Defaults: Anthropic (claude-sonnet-4-6). Trocável para OpenAI ou Ollama (local/grátis).
Usamos REST direto para não depender de SDKs que podem não ter wheel no Python 3.14.
"""
from __future__ import annotations

import json
import os
import re
import subprocess

from utils import http_post_json


def extract_json(text: str):
    """Extrai um objeto JSON da resposta do modelo (tolera ```json ... ``` e texto ao redor)."""
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*(.+?)```", text, re.DOTALL)
    if fence:
        text = fence.group(1).strip()
    # tenta o texto inteiro; se falhar, pega do primeiro { ao último }
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start != -1 and end != -1:
            return json.loads(text[start:end + 1])
        raise


class LLMProvider:
    name = "base"

    def __init__(self, model: str, env: dict, **opts):
        self.model = model
        self.env = env
        self.opts = opts

    def complete(self, system: str, user: str, *, max_tokens: int = 8000,
                 temperature: float = 0.7) -> str:
        raise NotImplementedError

    def credit(self) -> str:
        return f"{self.name} ({self.model})"


class AnthropicLLM(LLMProvider):
    name = "Anthropic"

    def complete(self, system, user, *, max_tokens=8000, temperature=0.7):
        key = self.env.get("ANTHROPIC_API_KEY")
        if not key:
            raise RuntimeError("ANTHROPIC_API_KEY ausente no .env")
        data = http_post_json(
            "https://api.anthropic.com/v1/messages",
            {
                "model": self.model,
                "max_tokens": max_tokens,
                "temperature": temperature,
                "system": system,
                "messages": [{"role": "user", "content": user}],
            },
            headers={
                "x-api-key": key,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
        )
        return "".join(b.get("text", "") for b in data.get("content", []))


class ClaudeCLILLM(LLMProvider):
    """Usa o Claude Code (CLI ``claude -p``) com a sua assinatura logada (ex.: Claude Max).

    NÃO usa ANTHROPIC_API_KEY e NÃO cobra por token — consome os limites da sua
    assinatura. Removemos ANTHROPIC_API_KEY do ambiente do subprocesso para garantir
    que a autenticação seja a da assinatura (OAuth), nunca uma chave de API.
    """
    name = "Claude Code (assinatura)"

    def complete(self, system, user, *, max_tokens=8000, temperature=0.7):
        # max_tokens/temperature não são expostos pelo CLI; o Claude Code usa seus
        # próprios defaults. O tamanho do roteiro é guiado pelo prompt (target_words).
        binary = self.env.get("CLAUDE_CLI_BIN", "claude")
        cmd = [
            binary, "-p",
            "--output-format", "json",
            "--model", self.model,
            "--system-prompt", system,
            # tarefa é só gerar texto/JSON; bloqueia ferramentas pra não divagar.
            "--disallowedTools",
            "Bash,Edit,Write,Read,Glob,Grep,WebFetch,WebSearch,Task,NotebookEdit",
        ]
        # força auth de assinatura: sem chave de API no ambiente do subprocesso.
        sub_env = {k: v for k, v in os.environ.items()
                   if k not in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")}
        try:
            proc = subprocess.run(
                cmd, input=user, capture_output=True, text=True,
                timeout=900, env=sub_env,
            )
        except FileNotFoundError:
            raise RuntimeError(
                f"CLI '{binary}' não encontrado. Instale o Claude Code ou defina "
                "CLAUDE_CLI_BIN no .env apontando para o binário.")
        if proc.returncode != 0:
            raise RuntimeError(
                f"'claude -p' falhou (rc={proc.returncode}): "
                f"{(proc.stderr or proc.stdout).strip()[:500]}")
        out = proc.stdout.strip()
        try:
            payload = json.loads(out)
        except json.JSONDecodeError:
            return out  # alguma versão pode devolver texto puro
        if payload.get("is_error"):
            raise RuntimeError(
                f"'claude -p' retornou erro: "
                f"{payload.get('result') or payload.get('api_error_status')}")
        return payload.get("result", "")

    def credit(self) -> str:
        return f"Claude Code / {self.model} (via assinatura)"


class OpenAILLM(LLMProvider):
    name = "OpenAI"

    def complete(self, system, user, *, max_tokens=8000, temperature=0.7):
        key = self.env.get("OPENAI_API_KEY")
        if not key:
            raise RuntimeError("OPENAI_API_KEY ausente no .env")
        data = http_post_json(
            "https://api.openai.com/v1/chat/completions",
            {
                "model": self.model,
                "max_tokens": max_tokens,
                "temperature": temperature,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
            },
            headers={"Authorization": f"Bearer {key}", "content-type": "application/json"},
        )
        return data["choices"][0]["message"]["content"]


class OllamaLLM(LLMProvider):
    name = "Ollama"

    def complete(self, system, user, *, max_tokens=8000, temperature=0.7):
        host = self.env.get("OLLAMA_HOST", "http://localhost:11434")
        data = http_post_json(
            f"{host}/api/chat",
            {
                "model": self.model,
                "stream": False,
                "options": {"temperature": temperature, "num_predict": max_tokens},
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
            },
        )
        return data["message"]["content"]


_REGISTRY = {
    "anthropic": AnthropicLLM,
    "claude-cli": ClaudeCLILLM,
    "claude-code": ClaudeCLILLM,  # alias
    "claude-max": ClaudeCLILLM,   # alias
    "openai": OpenAILLM,
    "ollama": OllamaLLM,
}


def get_llm(ctx, *, model_override: str | None = None, role: str = "script") -> LLMProvider:
    provider = ctx.cfg("llm.provider", "anthropic")
    model = model_override or ctx.cfg("llm.model", "claude-sonnet-4-6")
    if role == "factcheck":
        model = ctx.cfg("llm.factcheck_model") or model
    cls = _REGISTRY.get(provider)
    if not cls:
        raise RuntimeError(f"llm.provider desconhecido: {provider} (use {list(_REGISTRY)})")
    return cls(model, ctx.env)
