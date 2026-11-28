"""Guardrails: proteção contra prompt injection e redação de dados pessoais (PII).

Defesa em profundidade, independente do comportamento do LLM:

- `detect_injection`: heurística que sinaliza tentativas de prompt injection na entrada
  (usada para log/observabilidade — a defesa comportamental vive no system prompt).
- `redact_pii`: remove e-mails e nomes de clientes conhecidos da resposta final, como
  último recurso para garantir que dado pessoal nunca chegue ao usuário, mesmo que o
  modelo alucine.
"""
from __future__ import annotations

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
