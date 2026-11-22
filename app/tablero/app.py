"""Señal Temprana · tablero. Solo habla con la API (nunca con la base): separa presentación de datos.

Estructura del auditor: cinco páginas en el orden de las preguntas de negocio (docs/formulacion.md). Cada página es
un tablero del manual del curso (filtros, fila de KPIs y gráficos que se redibujan con los filtros) y no escribe
preguntas ni respuestas: la lectura queda en los gráficos.
  1. Priorización ............... pregunta principal y P1: k cupos y N días abiertos.
  2. Territorios y entidades .... P2: departamentos frente al país y entidades frente a lo esperable (observado).
  3. Expediente ................. P3: predicción al firmar | resultado observado; simulador de escenario.
  4. Condiciones al firmar ...... P4: tasa con y sin cada condición.
  5. Confiabilidad de la lista .. P5: modelo frente a una regla y al azar, con capacidad abierta.
La evidencia técnica (entrenamiento, desempeño, prueba 2024 frente al azar y a una regla) NO está en la navegación del
auditor: se abre con el engranaje del encabezado o con ?vista=tecnica. Es separación de uso, no de seguridad.
"""
import base64
from pathlib import Path

import pandas as pd
import streamlit as st

LOGO = Path(__file__).parent / "datos" / "logo.png"
LOGO_B64 = base64.b64encode(LOGO.read_bytes()).decode()
FONDO_PORTADA = "#010f28"     # color de fondo de la portada: rellena los lados cuando se limita su alto
st.set_page_config(page_title="Probabilidad de desviación contractual", page_icon=str(LOGO), layout="wide")

import base  # noqa: E402
import auditor  # noqa: E402
import tecnico  # noqa: E402
from base import (ALERTA, ALERTA_FONDO, ALERTA_TEXTO, AYUDA_ALERTAS, AYUDA_NIVEL, AYUDA_RIESGO, DEFINICION_DESVIACION,  # noqa: E402
                  EJE, FONDO_FILTROS, MARCA, PREDICCION, TENUE, TINTA, TINTA_2, fecha_hora, get_opcional, pct,
                  tasa_habitual)

st.markdown(f"""
<style>
  /* Ancho completo con márgenes laterales; una sola escala tipográfica (1,5 · 1,15 · 1 · 0,875 rem). */
  .block-container {{padding: 3.2rem 2.2rem 3rem; max-width: none;}}
  h3 {{font-size: 1.5rem !important; font-weight: 650 !important; color: {TINTA} !important; line-height: 1.3 !important;}}
  h4 {{font-size: 1.05rem !important; font-weight: 650 !important; color: {TINTA} !important; padding: .7rem 0 .25rem !important;}}
  .st-key-encabezado {{margin-bottom: .4rem;}}
  .marca {{display: flex; align-items: center; gap: .7rem;}}
  .marca img {{width: 40px; height: 40px;}}
  .marca .nombre {{font-size: 1.15rem; font-weight: 700; color: {MARCA}; line-height: 1.15;}}
  .marca .sub {{font-size: .82rem; color: {TINTA_2};}}
  .frescura {{font-size: .8rem; color: {TENUE}; text-align: right;}}
  .frescura.atraso {{color: {ALERTA_TEXTO}; font-weight: 600;}}
  [data-testid="stMetricValue"] {{font-weight: 600;}}
  /* Barra de filtros: gris claro, alineada con el contenido. */
  .st-key-barra_filtros {{background: {FONDO_FILTROS}; border-radius: .6rem; padding: .55rem .8rem; margin-bottom: .9rem;}}
  .st-key-barra_filtros [data-testid="stBaseButton-secondary"] {{border-radius: 999px; min-height: 2rem; padding: 0 .8rem;
      font-size: .82rem; background: #ffffff;}}
  [data-testid="stPlotlyChart"], [data-testid="stDeckGlJsonChart"] {{background: #ffffff; border-radius: .5rem;}}
  [class*="st-key-tarjeta_"] {{background: #ffffff; gap: .1rem;}}
  /* Streamlit resta 1rem bajo cada texto (lo compensa con el espacio entre bloques); con gap pequeño la minilínea
     del KPI se monta sobre la comparación. */
  [class*="st-key-tarjeta_kpi"] [data-testid="stMarkdownContainer"] {{margin-bottom: 0;}}
  .t-et {{font-size: .875rem; color: {TINTA_2};}}
  .t-val {{font-size: 2rem; font-weight: 650; line-height: 1.15; color: {TINTA}; font-variant-numeric: tabular-nums;}}
  .t-val.pred {{color: {PREDICCION};}}
  .t-val.aviso {{color: {ALERTA_TEXTO};}}
  .t-nota {{font-size: .85rem; color: {TINTA_2}; margin-top: .25rem;}}
  .bajada {{font-size: .95rem; color: {TINTA_2}; margin: -.2rem 0 .9rem; max-width: 70rem;}}
  .anota {{font-size: .85rem; color: {TINTA_2}; border-left: 3px solid {EJE}; padding: .1rem 0 .1rem .6rem; margin: .2rem 0 .6rem;}}
  /* Predicción (turquesa) frente a resultado observado (tinta): una franja de color y una etiqueta en cada bloque. */
  .columna {{font-size: .78rem; font-weight: 700; letter-spacing: .06em; text-transform: uppercase;
      padding-bottom: .3rem; margin-bottom: .2rem; border-bottom: 3px solid;}}
  .columna.pred {{color: {PREDICCION}; border-color: {PREDICCION};}}
  .columna.obs {{color: {TINTA}; border-color: {TINTA};}}
  .columna-nota {{font-size: .82rem; color: {TINTA_2}; margin-bottom: .7rem;}}
  .alerta {{background: {ALERTA_FONDO}; color: {ALERTA_TEXTO}; border: 1px solid {ALERTA}; border-radius: 999px;
      padding: .15rem .6rem; font-size: .82rem; font-weight: 650; display: inline-block; margin: .1rem 0 .3rem;}}
  .definicion {{font-size: .85rem; color: {TINTA_2}; background: {FONDO_FILTROS}; border-radius: .4rem; padding: .5rem .7rem;}}
  .st-key-panel_fila {{background: #ffffff; border-top: 4px solid {PREDICCION} !important;}}
  .ficha-entidad {{font-size: 1.05rem; font-weight: 650; color: {TINTA}; line-height: 1.25; margin-top: .2rem;}}
  /* Logo compacto: enlace a Inicio en las pantallas internas (el texto «Inicio» queda para lectores de pantalla). */
  .st-key-logo_inicio [data-testid="stPageLink"] a {{width: 44px; height: 44px; padding: 0; border-radius: .5rem;
      background: url("data:image/png;base64,{LOGO_B64}") center / 38px no-repeat;}}
  .st-key-logo_inicio [data-testid="stPageLink"] a:hover {{background-color: {FONDO_FILTROS};}}
  .st-key-logo_inicio [data-testid="stPageLink"] a > * {{position: absolute; width: 1px; height: 1px; overflow: hidden;
      clip: rect(0 0 0 0); white-space: nowrap;}}
  /* Inicio: portada a lo ancho del contenido; alto limitado para que los accesos se vean al cargar. */
  .portada {{background: {FONDO_PORTADA}; border-radius: .8rem; overflow: hidden; line-height: 0;}}
  .portada img {{display: block; width: 100%; max-height: min(46vh, 560px); object-fit: contain; margin: 0 auto;}}
  .inicio-bajada {{font-size: 1rem; color: {TINTA_2}; margin: .9rem 0 1rem; max-width: 62rem;}}
  [class*="st-key-acceso_"] {{background: #ffffff;}}
  .st-key-acceso_bandeja {{border: 2px solid {TINTA} !important;}}
  .acceso {{display: flex; gap: .9rem; align-items: flex-start; min-height: 5.6rem;}}
  .acceso img {{width: 56px; height: 56px; flex: 0 0 56px;}}
  .acceso-nombre {{font-size: 1.1rem; font-weight: 700; color: {TINTA}; margin-bottom: .2rem;}}
  .acceso-texto {{font-size: .9rem; color: {TINTA_2}; line-height: 1.4;}}
  /* El componente que monta el separador arrastrable no ocupa espacio. */
  [class*="st-key-js_"] {{position: absolute; height: 0; overflow: hidden; margin: 0;}}
  .st-key-controles_tabla {{margin: .2rem 0 .3rem;}}
</style>""", unsafe_allow_html=True)

# ---------------------------------------------------------------------- páginas
if "vista_tecnica" not in st.session_state:
    st.session_state["vista_tecnica"] = st.query_params.get("vista") == "tecnica"

AUDITOR = [
    st.Page(auditor.priorizacion, title="Priorización", icon=":material/format_list_numbered:", url_path="priorizacion",
            default=True),
    st.Page(auditor.plan, title="Territorios y entidades", icon=":material/map:", url_path="territorios"),
    st.Page(auditor.expediente, title="Expediente", icon=":material/description:", url_path="expediente"),
    st.Page(auditor.condiciones, title="Condiciones al firmar", icon=":material/rule:", url_path="condiciones"),
    st.Page(auditor.confiabilidad, title="Confiabilidad de la lista", icon=":material/verified:",
            url_path="confiabilidad"),
]
TECNICO = [
    st.Page(auditor.evidencia, title="Resultados en 2024 y 2025", icon=":material/verified:", url_path="resultados"),
    st.Page(tecnico.evidencia, title="Evidencia del problema", icon=":material/insights:", url_path="evidencia"),
    st.Page(tecnico.territorio, title="Territorio y entidades", icon=":material/map:", url_path="territorio"),
    st.Page(tecnico.entrenamiento, title="Entrenamiento y prueba", icon=":material/model_training:", url_path="entrenamiento"),
    st.Page(tecnico.en_uso, title="El modelo en uso", icon=":material/update:", url_path="en-uso"),
    st.Page(tecnico.impacto, title="Impacto para el auditor", icon=":material/target:", url_path="impacto"),
    st.Page(tecnico.casos, title="Casos aplicados", icon=":material/cases:", url_path="casos"),
    st.Page(tecnico.costo_beneficio, title="Costo-beneficio", icon=":material/balance:", url_path="costo-beneficio"),
    st.Page(tecnico.datos_arquitectura, title="Datos y arquitectura", icon=":material/schema:", url_path="arquitectura"),
]
# El primer nombre de cada página es el que se usa como «página actual»; inicio y revision quedan como alias.
base.PAGINAS.update(priorizacion=AUDITOR[0], plan=AUDITOR[1], expediente=AUDITOR[2], condiciones=AUDITOR[3],
                    confiabilidad=AUDITOR[4], evidencia=TECNICO[0], inicio=AUDITOR[0], revision=AUDITOR[0])
paginas = {"": AUDITOR}
if st.session_state["vista_tecnica"]:
    paginas["Evaluación del modelo"] = TECNICO
pg = st.navigation(paginas, position="top")
# Página actual: el expediente la usa para su botón «Volver».
st.session_state["_pagina"] = next((k for k, p in base.PAGINAS.items() if p.url_path == pg.url_path), "priorizacion")
en_inicio = False

# ---------------------------------------------------------------------- encabezado
fr = get_opcional("/frescura") or {}
revision = (fr.get("ultimo_seguimiento") or {}).get("ejecutada") or (fr.get("ultima_actualizacion") or {}).get("ejecutada")
try:
    horas = (pd.Timestamp.now(tz="UTC") - pd.Timestamp(revision).tz_convert("UTC")).total_seconds() / 3600
except (TypeError, ValueError):
    horas = None
if horas is None:
    frescura, clase = "Sin dato de actualización", "frescura"
else:
    hace = "hace menos de 1 h" if horas < 1 else f"hace {int(horas)} h" if horas < 48 else f"hace {int(horas // 24)} días"
    frescura, clase = (f"Actualizado {hace}", "frescura") if horas <= 30 else (f"Atrasado: actualizado {hace}",
                                                                               "frescura atraso")

# Una sola fila horizontal (no columnas): en móvil no se apila. En Inicio el nombre ya está en la portada y el
# encabezado solo lleva frescura, glosario y configuración.
with st.container(key="encabezado", horizontal=True, vertical_alignment="center", gap="small"):
    if not en_inicio:
        with st.container(key="logo_inicio", width=48):
            st.page_link(base.PAGINAS["priorizacion"], label="Priorización", help="Ir a priorización")
    st.markdown('' if en_inicio else '<div class="marca"><div><div class="nombre">Probabilidad de desviación '
                'contractual</div><div class="sub">Contratos de SECOP II</div></div></div>', unsafe_allow_html=True,
                width="stretch")
    st.markdown(f'<div class="{clase}">{frescura}</div>', unsafe_allow_html=True, width="content",
                help=f"Última revisión del sistema: {fecha_hora(revision)}. SECOP II se revisa dos veces al día.")
    with st.popover("", icon=":material/help:", help="Glosario"):
        st.markdown(f"""
**Probabilidad de desviación (al firmar).** {AYUDA_RIESGO}

**Nivel.** {AYUDA_NIVEL.format(habitual=pct(tasa_habitual()))}

**Desviación.** {DEFINICION_DESVIACION}

**Predicción y resultado.** En turquesa, lo que estima el modelo con los datos del día de la firma. En tinta, lo que
SECOP II registró después (el resultado observado). En rojo y con la palabra «Alerta», las alertas definidas.

**Alerta abierta.** {AYUDA_ALERTAS}

**Tasa de desviación observada.** De los contratos ya terminados, la parte que tuvo adición o prórroga. Es lo que
pasó, no lo que estima el modelo.

**Tope legal.** Las adiciones no pueden superar el 50 % del valor inicial, medido en salarios mínimos (Ley 80 de
1993, art. 40). Excepciones: interventoría prorrogada con el contrato vigilado (Ley 1474, art. 85), mayores
cantidades de obra a precios unitarios (concepto C-017 de 2025) y régimen especial. La ley no fija tope de plazo.

**Por qué del riesgo.** Las características que más empujan el riesgo de cada contrato (valores SHAP). Muestran lo
que el modelo asocia, no causas, y no prueban ninguna irregularidad.
""")
    with st.popover("", icon=":material/settings:", help="Configuración"):
        st.toggle("Evaluación del modelo", key="vista_tecnica",
                  help="Muestra las páginas con el desempeño, el costo-beneficio y los datos del modelo (para el equipo "
                       "técnico y la evaluación académica). También se abre con ?vista=tecnica en la dirección.")

pg.run()
