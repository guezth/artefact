"""Cliente HTTP para o Ollama (chat com function calling + embeddings)."""
from __future__ import annotations

import json
import time

import httpx

from . import config
from . import observability

_client = httpx.Client(base_url=config.OLLAMA_BASE_URL, timeout=config.REQUEST_TIMEOUT)


def _usage(data: dict) -> dict | None:
    """Extrai o uso de tokens da resposta do Ollama (Langfuse: input/output/total)."""
    prompt = data.get("prompt_eval_count")
    eval_count = data.get("eval_count")
    if prompt is None and eval_count is None:
        return None
    prompt = int(prompt or 0)
    eval_count = int(eval_count or 0)
    return {"input": prompt, "output": eval_count, "total": prompt + eval_count}


def chat(messages: list[dict], tools: list[dict] | None = None,
         model: str | None = None, deadline: float | None = None,
         trace=None) -> dict:
    """Chama /api/chat e devolve a mensagem do assistente.

    Se `model` for fornecido, usa apenas ele. Caso contrário, tenta o modelo
    principal (kimi) e, em falha, o fallback (gemma).

    `deadline` (monotonic, segundos) é o orçamento de tempo total: cada
    tentativa usa apenas o tempo restante e, se ele se esgotar, nenhum outro
    modelo é consultado.

    `trace` é o span raiz do Langfuse (opcional): cada tentativa gera um span
    `generation` filho com modelo, tokens e saída/erro.
    """
    payload = {
        "model": model or config.OLLAMA_MODEL,
        "messages": messages,
        "stream": False,
    }
    if tools:
        payload["tools"] = tools

    # Cadeia de modelos: principal + fallback (se houver).
    models = [payload["model"]]
    if model is None and config.OLLAMA_MODEL_FALLBACK and \
            payload["model"] != config.OLLAMA_MODEL_FALLBACK:
        models.append(config.OLLAMA_MODEL_FALLBACK)

    last_exc: Exception | None = None
    for i, m in enumerate(models):
        payload["model"] = m
        if deadline is not None:
            remaining = deadline - time.monotonic()
            # Reserva um tempo mínimo para os modelos seguintes (fallback), para
            # que o principal não consuma todo o orçamento.
            if i < len(models) - 1:
                remaining -= config.FALLBACK_RESERVE
            if remaining <= 0:
                break
            timeout = remaining
        else:
            timeout = config.REQUEST_TIMEOUT

        gen = observability.start_generation(trace, m, messages)
        try:
            resp = _client.post("/api/chat", json=payload, timeout=timeout)
            resp.raise_for_status()
            data = resp.json()
            message = data["message"]
            observability.finish(gen, output=message, usage_details=_usage(data))
            return message
        except Exception as exc:  # noqa: BLE001
            observability.finish(gen, level="ERROR", status_message=str(exc))
            last_exc = exc

    raise RuntimeError(f"Erro ao chamar o Ollama: {last_exc}") from last_exc


def embed(text: str, model: str | None = None, deadline: float | None = None) -> list[float]:
    """Chama /api/embeddings e devolve o vetor, respeitando o `deadline` se informado."""
    payload = {"model": model or config.OLLAMA_EMBED_MODEL, "prompt": text}
    timeout = config.REQUEST_TIMEOUT
    if deadline is not None:
        timeout = deadline - time.monotonic()
        if timeout <= 0:
            raise RuntimeError("tempo esgotado para embeddings")
    resp = _client.post("/api/embeddings", json=payload, timeout=timeout)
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
