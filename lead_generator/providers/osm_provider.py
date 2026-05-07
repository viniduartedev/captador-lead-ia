"""Provider de leads via OpenStreetMap usando Overpass API."""

from __future__ import annotations

import time
from dataclasses import dataclass

import requests

from lead_generator.utils import clean_text, extract_instagram_url

OVERPASS_URL = "https://overpass-api.de/api/interpreter"
USER_AGENT = "DevTecLeadGeneratorMVP/0.1 contato: devtec.sistemas@gmail.com"

SEGMENT_QUERIES = {
    "Restaurante": ["restaurant"],
    "Lanchonete / Fast Food": ["fast_food"],
    "Cafeteria": ["cafe"],
    "Bar": ["bar"],
    "Pub": ["pub"],
    "Padaria": ["bakery"],
    "Sorveteria": ["ice_cream"],
    "Pizzaria": ["pizza", "restaurant"],
    "Hamburgueria": ["burger", "fast_food"],
    "Acaí": ["acai", "ice_cream", "fast_food"],
    "Marmitaria": ["restaurant", "fast_food"],
    "Pastelaria": ["fast_food", "restaurant"],
}


@dataclass
class OverpassError(Exception):
    message: str


class OSMOverpassProvider:
    def __init__(self, timeout_seconds: int = 35, sleep_seconds: float = 1.0) -> None:
        self.timeout_seconds = timeout_seconds
        self.sleep_seconds = sleep_seconds

    def _build_query(self, city: str, state: str, segment: str, limit: int) -> str:
        amenity_values = SEGMENT_QUERIES.get(segment, [])
        if not amenity_values:
            raise OverpassError(f"Segmento nao mapeado no provider: {segment}")

        city_escaped = city.replace('"', "")
        state_escaped = state.replace('"', "")

        filters = "\n".join(
            [
                f'  nwr["amenity"="{amenity}"](area.searchArea);'
                for amenity in amenity_values
            ]
        )

        return f"""
[out:json][timeout:{self.timeout_seconds}];
area["name"="{city_escaped}"]["boundary"="administrative"]->.city;
area.city["is_in:state"~"{state_escaped}", i]->.searchArea;
(
{filters}
);
out center tags {limit};
""".strip()

    def _request(self, query: str) -> dict:
        headers = {"User-Agent": USER_AGENT}
        try:
            response = requests.post(
                OVERPASS_URL,
                data=query.encode("utf-8"),
                headers=headers,
                timeout=self.timeout_seconds,
            )
        except requests.Timeout as exc:
            raise OverpassError("Timeout ao consultar Overpass API.") from exc
        except requests.ConnectionError as exc:
            raise OverpassError("Falha de conexao com a Overpass API.") from exc

        if response.status_code == 429:
            raise OverpassError("Limite de requisicoes na Overpass API (HTTP 429).")
        if response.status_code >= 400:
            raise OverpassError(f"Erro HTTP {response.status_code} ao consultar Overpass API.")

        try:
            return response.json()
        except ValueError as exc:
            raise OverpassError("Resposta invalida da Overpass API.") from exc

    @staticmethod
    def _element_to_lead(element: dict, city: str, state: str, segment: str) -> dict:
        tags = element.get("tags", {})
        lat = element.get("lat")
        lon = element.get("lon")

        if lat is None or lon is None:
            center = element.get("center", {})
            lat = center.get("lat")
            lon = center.get("lon")

        osm_type = element.get("type", "node")
        osm_id = element.get("id")
        osm_link = ""
        if osm_id is not None:
            osm_link = f"https://www.openstreetmap.org/{osm_type}/{osm_id}"

        address_parts = [
            tags.get("addr:street", ""),
            tags.get("addr:housenumber", ""),
            tags.get("addr:suburb", ""),
        ]
        address = ", ".join([p.strip() for p in address_parts if p and str(p).strip()])

        instagram_raw = tags.get("contact:instagram") or tags.get("instagram")

        return {
            "Loja": clean_text(tags.get("name") or "Sem nome"),
            "Contato": "",
            "Telefone": clean_text(tags.get("contact:phone") or tags.get("phone")),
            "Instagram": extract_instagram_url(clean_text(instagram_raw)),
            "Site": clean_text(tags.get("contact:website") or tags.get("website")),
            "Endereço": clean_text(address),
            "Cidade": city,
            "Estado": state,
            "Segmento": segment,
            "Fonte": "OpenStreetMap/Overpass",
            "OpenStreetMap": osm_link,
            "Latitude": lat,
            "Longitude": lon,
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

        for idx, segment in enumerate(segments):
            query = self._build_query(city, state, segment, max_results_per_segment)
            payload = self._request(query)
            elements = payload.get("elements", [])

            for element in elements[:max_results_per_segment]:
                leads.append(self._element_to_lead(element, city, state, segment))

            if idx < len(segments) - 1:
                time.sleep(self.sleep_seconds)

        return leads
