"""Provider de leads via Google Places API com limites controlados."""

from __future__ import annotations

import time
from dataclasses import dataclass

import requests

from lead_generator.utils import clean_text, extract_instagram_url

TEXT_SEARCH_URL = "https://maps.googleapis.com/maps/api/place/textsearch/json"
USER_AGENT = "DevTecLeadGeneratorMVP/0.1 contato: devtec.sistemas@gmail.com"
PAGE_SIZE_MAX = 20

SEGMENT_QUERIES = {
    "Restaurante": "restaurante",
    "Lanchonete / Fast Food": "lanchonete fast food",
    "Cafeteria": "cafeteria",
    "Bar": "bar",
    "Pub": "pub",
    "Padaria": "padaria",
    "Sorveteria": "sorveteria",
    "Pizzaria": "pizzaria",
    "Hamburgueria": "hamburgueria",
    "Acaí": "acai",
    "Marmitaria": "marmitaria",
    "Pastelaria": "pastelaria",
}


@dataclass
class GooglePlacesError(Exception):
    message: str


class GooglePlacesProvider:
    def __init__(self, api_key: str, timeout_seconds: int = 20, sleep_seconds: float = 1.2) -> None:
        self.api_key = api_key
        self.timeout_seconds = timeout_seconds
        self.sleep_seconds = sleep_seconds

    def _request(self, params: dict) -> dict:
        try:
            response = requests.get(
                TEXT_SEARCH_URL,
                params=params,
                timeout=self.timeout_seconds,
                headers={"User-Agent": USER_AGENT},
            )
        except requests.Timeout as exc:
            raise GooglePlacesError(
                "A requisicao demorou demais. Tente reduzir a quantidade de resultados."
            ) from exc
        except requests.ConnectionError as exc:
            raise GooglePlacesError("Falha de conexao com a Google Places API.") from exc

        if response.status_code == 400:
            raise GooglePlacesError("Erro de requisicao. Verifique os parametros enviados para Google Places.")
        if response.status_code == 403:
            raise GooglePlacesError(
                "Nao autorizado. Verifique se a API Key esta correta, se a Places API esta ativa e se a chave possui permissao para essa API."
            )
        if response.status_code == 429:
            raise GooglePlacesError("Limite de requisicoes atingido. Reduza o volume ou tente novamente mais tarde.")
        if response.status_code in {500, 502, 503, 504}:
            raise GooglePlacesError("Erro temporario no servico da Google Places. Tente novamente em alguns minutos.")
        if response.status_code >= 400:
            raise GooglePlacesError(f"Erro HTTP {response.status_code} ao consultar Google Places.")

        try:
            data = response.json()
        except ValueError as exc:
            raise GooglePlacesError("Resposta invalida da Google Places API.") from exc

        api_status = data.get("status", "")
        if api_status == "REQUEST_DENIED":
            raise GooglePlacesError(
                "Nao autorizado. Verifique se a API Key esta correta, se a Places API esta ativa e se a chave possui permissao para essa API."
            )
        if api_status == "INVALID_REQUEST":
            raise GooglePlacesError("Erro de requisicao. Verifique os parametros enviados para Google Places.")
        if api_status == "OVER_QUERY_LIMIT":
            raise GooglePlacesError("Limite de requisicoes atingido. Reduza o volume ou tente novamente mais tarde.")
        if api_status not in {"OK", "ZERO_RESULTS"}:
            raise GooglePlacesError(f"Erro da Google Places API: {api_status}")

        return data

    @staticmethod
    def _to_lead(place: dict, city: str, state: str, segment: str) -> dict:
        geometry = place.get("geometry", {}).get("location", {})
        rating = place.get("rating")
        ratings_count = place.get("user_ratings_total")
        name = clean_text(place.get("name") or "Sem nome")
        address = clean_text(place.get("formatted_address"))

        place_id = place.get("place_id")
        maps_link = ""
        if place_id:
            maps_link = f"https://www.google.com/maps/place/?q=place_id:{place_id}"

        website = ""
        instagram = ""

        return {
            "Loja": name,
            "Contato": "",
            "Telefone": "",
            "Instagram": extract_instagram_url(instagram),
            "Site": website,
            "Endereço": address,
            "Cidade": city,
            "Estado": state,
            "Segmento": segment,
            "Fonte": "Google Places",
            "Google Maps": maps_link,
            "OpenStreetMap": "",
            "Avaliacao": rating if rating is not None else "",
            "Qtd avaliacoes": int(ratings_count) if isinstance(ratings_count, int) else 0,
            "Latitude": geometry.get("lat"),
            "Longitude": geometry.get("lng"),
            "Teve interesse": "",
            "Qual plano": "",
            "Obs": "",
        }

    def fetch_leads(
        self,
        city: str,
        state: str,
        segments: list[str],
        max_results_per_segment: int,
    ) -> list[dict]:
        leads: list[dict] = []

        for segment in segments:
            if segment not in SEGMENT_QUERIES:
                continue

            query = f"{SEGMENT_QUERIES[segment]} em {city} {state}"
            remaining = max(0, max_results_per_segment)
            next_page_token = ""
            first_page = True

            while remaining > 0:
                page_size = min(PAGE_SIZE_MAX, remaining)
                params = {
                    "query": query,
                    "key": self.api_key,
                    "language": "pt-BR",
                }

                if first_page:
                    params["pageSize"] = page_size
                else:
                    if not next_page_token:
                        break
                    # O token costuma exigir curto delay para ficar valido
                    time.sleep(2)
                    params = {
                        "pagetoken": next_page_token,
                        "key": self.api_key,
                        "language": "pt-BR",
                    }

                data = self._request(params)
                results = data.get("results", [])
                if not results:
                    break

                consumed = 0
                for place in results:
                    if consumed >= page_size:
                        break
                    leads.append(self._to_lead(place, city=city, state=state, segment=segment))
                    consumed += 1

                remaining -= consumed
                first_page = False
                next_page_token = data.get("next_page_token", "")

                if remaining <= 0 or not next_page_token:
                    break

                time.sleep(self.sleep_seconds)

        return leads
