# Conversa 1 — Catálogo de violões

**Cenário:** o cliente quer conhecer as opções de violão com cordas de nylon para iniciante.

---

**Cliente:** Oi! Quero começar a aprender violão. Vocês têm violões de nylon pra iniciante?

**Agente** *(chamou `search_products(query="violão nylon iniciante", in_stock_only=true)`)*:
Oi! Que legal que você vai começar 🎸 Temos várias opções de violão clássico (nylon) ótimas pra quem tá começando. Algumas:

- **Yamaha C40 Nylon Natural** — R$ 599,90
- **Tagima Memphis AC-39 Nylon Natural** — R$ 429,90
- **Rozini RC-104 Nylon Estudante** — R$ 459,90
- **Giannini GN-15 Nylon Cedr Natural** — R$ 689,00

Todos disponíveis em estoque. Quer que eu detalhe algum deles?

---

> **Objetivo do teste:** validar o roteamento para `search_products` e a filtragem por disponibilidade.
