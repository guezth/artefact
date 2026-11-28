# Conversa 2 — Endereço e horário da loja

**Cenário:** o cliente quer saber onde fica a loja e o horário de funcionamento (RAG sobre o manual).

---

**Cliente:** Onde fica a loja de vocês? E qual o horário de funcionamento?

**Agente** *(chamou `search_policies(query="endereço da loja")` e `search_policies(query="horário de funcionamento")`)*:
A gente fica na **Rua 14 de Maio, 3200 — Centro, Campo Grande/MS** (CEP 79202-333) 📍

Sobre o horário:
- **Segunda a sexta:** 09h às 18h
- **Sábado:** 09h às 13h
- **Domingo e feriados:** fechado

Se precisar, nosso WhatsApp é o **(67) 3341-4444**. Vem tomar um café e experimentar uns instrumentos! 🎶

---

> **Objetivo do teste:** validar a recuperação RAG (`search_policies`) para informações de contato e horário.
