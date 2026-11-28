# Conversa 4 — Devolução (fluxo não-trivial: política + pedido)

**Cenário:** o cliente quer devolver um item de um pedido específico. O agente precisa
combinar a política de devolução (RAG) com o status do pedido (dados estruturados).

---

**Cliente:** Recebi meu pedido #8 hoje e me arrependi. Como faço pra devolver?

**Agente** *(chamou `search_policies(query="política de devolução")` e `get_order_status(order_id=8)`)*:
Fica tranquilo, a gente resolve 😊 Primeiro, deixa eu te situar:

Seu **pedido #8** (Kala KA-C Concert Mogno) foi **entregue** — e pra compras online você tem o
**direito de arrependimento de até 7 dias corridos** após o recebimento, sem precisar justificar.

Pra devolução, é só garantir que:
- O instrumento está **na embalagem original, sem sinais de uso**, com todos os acessórios e manuais;
- O **reembolso** sai na mesma forma de pagamento (no seu caso, cartão de débito) em até **10 dias úteis**;
- O **frete da devolução fica por nossa conta** nesse caso.

Como você acabou de receber, ainda está dentro do prazo. Quer que eu registre a devolução pra você?

---

> **Objetivo do teste:** cenário multi-ferramenta — combina `search_policies` (regra de troca)
> com `get_order_status` (dados do pedido) numa única resposta coerente.
