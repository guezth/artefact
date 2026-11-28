# Empório da Música — Agente de Atendimento

**Repositório:** https://github.com/guezth/artefact

Prototipo de um agente de atendimento em **Python** para a loja fictícia *Empório da Música*
(Campo Grande/MS). O agente assume a persona da loja, responde com base nos dados reais
(catálogo, estoque, pedidos, promoções) e no manual de políticas, e sabe **quando consultar
dados** (preço/estoque/status) vs **políticas** (troca, frete, pagamento, horário).

## Arquitetura

O agente é **híbrido: function calling (ReAct) + RAG**, num único loop:

1. O LLM (`kimi-k2.5:cloud`) decide qual(is) ferramenta(s) chamar;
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
Dockerfile.nginx        # imagem do nginx (proxy reverso)
docker-compose.yml      # API (porta 8000) + UI nginx (porta 8080)
nginx.conf              # proxy da UI -> API
portainer-stack.yml     # stack de deploy para o Portainer
data/                   # CSVs + politicas_da_loja.pdf
app/
  config.py             # leitura de env
  llm.py                # cliente HTTP do Ollama (chat + embeddings)
  data_loader.py        # CSVs -> DataFrames (pandas)
  rag.py                # parse PDF (pymupdf), chunk por seção, embed, retrieve
  tools.py              # definições + implementações das ferramentas
  agent.py              # loop de function calling (ReAct)
  prompts.py            # system prompt / persona
  guardrails.py         # redação de PII + detecção de prompt injection
  observability.py      # traces/spans no Langfuse (opt-in)
  main.py               # FastAPI (/chat, /health) + serve a UI
static/index.html       # chat UI (HTML/CSS/JS vanilla)
examples/               # 5 conversas de exemplo
eval/eval_agent.py      # harness de avaliação (6 cenários com asserts)
tests/test_unit.py      # testes unitários determinísticos (sem LLM)
```

## Ferramentas (function calling)

| Ferramenta | Descrição |
|---|---|
| `search_products(query, max_price, category, in_stock_only)` | busca no catálogo |
| `get_product_price(product_name)` | preço (com promoção ativa, se houver) |
| `check_stock(product_name)` | disponibilidade qualitativa + status (disponível/esgotado/descontinuado/em breve) |
| `get_order_status(order_id, email)` | status, rastreio, itens, entrega estimada (exige e-mail para confirmar identidade) |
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

## Configuração (ambientes)

As URLs são diferentes entre **local** e **produção** e são definidas por variáveis de ambiente
(no `.env`, ignorado pelo git):

| Variável | Local (dev) | Produção |
|---|---|---|
| `OLLAMA_BASE_URL` | seu servidor Ollama (ex.: `http://localhost:11434` ou um remoto) | Ollama do ambiente produtivo |
| `API_BASE_URL` | vazio (mesma origem / localhost) | `https://artefact-api.t2o.com.br` |

> O endereço real do Ollama nunca fica no repositório: o `.env.example` traz apenas o default
> `localhost`, e cada ambiente define o seu no `.env` local.

## Docker (duas portas: API + UI)

Para rodar no Portainer (ou `docker compose up`), o `docker-compose.yml` sobe dois serviços:

- **`api`** — FastAPI na porta **8000** (acessível direto via curl);
- **`web`** — nginx (proxy reverso) na porta **8080**, encaminhando tudo para o container
  `api` — que serve a UI com a URL pública da API injetada.

```bash
docker compose up -d --build
```

Depois: UI em `http://localhost:8080` e API em `http://localhost:8000`.

> Os containers acessam o Ollama remoto via `OLLAMA_BASE_URL` (não há Ollama no compose).

### Imagens e Portainer

Para gerar as imagens (local, sem push):

```bash
docker compose build              # gera artefact-api:latest e artefact-web:latest
docker save artefact-api:latest artefact-web:latest -o dist/artefact-images.tar
```

No Portainer, use o arquivo `portainer-stack.yml` (ajuste `OLLAMA_BASE_URL`).

### URLs de produção

- **UI (chat):** https://artefact.t2o.com.br
- **API:** https://artefact-api.t2o.com.br

A interface chama a API pela URL pública configurada em `API_BASE_URL` (no `.env`). Em
desenvolvimento local essa variável fica vazia (mesma origem); em produção, aponte para
`https://artefact-api.t2o.com.br`.

## Observabilidade (Langfuse)

O agente envia **traces** para o [Langfuse](https://langfuse.com) — opt-in e
não-bloqueante: sem credenciais, o tracing fica desativado e o atendimento funciona
normalmente; falhas de rede/SDK do Langfuse são logadas e nunca derrubam uma resposta.

**O que é capturado** por conversa:

```
trace "chat" (agent, com session_id)
├── generation "llm"   — uma por tentativa de modelo (kimi e/ou gemma), com modelo,
│                         tokens (input/output) e saída ou erro
└── tool "check_stock" / "get_product_price" / ... — argumentos e resultado
```

**Configuração** (variáveis de ambiente):

| Variável | Descrição |
|---|---|
| `LANGFUSE_PUBLIC_KEY` | chave pública do projeto |
| `LANGFUSE_SECRET_KEY` | chave secreta do projeto |
| `LANGFUSE_HOST` | opcional — só para self-hosted (ex.: `http://localhost:3000`) |

Duas formas de usar:

1. **Langfuse Cloud** — crie um projeto gratuito, gere as chaves e defina
   `LANGFUSE_PUBLIC_KEY`/`LANGFUSE_SECRET_KEY`.
2. **Self-hosted (Docker)** — o `docker-compose.yml` traz um serviço Langfuse + Postgres
   atrás do profile `observability`:

   ```bash
   docker compose --profile observability up -d
   ```

   Depois acesse `http://localhost:3000`, crie as chaves do projeto e aponte
   `LANGFUSE_HOST=http://langfuse:3000` (rede interna) no serviço `api`.

## Verificação end-to-end

1. `pip install -r requirements.txt`
2. `uvicorn app.main:app --reload`
3. Abrir `http://localhost:8000` → chat HTML.
4. Conferir via `curl` os 5 cenários de `examples/` — as ferramentas chamadas aparecem nos logs
   (`tool call -> ...`) e no campo `tool_calls` da resposta.
5. Rodar o harness de avaliação: `python eval/eval_agent.py` (espera-se 6/6 cenários PASS).

## Decisões e justificativas

- **Modelo**: `kimi-k2.5:cloud` (padrão, configurável via `OLLAMA_MODEL`), com
  `gemma4:31b-cloud` como fallback automático. Embeddings com `embeddinggemma:latest`.
  A escolha do modelo principal veio de um **teste comparativo de qualidade e custo**: rodamos
  os mesmos cenários do desafio (preço, estoque, status de pedido, devolução e fora de escopo)
  em `deepseek-v4-pro:cloud` e `kimi-k2.5:cloud`. O kimi venceu em qualidade — chamou as
  ferramentas de forma mais precisa, com menos alucinação de preço/estoque e melhor aderência
  ao tom da persona — mantendo latência e custo equivalentes (ou menores) para o volume do demo.
  Por isso virou o padrão, enquanto o `deepseek` ficou de referência da comparação. O fallback
  `gemma4:31b-cloud` cobre indisponibilidades do modelo principal sem interromper o atendimento.
- **Timeout**: o agente tem um orçamento de tempo de `RESPONSE_TIMEOUT` (padrão **20s**) para
  produzir a resposta. A cadeia tenta o kimi e, em falha, o gemma, respeitando o tempo restante;
  uma reserva (`FALLBACK_RESERVE`) garante tempo para o modelo secundário, e o deadline também é
  propagado para a geração de embeddings (RAG). Se o prazo esgotar (ou os modelos falharem),
  devolve uma mensagem amigável (*"não consegui te responder, pode tentar de novo?"*).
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
- **Observabilidade**: traces/spans no Langfuse (agente → geração LLM → ferramenta), com modelo,
  tokens e latência por tentativa. É opt-in (sem chaves = desativado) e não-bloqueante — falhas
  do Langfuse nunca afetam o atendimento.
- **Guardrails (defesa em profundidade)**: proteção contra prompt injection em duas camadas —
  (1) instruções de segurança no system prompt (entrada tratada como dado não confiável) e
  (2) redação determinística de PII na saída (`guardrails.redact_pii` remove e-mails e nomes de
  clientes, mesmo que o modelo alucine). A sanitização é aplicada em **todo o fluxo** — resposta,
  `tool_calls` público, logs e spans do Langfuse (`guardrails.sanitize`). Entradas suspeitas são
  sinalizadas por heurística (`detect_injection`).
- **Anti-alucinação (grounding)**: antes de entregar a resposta, `guardrails.validate_grounding`
  verifica se preços citados vieram de alguma ferramenta de preço. A comparação é **exata**
  (Decimal, sem tolerância), usa apenas os *resultados* das ferramentas como evidência (não os
  argumentos) e associa o preço ao produto citado. Se um valor não estiver fundamentado, a
  resposta é descartada em favor de um fallback.
- **Exposição mínima da API**: o campo `tool_calls` (trace das ferramentas) só é retornado com
  `DEBUG=1`; em produção, a resposta contém apenas o texto final. O endereço do servidor Ollama
  não fica no repositório (default `localhost`; use o `.env` local para o endereço real).
- **Testes unitários determinísticos** (sem LLM) em `tests/test_unit.py`, cobrindo redação de PII,
  detecção de injeção, grounding (comparação exata/associação), busca de produtos e argumentos
  inválidos (`python -m unittest tests.test_unit -v`).
- **Estratégia de memória**: preço/estoque são dados dinâmicos — o agente **sempre reconsulta** a
  ferramenta a cada pergunta (o histórico serve de contexto, nunca de fonte de preço). Isso evita
  falsos negativos no grounding e garante informação atualizada.
- **Evaluation**: harness em `eval/eval_agent.py` que roda 6 cenários contra o agente e verifica
  propriedades observáveis (roteamento de ferramenta, ausência de PII, sem quantidade exata em
  estoque, recusa de fora-de-escopo e de injeção), com saída de sucesso/falha e exit code.

## Limitações conhecidas

- **Encoding do PDF**: a fonte do manual não mapeia corretamente caracteres acentuados, então a
  extração produz `�` em acentos. O `rag.py` remove o `U+FFFD` e normaliza acentos (NFC/NFKD)
  de forma consistente **em chunks e queries**, preservando a recuperação semântica; o texto
  bruto não é exibido ao cliente (apenas guia a resposta do LLM).
- **Busca de produtos**: heurística por sobreposição de tokens (sem índice invertido/Levenshtein),
  adequada ao tamanho do dataset.
- **Sem streaming** da resposta ao front (a UI aguarda a resposta completa).

## O que eu faria com mais tempo

- **Session management**: autenticação real do cliente (login/JWT) atrelada à sessão. Hoje a
  conversa é identificada apenas por um `session_id` efêmero; o e-mail é usado só para validar
  a identidade na consulta de pedido.
- **Memory**: persistir o histórico em Redis/Postgres em vez de em memória (hoje se perde ao
  reiniciar o processo), com janela deslizante configurável e eventual sumarização da conversa.
- **Escalonamento humano**: quando o agente não conseguir resolver (timeout, incerteza ou pedido
  explícito), encaminhar a um atendente humano via WhatsApp/telefone (contatos já no manual).
- **Mais testes**: expandir a cobertura de testes unitários (guardrails, busca, ferramentas) e
  transformar o harness de `eval/` em suíte automatizada com `pytest`, com relatório de cobertura.
- **Quality gates no GitHub**: CI com lint (ruff/mypy), testes unitários e o harness de avaliação
  rodando a cada PR, bloqueando merge em caso de falha (branch protection).
- **Deploy automático**: pipeline de CI/CD com GitHub Actions para build da imagem Docker e deploy
  automático nos ambientes (staging → produção) a cada merge na `main`.

## Uso de Claude Code neste projeto

O projeto foi desenvolvido com o Claude Code, em passos pequenos acompanhados e testados pelo autor, que fez os commits. A IA escreveu a maior parte do código e dos testes sob direção do autor, que definiu a stack, os modelos, as regras e a ordem do trabalho, e revisou o resultado.
As decisões de design (divisão dados-estruturados vs RAG, escolha de modelo, normalização) foram
validadas de forma humana, contra a sugestão da IA antes de serem fixadas. A revisão foi feita, além do QA Manual, por outros modelos como GLM e Deepseek.
