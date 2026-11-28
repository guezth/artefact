"""Aplicação FastAPI: expõe /chat e /health e serve a interface estática."""
from __future__ import annotations

import logging
import threading
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import config
from .agent import run_agent

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

STATIC_DIR = config.BASE_DIR / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Aquece os embeddings do RAG em background, sem bloquear o startup."""
    def _warmup() -> None:
        try:
            from .rag import _load_embedding_matrix  # import tardio (pymupdf/llm)
            _load_embedding_matrix()
            logging.getLogger("empório.main").info("embeddings do RAG pré-carregados")
        except Exception as exc:  # noqa: BLE001
            logging.getLogger("empório.main").warning(
                "falha ao pré-carregar embeddings (serão carregados sob demanda): %s", exc)

    threading.Thread(target=_warmup, daemon=True).start()
    yield


app = FastAPI(title="Empório da Música — Agente de Atendimento", lifespan=lifespan)

# Permite que a UI (mesmo em outro domínio/porta no Docker) chame a API.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Histórico de conversas em memória, indexado por session_id.
# Estrutura: {session_id: [{"role": "user"/"assistant", "content": str}]}
_sessions: dict[str, list[dict]] = {}


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1)
    session_id: str | None = None


class ChatResponse(BaseModel):
    session_id: str
    reply: str
    tool_calls: list[dict] = []


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "model": config.OLLAMA_MODEL,
            "embed_model": config.OLLAMA_EMBED_MODEL}


@app.post("/chat", response_model=ChatResponse)
def chat_endpoint(req: ChatRequest) -> ChatResponse:
    session_id = req.session_id or uuid.uuid4().hex
    history = _sessions.get(session_id, [])

    try:
        result = run_agent(req.message, history, session_id=session_id)
    except Exception as exc:  # noqa: BLE001
        logging.exception("erro no agente")
        raise HTTPException(status_code=502, detail=f"Erro ao processar a mensagem: {exc}")

    # Persiste apenas o diálogo visível (não os tool calls) no histórico.
    history.append({"role": "user", "content": req.message})
    history.append({"role": "assistant", "content": result["content"]})
    _sessions[session_id] = history[-40:]  # janela deslizante

    return ChatResponse(session_id=session_id, reply=result["content"],
                        tool_calls=result["tool_calls"] if config.DEBUG else [])


# Servir a UI no raiz, injetando a URL pública da API (config.API_BASE_URL).
@app.get("/", include_in_schema=False)
def index() -> HTMLResponse:
    html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    html = html.replace("__API_BASE_URL__", config.API_BASE_URL)
    return HTMLResponse(html)


app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)
