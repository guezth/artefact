"""Loop de function calling (ReAct) do agente."""
from __future__ import annotations

import logging

from . import config
from .llm import chat, parse_tool_arguments
from .prompts import SYSTEM_PROMPT
from .tools import TOOL_DEFINITIONS, execute_tool

logger = logging.getLogger("empório.agent")


def run_agent(user_message: str, history: list[dict]) -> dict:
    """Executa o loop ReAct até obter a resposta final.

    Devolve um dict com `content` (resposta final) e `tool_calls` (trace das
    ferramentas chamadas, útil para log/observabilidade).
    """
    messages: list[dict] = [{"role": "system", "content": SYSTEM_PROMPT}]
    # Histórico: apenas mensagens de usuário/assistente (sem tool calls antigas).
    messages.extend(history)
    messages.append({"role": "user", "content": user_message})

    trace: list[dict] = []

    for step in range(config.MAX_AGENT_STEPS):
        message = chat(messages, tools=TOOL_DEFINITIONS)

        tool_calls = message.get("tool_calls") or []
        if not tool_calls:
            content = message.get("content") or ""
            return {"content": content, "tool_calls": trace}

        # Registra a mensagem do assistente (com as tool_calls) e executa cada uma.
        messages.append(message)
        for tc in tool_calls:
            fn = tc.get("function", {})
            name = fn.get("name", "")
            args = parse_tool_arguments(fn.get("arguments", {}))
            logger.info("tool call -> %s(%s)", name, args)

            result = execute_tool(name, args)
            trace.append({"tool": name, "arguments": args, "result": result})

            messages.append({
                "role": "tool",
                "content": result,
                "tool_name": name,
            })

    # Esgotou o limite de passos: devolve o último conteúdo disponível.
    logger.warning("limite de %d passos atingido", config.MAX_AGENT_STEPS)
    return {"content": "Hmm, não consegui concluir a resposta. Pode reformular a pergunta?",
            "tool_calls": trace}
