"""Loop de function calling (ReAct) do agente."""
from __future__ import annotations

import json
import logging
import time

from . import config
from . import guardrails
from . import observability
from .llm import chat, parse_tool_arguments
from .prompts import SYSTEM_PROMPT
from .tools import TOOL_DEFINITIONS, execute_tool

logger = logging.getLogger("empório.agent")

FALLBACK_MESSAGE = "Não consegui te responder agora. Pode tentar de novo?"


def run_agent(user_message: str, history: list[dict],
              session_id: str | None = None) -> dict:
    """Executa o loop ReAct até obter a resposta final.

    Devolve um dict com `content` (resposta final) e `tool_calls` (trace das
    ferramentas chamadas, útil para log/observabilidade).

    O orçamento de tempo é `config.RESPONSE_TIMEOUT` (padrão 20s): se o modelo
    não produzir a resposta dentro desse prazo (ou a cadeia kimi→gemma falhar),
    devolve uma mensagem amigável convidando a tentar de novo.

    Se o Langfuse estiver configurado, cada conversa vira um trace com spans de
    geração (LLM) e de ferramenta.
    """
    messages: list[dict] = [{"role": "system", "content": SYSTEM_PROMPT}]
    # Histórico: apenas mensagens de usuário/assistente (sem tool calls antigas).
    messages.extend(history)
    messages.append({"role": "user", "content": user_message})

    trace_calls: list[dict] = []
    deadline = time.monotonic() + config.RESPONSE_TIMEOUT
    trace = observability.start_trace(session_id, user_message)
    reply = FALLBACK_MESSAGE

    if guardrails.detect_injection(user_message):
        logger.warning("possível prompt injection detectado na entrada")

    try:
        for step in range(config.MAX_AGENT_STEPS):
            if time.monotonic() >= deadline:
                logger.warning("tempo limite de %ss atingido", config.RESPONSE_TIMEOUT)
                break

            try:
                message = chat(messages, tools=TOOL_DEFINITIONS,
                               deadline=deadline, trace=trace)
            except Exception as exc:  # noqa: BLE001
                logger.warning("falha na cadeia de modelos: %s", exc)
                break

            tool_calls = message.get("tool_calls") or []
            if not tool_calls:
                reply = message.get("content") or ""
                break

            # Registra a mensagem do assistente (com as tool_calls) e executa cada uma.
            messages.append(message)
            for tc in tool_calls:
                fn = tc.get("function", {})
                name = fn.get("name", "")
                args = parse_tool_arguments(fn.get("arguments", {}))
                # Sanitiza argumentos/resultado para log, trace público e Langfuse
                # (o contexto do LLM continua com o resultado bruto).
                safe_args = guardrails.sanitize(args)
                logger.info("tool call -> %s(%s)", name, safe_args)

                tool_span = observability.start_tool(trace, name, safe_args)
                try:
                    result = execute_tool(name, args, deadline=deadline)
                except Exception as exc:  # noqa: BLE001
                    logger.warning("falha na ferramenta %s: %s", name, exc)
                    result = json.dumps(
                        {"error": f"Não consegui consultar {name}. Pode tentar de novo?"},
                        ensure_ascii=False,
                    )
                safe_result = guardrails.sanitize(result)
                observability.finish(tool_span, output=safe_result)
                trace_calls.append({"tool": name, "arguments": safe_args, "result": safe_result})

                messages.append({
                    "role": "tool",
                    "content": result,
                    "tool_name": name,
                })

        # Guardrails de saída: (1) redação de PII e (2) validação de grounding — se a
        # resposta citar um preço que não veio de nenhuma ferramenta, descarta e usa fallback.
        reply = guardrails.redact_pii(reply)
        grounded, reason = guardrails.validate_grounding(reply, trace_calls)
        if not grounded:
            logger.warning("resposta sem grounding (%s); usando fallback", reason)
            reply = FALLBACK_MESSAGE
    finally:
        observability.finish(trace, output=reply)
        observability.flush()

    return {"content": reply, "tool_calls": trace_calls}
