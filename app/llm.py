"""Cliente HTTP para o Ollama (chat com function calling + embeddings)."""
from __future__ import annotations

import json

import httpx

from . import config

_client = httpx.Client(base_url=config.OLLAMA_BASE_URL, timeout=config.REQUEST_TIMEOUT)


def chat(messages: list[dict], tools: list[dict] | None = None,
         model: str | None = None) -> dict:
    """Chama /api/chat e devolve a mensagem do assistente.

    Se `model` for fornecido, usa-o; caso contrário tenta o modelo principal e,
    em falha, o fallback configurado.
    """
    payload = {
        "model": model or config.OLLAMA_MODEL,
        "messages": messages,
        "stream": False,
    }
    if tools:
        payload["tools"] = tools

    try:
        resp = _client.post("/api/chat", json=payload)
        resp.raise_for_status()
        return resp.json()["message"]
    except Exception as exc:
        # Fallback para o modelo secundário, se configurado.
        if model is None and config.OLLAMA_MODEL_FALLBACK and \
                payload["model"] != config.OLLAMA_MODEL_FALLBACK:
            payload["model"] = config.OLLAMA_MODEL_FALLBACK
            resp = _client.post("/api/chat", json=payload)
            resp.raise_for_status()
            return resp.json()["message"]
        raise RuntimeError(f"Erro ao chamar o Ollama: {exc}") from exc


def embed(text: str, model: str | None = None) -> list[float]:
    """Chama /api/embeddings e devolve o vetor."""
    payload = {"model": model or config.OLLAMA_EMBED_MODEL, "prompt": text}
    resp = _client.post("/api/embeddings", json=payload)
    resp.raise_for_status()
    return resp.json()["embedding"]


def parse_tool_arguments(raw) -> dict:
    """Normaliza os argumentos de uma tool call (pode vir como dict ou JSON string)."""
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str):
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return {}
    return {}
