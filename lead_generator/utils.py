"""Utilitarios do projeto de geracao de leads."""

from __future__ import annotations

import re
from urllib.parse import quote


def normalize_phone(phone: str | None) -> str:
    """Remove caracteres nao numericos e ajusta DDI para numeros BR."""
    if not phone:
        return ""

    digits = re.sub(r"\D", "", phone)
    if not digits:
        return ""

    if len(digits) in {10, 11}:
        return f"55{digits}"

    return digits


def normalize_cnpj(cnpj: str | None) -> str:
    """Remove mascara e retorna apenas digitos do CNPJ."""
    if not cnpj:
        return ""
    return re.sub(r"\D", "", str(cnpj))


def build_whatsapp_link(phone: str | None, message: str) -> str:
    """Monta link wa.me com telefone normalizado e mensagem."""
    normalized = normalize_phone(phone)
    if not normalized:
        return ""

    msg = quote(message or "")
    return f"https://wa.me/{normalized}?text={msg}"


def extract_instagram_url(raw_instagram: str | None) -> str:
    """Normaliza campo de instagram para URL clicavel."""
    if not raw_instagram:
        return ""

    value = raw_instagram.strip()
    if not value:
        return ""

    if value.startswith("http://") or value.startswith("https://"):
        return value

    cleaned = value.lstrip("@").replace("instagram.com/", "").strip("/")
    if not cleaned:
        return ""

    return f"https://instagram.com/{cleaned}"


def clean_text(value: object) -> str:
    if value is None:
        return ""
    return str(value).strip()
