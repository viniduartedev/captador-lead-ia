# DevTec Lead Generator MVP

Ferramenta local em Python + Streamlit para mapear leads comerciais da DevTec com duas fontes:
- OpenStreetMap/Overpass (gratuita)
- Google Places API (opcional, com controles para reduzir consumo)

## Objetivo

Gerar listas de prospeccao comercial por cidade, estado e segmento para apoiar vendas de produtos como MenuTec e AgendaTec, com filtros, score comercial e exportacao para planilha.

## Stack

- Python 3.11+
- Streamlit
- Pandas
- Requests
- OpenPyXL

## Instalar e rodar

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

## Funcionalidades principais

- Fonte selecionavel: OpenStreetMap ou Google Places.
- Modo de uso:
  - Gratuito / Teste controlado (padrao)
  - Avancado
- Filtros comerciais e score de leads.
- Tabela editavel (`st.data_editor`) para acompanhamento comercial.
- Exportacao CSV (`;`, `utf-8-sig`) e XLSX.
- Cache de buscas com TTL de 1 hora para reduzir chamadas repetidas.

## Usando Google Places no modo gratuito/controlado

### 1) Configurar chave sem hardcode

Crie o arquivo `.streamlit/secrets.toml`:

```toml
GOOGLE_MAPS_API_KEY = "SUA_CHAVE"
```

Tambem e aceito fallback por variavel de ambiente:

```bash
export GOOGLE_MAPS_API_KEY="SUA_CHAVE"
```

### 2) Como testar com baixo consumo (recomendado)

Configuracao inicial recomendada:
- Cidade: Uberlandia
- Estado: MG
- Fonte: Google Places
- Segmento: Restaurante
- Maximo por segmento: 10
- Sem filtros fortes inicialmente

### 3) Regras de protecao no modo gratuito/controlado

- Maximo por segmento padrao: 10
- Maximo permitido por segmento: 20
- Maximo de segmentos por busca: 3
- Estimativa aproximada de chamadas antes da busca
- Aviso explicito de consumo potencial da API
- Cache de 1 hora para evitar chamadas desnecessarias ao repetir mesma busca

Importante: modo gratuito/controlado reduz risco de consumo excessivo, mas **nao garante custo zero**.

## Boas praticas no Google Cloud

- Configure alertas e orcamento no Google Cloud.
- Restrinja a API Key para uso apenas da Places API.
- Teste com limites baixos antes de ampliar volume.

## Limitações

- OpenStreetMap e base colaborativa: alguns leads podem nao ter telefone, site ou redes sociais.
- Google Places pode nao trazer todos os campos em uma unica consulta.

## Uso responsavel

- Nao fazer disparo em massa.
- Usar como ferramenta de mapeamento e prospeccao manual.
- Respeitar LGPD e abordagem comercial educada.
