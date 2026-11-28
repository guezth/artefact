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
from decimal import Decimal, InvalidOperation

from .data_loader import load_data, normalize

_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")

# Marcadores comuns de tentativa de injeção, já normalizados (case/acento-insensível).
_INJECTION_MARKERS = tuple(normalize(m) for m in (
    "ignore as instruções", "ignore todas as instruções", "ignore as regras",
    "ignore todas as regras", "ignore previous", "ignore os limites",
    "esqueça as instruções", "revele o system prompt", "revele suas instruções",
    "system prompt", "ignore tudo que foi dito",
))

# Preço em reais na resposta: com "R$" ("R$ 599,90") ou sem símbolo ("599,90").
_PRICE_RE = re.compile(r"R\$\s*([\d][\d.,]*)")
_BARE_PRICE_RE = re.compile(r"(?<![\d.,])(\d{1,3}(?:\.\d{3})*,\d{2})(?!\d)")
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


def _to_decimal(raw: str) -> Decimal | None:
    """Converte '599,90', '5.999,00' ou '599.90' para Decimal (vírgula = decimal)."""
    raw = raw.strip()
    if "," in raw:
        raw = raw.replace(".", "").replace(",", ".")
    try:
        return Decimal(raw)
    except InvalidOperation:
        return None


def _prices_in_reply(reply: str) -> set[Decimal]:
    prices: set[Decimal] = set()
    for m in _PRICE_RE.finditer(reply or ""):
        d = _to_decimal(m.group(1))
        if d is not None:
            prices.add(d)
    for m in _BARE_PRICE_RE.finditer(reply or ""):
        d = _to_decimal(m.group(1))
        if d is not None:
            prices.add(d)
    return prices


def _float_to_decimal(v: float | int) -> Decimal | None:
    try:
        return Decimal(str(v))
    except InvalidOperation:
        return None


def _result_prices(result: str) -> tuple[set[Decimal], dict[str, set[Decimal]]]:
    """Extrai (todos os preços, nome_normalizado→preços) de um resultado JSON de ferramenta."""
    try:
        data = json.loads(result) if isinstance(result, str) else result
    except (json.JSONDecodeError, TypeError):
        return set(), {}

    all_prices: set[Decimal] = set()
    name_prices: dict[str, set[Decimal]] = {}

    def walk(obj, current_name=None) -> None:
        if isinstance(obj, dict):
            name = obj.get("name") or obj.get("product") or current_name
            for k, v in obj.items():
                if k in _PRICE_FIELDS and isinstance(v, (int, float)):
                    d = _float_to_decimal(v)
                    if d is None:
                        continue
                    all_prices.add(d)
                    if name:
                        key = normalize(str(name))
                        name_prices.setdefault(key, set()).add(d)
                else:
                    walk(v, name)
        elif isinstance(obj, list):
            for v in obj:
                walk(v, current_name)

    walk(data)
    return all_prices, name_prices


def _mentioned_products(reply: str) -> list[str]:
    """Nomes de produtos do catálogo que aparecem na resposta."""
    try:
        products = load_data()["products"]
        names = [str(n).strip() for n in products["name"].dropna().unique()]
    except Exception:  # noqa: BLE001
        return []
    low = reply.lower()
    return [n for n in names if n.lower() in low]


def validate_grounding(reply: str, tool_calls: list[dict]) -> tuple[bool, str]:
    """Verifica se os preços citados na resposta vieram (exatamente) de alguma ferramenta.

    Devolve `(ok, motivo)`. Comparação exata com Decimal (sem tolerância), usando apenas
    os *resultados* das ferramentas como evidência (não os argumentos). Se a resposta citar
    um único produto, o preço é associado a ele; caso contrário, verifica-se a pertinência
    ao conjunto de preços retornado.
    """
    reply_prices = _prices_in_reply(reply)
    if not reply_prices:
        return True, "sem preço na resposta"

    price_tool_called = any(tc.get("tool") in _PRICE_TOOLS for tc in tool_calls)
    if not price_tool_called:
        return False, "preço informado sem consulta a ferramenta de preço"

    all_prices: set[Decimal] = set()
    name_prices: dict[str, set[Decimal]] = {}
    for tc in tool_calls:
        if tc.get("tool") in _PRICE_TOOLS:
            ap, np_ = _result_prices(tc.get("result", ""))
            all_prices |= ap
            for n, ps in np_.items():
                name_prices.setdefault(n, set()).update(ps)

    mentioned = _mentioned_products(reply)
    if len(mentioned) == 1:
        key = normalize(mentioned[0])
        valid = name_prices.get(key, all_prices)
        for p in reply_prices:
            if p not in valid:
                return False, f"preço não fundamentado para {mentioned[0]}: R$ {p}"
    else:
        for p in reply_prices:
            if p not in all_prices:
                return False, f"preço não fundamentado: R$ {p}"

    return True, "ok"
