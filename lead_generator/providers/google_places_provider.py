"""Provider de leads via Google Places API com limites controlados."""

from __future__ import annotations

import time
from dataclasses import dataclass

import requests

from lead_generator.utils import clean_text, extract_instagram_url

TEXT_SEARCH_URL = "https://maps.googleapis.com/maps/api/place/textsearch/json"
PLACE_DETAILS_URL = "https://places.googleapis.com/v1/places/{place_id}"
USER_AGENT = "DevTecLeadGeneratorMVP/0.1 contato: devtec.sistemas@gmail.com"
PAGE_SIZE_MAX = 20
PLACE_DETAILS_FIELD_MASK = (
    "id,displayName,formattedAddress,nationalPhoneNumber,internationalPhoneNumber,"
    "websiteUri,googleMapsUri,rating,userRatingCount,businessStatus,types"
)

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

    def _request(self, params: dict) -> tuple[dict, int]:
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

        return data, response.status_code

    @staticmethod
    def _to_lead(place: dict, city: str, state: str, segment: str) -> dict:
        geometry = place.get("geometry", {}).get("location", {})
        rating = place.get("rating")
        ratings_count = place.get("user_ratings_total")
        name = clean_text(place.get("name") or "Sem nome")
        address = clean_text(place.get("formatted_address"))

        place_id = place.get("id") or place.get("place_id")
        maps_link = ""
        if place_id:
            if str(place_id).startswith("places/"):
                maps_link = f"https://www.google.com/maps/place/?q=place_id:{place_id.split('/')[-1]}"
            else:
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
            "Place ID": clean_text(place_id),
            "Google Maps": maps_link,
            "OpenStreetMap": "",
            "Avaliacao": rating if rating is not None else "",
            "Qtd avaliacoes": int(ratings_count) if isinstance(ratings_count, int) else 0,
            "Telefone Details": "",
            "Enriquecido Google Details": "",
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
        return_debug: bool = False,
    ) -> list[dict] | dict:
        leads: list[dict] = []
        debug_requests: list[dict] = []

        for segment in segments:
            if segment not in SEGMENT_QUERIES:
                continue

            query = f"{SEGMENT_QUERIES[segment]} em {city} {state}"
            remaining = max(0, max_results_per_segment)
            next_page_token = ""
            first_page = True
            page_number = 1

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

                request_payload = {k: v for k, v in params.items() if k != "key"}
                try:
                    data, status_code = self._request(params)
                    debug_requests.append(
                        {
                            "tipo": "Text Search",
                            "segmento": segment,
                            "query": query,
                            "pagina": page_number,
                            "endpoint": TEXT_SEARCH_URL,
                            "status_code": status_code,
                            "request_payload": request_payload,
                            "field_mask": "",
                            "response_json": data,
                        }
                    )
                except GooglePlacesError as err:
                    debug_requests.append(
                        {
                            "tipo": "Text Search",
                            "segmento": segment,
                            "query": query,
                            "pagina": page_number,
                            "endpoint": TEXT_SEARCH_URL,
                            "status_code": None,
                            "request_payload": request_payload,
                            "field_mask": "",
                            "response_json": {},
                            "erro": err.message,
                        }
                    )
                    raise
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
                page_number += 1

        if return_debug:
            return {"leads": leads, "debug": debug_requests}
        return leads

    def get_place_details(self, place_id: str, return_debug: bool = False) -> dict:
        place_id = str(place_id or "").strip()
        if not place_id:
            raise GooglePlacesError("Erro na requisicao ao Google Place Details. Verifique o Place ID.")

        endpoint = PLACE_DETAILS_URL.format(place_id=place_id)
        headers = {
            "Content-Type": "application/json",
            "X-Goog-Api-Key": self.api_key,
            "X-Goog-FieldMask": PLACE_DETAILS_FIELD_MASK,
            "User-Agent": USER_AGENT,
        }

        try:
            response = requests.get(endpoint, headers=headers, timeout=self.timeout_seconds)
        except requests.Timeout as exc:
            raise GooglePlacesError(
                "A consulta ao Place Details demorou demais. Tente enriquecer menos leads."
            ) from exc
        except requests.ConnectionError as exc:
            raise GooglePlacesError("Falha de conexao com a Google Places API.") from exc

        if response.status_code == 400:
            raise GooglePlacesError("Erro na requisicao ao Google Place Details. Verifique o Place ID.")
        if response.status_code == 403:
            raise GooglePlacesError(
                "Nao autorizado. Verifique se a Places API esta ativa e se a API Key permite Place Details."
            )
        if response.status_code == 429:
            raise GooglePlacesError("Limite de requisicoes atingido. Tente menos leads ou aguarde.")
        if response.status_code in {500, 502, 503, 504}:
            raise GooglePlacesError("Erro temporario no Google Place Details. Tente novamente em alguns minutos.")
        if response.status_code >= 400:
            raise GooglePlacesError(f"Erro HTTP {response.status_code} ao consultar Google Place Details.")

        try:
            data = response.json()
        except ValueError as exc:
            raise GooglePlacesError("Resposta invalida da Google Places API.") from exc

        normalized = self._normalize_place_details(data, place_id)
        if return_debug:
            return {
                "details": normalized,
                "debug": {
                    "tipo": "Place Details",
                    "place_id": place_id,
                    "endpoint": endpoint,
                    "status_code": response.status_code,
                    "field_mask": PLACE_DETAILS_FIELD_MASK,
                    "response_json": data,
                },
            }
        return normalized

    @staticmethod
    def _normalize_place_details(data: dict, place_id: str) -> dict:
        phone = clean_text(data.get("nationalPhoneNumber") or data.get("internationalPhoneNumber"))
        return {
            "Place ID": clean_text(data.get("id") or place_id),
            "Telefone Details": phone,
            "Site Details": clean_text(data.get("websiteUri")),
            "Endereço Details": clean_text(data.get("formattedAddress")),
            "Google Maps Details": clean_text(data.get("googleMapsUri")),
            "Avaliacao Details": data.get("rating") if data.get("rating") is not None else "",
            "Qtd avaliacoes Details": int(data.get("userRatingCount") or 0),
            "Status Google Details": clean_text(data.get("businessStatus")),
        }
