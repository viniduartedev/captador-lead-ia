"""Provider para enriquecimento por CNPJ via BrasilAPI."""

from __future__ import annotations

from dataclasses import dataclass

import requests

from lead_generator.utils import clean_text, normalize_cnpj

BRASIL_API_URL = "https://brasilapi.com.br/api/cnpj/v1/{cnpj}"


@dataclass
class CNPJLookupError(Exception):
    message: str


@dataclass
class CNPJInvalidError(Exception):
    message: str


@dataclass
class CNPJNotFoundError(Exception):
    message: str


class BrasilAPICNPJProvider:
    def __init__(self, timeout_seconds: int = 15) -> None:
        self.timeout_seconds = timeout_seconds

    def get_cnpj_details(self, cnpj: str) -> dict:
        normalized = normalize_cnpj(cnpj)
        if len(normalized) != 14:
            raise CNPJInvalidError("CNPJ invalido. Informe um CNPJ com 14 digitos.")

        try:
            response = requests.get(
                BRASIL_API_URL.format(cnpj=normalized),
                timeout=self.timeout_seconds,
            )
        except requests.Timeout as exc:
            raise CNPJLookupError("A consulta a BrasilAPI demorou demais. Tente novamente.") from exc
        except requests.ConnectionError as exc:
            raise CNPJLookupError("Falha de conexao com a BrasilAPI.") from exc

        if response.status_code == 400:
            raise CNPJInvalidError("CNPJ invalido. Informe um CNPJ com 14 digitos.")
        if response.status_code == 404:
            raise CNPJNotFoundError("CNPJ nao encontrado na BrasilAPI.")
        if response.status_code == 429:
            raise CNPJLookupError("Limite temporario da BrasilAPI atingido. Aguarde e tente novamente.")
        if response.status_code >= 500:
            raise CNPJLookupError("Erro temporario na BrasilAPI. Tente novamente mais tarde.")
        if response.status_code >= 400:
            raise CNPJLookupError(f"Erro HTTP {response.status_code} na consulta de CNPJ.")

        try:
            payload = response.json()
        except ValueError as exc:
            raise CNPJLookupError("Resposta invalida da BrasilAPI.") from exc

        cnae_principal = payload.get("cnae_fiscal")
        descricao_cnae = payload.get("cnae_fiscal_descricao")

        return {
            "CNPJ": normalized,
            "Razão Social": clean_text(payload.get("razao_social") or payload.get("nome")),
            "Nome Fantasia CNPJ": clean_text(payload.get("nome_fantasia") or payload.get("fantasia")),
            "CNAE Principal": clean_text(cnae_principal),
            "Descrição CNAE": clean_text(descricao_cnae),
            "Situação Cadastral": clean_text(payload.get("descricao_situacao_cadastral") or payload.get("situacao_cadastral")),
            "Telefone CNPJ": clean_text(payload.get("ddd_telefone_1") or payload.get("telefone")),
            "E-mail CNPJ": clean_text(payload.get("email")),
            "Endereço CNPJ": clean_text(
                " ".join(
                    [
                        str(payload.get("logradouro") or "").strip(),
                        str(payload.get("numero") or "").strip(),
                        str(payload.get("bairro") or "").strip(),
                    ]
                ).strip()
            ),
            "Município CNPJ": clean_text(payload.get("municipio")),
            "UF CNPJ": clean_text(payload.get("uf")),
            "Fonte CNPJ": "BrasilAPI",
            "CNPJ Enriquecido": "Sim",
        }



def get_cnpj_details(cnpj: str) -> dict:
    """Funcao utilitaria para consulta direta por CNPJ na BrasilAPI."""
    provider = BrasilAPICNPJProvider()
    return provider.get_cnpj_details(cnpj)
