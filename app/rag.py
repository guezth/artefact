"""RAG sobre o manual de políticas (PDF) usando embeddings + similaridade de cosseno.

Estratégia: parse do PDF via PyMuPDF (a extração do pypdf vinha fragmentada por
glifos), chunking por seção (1., 2., ... 10.) e recuperação por similaridade de
cosseno sobre embeddings do `embeddinggemma`. Sem vector DB externo: os vetores
ficam numa matriz numpy em memória.
"""
from __future__ import annotations

import re
import unicodedata
from functools import lru_cache

import numpy as np

from . import config
from .data_loader import normalize

_HEADING_RE = re.compile(r"^\s*(\d{1,2})\.\s+(.+)$")

# Palavras que indicam cabeçalho/rodapé de página e devem ser descartadas.
_NOISE = {"página", "pagina", "empório", "emporio", "da", "música", "musica",
          "manual", "políticas", "politicas", "e", "procedimentos",
          "sua", "começa", "comeca", "aqui", "última", "ultima",
          "atualização", "atualizacao", "junho", "versão", "versao"}


def _clean_text(text: str) -> str:
    """Remove o caractere de substituição (U+FFFD) e colapsa espaços extras."""
    text = text.replace("\ufffd", "")
    text = text.replace("\u00a0", " ")
    text = re.sub(r"\s+", " ", text)
    return text.strip()


@lru_cache(maxsize=1)
def _load_chunks() -> list[str]:
    """Extrai e fati o PDF em seções (uma por seção de nível 1)."""
    import pymupdf  # import tardio: evita depender do pymupdf em testes unitários

    doc = pymupdf.open(str(config.PDF_PATH))
    raw = "\n".join(page.get_text() for page in doc)
    doc.close()

    lines = [_clean_text(ln) for ln in raw.splitlines()]
    sections: dict[str, list[str]] = {}
    order: list[str] = []
    current: str | None = None

    for ln in lines:
        if not ln:
            continue
        m = _HEADING_RE.match(ln)
        if m and m.group(1) not in _NOISE and len(m.group(2)) < 60:
            # Inicia uma nova seção de nível 1.
            current = m.group(1)
            if current not in sections:
                sections[current] = []
                order.append(current)
            sections[current].append(ln)
        elif current is not None:
            sections[current].append(ln)

    chunks = [" ".join(sections[k]) for k in order]
    # Normaliza acentos para casar com a query (ver data_loader.normalize).
    chunks = [normalize(c) for c in chunks if len(c) > 20]
    return chunks


@lru_cache(maxsize=1)
def _load_embedding_matrix() -> tuple[np.ndarray, list[str]]:
    """Embebe cada chunk e devolve a matriz (n_chunks x dim) + lista de textos."""
    from .llm import embed  # import tardio para evitar ciclo

    chunks = _load_chunks()
    vecs = [embed(c) for c in chunks]
    matrix = np.vstack(vecs).astype(np.float32)
    # Normaliza por linha para o cosseno virar produto interno.
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    matrix /= norms
    return matrix, chunks


def search_policies(query: str, top_k: int | None = None,
                    deadline: float | None = None) -> list[dict]:
    """Recupera as seções do manual mais relevantes para a query."""
    top_k = top_k or config.TOP_K_POLICIES
    from .llm import embed

    matrix, chunks = _load_embedding_matrix()
    q = np.asarray(embed(normalize(query), deadline=deadline), dtype=np.float32)
    q = q / (np.linalg.norm(q) or 1.0)

    scores = matrix @ q
    idxs = np.argsort(scores)[::-1][:top_k]

    results = []
    for i in idxs:
        if scores[i] < 0.15:  # limiar mínimo de relevância
            continue
        results.append({"score": float(scores[i]), "section": chunks[i]})
    return results
