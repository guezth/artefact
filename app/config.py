"""Configuração central do agente (leitura de variáveis de ambiente)."""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

# Carrega .env se existir (não sobrescreve variáveis já definidas no ambiente).
load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent

# --- Ollama -------------------------------------------------------------
# Atenção: não exponha o endereço real do seu servidor Ollama aqui; use o .env
# local (ignorado) para isso.
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "kimi-k2.5:cloud")
OLLAMA_EMBED_MODEL = os.getenv("OLLAMA_EMBED_MODEL", "embeddinggemma:latest")
# Fallback opcional para o chat, caso o modelo principal falhe.
OLLAMA_MODEL_FALLBACK = os.getenv("OLLAMA_MODEL_FALLBACK", "gemma4:31b-cloud")

# --- Dados --------------------------------------------------------------
DATA_DIR = Path(os.getenv("DATA_DIR", BASE_DIR / "data"))
PDF_PATH = Path(os.getenv("PDF_PATH", DATA_DIR / "politicas_da_loja.pdf"))

# --- Agente -------------------------------------------------------------
MAX_AGENT_STEPS = int(os.getenv("MAX_AGENT_STEPS", "8"))
TOP_K_POLICIES = int(os.getenv("TOP_K_POLICIES", "3"))
REQUEST_TIMEOUT = float(os.getenv("REQUEST_TIMEOUT", "120.0"))
# Orçamento total de tempo (segundos) para o agente produzir uma resposta.
# Se exceder, o agente devolve uma mensagem amigável de "tente de novo".
RESPONSE_TIMEOUT = float(os.getenv("RESPONSE_TIMEOUT", "20.0"))
# Tempo (segundos) reservado para o modelo de fallback, para que o principal
# não consuma todo o orçamento e inviabilize a segunda tentativa.
FALLBACK_RESERVE = float(os.getenv("FALLBACK_RESERVE", "5.0"))

# --- Observabilidade (Langfuse) -----------------------------------------
# Opt-in: sem chaves configuradas, o tracing fica desativado.
LANGFUSE_PUBLIC_KEY = os.getenv("LANGFUSE_PUBLIC_KEY", "")
LANGFUSE_SECRET_KEY = os.getenv("LANGFUSE_SECRET_KEY", "")
LANGFUSE_HOST = os.getenv("LANGFUSE_HOST", "")  # opcional (self-hosted)

# --- UI / API pública ----------------------------------------------------
# URL pública da API usada pela interface (ex.: https://artefact-api.t2o.com.br).
# Vazio = mesma origem (dev local). Injetado no HTML servido pela rota `/`.
API_BASE_URL = os.getenv("API_BASE_URL", "")

# --- Debug ---------------------------------------------------------------
# Quando ativo, a API expõe o campo `tool_calls` (trace das ferramentas) na
# resposta. Em produção, mantenha desativado (não expõe dados internos).
DEBUG = os.getenv("DEBUG", "").lower() in ("1", "true", "yes", "on")
