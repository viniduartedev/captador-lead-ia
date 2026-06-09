"""Regras de pontuacao comercial dos leads."""

from __future__ import annotations

ADHERENT_SEGMENTS = {
    "pizzaria",
    "hamburgueria",
    "lanchonete",
    "fast food",
    "acai",
    "açaí",
    "marmitaria",
    "restaurante",
    "pastelaria",
}


def _has_value(value: object) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return value.strip() != ""
    return True


def calculate_lead_score(lead: dict) -> int:
    """Calcula score de 0 a 100 para um lead."""
    score = 0

    if _has_value(lead.get("Telefone")):
        score += 35

    if _has_value(lead.get("Site")):
        score += 5
    else:
        score += 25

    if _has_value(lead.get("Instagram")):
        score += 15

    if _has_value(lead.get("Endereço")):
        score += 10

    if _has_value(lead.get("OpenStreetMap")):
        score += 5

    segment = str(lead.get("Segmento", "")).strip().lower()
    if segment in ADHERENT_SEGMENTS:
        score += 10

    if str(lead.get("CNPJ Enriquecido", "")).strip().lower() == "sim":
        score += 15

    situacao = str(lead.get("Situação Cadastral", "")).strip().lower()
    if situacao.startswith("ativa"):
        score += 10

    if _has_value(lead.get("E-mail CNPJ")):
        score += 10

    if _has_value(lead.get("Telefone CNPJ")):
        score += 10

    if str(lead.get("Fonte telefone", "")).strip().lower() == "google place details":
        score += 10

    if str(lead.get("Enriquecido Google Details", "")).strip().lower() == "sim":
        score += 10

    return min(score, 100)


def classify_lead(score: int) -> str:
    """Classifica temperatura do lead com base no score."""
    if score >= 75:
        return "Quente"
    if score >= 50:
        return "Medio"
    return "Frio"
