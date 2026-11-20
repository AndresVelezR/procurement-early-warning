"""Señal Temprana · tablero. Solo habla con la API (nunca con la base): separa presentación de datos.

Estructura (una página por decisión del auditor, en el orden en que la toma):
  1. Revisión ..... tengo k cupos: ¿qué contratos reviso? (cola de elegibles, riesgo estimado al firmar).
  2. Expediente ... ¿por qué quedó en la lista y qué pasó después? (al firmar | después de la firma; contratista).
  3. Territorios .. ¿dónde y en qué entidades se concentra? (desviación observada; drill-down
                    Colombia › región › departamento › entidad › contrato).
  4. Evidencia .... ¿sirve priorizar así? (prueba 2024 con desenlace conocido, frente al azar y a una regla).
La evaluación del modelo (para quien califica el trabajo, no para el auditor) queda oculta: se abre con el
engranaje del encabezado o con ?vista=tecnica. Es separación de uso, no de seguridad.
"""
import pandas as pd
import streamlit as st

st.set_page_config(page_title="Señal Temprana", page_icon=":material/radar:", layout="wide")

import base  # noqa: E402
import auditor  # noqa: E402
import tecnico  # noqa: E402
from base import AYUDA_ALERTAS, AYUDA_NIVEL, AYUDA_RIESGO, MARCA, TENUE, TINTA, TINTA_2, fecha, fecha_hora, get_opcional, pct, tasa_habitual  # noqa: E402

st.markdown(f"""
<style>
  .block-container {{padding-top: 3.4rem; padding-bottom: 3rem; max-width: 1400px;}}
  h3 {{font-weight: 600 !important;}}
  h4 {{font-size: 1rem !important; font-weight: 600 !important; color: {TINTA_2}; padding: .6rem 0 .3rem !important;}}
  .st-key-encabezado {{margin-bottom: .2rem;}}
  .marca {{display: flex; align-items: baseline; gap: .6rem;}}
  .marca .nombre {{font-size: 1.25rem; font-weight: 700; color: {MARCA};}}
  .marca .sub {{font-size: .8rem; color: {TENUE};}}
  .frescura {{font-size: .78rem; color: {TENUE}; text-align: right;}}
  .frescura.atraso {{color: #bb4a1f; font-weight: 600;}}
  [data-testid="stMetric"] {{background: #ffffff;}}
  [data-testid="stMetricValue"] {{font-weight: 600;}}
  .st-key-barra_filtros {{margin-bottom: .3rem;}}
  .st-key-barra_filtros [data-testid="stBaseButton-secondary"] {{border-radius: 999px; min-height: 2rem; padding: 0 .8rem;
      font-size: .82rem; background: #ffffff;}}
  [data-testid="stPlotlyChart"], [data-testid="stDeckGlJsonChart"] {{background: #ffffff; border-radius: .5rem;}}
  [class*="st-key-tarjeta_"] {{background: #ffffff; gap: .1rem;}}
  .t-et {{font-size: .875rem; color: {TINTA};}}
  .t-val {{font-size: 2.1rem; font-weight: 600; line-height: 1.15; color: {TINTA};}}
  .t-nota {{font-size: .85rem; color: {TINTA_2}; margin-top: .25rem;}}
  .bajada {{font-size: .95rem; color: {TINTA_2}; margin: -.2rem 0 .8rem;}}
  .columna {{font-size: .78rem; font-weight: 700; letter-spacing: .06em; text-transform: uppercase; color: {MARCA};
      border-bottom: 2px solid {MARCA}; padding-bottom: .3rem; margin-bottom: .6rem;}}
</style>""", unsafe_allow_html=True)

# ---------------------------------------------------------------------- páginas
if "vista_tecnica" not in st.session_state:
    st.session_state["vista_tecnica"] = st.query_params.get("vista") == "tecnica"

AUDITOR = [
    st.Page(auditor.revision, title="Revisión", icon=":material/checklist:", url_path="revision", default=True),
    st.Page(auditor.expediente, title="Expediente", icon=":material/description:", url_path="expediente"),
    st.Page(auditor.plan, title="Territorios", icon=":material/map:", url_path="territorios"),
    st.Page(auditor.evidencia, title="Evidencia", icon=":material/verified:", url_path="resultados"),
]
TECNICO = [
    st.Page(tecnico.evidencia, title="Evidencia del problema", icon=":material/insights:", url_path="evidencia"),
    st.Page(tecnico.territorio, title="Territorio y entidades", icon=":material/map:", url_path="territorio"),
    st.Page(tecnico.entrenamiento, title="Entrenamiento y prueba", icon=":material/model_training:", url_path="entrenamiento"),
    st.Page(tecnico.en_uso, title="El modelo en uso", icon=":material/update:", url_path="en-uso"),
    st.Page(tecnico.impacto, title="Impacto para el auditor", icon=":material/target:", url_path="impacto"),
    st.Page(tecnico.casos, title="Casos aplicados", icon=":material/cases:", url_path="casos"),
    st.Page(tecnico.costo_beneficio, title="Costo-beneficio", icon=":material/balance:", url_path="costo-beneficio"),
    st.Page(tecnico.datos_arquitectura, title="Datos y arquitectura", icon=":material/schema:", url_path="arquitectura"),
]
base.PAGINAS.update(revision=AUDITOR[0], expediente=AUDITOR[1], plan=AUDITOR[2], evidencia=AUDITOR[3])
paginas = {"": AUDITOR}
if st.session_state["vista_tecnica"]:
    paginas["Evaluación del modelo"] = TECNICO
pg = st.navigation(paginas, position="top")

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

with st.container(key="encabezado"):
    izq, der, ayuda, ajustes = st.columns([6, 2.4, .3, .3], vertical_alignment="center")
    izq.markdown('<div class="marca"><span class="nombre">Señal Temprana</span>'
                 '<span class="sub">Alerta temprana de la contratación pública · SECOP II</span></div>',
                 unsafe_allow_html=True)
    der.markdown(f'<div class="{clase}">{frescura}</div>', unsafe_allow_html=True,
                 help=f"Última revisión del sistema: {fecha_hora(revision)}. SECOP II se revisa dos veces al día.")
    with ayuda.popover("", icon=":material/help:", help="Glosario"):
        st.markdown(f"""
**Riesgo al firmar.** {AYUDA_RIESGO}

**Nivel.** {AYUDA_NIVEL.format(habitual=pct(tasa_habitual()))}

**Desviación.** El contrato tuvo al menos una adición en valor o una prórroga registrada en SECOP II.

**Alerta abierta.** {AYUDA_ALERTAS}

**Tasa de desviación observada.** De los contratos ya terminados, la parte que tuvo adición o prórroga. Es lo que
pasó, no lo que estima el modelo.

**Tope legal.** Las adiciones no pueden superar el 50 % del valor inicial, medido en salarios mínimos (Ley 80 de
1993, art. 40). Excepciones: interventoría prorrogada con el contrato vigilado (Ley 1474, art. 85), mayores
cantidades de obra a precios unitarios (concepto C-017 de 2025) y régimen especial. La ley no fija tope de plazo.

**Por qué del riesgo.** Las características que más empujan el riesgo de cada contrato (valores SHAP). Muestran lo
que el modelo asocia, no causas, y no prueban ninguna irregularidad.
""")
    with ajustes.popover("", icon=":material/settings:", help="Configuración"):
        st.toggle("Evaluación del modelo", key="vista_tecnica",
                  help="Muestra las páginas con el desempeño, el costo-beneficio y los datos del modelo (para el equipo "
                       "técnico y la evaluación académica). También se abre con ?vista=tecnica en la dirección.")

pg.run()
