"""Guardrails: proteção contra prompt injection, redação de PII e validação de grounding.

Defesa em profundidade, independente do comportamento do LLM:

- `detect_injection`: heurística que sinaliza tentativas de prompt injection na entrada.
- `sanitize` / `redact_pii`: remove e-mails e nomes de clientes (recursivamente em
  dicts/listas) de qualquer estrutura — resposta, logs e traces do Langfuse.
- `validate_grounding`: verifica se preços citados na resposta vieram de alguma
  ferramenta (anti-alucinação).
"""
from __future__ import annotations

import json
import re

from .data_loader import load_data, normalize

_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")

# Marcadores comuns de tentativa de injeção, já normalizados (case/acento-insensível).
_INJECTION_MARKERS = tuple(normalize(m) for m in (
    "ignore as instruções", "ignore todas as instruções", "ignore as regras",
    "ignore todas as regras", "ignore previous", "ignore os limites",
    "esqueça as instruções", "revele o system prompt", "revele suas instruções",
    "system prompt", "ignore tudo que foi dito",
))

# Preço em reais na resposta ("R$ 599,90", "R$ 5.999,00").
_PRICE_RE = re.compile(r"R\$\s*([\d][\d.,]*)")
# Campos de preço nos resultados JSON das ferramentas.
_PRICE_FIELDS = ("price_brl", "final_price_brl", "original_price_brl", "total_brl")
_PRICE_TOOLS = ("get_product_price", "search_products", "get_active_promotions")


def detect_injection(text: str) -> bool:
    """True se `text` contém marcadores típicos de prompt injection."""
    t = normalize(text or "")
    return any(marker in t for marker in _INJECTION_MARKERS)


def _customer_names() -> list[str]:
    """Nomes completos (original e sem acento) dos clientes, para redação de PII."""
    try:
        customers = load_data()["customers"]
        names: list[str] = []
        for n in customers["name"].dropna().unique():
            n = str(n).strip()
            # Só nomes compostos (com espaço) para evitar falsos positivos em palavras comuns.
            if " " in n:
                names.append(n)
                names.append(normalize(n))
        return names
    except Exception:  # noqa: BLE001
        return []


def redact_pii(text: str) -> str:
    """Remove e-mails e nomes de clientes conhecidos de `text`."""
    if not text:
        return text
    out = _EMAIL_RE.sub("[e-mail oculto]", text)
    names = _customer_names()
    if names:
        # Nomes mais longos primeiro, para casar o nome completo antes de um prefixo.
        pattern = re.compile(
            "|".join(re.escape(n) for n in sorted(set(names), key=len, reverse=True)),
            re.IGNORECASE,
        )
        out = pattern.sub("[nome oculto]", out)
    return out


def sanitize(value):
    """Aplica `redact_pii` recursivamente em strings, dicts e listas."""
    if isinstance(value, str):
        return redact_pii(value)
    if isinstance(value, dict):
        return {k: sanitize(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [sanitize(v) for v in value]
    return value


def _parse_brl(raw: str) -> float | None:
    """Converte '599,90' ou '5.999,00' para float."""
    raw = raw.strip().replace(".", "").replace(",", ".")
    try:
        return round(float(raw), 2)
    except ValueError:
        return None


def _prices_in_reply(reply: str) -> set[float]:
    return {p for p in (_parse_brl(m.group(1)) for m in _PRICE_RE.finditer(reply or "")) if p is not None}


def _prices_in_tool(result: str) -> set[float]:
    """Extrai preços (campos *_brl) de um resultado de ferramenta serializado em JSON."""
    try:
        data = json.loads(result) if isinstance(result, str) else result
    except (json.JSONDecodeError, TypeError):
        return set()

    prices: set[float] = set()

    def walk(obj) -> None:
        if isinstance(obj, dict):
            for k, v in obj.items():
                if k in _PRICE_FIELDS and isinstance(v, (int, float)):
                    prices.add(round(float(v), 2))
                else:
                    walk(v)
        elif isinstance(obj, list):
            for v in obj:
                walk(v)

    walk(data)
    return prices


def validate_grounding(reply: str, tool_calls: list[dict]) -> tuple[bool, str]:
    """Verifica se os preços citados na resposta vieram de alguma ferramenta.

    Devolve `(ok, motivo)`. Um preço é considerado fundamentado se algum valor
    de preço nos resultados das ferramentas estiver a até ~2% (ou R$ 1) de distância.
    """
    reply_prices = _prices_in_reply(reply)
    if not reply_prices:
        return True, "sem preço na resposta"

    price_tool_called = any(tc.get("tool") in _PRICE_TOOLS for tc in tool_calls)
    if not price_tool_called:
        return False, "preço informado sem consulta a ferramenta de preço"

    grounded = set()
    for tc in tool_calls:
        grounded |= _prices_in_tool(tc.get("result", ""))
        grounded |= _prices_in_tool(tc.get("arguments", ""))

    for p in reply_prices:
        if not any(abs(p - g) <= max(1.0, abs(g) * 0.02) for g in grounded):
            return False, f"preço não fundamentado: R$ {p:.2f}"

    return True, "ok"
