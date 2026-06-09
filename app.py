from __future__ import annotations

import os
import json
from datetime import datetime
from io import BytesIO

import pandas as pd
import streamlit as st

from lead_generator.providers.cnpj_provider import (
    BrasilAPICNPJProvider,
    CNPJInvalidError,
    CNPJLookupError,
    CNPJNotFoundError,
)
from lead_generator.providers.google_places_provider import GooglePlacesError, GooglePlacesProvider
from lead_generator.providers.osm_provider import OSMOverpassProvider, OverpassError
from lead_generator.scoring import calculate_lead_score, classify_lead
from lead_generator.utils import build_whatsapp_link, normalize_cnpj

st.set_page_config(page_title="Gerador de Leads - DevTec", layout="wide")
st.title("Gerador de Leads - DevTec")

USAGE_MODES = ["Gratuito / Teste controlado", "Avancado"]
SOURCES = ["OpenStreetMap", "Google Places"]
SEGMENTS = [
    "Restaurante",
    "Lanchonete / Fast Food",
    "Cafeteria",
    "Bar",
    "Pub",
    "Padaria",
    "Sorveteria",
    "Pizzaria",
    "Hamburgueria",
    "Acaí",
    "Marmitaria",
    "Pastelaria",
]

FINAL_COLUMNS = [
    "Temperatura",
    "Score",
    "Loja",
    "Contato",
    "CNPJ",
    "Telefone",
    "WhatsApp",
    "Instagram",
    "Site",
    "Endereço",
    "Cidade",
    "Estado",
    "Segmento",
    "Fonte",
    "Place ID",
    "Google Maps",
    "OpenStreetMap",
    "Avaliacao",
    "Qtd avaliacoes",
    "Telefone Details",
    "Site Details",
    "Endereço Details",
    "Google Maps Details",
    "Avaliacao Details",
    "Qtd avaliacoes Details",
    "Status Google Details",
    "Enriquecido Google Details",
    "Razão Social",
    "Nome Fantasia CNPJ",
    "CNAE Principal",
    "Descrição CNAE",
    "Situação Cadastral",
    "Telefone CNPJ",
    "E-mail CNPJ",
    "Endereço CNPJ",
    "Município CNPJ",
    "UF CNPJ",
    "Fonte CNPJ",
    "CNPJ Enriquecido",
    "Fonte telefone",
    "Latitude",
    "Longitude",
    "Teve interesse",
    "Qual plano",
    "Obs",
]


@st.cache_data(ttl=3600)
def cached_osm_search(city: str, state: str, segments: tuple[str, ...], max_results_per_segment: int) -> list[dict]:
    provider = OSMOverpassProvider()
    return provider.fetch_leads(
        city=city,
        state=state,
        segments=list(segments),
        max_results_per_segment=max_results_per_segment,
    )


@st.cache_data(ttl=3600)
def cached_google_search(city: str, state: str, segments: tuple[str, ...], max_results_per_segment: int, api_key: str) -> dict:
    provider = GooglePlacesProvider(api_key=api_key)
    return provider.fetch_leads(
        city=city,
        state=state,
        segments=list(segments),
        max_results_per_segment=max_results_per_segment,
        return_debug=True,
    )


@st.cache_data(ttl=3600)
def cached_place_details(api_key: str, place_id: str) -> dict:
    provider = GooglePlacesProvider(api_key=api_key)
    return provider.get_place_details(place_id=place_id, return_debug=True)


@st.cache_data(ttl=86400)
def cached_cnpj_lookup(cnpj: str) -> dict:
    provider = BrasilAPICNPJProvider()
    return provider.get_cnpj_details(cnpj)


def estimate_google_calls(max_per_segment: int, segment_count: int) -> int:
    if max_per_segment <= 20:
        calls_per_segment = 1
    elif max_per_segment <= 40:
        calls_per_segment = 2
    else:
        calls_per_segment = 3
    return calls_per_segment * segment_count


def get_google_api_key() -> str:
    secret_value = st.secrets.get("GOOGLE_MAPS_API_KEY", "") if hasattr(st, "secrets") else ""
    env_value = os.getenv("GOOGLE_MAPS_API_KEY", "")
    return str(secret_value or env_value).strip()


def sort_leads(df: pd.DataFrame) -> pd.DataFrame:
    temp_order = {"Quente": 0, "Medio": 1, "Frio": 2}
    sorted_df = df.copy()
    sorted_df["_temp_order"] = sorted_df["Temperatura"].map(temp_order).fillna(9)
    sorted_df["Qtd avaliacoes"] = pd.to_numeric(sorted_df["Qtd avaliacoes"], errors="coerce").fillna(0)
    sorted_df = sorted_df.sort_values(
        by=["_temp_order", "Score", "Qtd avaliacoes"],
        ascending=[True, False, False],
    ).drop(columns=["_temp_order"])
    return sorted_df


with st.sidebar:
    st.header("Filtros")
    usage_mode = st.selectbox("Modo de uso", options=USAGE_MODES, index=0)
    source = st.selectbox("Fonte de dados", options=SOURCES, index=0)

    city = st.text_input("Cidade", value="Uberlandia")
    state = st.text_input("Estado", value="MG")

    default_segments = ["Restaurante"] if usage_mode == "Gratuito / Teste controlado" else ["Restaurante", "Pizzaria"]
    selected_segments = st.multiselect("Segmentos", options=SEGMENTS, default=default_segments)

    max_allowed = 20 if usage_mode == "Gratuito / Teste controlado" else 60
    default_max = 10 if usage_mode == "Gratuito / Teste controlado" else 25
    max_results = st.slider("Maximo de resultados por segmento", min_value=5, max_value=max_allowed, value=default_max, step=5)

    only_with_phone = st.checkbox("Somente com telefone", value=False)
    only_with_site = st.checkbox("Somente com site", value=False)
    only_without_site = st.checkbox("Somente sem site", value=False)
    only_with_instagram = st.checkbox("Somente com Instagram", value=False)
    min_score = st.slider("Score minimo", min_value=0, max_value=100, value=0, step=5)

    default_message = st.text_area(
        "Mensagem padrao para WhatsApp",
        value=(
            "Ola! Tudo bem? Sou da DevTec Sistemas. "
            "Temos solucoes para cardapio digital e pedidos online que podem ajudar seu negocio."
        ),
    )
    if source == "Google Places":
        st.warning(
            "Voce esta usando Google Places API. Mesmo em teste gratuito/creditos promocionais, "
            "cada busca pode consumir chamadas da API. Use limites baixos enquanto valida o MVP."
        )
        if usage_mode == "Gratuito / Teste controlado":
            st.info("Modo gratuito ativo: limite reduzido para proteger seus creditos de teste.")

    if usage_mode == "Gratuito / Teste controlado":
        st.caption("Modo controlado: cache de 1 hora, limite de ate 20 resultados e ate 3 segmentos por busca.")
    else:
        st.caption("Modo avancado: maior volume permitido. Ainda pode haver consumo na Google Places API.")

    estimated_calls = estimate_google_calls(max_results, len(selected_segments))
    if source == "Google Places":
        st.markdown(f"**Estimativa aproximada: {estimated_calls} chamada(s) a Google Places API**")

    if source == "Google Places":
        st.caption("Confirme que deseja executar a busca com os limites atuais.")
        search_clicked = st.button("Buscar leads com Google Places", type="primary")
    else:
        search_clicked = st.button("Buscar leads", type="primary")

if only_with_site and only_without_site:
    st.warning("Nao e possivel marcar 'somente com site' e 'somente sem site' ao mesmo tempo.")

if "result_df" not in st.session_state:
    st.session_state["result_df"] = pd.DataFrame(columns=FINAL_COLUMNS)
if "google_raw_debug" not in st.session_state:
    st.session_state["google_raw_debug"] = None
if "show_google_json" not in st.session_state:
    st.session_state["show_google_json"] = False

if search_clicked:
    if only_with_site and only_without_site:
        st.stop()

    if not city.strip() or not state.strip() or not selected_segments:
        st.warning("Preencha cidade, estado e ao menos um segmento para buscar leads.")
        st.stop()

    if usage_mode == "Gratuito / Teste controlado" and source == "Google Places" and len(selected_segments) > 3:
        st.error(
            "No modo gratuito/controlado, selecione no maximo 3 segmentos por busca para evitar consumo desnecessario da API."
        )
        st.stop()

    if usage_mode == "Gratuito / Teste controlado" and max_results > 20:
        st.warning("No modo gratuito/controlado, o maximo por segmento foi ajustado para 20.")
        max_results = 20

    with st.spinner(f"Buscando leads na fonte {source}..."):
        try:
            if source == "OpenStreetMap":
                leads = cached_osm_search(
                    city=city.strip(),
                    state=state.strip(),
                    segments=tuple(selected_segments),
                    max_results_per_segment=max_results,
                )
            else:
                api_key = get_google_api_key()
                if not api_key:
                    st.error(
                        "Configure GOOGLE_MAPS_API_KEY em .streamlit/secrets.toml ou variavel de ambiente para usar Google Places."
                    )
                    st.stop()

                google_result = cached_google_search(
                    city=city.strip(),
                    state=state.strip(),
                    segments=tuple(selected_segments),
                    max_results_per_segment=max_results,
                    api_key=api_key,
                )
                leads = google_result.get("leads", [])
                st.session_state["google_raw_debug"] = {
                    "fonte": "Google Places",
                    "cidade": city.strip(),
                    "estado": state.strip(),
                    "segmentos": selected_segments,
                    "requests": google_result.get("debug", []),
                }
                st.session_state["show_google_json"] = False
        except OverpassError as err:
            st.error(f"Erro ao buscar dados: {err.message}")
            st.stop()
        except GooglePlacesError as err:
            st.error(err.message)
            st.stop()
        except Exception as err:
            st.error(f"Erro inesperado na busca: {err}")
            st.stop()
    if source != "Google Places":
        st.session_state["google_raw_debug"] = None

    if not leads:
        st.warning("Nenhum dado encontrado para os filtros informados.")
        st.stop()

    df = pd.DataFrame(leads)

    for col in FINAL_COLUMNS:
        if col not in df.columns:
            if col in {"Qtd avaliacoes", "Qtd avaliacoes Details", "Score"}:
                df[col] = 0
            else:
                df[col] = ""

    df = df.drop_duplicates(subset=["Loja", "Endereço", "Telefone"], keep="first").copy()

    df["CNPJ"] = df["CNPJ"].apply(normalize_cnpj)
    df["WhatsApp"] = df["Telefone"].apply(lambda phone: build_whatsapp_link(phone, default_message))
    df["Score"] = df.apply(lambda row: calculate_lead_score(row.to_dict()), axis=1)
    df["Temperatura"] = df["Score"].apply(classify_lead)

    if only_with_phone:
        df = df[df["Telefone"].fillna("").astype(str).str.strip() != ""]
    if only_with_site:
        df = df[df["Site"].fillna("").astype(str).str.strip() != ""]
    if only_without_site:
        df = df[df["Site"].fillna("").astype(str).str.strip() == ""]
    if only_with_instagram:
        df = df[df["Instagram"].fillna("").astype(str).str.strip() != ""]

    df = df[df["Score"] >= min_score]

    if df.empty:
        st.warning("Nenhum lead permaneceu apos aplicar os filtros pos-busca.")
        st.stop()

    df = sort_leads(df)
    st.session_state["result_df"] = df[FINAL_COLUMNS].reset_index(drop=True)

result_df = st.session_state["result_df"]
google_debug = st.session_state.get("google_raw_debug")

if not result_df.empty:
    st.subheader("Leads encontrados")
    edited_df = st.data_editor(
        result_df,
        use_container_width=True,
        num_rows="dynamic",
        column_config={
            "Score": st.column_config.ProgressColumn("Score", min_value=0, max_value=100, format="%d"),
            "WhatsApp": st.column_config.LinkColumn("WhatsApp"),
            "Instagram": st.column_config.LinkColumn("Instagram"),
            "Site": st.column_config.LinkColumn("Site"),
            "OpenStreetMap": st.column_config.LinkColumn("OpenStreetMap"),
            "Google Maps": st.column_config.LinkColumn("Google Maps"),
            "Avaliacao": st.column_config.NumberColumn("Avaliacao", format="%.1f"),
            "Qtd avaliacoes": st.column_config.NumberColumn("Qtd avaliacoes", format="%d"),
            "Contato": st.column_config.TextColumn("Contato"),
            "CNPJ": st.column_config.TextColumn("CNPJ"),
            "Teve interesse": st.column_config.SelectboxColumn(
                "Teve interesse",
                options=["", "Sim", "Nao", "Retornar depois"],
            ),
            "Qual plano": st.column_config.TextColumn("Qual plano"),
            "Obs": st.column_config.TextColumn("Obs"),
        },
        disabled=[
            "Temperatura",
            "Score",
            "Loja",
            "Telefone",
            "WhatsApp",
            "Instagram",
            "Site",
            "Endereço",
            "Cidade",
            "Estado",
            "Segmento",
            "Fonte",
            "Place ID",
            "Google Maps",
            "OpenStreetMap",
            "Avaliacao",
            "Qtd avaliacoes",
            "Telefone Details",
            "Site Details",
            "Endereço Details",
            "Google Maps Details",
            "Avaliacao Details",
            "Qtd avaliacoes Details",
            "Status Google Details",
            "Enriquecido Google Details",
            "Razão Social",
            "Nome Fantasia CNPJ",
            "CNAE Principal",
            "Descrição CNAE",
            "Situação Cadastral",
            "Telefone CNPJ",
            "E-mail CNPJ",
            "Endereço CNPJ",
            "Município CNPJ",
            "UF CNPJ",
            "Fonte CNPJ",
            "CNPJ Enriquecido",
            "Fonte telefone",
            "Latitude",
            "Longitude",
        ],
        key="leads_editor",
    )

    if st.button("Enriquecer CNPJ via BrasilAPI"):
        df_enrich = edited_df.copy()
        df_enrich["CNPJ"] = df_enrich["CNPJ"].apply(normalize_cnpj)

        filled = df_enrich[df_enrich["CNPJ"].astype(str).str.strip() != ""]
        if filled.empty:
            st.warning("Nenhum CNPJ preenchido para enriquecimento.")
        else:
            enriched_count = 0
            invalid_count = 0
            not_found_count = 0
            timeout_count = 0
            rate_limit_count = 0
            server_error_count = 0
            fail_count = 0

            for idx, row in df_enrich.iterrows():
                cnpj = normalize_cnpj(row.get("CNPJ", ""))
                if not cnpj:
                    continue
                if len(cnpj) != 14:
                    invalid_count += 1
                    continue

                try:
                    details = cached_cnpj_lookup(cnpj)
                except CNPJInvalidError:
                    invalid_count += 1
                    continue
                except CNPJNotFoundError:
                    not_found_count += 1
                    continue
                except CNPJLookupError as err:
                    message = str(err.message).lower()
                    if "demorou demais" in message:
                        timeout_count += 1
                    elif "limite temporario" in message:
                        rate_limit_count += 1
                    elif "erro temporario" in message:
                        server_error_count += 1
                    else:
                        fail_count += 1
                    continue
                except Exception:
                    fail_count += 1
                    continue

                for key, value in details.items():
                    df_enrich.at[idx, key] = value

                # Atualiza telefone principal apenas se vazio
                main_phone = str(df_enrich.at[idx, "Telefone"] or "").strip()
                cnpj_phone = str(df_enrich.at[idx, "Telefone CNPJ"] or "").strip()
                if (not main_phone) and cnpj_phone:
                    df_enrich.at[idx, "Telefone"] = cnpj_phone
                    df_enrich.at[idx, "WhatsApp"] = build_whatsapp_link(cnpj_phone, default_message)
                    df_enrich.at[idx, "Fonte telefone"] = "BrasilAPI CNPJ"

                enriched_count += 1

            if invalid_count > 0:
                st.warning("CNPJ invalido. Informe um CNPJ com 14 digitos.")
            if not_found_count > 0:
                st.warning("CNPJ nao encontrado na BrasilAPI.")
            if timeout_count > 0:
                st.warning("A consulta a BrasilAPI demorou demais. Tente novamente.")
            if rate_limit_count > 0:
                st.warning("Limite temporario da BrasilAPI atingido. Aguarde e tente novamente.")
            if server_error_count > 0:
                st.warning("Erro temporario na BrasilAPI. Tente novamente mais tarde.")
            if fail_count > 0:
                st.warning("Erro temporario na consulta de alguns CNPJs na BrasilAPI.")

            if enriched_count > 0:
                st.success(f"Enriquecimento concluido: {enriched_count} lead(s) enriquecido(s).")

            # Recalcula score/temperatura apos enriquecimento
            df_enrich["Score"] = df_enrich.apply(lambda r: calculate_lead_score(r.to_dict()), axis=1)
            df_enrich["Temperatura"] = df_enrich["Score"].apply(classify_lead)
            df_enrich = sort_leads(df_enrich)

            st.session_state["result_df"] = df_enrich[FINAL_COLUMNS].reset_index(drop=True)
            st.rerun()

    has_google_rows = bool((edited_df["Fonte"] == "Google Places").any()) if "Fonte" in edited_df.columns else False
    can_enrich_details = has_google_rows and ("Place ID" in edited_df.columns)
    if can_enrich_details:
        st.warning(
            "Esta acao usa Google Place Details e pode consumir chamadas adicionais da API. "
            "Use com limite baixo durante os testes."
        )
        if st.button("Enriquecer telefones com Google Details"):
            api_key = get_google_api_key()
            if not api_key:
                st.error(
                    "Configure GOOGLE_MAPS_API_KEY em .streamlit/secrets.toml ou variavel de ambiente para usar Google Places."
                )
                st.stop()

            enrich_limit = 10 if usage_mode == "Gratuito / Teste controlado" else 30
            df_details = edited_df.copy()
            df_details["Score"] = pd.to_numeric(df_details["Score"], errors="coerce").fillna(0)
            df_details["Telefone"] = df_details["Telefone"].fillna("").astype(str)
            df_details["Place ID"] = df_details["Place ID"].fillna("").astype(str)

            candidates = df_details[
                (df_details["Fonte"] == "Google Places")
                & (df_details["Place ID"].str.strip() != "")
                & (df_details["Telefone"].str.strip() == "")
            ].sort_values(by="Score", ascending=False).head(enrich_limit)

            if candidates.empty:
                st.warning("Nenhum lead elegivel para enriquecimento (sem telefone e com Place ID).")
            else:
                details_success = 0
                details_no_phone = 0
                details_errors = 0
                bad_request_count = 0
                forbidden_count = 0
                rate_limit_count = 0
                timeout_count = 0
                temporary_count = 0
                debug_requests = (
                    st.session_state.get("google_raw_debug", {}).get("requests", [])
                    if st.session_state.get("google_raw_debug")
                    else []
                )

                for idx, row in candidates.iterrows():
                    place_id = str(row.get("Place ID", "")).strip()
                    try:
                        details_result = cached_place_details(api_key=api_key, place_id=place_id)
                        normalized = details_result.get("details", {})
                        debug_req = details_result.get("debug", {})
                        debug_requests.append(debug_req)

                        for k, v in normalized.items():
                            if k in df_details.columns:
                                df_details.at[idx, k] = v

                        phone_details = str(normalized.get("Telefone Details", "")).strip()
                        if str(df_details.at[idx, "Telefone"]).strip() == "" and phone_details:
                            df_details.at[idx, "Telefone"] = phone_details
                            df_details.at[idx, "WhatsApp"] = build_whatsapp_link(phone_details, default_message)
                            df_details.at[idx, "Fonte telefone"] = "Google Place Details"
                            df_details.at[idx, "Enriquecido Google Details"] = "Sim"
                            details_success += 1
                        else:
                            df_details.at[idx, "Enriquecido Google Details"] = "Sem telefone"
                            details_no_phone += 1

                        if str(df_details.at[idx, "Site"]).strip() == "" and str(normalized.get("Site Details", "")).strip():
                            df_details.at[idx, "Site"] = normalized.get("Site Details", "")
                        if str(df_details.at[idx, "Endereço"]).strip() == "" and str(normalized.get("Endereço Details", "")).strip():
                            df_details.at[idx, "Endereço"] = normalized.get("Endereço Details", "")
                        if str(df_details.at[idx, "Google Maps"]).strip() == "" and str(normalized.get("Google Maps Details", "")).strip():
                            df_details.at[idx, "Google Maps"] = normalized.get("Google Maps Details", "")
                        if str(df_details.at[idx, "Avaliacao"]).strip() == "" and str(normalized.get("Avaliacao Details", "")).strip():
                            df_details.at[idx, "Avaliacao"] = normalized.get("Avaliacao Details", "")
                        current_qtd = pd.to_numeric(df_details.at[idx, "Qtd avaliacoes"], errors="coerce")
                        current_qtd_int = int(current_qtd) if pd.notna(current_qtd) else 0
                        if current_qtd_int == 0:
                            qd = int(normalized.get("Qtd avaliacoes Details", 0) or 0)
                            if qd > 0:
                                df_details.at[idx, "Qtd avaliacoes"] = qd
                    except GooglePlacesError as err:
                        details_errors += 1
                        msg = str(err.message).lower()
                        if "verifique o place id" in msg:
                            bad_request_count += 1
                        elif "nao autorizado" in msg:
                            forbidden_count += 1
                        elif "limite de requisicoes" in msg:
                            rate_limit_count += 1
                        elif "demorou demais" in msg:
                            timeout_count += 1
                        elif "erro temporario" in msg:
                            temporary_count += 1
                        df_details.at[idx, "Enriquecido Google Details"] = "Erro"
                        debug_requests.append(
                            {
                                "tipo": "Place Details",
                                "place_id": place_id,
                                "endpoint": f"https://places.googleapis.com/v1/places/{place_id}",
                                "status_code": None,
                                "field_mask": (
                                    "id,displayName,formattedAddress,nationalPhoneNumber,internationalPhoneNumber,"
                                    "websiteUri,googleMapsUri,rating,userRatingCount,businessStatus,types"
                                ),
                                "response_json": {},
                                "erro": err.message,
                            }
                        )
                    except Exception as err:
                        details_errors += 1
                        df_details.at[idx, "Enriquecido Google Details"] = "Erro"
                        debug_requests.append(
                            {
                                "tipo": "Place Details",
                                "place_id": place_id,
                                "endpoint": f"https://places.googleapis.com/v1/places/{place_id}",
                                "status_code": None,
                                "field_mask": (
                                    "id,displayName,formattedAddress,nationalPhoneNumber,internationalPhoneNumber,"
                                    "websiteUri,googleMapsUri,rating,userRatingCount,businessStatus,types"
                                ),
                                "response_json": {},
                                "erro": str(err),
                            }
                        )

                if st.session_state.get("google_raw_debug"):
                    st.session_state["google_raw_debug"]["requests"] = debug_requests

                if details_success > 0:
                    st.success(f"Google Details: {details_success} lead(s) com telefone enriquecido.")
                if details_no_phone > 0:
                    st.warning(f"Google Details: {details_no_phone} lead(s) sem telefone retornado.")
                if details_errors > 0:
                    st.warning("Alguns leads falharam no Place Details, mas o processo continuou.")
                if bad_request_count > 0:
                    st.warning("Erro na requisicao ao Google Place Details. Verifique o Place ID.")
                if forbidden_count > 0:
                    st.warning(
                        "Nao autorizado. Verifique se a Places API esta ativa e se a API Key permite Place Details."
                    )
                if rate_limit_count > 0:
                    st.warning("Limite de requisicoes atingido. Tente menos leads ou aguarde.")
                if timeout_count > 0:
                    st.warning("A consulta ao Place Details demorou demais. Tente enriquecer menos leads.")
                if temporary_count > 0:
                    st.warning("Erro temporario no Google Place Details. Tente novamente em alguns minutos.")

                df_details["Score"] = df_details.apply(lambda r: calculate_lead_score(r.to_dict()), axis=1)
                df_details["Temperatura"] = df_details["Score"].apply(classify_lead)
                df_details = sort_leads(df_details)
                st.session_state["result_df"] = df_details[FINAL_COLUMNS].reset_index(drop=True)
                st.rerun()

    st.session_state["result_df"] = edited_df

    csv_data = edited_df.to_csv(index=False, sep=";", encoding="utf-8-sig").encode("utf-8-sig")
    st.download_button(
        label="Baixar CSV",
        data=csv_data,
        file_name="leads_devtec.csv",
        mime="text/csv",
    )

    excel_buffer = BytesIO()
    with pd.ExcelWriter(excel_buffer, engine="openpyxl") as writer:
        edited_df.to_excel(writer, index=False, sheet_name="Leads")

    st.download_button(
        label="Baixar Excel XLSX",
        data=excel_buffer.getvalue(),
        file_name="leads_devtec.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )

    has_google_debug = bool(google_debug and google_debug.get("fonte") == "Google Places")
    if has_google_debug and not st.session_state["show_google_json"]:
        if st.button("Ver JSON bruto do Google"):
            st.session_state["show_google_json"] = True
            st.rerun()

    if st.session_state["show_google_json"] and has_google_debug:
        st.markdown("### JSON bruto retornado pelo Google")
        st.warning(
            "Esta visualizacao e apenas para desenvolvimento. O JSON pode conter dados publicos de empresas, "
            "telefones, enderecos e links. Revise antes de compartilhar. A API Key nao deve aparecer aqui."
        )
        col1, col2 = st.columns(2)
        with col1:
            if st.button("Ocultar JSON"):
                st.session_state["show_google_json"] = False
                st.rerun()
        with col2:
            if st.button("Limpar JSON debug"):
                st.session_state["google_raw_debug"] = None
                st.session_state["show_google_json"] = False
                st.rerun()

        st.write(f"**Fonte:** {google_debug.get('fonte', '')}")
        st.write(f"**Cidade:** {google_debug.get('cidade', '')}")
        st.write(f"**Estado:** {google_debug.get('estado', '')}")
        st.write(f"**Segmentos:** {', '.join(google_debug.get('segmentos', []))}")
        requests_debug = google_debug.get("requests", [])
        st.write(f"**Total de requests registradas:** {len(requests_debug)}")

        file_name = f"google_places_debug_{datetime.now().strftime('%Y%m%d_%H%M')}.json"
        st.download_button(
            label="Baixar JSON bruto do Google",
            data=json.dumps(google_debug, ensure_ascii=False, indent=2).encode("utf-8"),
            file_name=file_name,
            mime="application/json",
        )

        for req in requests_debug:
            req_type = req.get("tipo", "Text Search")
            segment = req.get("segmento", req.get("place_id", "N/A"))
            status = req.get("status_code", "N/A")
            pagina = req.get("pagina")
            suffix = f" - pagina {pagina}" if pagina else ""
            title = f"Google {req_type} - {segment}{suffix} - Status {status}"
            with st.expander(title):
                st.write(f"**Query:** {req.get('query', '')}")
                st.write(f"**Endpoint:** {req.get('endpoint', '')}")
                st.write(f"**Status Code:** {status}")
                st.write("**Payload enviado:**")
                st.json(req.get("request_payload", {}))
                st.write(f"**Field Mask:** {req.get('field_mask', '')}")
                if req.get("erro"):
                    st.write(f"**Erro:** {req.get('erro')}")
                st.write("**JSON de resposta:**")
                st.json(req.get("response_json", {}))
else:
    st.info("Use os filtros na lateral e clique no botao de busca para iniciar.")
