"""Carregamento e normalização dos CSVs em DataFrames (pandas)."""
from __future__ import annotations

import json
import unicodedata
from functools import lru_cache

import pandas as pd

from . import config


def normalize(s: str) -> str:
    """Normaliza texto para busca: minúsculas e sem acentos/diacríticos."""
    if s is None:
        return ""
    s = str(s).lower()
    s = unicodedata.normalize("NFKD", s)
    return "".join(c for c in s if not unicodedata.combining(c))


def _parse_specs(value) -> dict:
    """Converte a coluna `specs` (JSON string) em dict, de forma tolerante."""
    if pd.isna(value) or value in (None, "", "null"):
        return {}
    if isinstance(value, dict):
        return value
    try:
        return json.loads(value)
    except (json.JSONDecodeError, TypeError):
        return {}


@lru_cache(maxsize=1)
def load_data() -> dict[str, pd.DataFrame]:
    """Carrega todos os CSVs e devolve um dict de DataFrames normalizados."""
    products = pd.read_csv(config.DATA_DIR / "products.csv")
    categories = pd.read_csv(config.DATA_DIR / "categories.csv")
    orders = pd.read_csv(config.DATA_DIR / "orders.csv")
    order_items = pd.read_csv(config.DATA_DIR / "order_items.csv")
    customers = pd.read_csv(config.DATA_DIR / "customers.csv")
    promotions = pd.read_csv(config.DATA_DIR / "promotions.csv")

    # price_brl -> float
    products["price_brl"] = pd.to_numeric(products["price_brl"], errors="coerce")

    # specs (JSON string) -> dict
    products["specs"] = products["specs"].apply(_parse_specs)

    # Nomes normalizados para busca
    products["name_norm"] = products["name"].apply(normalize)
    products["desc_norm"] = products["description"].apply(normalize)
    categories["name_norm"] = categories["name"].apply(normalize)

    # Mapa category_id -> nome
    cat_map = dict(zip(categories["category_id"], categories["name"]))
    products["category_name"] = products["category_id"].map(cat_map)

    # Status consolidado do produto (ver política 7.3)
    def product_status(row) -> str:
        if row["status"] == "discontinued":
            return "descontinuado"
        if row["status"] == "coming_soon":
            return "em breve"
        if row["status"] == "active":
            return "disponível" if row["stock_quantity"] > 0 else "esgotado"
        return str(row["status"])

    products["status_label"] = products.apply(product_status, axis=1)

    # Promoções ativas (is_active == 1)
    active_promos = promotions[promotions["is_active"] == 1].copy()
    active_promos = active_promos.merge(
        products[["product_id", "name", "price_brl", "category_name"]],
        on="product_id",
        how="left",
    )

    return {
        "products": products,
        "categories": categories,
        "orders": orders,
        "order_items": order_items,
        "customers": customers,
        "promotions": promotions,
        "active_promotions": active_promos,
    }
