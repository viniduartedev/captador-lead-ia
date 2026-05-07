from __future__ import annotations

import os
from io import BytesIO

import pandas as pd
import streamlit as st

from lead_generator.providers.google_places_provider import GooglePlacesError, GooglePlacesProvider
from lead_generator.providers.osm_provider import OSMOverpassProvider, OverpassError
from lead_generator.scoring import calculate_lead_score, classify_lead
from lead_generator.utils import build_whatsapp_link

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
    "Telefone",
    "WhatsApp",
    "Instagram",
    "Site",
    "Endereço",
    "Cidade",
    "Estado",
    "Segmento",
    "Fonte",
    "Google Maps",
    "OpenStreetMap",
    "Avaliacao",
    "Qtd avaliacoes",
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
def cached_google_search(city: str, state: str, segments: tuple[str, ...], max_results_per_segment: int, api_key: str) -> list[dict]:
    provider = GooglePlacesProvider(api_key=api_key)
    return provider.fetch_leads(
        city=city,
        state=state,
        segments=list(segments),
        max_results_per_segment=max_results_per_segment,
    )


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

                leads = cached_google_search(
                    city=city.strip(),
                    state=state.strip(),
                    segments=tuple(selected_segments),
                    max_results_per_segment=max_results,
                    api_key=api_key,
                )
        except OverpassError as err:
            st.error(f"Erro ao buscar dados: {err.message}")
            st.stop()
        except GooglePlacesError as err:
            st.error(err.message)
            st.stop()
        except Exception as err:
            st.error(f"Erro inesperado na busca: {err}")
            st.stop()

    if not leads:
        st.warning("Nenhum dado encontrado para os filtros informados.")
        st.stop()

    df = pd.DataFrame(leads)

    for col in FINAL_COLUMNS:
        if col not in df.columns:
            if col in {"Qtd avaliacoes", "Score"}:
                df[col] = 0
            else:
                df[col] = ""

    df = df.drop_duplicates(subset=["Loja", "Endereço", "Telefone"], keep="first").copy()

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

    temp_order = {"Quente": 0, "Medio": 1, "Frio": 2}
    df["_temp_order"] = df["Temperatura"].map(temp_order).fillna(9)
    df["Qtd avaliacoes"] = pd.to_numeric(df["Qtd avaliacoes"], errors="coerce").fillna(0)
    df = df.sort_values(by=["_temp_order", "Score", "Qtd avaliacoes"], ascending=[True, False, False]).drop(
        columns=["_temp_order"]
    )

    st.session_state["result_df"] = df[FINAL_COLUMNS].reset_index(drop=True)

result_df = st.session_state["result_df"]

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
            "Google Maps",
            "OpenStreetMap",
            "Avaliacao",
            "Qtd avaliacoes",
            "Latitude",
            "Longitude",
        ],
        key="leads_editor",
    )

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
else:
    st.info("Use os filtros na lateral e clique no botao de busca para iniciar.")
