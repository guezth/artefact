"""Definições (JSON Schema) e implementações das ferramentas do agente.

Ferramentas de dados consultam os DataFrames de forma determinística; a
ferramenta `search_policies` faz RAG sobre o manual em PDF.
"""
from __future__ import annotations

import json
from typing import Any

from . import config
from .data_loader import load_data, normalize
from .rag import search_policies as _search_policies

# --------------------------------------------------------------------------
# Definições (function calling)
# --------------------------------------------------------------------------
TOOL_DEFINITIONS: list[dict] = [
    {
        "type": "function",
        "function": {
            "name": "search_products",
            "description": "Busca produtos no catálogo por nome, descrição ou categoria. "
                           "Use para listar opções (ex.: 'quais violões vocês têm?').",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string",
                              "description": "Termo de busca (ex.: 'violão nylon', 'guitarra')."},
                    "max_price": {"type": "number",
                                  "description": "Preço máximo (R$) para filtrar. Opcional."},
                    "category": {"type": "string",
                                 "description": "Categoria (ex.: 'Violões', 'Guitarras'). Opcional."},
                    "in_stock_only": {"type": "boolean",
                                      "description": "Se true, retorna apenas itens disponíveis. "
                                                     "Padrão true."},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_product_price",
            "description": "Retorna o preço atual de um produto específico pelo nome. "
                           "Use quando o cliente perguntar quanto custa um item.",
            "parameters": {
                "type": "object",
                "properties": {
                    "product_name": {"type": "string",
                                     "description": "Nome (ou parte) do produto."},
                },
                "required": ["product_name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "check_stock",
            "description": "Verifica a disponibilidade de um produto (se está em estoque, em que nível e "
                           "o status) pelo nome. Use quando o cliente perguntar se tem em estoque.",
            "parameters": {
                "type": "object",
                "properties": {
                    "product_name": {"type": "string",
                                     "description": "Nome (ou parte) do produto."},
                },
                "required": ["product_name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_order_status",
            "description": "Retorna status, código de rastreio, itens e previsão de entrega de um "
                           "pedido. Por privacidade (LGPD), exige o e-mail do cliente para verificar "
                           "identidade: só retorna dados se o e-mail corresponder ao pedido.",
            "parameters": {
                "type": "object",
                "properties": {
                    "order_id": {"type": "integer", "description": "Número do pedido."},
                    "email": {"type": "string",
                              "description": "E-mail do cliente, usado para confirmar que ele é o "
                                             "dono do pedido."},
                },
                "required": ["order_id", "email"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_active_promotions",
            "description": "Lista as promoções ativas no momento, com produto, desconto e preço.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_policies",
            "description": "Consulta o manual de políticas da loja (troca, devolução, frete, "
                           "pagamento, horário, endereço, garantia, promoções). Use para qualquer "
                           "pergunta sobre regras e procedimentos da loja.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string",
                              "description": "Pergunta ou tema (ex.: 'política de devolução')."},
                },
                "required": ["query"],
            },
        },
    },
]

STATUS_TRANSLATION = {
    "delivered": "Entregue",
    "shipped": "Enviado",
    "confirmed": "Confirmado",
    "pending": "Pendente",
    "cancelled": "Cancelado",
}

PAYMENT_TRANSLATION = {
    "pix": "PIX",
    "debit": "Cartão de débito",
    "credit_3x": "Cartão de crédito (3x)",
    "credit_6x": "Cartão de crédito (6x)",
    "credit_12x": "Cartão de crédito (12x)",
    "boleto": "Boleto bancário",
}


# --------------------------------------------------------------------------
# Helpers internos
# --------------------------------------------------------------------------
def _data() -> dict[str, Any]:
    return load_data()


def _match_products(query: str) -> list[dict]:
    """Ranqueia produtos por sobreposição de tokens com a query."""
    df = _data()["products"]
    tokens = [t for t in normalize(query).split() if len(t) > 2]
    if not tokens:
        return []

    def score(row) -> int:
        hay = f"{row['name_norm']} {row['desc_norm']} {normalize(row['category_name'])}"
        return sum(1 for t in tokens if t in hay)

    scored = df.assign(_score=df.apply(score, axis=1))
    scored = scored[scored["_score"] > 0].sort_values(
        ["_score", "price_brl"], ascending=[False, True]
    )
    return scored.head(10).to_dict("records")


def _availability_hint(quantity: int) -> str:
    """Traduz a quantidade em estoque para uma indicação qualitativa, sem revelar o número."""
    if quantity <= 0:
        return "esgotado"
    if quantity <= 3:
        return "poucas unidades"
    if quantity <= 8:
        return "estoque razoável"
    return "bastante estoque"


def _serialize_product(row: dict) -> dict:
    qty = int(row["stock_quantity"]) if row["stock_quantity"] == row["stock_quantity"] else 0
    return {
        "id": int(row["product_id"]),
        "name": row["name"],
        "price_brl": row["price_brl"],
        "category": row["category_name"],
        "availability": _availability_hint(qty),
        "status": row["status_label"],
        "description": row["description"],
    }


# --------------------------------------------------------------------------
# Implementações
# --------------------------------------------------------------------------
def search_products(query: str, max_price: float | None = None,
                    category: str | None = None, in_stock_only: bool = True) -> dict:
    matches = _match_products(query)
    if max_price is not None:
        matches = [m for m in matches if m["price_brl"] <= max_price]
    if category:
        cat_norm = normalize(category)
        matches = [m for m in matches if cat_norm in normalize(m["category_name"])]
    if in_stock_only:
        matches = [m for m in matches if m["status_label"] == "disponível"]

    items = [_serialize_product(m) for m in matches]
    return {"count": len(items), "products": items}


def _find_product(product_name: str) -> dict | None:
    matches = _match_products(product_name)
    return matches[0] if matches else None


def get_product_price(product_name: str) -> dict:
    prod = _find_product(product_name)
    if prod is None:
        return {"found": False, "message": f"Não encontrei '{product_name}' no catálogo."}

    # Verifica promoção ativa para o produto.
    promos = _data()["active_promotions"]
    promo = promos[promos["product_id"] == prod["product_id"]]
    result = {
        "found": True,
        "name": prod["name"],
        "price_brl": prod["price_brl"],
        "status": prod["status_label"],
    }
    if not promo.empty:
        p = promo.iloc[0]
        discount = p["discount_percent"]
        final = round(prod["price_brl"] * (1 - discount / 100), 2)
        result["promotion"] = {
            "description": p["description"],
            "discount_percent": discount,
            "final_price_brl": final,
        }
    return result


def check_stock(product_name: str) -> dict:
    prod = _find_product(product_name)
    if prod is None:
        return {"found": False, "message": f"Não encontrei '{product_name}' no catálogo."}
    qty = int(prod["stock_quantity"]) if prod["stock_quantity"] == prod["stock_quantity"] else 0
    return {
        "found": True,
        "name": prod["name"],
        "availability": _availability_hint(qty),
        "status": prod["status_label"],
    }


def get_order_status(order_id: int, email: str) -> dict:
    df = _data()["orders"]
    items_df = _data()["order_items"]
    products = _data()["products"]
    customers = _data()["customers"]

    order = df[df["order_id"] == int(order_id)]
    if order.empty:
        return {"found": False, "message": f"Não encontrei o pedido #{order_id}."}

    o = order.iloc[0]

    # Verificação de identidade por e-mail (privacidade/LGPD): sem correspondência,
    # não revelamos nenhum dado do pedido.
    customer = customers[customers["customer_id"] == o["customer_id"]]
    expected = str(customer.iloc[0]["email"]).strip().lower() if not customer.empty else ""
    given = (email or "").strip().lower()
    if not expected or given != expected:
        return {"found": False, "authorized": False,
                "message": "O e-mail informado não confere com este pedido. Não posso revelar "
                           "dados do pedido sem confirmar a identidade do cliente."}

    # Itens do pedido (pode ser mais de um).
    item_rows = items_df[items_df["order_id"] == int(order_id)]
    items = []
    for _, it in item_rows.iterrows():
        p = products[products["product_id"] == it["product_id"]]
        if not p.empty:
            items.append({"product": p.iloc[0]["name"],
                          "quantity": int(it["quantity"])})

    result = {
        "found": True,
        "order_id": int(o["order_id"]),
        "status": STATUS_TRANSLATION.get(o["status"], o["status"]),
        "order_date": str(o["order_date"]),
        "payment_method": PAYMENT_TRANSLATION.get(o["payment_method"], o["payment_method"]),
        "total_brl": float(o["total_brl"]),
        "items": items,
    }
    # Observação: NÃO retornamos nome/identidade do cliente — dado pessoal
    # (LGPD/privacidade) que nunca deve sair da ferramenta.
    if o.get("tracking_code") and str(o["tracking_code"]) not in ("nan", ""):
        result["tracking_code"] = o["tracking_code"]
    if o.get("estimated_delivery") and str(o["estimated_delivery"]) not in ("nan", ""):
        result["estimated_delivery"] = str(o["estimated_delivery"])
    if o.get("notes") and str(o["notes"]) not in ("nan", ""):
        result["notes"] = o["notes"]
    return result


def get_active_promotions() -> dict:
    promos = _data()["active_promotions"]
    items = []
    for _, p in promos.iterrows():
        items.append({
            "product": p["name"],
            "discount_percent": int(p["discount_percent"]),
            "description": p["description"],
            "original_price_brl": float(p["price_brl"]),
            "final_price_brl": round(float(p["price_brl"]) * (1 - int(p["discount_percent"]) / 100), 2),
        })
    return {"count": len(items), "promotions": items}


def search_policies(query: str) -> dict:
    results = _search_policies(query)
    return {"query": query, "results": results}


# --------------------------------------------------------------------------
# Dispatcher
# --------------------------------------------------------------------------
_TOOL_IMPL = {
    "search_products": search_products,
    "get_product_price": get_product_price,
    "check_stock": check_stock,
    "get_order_status": get_order_status,
    "get_active_promotions": get_active_promotions,
    "search_policies": search_policies,
}


def execute_tool(name: str, arguments: dict) -> str:
    """Executa uma ferramenta e devolve o resultado serializado em JSON."""
    fn = _TOOL_IMPL.get(name)
    if fn is None:
        return json.dumps({"error": f"Ferramenta desconhecida: {name}"}, ensure_ascii=False)
    try:
        result = fn(**arguments)
    except TypeError:
        # Tenta filtrar apenas os argumentos aceitos pela função.
        import inspect
        valid = inspect.signature(fn).parameters
        filtered = {k: v for k, v in arguments.items() if k in valid}
        result = fn(**filtered)
    return json.dumps(result, ensure_ascii=False, default=str)
