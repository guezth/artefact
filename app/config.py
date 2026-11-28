"""Configuração central do agente (leitura de variáveis de ambiente)."""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

# Carrega .env se existir (não sobrescreve variáveis já definidas no ambiente).
load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent

# --- Ollama -------------------------------------------------------------
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://161.97.187.233:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "deepseek-v4-pro:cloud")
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
