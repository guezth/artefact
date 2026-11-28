# Empório da Música — Agente de Atendimento

Prototipo de um agente de atendimento em **Python** para a loja fictícia *Empório da Música*
(Campo Grande/MS). O agente assume a persona da loja, responde com base nos dados reais
(catálogo, estoque, pedidos, promoções) e no manual de políticas, e sabe **quando consultar
dados** (preço/estoque/status) vs **políticas** (troca, frete, pagamento, horário).

## Arquitetura

O agente é **híbrido: function calling (ReAct) + RAG**, num único loop:

1. O LLM (`deepseek-v4-pro:cloud`) decide qual(is) ferramenta(s) chamar;
2. Executamos a ferramenta e devolvemos o resultado;
3. Repetimos até o modelo produzir a resposta final.

As ferramentas são de dois tipos:

- **Dados estruturados** — consulta determinística nos CSVs via `pandas` (`search_products`,
  `get_product_price`, `check_stock`, `get_order_status`, `get_active_promotions`). Dados de
  preço/estoque **nunca** saem do modelo diretamente: evitam alucinação e atendem à regra
  explícita do manual (*"nunca informar preço/estoque sem consultar o sistema"*).
- **Políticas** — RAG sobre o PDF do manual (`search_policies`), usando embeddings
  `embeddinggemma` (dim 768) + similaridade de cosseno em `numpy` (sem vector DB externo).

**Por que essa divisão?** Dados tabulares (preço, estoque, pedido) pedem consulta determinística
e exata; o manual é texto não-estruturado, onde a busca semântica faz mais sentido. Um único
modelo decide o roteamento, o que simplifica o fluxo (sem orquestrador explícito).

### Fluxo

```
usuário ─► /chat ─► loop ReAct ─► LLM (tool_calls?) ─► executa ferramenta ─► LLM ─► resposta
                         ▲                                        │
                         └────────────────────────────────────────┘
```

## Estrutura do projeto

```
README.md
requirements.txt
.env.example            # OLLAMA_BASE_URL, OLLAMA_MODEL, OLLAMA_EMBED_MODEL
Dockerfile              # imagem da API
docker-compose.yml      # API (porta 8000) + UI nginx (porta 8080)
nginx.conf              # proxy da UI -> API
data/                   # CSVs + politicas_da_loja.pdf
app/
  config.py             # leitura de env
  llm.py                # cliente HTTP do Ollama (chat + embeddings)
  data_loader.py        # CSVs -> DataFrames (pandas)
  rag.py                # parse PDF (pymupdf), chunk por seção, embed, retrieve
  tools.py              # definições + implementações das ferramentas
  agent.py              # loop de function calling (ReAct)
  prompts.py            # system prompt / persona
  main.py               # FastAPI (/chat, /health) + serve a UI
static/index.html       # chat UI (HTML/CSS/JS vanilla)
examples/               # 5 conversas de exemplo
```

## Ferramentas (function calling)

| Ferramenta | Descrição |
|---|---|
| `search_products(query, max_price, category, in_stock_only)` | busca no catálogo |
| `get_product_price(product_name)` | preço (com promoção ativa, se houver) |
| `check_stock(product_name)` | quantidade + status (disponível/esgotado/descontinuado/em breve) |
| `get_order_status(order_id)` | status, rastreio, itens, entrega estimada |
| `get_active_promotions()` | promoções ativas (`is_active == 1`) |
| `search_policies(query)` | RAG sobre o manual (troca, frete, pagamento, horário, endereço) |

## Como rodar

### Pré-requisitos

- Python 3.11+ e um servidor Ollama acessível (configurado em `.env`).

### 1. Instalar dependências

```bash
pip install -r requirements.txt
```

### 2. Configurar (opcional)

```bash
cp .env.example .env   # ajuste OLLAMA_BASE_URL se necessário
```

### 3. Subir a API

```bash
uvicorn app.main:app --reload --port 8000
# ou
python -m app.main
```

### 4. Abrir o chat

Acesse `http://localhost:8000` no navegador.

### 5. Testar via curl

```bash
curl -s http://localhost:8000/health

curl -s -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{"message": "Qual o preço do Yamaha C40?", "session_id": "teste"}'
```

## Docker (duas portas: API + UI)

Para rodar no Portainer (ou `docker compose up`), o `docker-compose.yml` sobe dois serviços:

- **`api`** — FastAPI na porta **8000** (acessível direto via curl);
- **`web`** — nginx servindo a UI na porta **8080** e fazendo proxy de `/chat` e `/health`
  para o container `api`.

```bash
docker compose up -d --build
```

Depois: UI em `http://localhost:8080` e API em `http://localhost:8000`.

> Os containers acessam o Ollama remoto via `OLLAMA_BASE_URL` (não há Ollama no compose).

## Decisões e justificativas

- **Modelo**: `deepseek-v4-pro:cloud` (padrão, configurável via `OLLAMA_MODEL`), com
  `gemma4:31b-cloud` como fallback automático. Embeddings com `embeddinggemma:latest`.
- **Idioma do atendimento**: o agente **segue o idioma do cliente** — se a conversa começa
  em português, responde em português; se começa em inglês (ou outro idioma), segue nesse
  idioma. Não há tradução forçada: a regra vive no system prompt, e o português é o padrão
  quando o idioma não está claro. Os dados (catálogo, manual) continuam em português, e a
  recuperação (RAG + busca por tokens) é multilíngue o suficiente para casar termos como
  "guitar"→"guitarra" e "return policy"→seções do manual.
- **Histórico**: em memória por `session_id` (janela deslizante de 40 mensagens). Suficiente
  para o demo; persistência em disco/Redis fica como melhoria futura.
- **Dados**: `price_brl` → float; `specs` (JSON string) → dict; normalização de nomes
  (minúsculas + remoção de diacríticos) para busca; distinção de status do produto
  (`active`+estoque>0, `active`+estoque=0, `discontinued`, `coming_soon`) conforme a
  política 7.3 (fora de estoque/descontinuado → sugerir alternativa).
- **RAG**: chunking por seção do manual (1–10), recuperação por cosseno com limiar mínimo de
  relevância. Os embeddings são pré-computados uma vez na inicialização (`lru_cache`).

## Limitações conhecidas

- **Encoding do PDF**: a fonte do manual não mapeia corretamente caracteres acentuados, então a
  extração produz `�` em acentos. O `rag.py` remove o `U+FFFD` e normaliza acentos (NFC/NFKD)
  de forma consistente **em chunks e queries**, preservando a recuperação semântica; o texto
  bruto não é exibido ao cliente (apenas guia a resposta do LLM).
- **Histórico em memória**: perdido ao reiniciar o processo.
- **Busca de produtos**: heurística por sobreposição de tokens (sem índice invertido/Levenshtein),
  adequada ao tamanho do dataset.
- **Sem streaming** da resposta ao front (a UI aguarda a resposta completa).

## Uso de Claude Code neste projeto

O desenvolvimento foi guiado com Claude Code, que produziu o código-fonte dos módulos (`app/`),
a UI (`static/`), o `README`, o Docker e os exemplos, a partir do plano de arquitetura. As
decisões de design (divisão dados-estruturados vs RAG, escolha de modelo, normalização) foram
validadas empiricamente contra o Ollama remoto antes de serem fixadas. A revisão e os commits
progressivos também foram realizados com o Claude Code.

## Verificação end-to-end

1. `pip install -r requirements.txt`
2. `uvicorn app.main:app --reload`
3. Abrir `http://localhost:8000` → chat HTML.
4. Conferir via `curl` os 5 cenários de `examples/` — as ferramentas chamadas aparecem nos logs
   (`tool call -> ...`) e no campo `tool_calls` da resposta.
