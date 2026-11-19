"""Señal Temprana · tablero. Solo habla con la API (nunca con la base): separa presentación de datos.

Estructura (una página por decisión del auditor, en el orden en que la toma):
  1. Panorama nacional ............ ¿cómo está la contratación hoy? cifras de la semana y lo más urgente.
  2. Alertas de contratos nuevos .. ¿qué vigilo de lo que acaba de llegar? (unidad: el contrato, riesgo estimado).
  3. Plan de auditoría por entidad  ¿a qué entidades voy? (unidad: la entidad, desviación observada; drill-down
                                    Colombia › región › departamento › entidad › contrato).
  4. Expediente del contrato ...... ¿qué pasa con este contrato y por qué tiene ese riesgo?
La evaluación del modelo (para quien califica el trabajo, no para el auditor) queda oculta: se abre con el
engranaje del encabezado o con ?vista=tecnica. Es separación de uso, no de seguridad.
"""
import streamlit as st

st.set_page_config(page_title="Señal Temprana", page_icon=":material/radar:", layout="wide")

import base  # noqa: E402
import auditor  # noqa: E402
import tecnico  # noqa: E402
from base import AYUDA_ALERTAS, AYUDA_NIVEL, AYUDA_RIESGO, MARCA, TENUE, TINTA_2, fecha, fecha_hora, get_opcional, pct, tasa_habitual  # noqa: E402

st.markdown(f"""
<style>
  .block-container {{padding-top: 3.6rem; padding-bottom: 3rem; max-width: 1480px;}}
  h1, h2, h3, h4 {{letter-spacing: -0.01em;}}
  h4 {{font-size: 1.02rem !important; font-weight: 600 !important; padding-bottom: .2rem !important;}}
  .st-key-encabezado {{border-bottom: 1px solid #dde1e5; padding-bottom: .55rem; margin-bottom: .4rem;}}
  .marca {{display: flex; align-items: center; gap: .7rem;}}
  .marca .sello {{width: 38px; height: 38px; border-radius: 9px; background: {MARCA}; display: grid; place-items: center;}}
  .marca .nombre {{font-size: 1.45rem; font-weight: 700; color: {MARCA}; line-height: 1.1;}}
  .marca .sub {{font-size: .82rem; color: {TINTA_2}; line-height: 1.2;}}
  .frescura {{font-size: .78rem; color: {TENUE}; text-align: right; line-height: 1.25; padding-top: .25rem;}}
  .frescura b {{color: {TINTA_2}; font-weight: 600;}}
  [data-testid="stMetric"] {{background: #ffffff;}}
  [data-testid="stMetricValue"] {{font-weight: 600;}}
  .st-key-filtros {{background: #ffffff; border: 1px solid #dde1e5; border-radius: .5rem; padding: .5rem .75rem .1rem;}}
  [data-testid="stPlotlyChart"], [data-testid="stDeckGlJsonChart"] {{background: #ffffff; border-radius: .5rem;}}
</style>""", unsafe_allow_html=True)

# ---------------------------------------------------------------------- páginas
if "vista_tecnica" not in st.session_state:
    st.session_state["vista_tecnica"] = st.query_params.get("vista") == "tecnica"

AUDITOR = [
    st.Page(auditor.panorama, title="Panorama nacional", icon=":material/dashboard:", url_path="panorama", default=True),
    st.Page(auditor.alertas, title="Alertas de contratos nuevos", icon=":material/notifications_active:", url_path="alertas"),
    st.Page(auditor.plan, title="Plan de auditoría por entidad", icon=":material/account_balance:", url_path="plan"),
    st.Page(auditor.expediente, title="Expediente del contrato", icon=":material/description:", url_path="expediente"),
]
TECNICO = [
    st.Page(tecnico.evidencia, title="Evidencia del problema", icon=":material/insights:", url_path="evidencia"),
    st.Page(tecnico.entrenamiento, title="Entrenamiento y prueba", icon=":material/model_training:", url_path="entrenamiento"),
    st.Page(tecnico.en_uso, title="El modelo en uso", icon=":material/update:", url_path="en-uso"),
    st.Page(tecnico.impacto, title="Impacto para el auditor", icon=":material/target:", url_path="impacto"),
    st.Page(tecnico.casos, title="Casos aplicados", icon=":material/cases:", url_path="casos"),
    st.Page(tecnico.costo_beneficio, title="Costo-beneficio", icon=":material/balance:", url_path="costo-beneficio"),
    st.Page(tecnico.datos_arquitectura, title="Datos y arquitectura", icon=":material/schema:", url_path="arquitectura"),
]
base.PAGINAS.update(panorama=AUDITOR[0], alertas=AUDITOR[1], plan=AUDITOR[2], expediente=AUDITOR[3])
paginas = {"": AUDITOR}
if st.session_state["vista_tecnica"]:
    paginas["Evaluación del modelo"] = TECNICO
pg = st.navigation(paginas, position="top")

# ---------------------------------------------------------------------- encabezado
SELLO = ('<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="#ffffff" stroke-width="2" '
         'stroke-linecap="round"><path d="M4.9 19.1a10 10 0 0 1 0-14.2"/><path d="M19.1 4.9a10 10 0 0 1 0 14.2"/>'
         '<path d="M7.8 16.2a6 6 0 0 1 0-8.4"/><path d="M16.2 7.8a6 6 0 0 1 0 8.4"/><circle cx="12" cy="12" r="2" '
         'fill="#f0a06a" stroke="none"/></svg>')
fr = get_opcional("/frescura") or {}
pub = fr.get("secop_publicado") or {}
revision = (fr.get("ultimo_seguimiento") or {}).get("ejecutada") or (fr.get("ultima_actualizacion") or {}).get("ejecutada")

with st.container(key="encabezado"):
    izq, der, ayuda, ajustes = st.columns([6, 2.6, .32, .32], vertical_alignment="center")
    izq.markdown(f"""<div class="marca"><div class="sello">{SELLO}</div><div>
        <div class="nombre">Señal Temprana</div>
        <div class="sub">Sistema de alerta temprana de la contratación pública · SECOP II</div></div></div>""",
                 unsafe_allow_html=True)
    der.markdown(f"""<div class="frescura">Revisión del sistema: <b>{fecha_hora(revision)}</b><br>
        SECOP II publicado: {fecha_hora(pub.get('contratos'))} · Firma más reciente: {fecha(fr.get('ultima_firma'))}</div>""",
                 unsafe_allow_html=True,
                 help="datos.gov.co republica SECOP II una vez al día, con uno o dos días de retraso frente a la firma. "
                      "El sistema revisa dos veces al día (6:00 y 16:00, hora de Colombia): puntúa los contratos nuevos "
                      "y actualiza adiciones y prórrogas.")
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

try:
    import pandas as pd
    if (pd.Timestamp.now(tz="UTC") - pd.Timestamp(revision).tz_convert("UTC")).total_seconds() > 30 * 3600:
        st.warning("La revisión automática no ha corrido en más de 30 horas: los datos pueden estar atrasados.",
                   icon=":material/schedule:")
except (TypeError, ValueError):
    pass

pg.run()
