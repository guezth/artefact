"""Camada de observabilidade (Langfuse).

Integração **opt-in e não-bloqueante**:

- Se `LANGFUSE_PUBLIC_KEY` e `LANGFUSE_SECRET_KEY` não estiverem definidas, todas
  as funções viram *no-op* e o agente funciona normalmente.
- Falhas do Langfuse (rede, SDK, configuração) **nunca** derrubam o atendimento:
  são logadas em nível debug e ignoradas.

Estrutura capturada por conversa:

    trace "chat" (agent)
    ├── generation "llm"   (uma por tentativa de modelo: kimi e/ou gemma)
    └── tool "check_stock" / "get_product_price" / ... (uma por chamada)
"""
from __future__ import annotations

import logging
from typing import Any

from . import config
from . import guardrails

logger = logging.getLogger("empório.observabilidade")

_client: Any | None = None
_disabled = False


def is_enabled() -> bool:
    """True se as credenciais do Langfuse estiverem configuradas."""
    return bool(config.LANGFUSE_PUBLIC_KEY and config.LANGFUSE_SECRET_KEY)


def _get_client() -> Any | None:
    """Devolve o cliente Langfuse (criado uma única vez) ou None se desativado."""
    global _client, _disabled
    if _disabled:
        return None
    if _client is None:
        if not is_enabled():
            _disabled = True
            return None
        try:
            from langfuse import Langfuse

            kwargs = {
                "public_key": config.LANGFUSE_PUBLIC_KEY,
                "secret_key": config.LANGFUSE_SECRET_KEY,
            }
            if config.LANGFUSE_HOST:
                kwargs["host"] = config.LANGFUSE_HOST
            _client = Langfuse(**kwargs)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Langfuse indisponível (%s); tracing desativado", exc)
            _disabled = True
            return None
    return _client


def flush() -> None:
    """Envia as observações pendentes (chame ao final de cada requisição)."""
    client = _get_client()
    if client is None:
        return
    try:
        client.flush()
    except Exception as exc:  # noqa: BLE001
        logger.debug("flush do Langfuse falhou: %s", exc)


def start_trace(session_id: str | None, input_: Any) -> Any | None:
    """Inicia o trace raiz da conversa (tipo `agent`). Devolve o span ou None."""
    client = _get_client()
    if client is None:
        return None
    try:
        return client.start_observation(
            name="chat",
            as_type="agent",
            input=guardrails.sanitize(input_),
            metadata={"session_id": session_id} if session_id else None,
        )
    except Exception as exc:  # noqa: BLE001
        logger.debug("erro ao iniciar trace: %s", exc)
        return None


def start_generation(parent: Any | None, model: str, input_: Any) -> Any | None:
    """Inicia uma geração (chamada LLM) filha de `parent`. Devolve o span ou None."""
    if parent is None:
        return None
    try:
        return parent.start_observation(
            name="llm",
            as_type="generation",
            model=model,
            input=guardrails.sanitize(input_),
        )
    except Exception as exc:  # noqa: BLE001
        logger.debug("erro ao iniciar generation: %s", exc)
        return None


def start_tool(parent: Any | None, name: str, arguments: dict) -> Any | None:
    """Inicia um span de ferramenta filho de `parent`. Devolve o span ou None."""
    if parent is None:
        return None
    try:
        return parent.start_observation(
            name=name,
            as_type="tool",
            input=guardrails.sanitize(arguments),
        )
    except Exception as exc:  # noqa: BLE001
        logger.debug("erro ao iniciar tool span: %s", exc)
        return None


def finish(span: Any | None, **kwargs: Any) -> None:
    """Atualiza e encerra uma observação. No-op se `span` for None."""
    if span is None:
        return
    try:
        if kwargs:
            # Sanitiza saída/status antes de enviar ao Langfuse.
            kwargs = {k: (guardrails.sanitize(v) if k in ("output", "status_message") else v)
                      for k, v in kwargs.items()}
            span.update(**kwargs)
    except Exception as exc:  # noqa: BLE001
        logger.debug("erro ao atualizar observação: %s", exc)
    try:
        span.end()
    except Exception as exc:  # noqa: BLE001
        logger.debug("erro ao encerrar observação: %s", exc)
