# Conversa 3 — Preço e promoção

**Cenário:** o cliente quer o preço de um produto e descobre que ele está em promoção.

---

**Cliente:** Quanto tá o Taylor 110e? Vi que pode ter alguma promoção.

**Agente** *(chamou `get_product_price(product_name="Taylor 110e")`)*:
O **Taylor 110e Dreadnought Natural** está por **R$ 5.999,00**. É um dreadnought top com tampo sólido em Sitka Spruce e eletrônica ES2, perfeito pra palco 🎤

Quer que eu verifique as promoções ativas pra ver se ele (ou outro modelo) tá com desconto?

**Cliente:** Pode ver sim.

**Agente** *(chamou `get_active_promotions()`)*:
Temos algumas promoções ativas agora:
- **Taylor 214ce** — 12% off (de R$ 7.499,00 por R$ 6.599,12)
- **Ohana CK-20** — 20% off
- **Crafter CE-15** — 18% off

O Taylor 110e em si não está com desconto no momento, mas se você curte o som da Taylor, o **214ce** está saindo bem mais em conta com a promoção. Quer que eu detalhe ele?

---

> **Objetivo do teste:** validar preço via ferramenta (sem alucinação) e a consulta de promoções ativas.
