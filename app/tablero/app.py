"""Tablero de Señal Temprana. Solo habla con la API (nunca con la base): separa presentación de datos.

Decisiones de diseño (cada una responde a una necesidad del auditor o a un criterio de evaluación):
  * Una página de entrada (Inicio) cuenta la historia en cuatro pasos con datos: el problema, si el modelo ayuda,
    dónde mirar hoy y qué hacer (argumentación visual en secuencia). Luego tres páginas para el auditor, una por
    decisión: qué vigilar de lo que acaba de llegar (Contratos nuevos), qué pasa con un contrato puntual (Consultar) y
    dónde planear auditorías (Priorizar: contratos, entidades y departamentos, cada uno con profundización hasta la
    ficha del contrato).
  * La ficha es una sola para todo el tablero: valor inicial, valor hoy, plazo, tope legal y por qué del riesgo.
  * Títulos declarativos: cada gráfico dice en el título lo que muestra y el hallazgo, con la cifra calculada.
  * Sin texto explicativo a la vista: las definiciones van en la ayuda de cada cifra o encabezado (el signo de
    interrogación) y en «Cómo se calcula», que se abre solo si se pide. Sin emojis.
  * Tablas cortas: se ven las columnas que deciden; «Ver todas las columnas» muestra el resto y permite descargar.
  * La forma del gráfico sigue a la pregunta: proporción de 100 (cuadrícula), comparación de métodos (puntos),
    antes/después (pesas), evolución continua (líneas), una cifra frente a un tope (barra con meta), territorio (mapa).
  * La vista técnica (desempeño, costo-beneficio, variables) queda oculta: interruptor «Equipo técnico» o
    ?vista=tecnica. Es separación de uso, no de seguridad: todo el tablero está detrás de la contraseña.

Colores (validados con un simulador de daltonismo; el gris da contexto y no compite):
  azul = el modelo y lo que de verdad pasó · gris oscuro = regresión logística · gris = reglas y lo estimado
  gris claro = azar · rojo/azul = sube/baja el riesgo · naranjas = escala de menor a mayor
"""
import json
import math
import os
import textwrap
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import plotly.io as pio
import requests
import streamlit as st

API = os.environ.get("API_URL", "http://api:8000")
st.set_page_config(page_title="Señal Temprana", layout="wide")

AZUL, GRIS_OSC, GRIS, GRIS_CLARO, ROJO = "#2a78d6", "#52514e", "#9a9890", "#c3c2b7", "#e34948"
NARANJAS = ["#f0a06a", "#e0703c", "#bb4a1f", "#7f2a0e"]
TINTA, TINTA_2, REJILLA, VACIO = "#0b0b0b", "#52514e", "#e1e0d9", "#ecebe5"
COLOR_MODELO = {"Azar": GRIS_CLARO, "Regla: tipo de contrato": GRIS, "Regla: historial de la entidad": GRIS,
                "Regresión logística": GRIS_OSC, "Random Forest": GRIS_OSC, "LightGBM": AZUL, "LightGBM operativo (2021-2023)": AZUL,
                "LightGBM de evaluación (2021-2022)": GRIS_OSC}
NOMBRES_MODELO = {"Azar": "Revisar al azar", "LightGBM": "Señal Temprana (LightGBM)",
                  "Regla: tipo de contrato": "Regla: según el tipo de contrato",
                  "Regla: historial de la entidad": "Regla: según el historial de la entidad",
                  "LightGBM operativo (2021-2023)": "Señal Temprana en uso (2021–2023)",
                  "LightGBM de evaluación (2021-2022)": "Señal Temprana de evaluación (2021–2022)"}

pio.templates["senal"] = go.layout.Template(data=dict(bar=[go.Bar(cliponaxis=False, textfont=dict(color=TINTA))]), layout=dict(
    separators=",.", font=dict(size=13, color=TINTA), title=dict(font=dict(size=15, color=TINTA), x=0, xanchor="left"),
    colorway=[AZUL, GRIS_OSC, GRIS, NARANJAS[1]], plot_bgcolor="#ffffff", paper_bgcolor="#ffffff",
    xaxis=dict(gridcolor=REJILLA, linecolor=GRIS_CLARO, zerolinecolor=GRIS_CLARO, tickfont=dict(color=TINTA_2)),
    yaxis=dict(gridcolor=REJILLA, linecolor=GRIS_CLARO, zerolinecolor=GRIS_CLARO, tickfont=dict(color=TINTA_2)),
    legend=dict(orientation="h", y=-0.2, font=dict(color=TINTA_2)), margin=dict(t=56, l=10, r=10, b=10),
    hoverlabel=dict(font_size=13), bargap=0.3))
pio.templates.default = "plotly_white+senal"


# ---------------------------------------------------------------------- acceso a la API
@st.cache_data(ttl=300, show_spinner=False)
def get(ruta, **params):
    r = requests.get(f"{API}{ruta}", params={k: v for k, v in params.items() if v not in (None, "", "Todos")}, timeout=90)
    r.raise_for_status()
    return r.json()


def get_opcional(ruta, **params):
    try:
        return get(ruta, **params)
    except requests.HTTPError:
        return None


def post(ruta, cuerpo):
    r = requests.post(f"{API}{ruta}", json=cuerpo, timeout=90)
    r.raise_for_status()
    return r.json()


@st.cache_data(ttl=600, show_spinner=False)
def consultar_vivo(ref):
    """Consulta en vivo a SECOP II por medio de la API. Devuelve (código, cuerpo)."""
    r = requests.get(f"{API}/consultar", params={"ref": ref}, timeout=150)
    try:
        return r.status_code, r.json()
    except ValueError:
        return r.status_code, {"detail": "La API no respondió con datos."}


def grafico(fig, ancho=70):
    """Dibuja un gráfico. La rueda del ratón baja la página; en los mapas se acerca con los botones + y −."""
    # El fondo se fija aquí: Streamlit pinta el área del gráfico con su color secundario aunque se use theme=None.
    fig.update_layout(plot_bgcolor="#ffffff", paper_bgcolor="#ffffff")
    # Plotly no parte los títulos: si no caben, los corta. Se parten en líneas de `ancho` caracteres (70 a ancho
    # completo, menos en columnas) y se agranda el margen superior para que no tapen el gráfico.
    titulo = fig.layout.title.text
    if titulo and "<br>" not in titulo and len(titulo) > ancho:
        lineas = textwrap.wrap(titulo, ancho)
        arriba = fig.layout.margin.t if fig.layout.margin.t is not None else 60
        fig.update_layout(title_text="<br>".join(lineas), margin_t=arriba + 20 * (len(lineas) - 1))
    st.plotly_chart(fig, use_container_width=True, theme=None,
                    config={"scrollZoom": False, "displaylogo": False, "modeBarButtonsToRemove": ["lasso2d", "select2d"]})


def como_se_calcula(texto):
    """Ayuda de activación voluntaria: no ocupa pantalla hasta que se pide."""
    with st.popover("Cómo se calcula"):
        st.markdown(texto)


# ---------------------------------------------------------------------- formatos (colombianos)
MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]


def vacio(x):
    return x is None or (isinstance(x, float) and math.isnan(x))


def num(x, dec=0):
    if vacio(x):
        return "—"
    return f"{x:,.{dec}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def pct(x, dec=0):
    return "—" if vacio(x) else f"{num(100 * x, dec)} %"


def pct_riesgo(x):
    """Probabilidad del modelo en pantalla, entre 1 % y 99 %: redondear 0,996 a «100 %» se lee como certeza."""
    return "—" if vacio(x) else pct(min(max(float(x), 0.01), 0.99))


def pesos(x):
    return "—" if vacio(x) else f"$ {num(x)}"


def millones(x):
    """Cifra en millones de pesos con un decimal si es pequeña: 1.234,5."""
    return "—" if vacio(x) else num(x / 1e6, 1 if abs(x) < 1e9 else 0)


def fecha(x):
    if vacio(x) or not x:
        return "—"
    t = pd.Timestamp(x)
    return f"{t.day} {MESES[t.month - 1]} {t.year}"


def fecha_hora(x):
    """Fecha y hora de Colombia (UTC-5) a partir de una marca con zona."""
    if not x:
        return "—"
    t = pd.Timestamp(x)
    t = (t.tz_localize("UTC") if t.tzinfo is None else t).tz_convert("America/Bogota")
    return f"{t.day} {MESES[t.month - 1]} {t.year}, {t:%H:%M}"


def nivel(r):
    if vacio(r):
        return "—"
    return "Alto" if r >= 0.5 else "Medio" if r >= 0.3 else "Bajo"


# ---------------------------------------------------------------------- definiciones (una sola vez, en la ayuda)
AYUDA_RIESGO = ("Probabilidad, estimada con lo que se sabía el día de la firma, de que el contrato termine con adición "
                "en valor o prórroga. 40 % = de cada 100 contratos con ese riesgo, unos 40 se desvían. No cambia "
                "después de la firma.")
AYUDA_NIVEL = ("Alto: 50 % o más (es más probable que se desvíe a que no). Medio: 30 % a 50 % (por encima de lo "
               "habitual). Bajo: menos de 30 % (lo habitual o menos). Lo habitual: {habitual} de los contratos de "
               "2025–2026 ya terminados se desvió.")
AYUDA_ESTADO = ("Lo que registra SECOP II después de la firma (se revisa dos veces al día). «Adición +X %»: cuánto "
                "creció el valor frente al inicial. «Prórroga +X %»: días agregados frente al plazo pactado. «Supera "
                "el tope legal»: la adición pasa del 50 % del valor inicial medido en salarios mínimos (Ley 80, art. 40).")
AYUDA_MOTIVO = ("La característica del contrato que más sube su riesgo según el modelo (valores SHAP), escrita con una "
                "plantilla fija y el dato real. No la redacta una IA.")
AYUDA_VALOR_INICIAL = ("Precio base del proceso menos el descuento con que se adjudicó: lo que se firmó. SECOP II no "
                       "publica el valor inicial aparte, porque el campo «valor del contrato» se actualiza con cada adición.")
AYUDA_ALERTAS = ("Contratos todavía en ejecución, con riesgo alto (50 % o más) y que aún no tienen adición ni prórroga: "
                 "donde una auditoría todavía llega a tiempo.")
AYUDA_TOPE = ("Contratos cuya adición en valor pasa del 50 % del valor inicial medido en salarios mínimos (Ley 80 de "
              "1993, art. 40). No se cuentan los de régimen especial (no se rigen por la Ley 80) ni las interventorías "
              "(Ley 1474, art. 85 permite ajustar su valor si se prorrogan con el contrato vigilado). En obra a precios "
              "unitarios puede tratarse de mayores cantidades de obra, que no cuentan (concepto C-017 de 2025): es un "
              "exceso posible, para revisar.")


# ---------------------------------------------------------------------- tablas con detalle al seleccionar
def que_paso(r):
    """Estado hoy en pocas palabras (columna de las tablas)."""
    if not r.get("ya_desviado"):
        return "Sin adición ni prórroga"
    partes = []
    if (r.get("n_adiciones_valor") or 0) > 0:
        partes.append("Adición" + ("" if vacio(r.get("pct_valor_adicionado")) else f" +{pct(r['pct_valor_adicionado'])}"))
    if (r.get("dias_adicionados") or 0) > 0:
        partes.append("Prórroga" + ("" if vacio(r.get("pct_plazo_adicionado")) else f" +{pct(r['pct_plazo_adicionado'])}"))
    texto = " · ".join(partes) or "Desviado"
    if r.get("excede_tope"):
        texto = ("Posible exceso del tope · " if r.get("tipo_de_contrato") == "Obra" else "Supera el tope legal · ") + texto
    return texto


def preparar(df):
    df = df.copy()
    df["nivel"] = df["riesgo"].map(nivel)
    df["que_paso"] = df.apply(lambda r: que_paso(r.to_dict()), axis=1)
    df["riesgo_pct"] = 100 * pd.to_numeric(df["riesgo"], errors="coerce").clip(0.01, 0.99)  # ver pct_riesgo
    for c in ("fecha_de_firma", "llegada"):
        if c in df:
            df[c] = pd.to_datetime(df[c], errors="coerce", utc=True, format="ISO8601").dt.tz_convert(None)
    for c in ("valor_inicial", "valor_actual"):
        if c in df:
            df[c + "_m"] = df[c].map(millones)
    return df


def config_columnas(habitual):
    return {
        "riesgo_pct": st.column_config.ProgressColumn("Riesgo al firmar", format="%.0f %%", min_value=0, max_value=100,
                                                      help=AYUDA_RIESGO),
        "nivel": st.column_config.TextColumn("Nivel", help=AYUDA_NIVEL.format(habitual=habitual), width="small"),
        "nombre_entidad": st.column_config.TextColumn("Entidad", width="medium", help="Entidad pública que firmó."),
        "tipo_de_contrato": st.column_config.TextColumn("Tipo", help="Tipo de contrato según SECOP II."),
        "valor_inicial_m": st.column_config.TextColumn("Valor inicial (millones $)", help=AYUDA_VALOR_INICIAL),
        "valor_actual_m": st.column_config.TextColumn("Valor hoy (millones $)",
                                                      help="Valor del contrato hoy en SECOP II (incluye las adiciones)."),
        "que_paso": st.column_config.TextColumn("Qué ha pasado", width="medium", help=AYUDA_ESTADO),
        "departamento": st.column_config.TextColumn("Departamento", help="Departamento de la entidad según SECOP II."),
        "modalidad_de_contratacion": st.column_config.TextColumn("Modalidad", help="Cómo se escogió al contratista."),
        "fecha_de_firma": st.column_config.DateColumn("Firma", format="DD/MM/YYYY", help="Fecha de firma del contrato."),
        "llegada": st.column_config.DateColumn("Llegó al sistema", format="DD/MM/YYYY",
                                               help="Día en que el sistema lo encontró publicado en SECOP II. Si es "
                                                    "muy posterior a la firma, la entidad lo publicó tarde."),
        "duracion_pactada_dias": st.column_config.NumberColumn("Plazo (días)", format="%d", help="Plazo pactado al firmar."),
        "motivo_1": st.column_config.TextColumn("Motivo principal del riesgo", width="large", help=AYUDA_MOTIVO),
        "id_contrato": st.column_config.TextColumn("ID en SECOP II", help="Identificador del contrato (CO1.PCCNTR…)."),
        "anio_firma": st.column_config.NumberColumn("Año", format="%d", help="Año de firma."),
    }


CORTAS = ["riesgo_pct", "nivel", "nombre_entidad", "tipo_de_contrato", "valor_inicial_m", "que_paso"]
TODAS = ["riesgo_pct", "nivel", "nombre_entidad", "tipo_de_contrato", "valor_inicial_m", "valor_actual_m", "que_paso",
         "departamento", "modalidad_de_contratacion", "fecha_de_firma", "llegada", "duracion_pactada_dias", "motivo_1",
         "id_contrato"]


def tabla_seleccionable(df, clave, cortas=CORTAS, todas=TODAS, archivo="senal_temprana.csv", alto=None):
    """Tabla con las columnas que deciden; «Ver todas las columnas» muestra el resto y permite descargar.
    Al seleccionar una fila devuelve ese registro (para abrir su detalle)."""
    todo = st.toggle("Ver todas las columnas", key=f"todo_{clave}")
    cols = [c for c in (todas if todo else cortas) if c in df]
    ev = st.dataframe(df[cols], column_config=config_columnas(pct(TASA_HABITUAL)), hide_index=True,
                      use_container_width=True, on_select="rerun", selection_mode="single-row", key=f"tabla_{clave}",
                      height=alto or min(38 + 35 * max(len(df), 1), 420))
    if todo:
        st.download_button("Descargar (CSV)", df[cols].to_csv(index=False).encode("utf-8"), archivo, key=f"csv_{clave}")
    filas = ev["selection"]["rows"]
    return df.iloc[filas[0]] if filas else None


# ---------------------------------------------------------------------- ficha de un contrato (una sola para todo)
def resultado_vivo(idc):
    try:
        cod, cuerpo = consultar_vivo(idc)
    except requests.RequestException:
        return None
    if cod != 200:
        return None
    return next((r for r in cuerpo.get("resultados", []) if r["ficha"].get("id_contrato") == idc), None)


def valores_de_base(c):
    ini = c.get("valor_inicial")
    act = c.get("valor_actual") if (c.get("n_adiciones_valor") or 0) > 0 else ini
    pv = c.get("pct_valor_adicionado")
    return {"valor_inicial": ini, "valor_actual": act, "adicionado": (act - ini) if not vacio(pv) and ini and act else 0,
            "pct_valor": pv, "pct_valor_smmlv": c.get("pct_valor_smmlv"), "plazo_inicial_dias": c.get("duracion_pactada_dias"),
            "dias_prorroga": c.get("dias_adicionados"), "pct_plazo": c.get("pct_plazo_adicionado"), "tope": c.get("tope") or {}}


def grafico_tope(va, tipo):
    """Barra con meta: cuánto se adicionó, en salarios mínimos, frente al tope legal del 50 %."""
    p, tope = va.get("pct_valor_smmlv"), va.get("tope") or {}
    if vacio(p):
        return
    estado = tope.get("estado")
    color = {"excede": ROJO, "posible_exceso": ROJO, "cerca": NARANJAS[1]}.get(estado, GRIS_OSC)
    if estado == "no_aplica":
        titulo = f"Adición de {pct(p)} del valor inicial (en salarios mínimos); régimen especial: no aplica el tope del 50 %"
    elif estado in ("excede", "posible_exceso", "excepcion"):
        titulo = f"La adición llega al {pct(p)} del valor inicial en salarios mínimos: pasa el tope legal del 50 %"
    else:
        titulo = f"La adición llega al {pct(p)} del valor inicial en salarios mínimos: usa {pct(p / 0.5)} del tope legal"
    tope_x = max(0.6, p * 1.15)
    fig = go.Figure(go.Bar(x=[p], y=[""], orientation="h", marker_color=color, width=0.5, text=[pct(p)],
                           textposition="outside", hovertemplate="Adicionado: %{x:.1%} del valor inicial (en SMMLV)<extra></extra>"))
    fig.add_vline(x=0.5, line_color=TINTA, line_width=2, annotation_text="Tope legal 50 %", annotation_position="top",
                  annotation_font_color=TINTA)
    fig.update_layout(title=titulo, height=150, margin=dict(t=60, b=10, l=10, r=40), showlegend=False,
                      xaxis=dict(range=[0, tope_x], tickformat=".0%", title=None), yaxis=dict(visible=False))
    grafico(fig)


def grafico_por_que(contrib, variables, nombres):
    """Contribución de cada característica al riesgo de ESTE contrato (SHAP): rojo sube, azul baja."""
    s = pd.Series({k: v for k, v in (contrib or {}).items() if k != "id_contrato" and not vacio(v)}, dtype=float)
    if s.empty:
        return
    s = s.reindex(s.abs().sort_values(ascending=False).index).head(10)[::-1]

    def valor(k):
        v = (variables or {}).get(k)
        if vacio(v):
            return "no reportado"
        if k == "log_precio_base":
            return pesos(math.expm1(v))
        if isinstance(v, float):
            return num(v, 0 if abs(v) >= 10 else 2)
        return str(v)

    fig = go.Figure(go.Bar(x=s.values, y=[nombres.get(k, k) for k in s.index], orientation="h",
                           marker_color=[ROJO if v > 0 else AZUL for v in s.values],
                           customdata=[valor(k) for k in s.index],
                           hovertemplate="%{y}<br>Valor en este contrato: %{customdata}<extra></extra>"))
    fig.add_vline(x=0, line_color=GRIS_OSC)
    lim = float(s.abs().max()) * 1.1
    fig.update_layout(title="Qué sube (rojo) y qué baja (azul) el riesgo de este contrato", height=400, showlegend=False,
                      xaxis=dict(range=[-lim, lim], showticklabels=False, title="← baja el riesgo      sube el riesgo →"),
                      yaxis=dict(automargin=True))
    grafico(fig)


def simulador(variables, clave):
    with st.expander("Probar otro escenario"):
        v = variables
        sin_plazo = vacio(v.get("duracion_pactada_dias"))
        dur0 = 180 if sin_plazo else int(v["duracion_pactada_dias"])
        ofe0 = max(1, int(v.get("proveedores_unicos_con") or 1))
        pb0 = float(math.expm1(v["log_precio_base"]) / 1e6) if not vacio(v.get("log_precio_base")) else 100.0
        a, b, c = st.columns(3)
        dur = a.number_input("Plazo pactado (días)", 1, 7300, min(dur0, 7300), key=f"d{clave}",
                             help="Este contrato no reportó plazo; 180 es solo un punto de partida." if sin_plazo else
                             "Plazo pactado al firmar. Plazos largos se asocian con más prórrogas.")
        ofe = b.number_input("Oferentes", 1, max(1000, ofe0), ofe0, key=f"o{clave}",
                             help="Personas o empresas que presentaron oferta. 1 = sin competencia.")
        pb = c.number_input("Precio base (millones $)", 0.0, max(1e7, pb0), float(round(pb0)), step=1.0, format="%.0f",
                            key=f"p{clave}", help=f"Presupuesto oficial del proceso. Valor real: {pesos(pb0 * 1e6)}.")
        if st.button("Recalcular", key=f"b{clave}"):
            sim = post("/simular", {"variables": v, "cambios": {"duracion_pactada_dias": dur, "proveedores_unicos_con": ofe,
                                                                "log_precio_base": math.log1p(max(pb, 0.001) * 1e6)}})
            st.metric("Riesgo con estos cambios", pct(sim["riesgo_simulado"]), delta=f"{num(100 * sim['cambio'], 0)} puntos",
                      delta_color="inverse", help="Lo que el modelo asocia con esas condiciones en los datos; no es una "
                                                  "relación de causa y efecto.")


def mostrar_ficha(idc, clave, vivo=None):
    """Ficha de un contrato: datos de la base (riesgo al firmar, explicación) + SECOP II en vivo (estado de hoy)."""
    db = get_opcional(f"/contratos/{idc}")
    if vivo is None:
        with st.spinner("Consultando SECOP II en vivo…"):
            vivo = resultado_vivo(idc)
    if not db and not vivo:
        st.warning("No se encontró el contrato en la base ni en SECOP II.")
        return
    c = (db or {}).get("contrato") or {}
    fi, d = (vivo or {}).get("ficha") or {}, (vivo or {}).get("desenlace") or {}
    variables = (db or {}).get("variables") or (vivo or {}).get("variables") or {}
    va = (vivo or {}).get("valores") or valores_de_base(c)
    tipo = c.get("tipo_de_contrato") or variables.get("tipo_de_contrato")
    riesgo = c["riesgo"] if c else vivo["riesgo"]

    st.subheader(fi.get("nombre_entidad") or c.get("nombre_entidad") or idc)
    st.caption(" · ".join(str(x) for x in (
        idc, tipo, c.get("modalidad_de_contratacion") or variables.get("modalidad_de_contratacion"),
        c.get("departamento") or variables.get("departamento"),
        f"firmado el {fecha(fi.get('fecha_de_firma') or c.get('fecha_de_firma'))}",
        f"estado en SECOP: {d['estado_contrato']}" if d.get("estado_contrato") else None) if x))
    if fi.get("objeto"):
        st.caption(f"Objeto: {fi['objeto'][:280]}{'…' if len(fi['objeto']) > 280 else ''}")
    if fi.get("url_secop"):
        st.link_button("Abrir en SECOP II", fi["url_secop"])
    if not vivo:
        st.caption("SECOP II no respondió: el estado es el de la última revisión del sistema.")

    # Etiquetas cortas y la unidad en la cifra: en columnas angostas Streamlit corta lo que no cabe.
    k = st.columns(4)
    k[0].metric(f"Riesgo · {nivel(riesgo)}", pct_riesgo(riesgo),
                help=AYUDA_RIESGO + " " + AYUDA_NIVEL.format(habitual=pct(TASA_HABITUAL)))
    k[1].metric("Valor inicial", f"$ {millones(va.get('valor_inicial'))} M" if not vacio(va.get("valor_inicial")) else "—",
                help=AYUDA_VALOR_INICIAL + f" Cifra completa: {pesos(va.get('valor_inicial'))}. M = millones de pesos.")
    sube = not vacio(va.get("pct_valor")) and va.get("pct_valor") > 0
    k[2].metric("Valor hoy", f"$ {millones(va.get('valor_actual'))} M" if not vacio(va.get("valor_actual")) else "—",
                delta=f"+$ {millones(va['adicionado'])} M (+{pct(va['pct_valor'])})" if sube else None,
                delta_color="inverse",
                help=f"Valor del contrato hoy en SECOP II, con las adiciones. Cifra completa: {pesos(va.get('valor_actual'))}.")
    dias = va.get("dias_prorroga") or 0
    k[3].metric("Plazo", f"{num(va.get('plazo_inicial_dias'))} días" if not vacio(va.get("plazo_inicial_dias")) else "—",
                delta=f"+{num(dias)} días" + (f" (+{pct(va['pct_plazo'])})" if not vacio(va.get("pct_plazo")) else "")
                if dias else None, delta_color="inverse",
                help="Plazo pactado al firmar y, debajo, los días agregados después por prórrogas. "
                     "«—» = SECOP II no registra el plazo de este contrato.")

    if sube:
        grafico_tope(va, tipo)
    tope = va.get("tope") or {}
    leyes = [tope.get("texto")] if tope.get("texto") else []
    if dias:
        leyes.append("Plazo: la ley no fija un porcentaje máximo de prórroga; debe pactarse antes del vencimiento, estar "
                     "justificada y no cambiar el objeto.")
    if leyes and (sube or dias):
        st.caption(" ".join(leyes))

    st.markdown("**Por qué este riesgo**")
    if c:
        motivos = [m for m in (c.get("motivo_1"), c.get("motivo_2"), c.get("motivo_3")) if m]
        for m in motivos:
            st.markdown(f"- {m}")
    else:
        a, b = st.columns(2)
        a.markdown("Sube el riesgo")
        for m in vivo.get("motivos_sube", []):
            a.markdown(f"- {m}")
        b.markdown("Baja el riesgo")
        for m in vivo.get("motivos_baja", []):
            b.markdown(f"- {m}")
    nombres = {x["variable"]: x["nombre"] for x in get("/importancia")}
    grafico_por_que((db or {}).get("contribuciones") or (vivo or {}).get("contribuciones"), variables, nombres)
    if variables:
        simulador(variables, clave)


# ---------------------------------------------------------------------- mapa
REGIONES = ["Andina", "Caribe", "Pacífica", "Orinoquía", "Amazonía", "Insular"]


@st.cache_data
def geojson_departamentos():
    """Límites departamentales (DANE). Fuente y tratamiento en el propio archivo (campo "fuente")."""
    return json.loads((Path(__file__).parent / "datos" / "colombia_departamentos.geojson").read_text(encoding="utf-8"))


def encuadre(features, ancho_px=680, alto_px=620):
    """Centro y zoom del mapa que encuadran los departamentos (Mercator: en el zoom z el mundo mide 256·2^z px)."""
    xs, ys = [], []

    def recorrer(c):
        if isinstance(c[0], (int, float)):
            xs.append(c[0]); ys.append(c[1])
        else:
            for x in c:
                recorrer(x)
    for ft in features:
        recorrer(ft["geometry"]["coordinates"])
    merc = lambda lat: math.log(math.tan(math.pi / 4 + math.radians(lat) / 2))  # noqa: E731
    z_lon = math.log2(ancho_px * 360 / (256 * max(max(xs) - min(xs), 0.3)))
    z_lat = math.log2(alto_px * 2 * math.pi / (256 * max(merc(max(ys)) - merc(min(ys)), 0.005)))
    lat_c = math.degrees(2 * math.atan(math.exp((merc(max(ys)) + merc(min(ys))) / 2)) - math.pi / 2)
    return {"lon": (max(xs) + min(xs)) / 2, "lat": lat_c}, min(z_lon, z_lat) - 0.6


# Mapa: colores en 5 clases (no continuos) para que ningún departamento quede casi blanco. Validados con el validador
# de paletas (paso más claro ≥ 2:1 contra el fondo; clases vecinas distinguibles con y sin daltonismo, ΔE ≥ 15).
# Borde gris delgado: cada departamento se ve aunque caiga en «cerca del promedio».
#   conteos -> 5 naranjas (más = más oscuro); tasas -> frente al promedio nacional: azul debajo, gris cerca, naranja encima.
CLASES_CONTEO = ["#eb9a63", "#dc7340", "#c0531f", "#953812", "#66220a"]
CLASES_TASA = ["#184f95", "#5598e7", "#cfcdc4", "#e0703c", "#953812"]
# Fondo: mapa gris claro de Esri (sin clave; uso no comercial con atribución). Debajo de los colores va la base (costa,
# países vecinos) y encima las ciudades, para que se lean sobre el color. Los mapas de CARTO que trae Plotly ya piden clave.
ESRI = "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_{}/MapServer/tile/{{z}}/{{y}}/{{x}}"
FONDO_MAPA = [dict(below="traces", sourcetype="raster", source=[ESRI.format("Base")],
                   sourceattribution="Mapa base: Esri, HERE, Garmin, © colaboradores de OpenStreetMap"),
              dict(sourcetype="raster", source=[ESRI.format("Reference")])]


def mapa_departamentos(d, col, es_tasa, peso, titulo_metrica, alto=620, ancho=680):
    """Mapa de Colombia por departamento (fondo con países vecinos, ciudades y costa; botones + y − para acercar).
    d: filas de /territorio con columna 'region'. Streamlit 1.40 no entrega el clic sobre mapas (verificado), así que la
    profundización se hace desde la tabla de abajo."""
    gj = geojson_departamentos()
    d = d[d["region"].notna()].copy()
    v = pd.to_numeric(d[col], errors="coerce").fillna(0)
    if es_tasa:
        ref = ponderado(d.assign(_v=v), "_v", peso)
        ref = float(v.mean()) if ref is None else ref
        dif = 100 * (v - ref)
        cortes = [-np.inf, -5, -2, 2, 5, np.inf]
        clase = pd.cut(dif, cortes, labels=False, right=False).astype(int)
        etiquetas = ["5 o más puntos debajo", "2 a 5 puntos debajo", f"Cerca del promedio ({pct(ref)})",
                     "2 a 5 puntos encima", "5 o más puntos encima"]
        colores, leyenda = CLASES_TASA, "Frente al promedio<br>nacional"
    else:
        # Cortes por quintiles: con conteos muy desiguales (Bogotá, Antioquia) una escala continua deja el resto pálido.
        bordes = np.unique(np.quantile(v, [0, 0.2, 0.4, 0.6, 0.8, 1]).round())
        if len(bordes) < 2:
            bordes = np.array([v.min(), v.max() + 1])
        clase = np.clip(np.searchsorted(bordes[1:-1], v.values, side="left"), 0, len(bordes) - 2)
        desde = [bordes[i] + (i > 0) for i in range(len(bordes) - 1)]
        etiquetas = [num(a) if a >= b else f"{num(a)} a {num(b)}" for a, b in zip(desde, bordes[1:])]
        colores = CLASES_CONTEO[-len(etiquetas):] if len(etiquetas) < 5 else CLASES_CONTEO
        leyenda = titulo_metrica
    n = len(etiquetas)
    escala = [x for i, c in enumerate(colores[:n]) for x in ([i / n, c], [(i + 1) / n, c])]
    fig = go.Figure(go.Choroplethmapbox(
        geojson=gj, locations=d["departamento"], z=np.asarray(clase), zmin=-0.5, zmax=n - 0.5, colorscale=escala,
        marker_opacity=0.9, marker_line_color="#7d7b74", marker_line_width=0.7,
        colorbar=dict(title=dict(text=leyenda, font=dict(size=12)), tickvals=list(range(n)), ticktext=etiquetas,
                      len=0.75, thickness=16, x=0.99, xanchor="right", bgcolor="rgba(255,255,255,0.85)"),
        customdata=d[["region", "contratos", "alertas_vigentes", "excede_tope", "riesgo_medio", "tasa_observada"]]
        .fillna(0).values,
        hovertemplate="<b>%{location}</b> · región %{customdata[0]}<br>Contratos: %{customdata[1]:,.0f}"
                      "<br>Alertas abiertas: %{customdata[2]:,.0f}<br>Sobre tope legal: %{customdata[3]:,.0f}"
                      "<br>Riesgo medio al firmar: %{customdata[4]:.0%}<br>Se desviaron (terminados): "
                      "%{customdata[5]:.0%}<extra></extra>"))
    mayor = d.assign(_v=v).sort_values("_v", ascending=False).iloc[0]
    centro, zoom = encuadre(gj["features"], ancho_px=ancho, alto_px=alto - 46)
    fig.update_layout(title=f"Más alto en {titulo_metrica.lower()}: {mayor['departamento']} "
                            f"({pct(mayor['_v']) + ', ' + num(mayor[peso]) + ' ' + peso if es_tasa else num(mayor['_v'])})",
                      height=alto, margin=dict(l=0, r=0, t=46, b=0), mapbox_style="white-bg",
                      mapbox_layers=FONDO_MAPA, mapbox_center=centro, mapbox_zoom=zoom)
    grafico(fig)


def dona(partes, titulo, centro, alto=300):
    """Dona para una parte de un todo (2 a 4 partes). partes = [(nombre, cantidad, color, color_del_texto)]."""
    partes = [x for x in partes if x[1] > 0]
    fig = go.Figure(go.Pie(
        labels=[x[0] for x in partes], values=[x[1] for x in partes], hole=0.62, sort=False, direction="clockwise",
        marker=dict(colors=[x[2] for x in partes], line=dict(color="white", width=2)),
        textinfo="percent", texttemplate="%{percent:.0%}", insidetextfont=dict(color=[x[3] for x in partes], size=13),
        hovertemplate="%{label}: %{value:,.0f} contratos (%{percent:.0%})<extra></extra>"))
    fig.update_layout(title=titulo, height=alto, margin=dict(t=56, b=10, l=10, r=10),
                      legend=dict(orientation="v", y=0.5, x=1.02, yanchor="middle"),
                      annotations=[dict(text=centro, showarrow=False, font=dict(size=15, color=TINTA))])
    return fig


def ponderado(d, v, w):
    w_ = d[w].fillna(0)
    return (d[v].fillna(0) * w_).sum() / w_.sum() if w_.sum() else None


# ---------------------------------------------------------------------- entidades (Priorizar: pestaña y departamento)
def explorar_entidades(e, clave, anio, tipo, elegir_estado):
    """Tabla de entidades; al elegir una, sus contratos de mayor a menor riesgo; al elegir un contrato, su ficha."""
    e = e.copy()
    e["riesgo_medio_pct"] = 100 * pd.to_numeric(e["riesgo_medio"], errors="coerce")
    e["tasa_pct"] = 100 * pd.to_numeric(e["tasa_observada"], errors="coerce")
    cfg_e = {"nombre_entidad": st.column_config.TextColumn("Entidad", width="large"),
             "departamento": st.column_config.TextColumn("Departamento"),
             "alertas_abiertas": st.column_config.NumberColumn("Alertas abiertas", format="%d", help=AYUDA_ALERTAS),
             "contratos_top10": st.column_config.NumberColumn(
                 "En el 10 % más riesgoso de su año", format="%d",
                 help="Contratos de la entidad que quedaron entre el 10 % de mayor riesgo de los firmados ese año."),
             "contratos": st.column_config.NumberColumn("Contratos", format="%d", help="Con estos filtros."),
             "riesgo_medio_pct": st.column_config.ProgressColumn("Riesgo medio al firmar", format="%.0f %%", min_value=0,
                                                                  max_value=100, help="Promedio del riesgo de sus contratos."),
             "tasa_pct": st.column_config.ProgressColumn("Se desviaron (terminados)", format="%.0f %%", min_value=0,
                                                         max_value=100, help="De sus contratos ya terminados, qué parte "
                                                                             "tuvo adición en valor o prórroga."),
             "ya_desviados": st.column_config.NumberColumn("Ya desviados", format="%d"),
             "excede_tope": st.column_config.NumberColumn("Sobre tope legal", format="%d", help=AYUDA_TOPE),
             "nit_entidad": st.column_config.TextColumn("NIT")}
    todo = st.toggle("Ver todas las columnas", key=f"todo_{clave}")
    cols = (["nombre_entidad", "departamento", "nit_entidad", "contratos", "alertas_abiertas", "contratos_top10",
             "ya_desviados", "excede_tope", "riesgo_medio_pct", "tasa_pct"] if todo else
            ["nombre_entidad", "alertas_abiertas", "contratos_top10", "riesgo_medio_pct", "tasa_pct"])
    cols = [c for c in cols if c in e]
    ev = st.dataframe(e[cols], column_config=cfg_e, hide_index=True, use_container_width=True, on_select="rerun",
                      selection_mode="single-row", key=f"tabla_{clave}", height=min(38 + 35 * len(e), 360))
    if todo:
        st.download_button("Descargar (CSV)", e[cols].to_csv(index=False).encode("utf-8"), "entidades.csv", key=f"csv_{clave}")
    if not ev["selection"]["rows"]:
        st.caption("Seleccione una entidad para ver sus contratos.")
        return
    ent = e.iloc[ev["selection"]["rows"][0]]
    st.divider()
    st.subheader(ent["nombre_entidad"])
    est_e = elegir_estado(f"estado_{clave}")
    dfe = pd.DataFrame(get("/ranking", anio=anio, tipo=tipo, nit=ent["nit_entidad"], estado=est_e, limite=300))
    if dfe.empty:
        st.info("Esta entidad no tiene contratos con ese estado.")
        return
    st.caption(f"Sus {num(len(dfe))} contratos con estos filtros, de mayor a menor riesgo")
    sel = tabla_seleccionable(preparar(dfe), f"{clave}_contratos", archivo="contratos_entidad.csv")
    if sel is not None:
        mostrar_ficha(sel["id_contrato"], f"{clave}_ficha")


# ---------------------------------------------------------------------- gráficos reutilizados por la vista técnica
def puntos_modelos(filas, clave_valor, titulo, tasa, eje="Desviados por cada 100 contratos revisados"):
    """Comparación de métodos con el mismo esfuerzo: un punto por método, la tasa del azar como referencia."""
    filas = sorted(filas, key=lambda r: r[clave_valor])
    nombres = [NOMBRES_MODELO.get(r["modelo"], r["modelo"]) for r in filas]
    vals = [r[clave_valor] for r in filas]
    fig = go.Figure()
    for n_, v in zip(nombres, vals):
        fig.add_shape(type="line", x0=0, x1=v, y0=n_, y1=n_, line=dict(color=REJILLA, width=2))
    fig.add_scatter(x=vals, y=nombres, mode="markers+text", text=[pct(v, 1) for v in vals], textposition="middle right",
                    marker=dict(size=14, color=[COLOR_MODELO.get(r["modelo"], GRIS) for r in filas],
                                line=dict(color="white", width=2)),
                    hovertemplate="%{y}: %{x:.1%}<extra></extra>", showlegend=False)
    fig.add_vline(x=tasa, line_dash="dot", line_color=GRIS_OSC, annotation_text=f"al azar: {pct(tasa, 1)}",
                  annotation_position="top", annotation_font_color=TINTA_2)
    fig.update_layout(title=titulo, height=110 + 48 * len(filas), xaxis=dict(range=[0, max(vals) * 1.22], tickformat=".0%",
                                                                            title=eje), yaxis=dict(automargin=True))
    return fig


def pesas(etiquetas, antes, despues, nombre_antes, nombre_despues, titulo, color_antes=GRIS, color_despues=AZUL, n=None):
    """Antes/después por categoría: dos puntos unidos por una línea."""
    fig = go.Figure()
    for e, a, b in zip(etiquetas, antes, despues):
        fig.add_shape(type="line", x0=a, x1=b, y0=e, y1=e, line=dict(color=GRIS_CLARO, width=3))
    extra = [] if n is None else [f"{num(x)} contratos" for x in n]
    fig.add_scatter(x=antes, y=etiquetas, mode="markers", name=nombre_antes, marker=dict(color=color_antes, size=13),
                    customdata=extra or None,
                    hovertemplate="%{y}: %{x:.1%}" + ("<br>%{customdata}" if extra else "") + f"<extra>{nombre_antes}</extra>")
    fig.add_scatter(x=despues, y=etiquetas, mode="markers+text", name=nombre_despues, marker=dict(color=color_despues, size=13),
                    text=[pct(v) for v in despues], textposition="middle right",
                    hovertemplate=f"%{{y}}: %{{x:.1%}}<extra>{nombre_despues}</extra>")
    tope = max(max(antes), max(despues))
    fig.update_layout(title=titulo, height=150 + 44 * len(etiquetas), xaxis=dict(tickformat=".0%", range=[0, min(1.12, tope * 1.2)]),
                      yaxis=dict(automargin=True), legend=dict(y=-0.25))
    return fig


def frase_segmento(dimension, segmento):
    """«Menos de $ 20 millones» -> «contratos de menos de $ 20 millones», para que el título se lea como frase."""
    seg = segmento[0].lower() + segmento[1:]
    if dimension == "Tamaño del contrato":
        return "contratos sin precio base" if segmento == "Sin precio base" else f"contratos de {seg}"
    if dimension == "Historial de la entidad":
        return f"entidades {seg}" if seg.startswith("sin") else f"entidades con {seg}"
    return seg


def cuadricula(valor_izq, valor_der, nombre_izq, nombre_der, titulo):
    """Dos cuadrículas de 100: cuántos de cada 100 revisados resultan desviados."""
    fig = go.Figure()
    for j, (v, nombre, color) in enumerate(((valor_izq, nombre_izq, GRIS), (valor_der, nombre_der, AZUL))):
        k = int(round(100 * v))
        xs = [j * 12 + (i % 10) for i in range(100)]
        ys = [9 - (i // 10) for i in range(100)]
        fig.add_scatter(x=xs, y=ys, mode="markers", showlegend=False,
                        marker=dict(symbol="square", size=17, color=[color if i < k else VACIO for i in range(100)]),
                        hovertemplate=f"{nombre}: {k} de cada 100 revisados se desviaron<extra></extra>")
        fig.add_annotation(x=j * 12 + 4.5, y=11.1, text=f"<b>{k} de 100</b> · {nombre}", showarrow=False,
                           font=dict(size=14, color=TINTA))
    fig.update_layout(title=titulo, height=380, margin=dict(t=70, l=10, r=10, b=10),
                      xaxis=dict(visible=False, range=[-1, 22]), yaxis=dict(visible=False, range=[-1, 12], scaleanchor="x"))
    return fig


# ====================================================================== barra lateral
AUDITOR = ["Inicio", "Contratos nuevos", "Consultar un contrato", "Priorizar auditorías"]
TECNICO = ["Modelo: entrenamiento y prueba", "Modelo: en uso", "Modelo: impacto para el auditor", "Modelo: casos aplicados",
           "Modelo: costo-beneficio", "Datos y arquitectura"]
if "vista_tecnica" not in st.session_state:
    st.session_state["vista_tecnica"] = st.query_params.get("vista") == "tecnica"
st.sidebar.title("Señal Temprana")
st.sidebar.caption("Riesgo de adición en valor o prórroga de contratos de SECOP II, estimado el día de la firma")
OPCIONES = AUDITOR + (TECNICO if st.session_state["vista_tecnica"] else [])
if st.session_state.get("pagina") not in OPCIONES:
    st.session_state["pagina"] = "Inicio"
pagina = st.sidebar.radio("Sección", OPCIONES, key="pagina", label_visibility="collapsed")

fr = get("/frescura")
pub = fr.get("secop_publicado") or {}
seg_ = (fr.get("ultimo_seguimiento") or {}).get("ejecutada") or (fr.get("ultima_actualizacion") or {}).get("ejecutada")
st.sidebar.divider()
st.sidebar.markdown(
    f"**Datos**  \nSECOP II publicado: {fecha_hora(pub.get('contratos'))}  \n"
    f"Firma más reciente: {fecha(fr.get('ultima_firma'))}  \nÚltima revisión del sistema: {fecha_hora(seg_)}",
    help="datos.gov.co republica SECOP II una vez al día, con uno o dos días de retraso frente a la firma: un contrato "
         "firmado hoy aparece cuando la entidad lo registra y el portal se republica. El sistema revisa dos veces al "
         "día (6:00 y 16:00, hora de Colombia), puntúa los contratos nuevos y actualiza adiciones y prórrogas.")
try:
    if (pd.Timestamp.now(tz="UTC") - pd.Timestamp(seg_).tz_convert("UTC")).total_seconds() > 30 * 3600:
        st.sidebar.error("La revisión automática no ha corrido en más de 30 horas: los datos pueden estar atrasados.")
except (TypeError, ValueError):
    pass

m = get("/metricas")
modelos = {r["modelo"]: r for r in m["prueba_2024"]}
gbm, azar = modelos["LightGBM"], modelos["Azar"]
vo = (m.get("operativo") or {}).get("validacion") or {}
_op = {r["modelo"]: r for r in vo.get("tabla", [])}.get("LightGBM operativo (2021-2023)")
TASA_HABITUAL = _op["tasa_base"] if _op else gbm["tasa_base"]

with st.sidebar.expander("Glosario"):
    st.markdown(f"""
**Riesgo al firmar.** {AYUDA_RIESGO}

**Nivel.** {AYUDA_NIVEL.format(habitual=pct(TASA_HABITUAL))}

**Desviación.** El contrato tuvo al menos una adición en valor o una prórroga registrada en SECOP II.

**Alerta abierta.** {AYUDA_ALERTAS}

**Tope legal.** Las adiciones no pueden superar el 50 % del valor inicial, medido en salarios mínimos (Ley 80 de
1993, art. 40). Excepciones: interventoría prorrogada con el contrato vigilado (Ley 1474, art. 85), mayores
cantidades de obra a precios unitarios (concepto C-017 de 2025) y régimen especial (no se rige por la Ley 80). La ley
no fija un tope de plazo para las prórrogas.

**Por qué del riesgo.** Las características que más empujan el riesgo de cada contrato (valores SHAP).
Muestran lo que el modelo asocia, no causas, y no prueban ninguna irregularidad.
""")
with st.sidebar.expander("Equipo técnico"):
    st.toggle("Mostrar las páginas del modelo", key="vista_tecnica",
              help="Desempeño, costo-beneficio y variables del modelo. También se abre con ?vista=tecnica en la dirección.")

f_ = get("/filtros")

# ====================================================================== páginas del AUDITOR
if pagina == "Inicio":
    # Cuatro pasos en orden: el problema -> ¿el modelo ayuda? -> ¿dónde mirar hoy? -> qué hacer. Cada título dice el
    # hallazgo con la cifra calculada; el detalle de cada paso está en su página.
    st.title("Señal Temprana")
    im = get_opcional("/impacto")

    st.subheader("1. El problema")
    filas_a = []
    for a_ in [x for x in f_["anio_firma"] if x <= 2025]:
        t_ = pd.DataFrame(get("/territorio", anio=a_))
        if not t_.empty and t_["terminados"].fillna(0).sum() > 0:
            filas_a.append({"anio": a_, "tasa": ponderado(t_, "tasa_observada", "terminados"),
                            "terminados": int(t_["terminados"].fillna(0).sum())})
    fa = pd.DataFrame(filas_a)
    a, b = st.columns([2.2, 1])
    if not fa.empty:
        antes = fa[fa.anio <= 2024]
        tasa_antes = ponderado(antes, "tasa", "terminados")
        ult = fa.iloc[-1]
        fig = go.Figure(go.Bar(x=fa["anio"].astype(str), y=fa["tasa"], marker_color=[GRIS] * (len(fa) - 1) + [NARANJAS[2]],
                               text=[pct(v) for v in fa["tasa"]], textposition="outside", customdata=fa["terminados"],
                               hovertemplate="Firmados en %{x}: %{y:.1%} de %{customdata:,} terminados<extra></extra>"))
        fig.update_layout(title=f"{pct(tasa_antes)} de los contratos terminados de 2021–2024 tuvo adición o prórroga; "
                                f"en {int(ult['anio'])}, {pct(ult['tasa'])}", height=330, showlegend=False,
                          xaxis=dict(title="Año de firma", type="category"),
                          yaxis=dict(tickformat=".0%", range=[0, fa["tasa"].max() * 1.25],
                                                                 title="Terminaron con adición o prórroga"))
        if tasa_antes is not None and len(fa) > 1:
            fig.add_hline(y=tasa_antes, line_dash="dot", line_color=GRIS, annotation_text="Promedio 2021–2024",
                          annotation_position="bottom left", annotation=dict(font_color=TINTA, bgcolor="white"))
        with a:
            grafico(fig, ancho=60)
    if im:
        t24 = im["prueba_2024"]["totales"]
        b.metric("Pesos adicionados (contratos de 2024)", f"$ {num(t24['pesos'] / 1e9)} mil M",
                 help="Suma de lo que creció el valor de los contratos de 2024 con adición en valor medible (valor hoy en "
                      "SECOP II menos el valor inicial). M = millones de pesos.")
        b.metric("Días de prórroga (contratos de 2024)", num(t24["dias"]),
                 help="Suma de los días agregados al plazo por prórrogas en los contratos de 2024 ya terminados.")
        b.metric("Contratos desviados (2024)", num(t24["desviados"]),
                 help="Contratos de 2024 ya terminados con al menos una adición en valor o una prórroga.")
    como_se_calcula("Contratos de obra, interventoría, consultoría, suministros y compraventa de SECOP II ya terminados "
                    "(fin pactado al menos 90 días antes del corte). La subida de 2025 no es un efecto de mezcla: con "
                    "la misma regla un año antes, todos los plazos suben, sobre todo por prórrogas (página técnica "
                    "«Modelo: en uso»).")

    st.subheader("2. ¿El modelo ayuda?")
    a, b = st.columns([2.2, 1])
    with a:
        grafico(cuadricula(gbm["tasa_base"], gbm["precision_top10"], "revisando al azar", "revisando con el modelo",
                           f"Revisando 1 de cada 10 contratos de 2024 con el modelo se encuentran "
                           f"{round(100 * gbm['precision_top10'])} desviados por cada 100; al azar, "
                           f"{round(100 * gbm['tasa_base'])}"), ancho=60)
    if im:
        c10 = next(c for c in im["prueba_2024"]["capacidades"] if abs(c["capacidad"] - 0.10) < 1e-9)
        b.metric("Pesos adicionados cubiertos", pct(c10["cobertura_modelo"]["pesos"]),
                 help="Parte de todos los pesos adicionados de 2024 que está en el 10 % de contratos de mayor riesgo. "
                      "Al azar sería el 10 %.")
        b.metric("Desviados encontrados", f"{num(c10['modelo']['desviados'])} de {num(c10['revisiones'])}",
                 delta=f"+{num(c10['modelo']['desviados'] - c10['azar']['desviados'])} frente al azar",
                 help="Revisando el 10 % de mayor riesgo de 2024 (contratos que el modelo nunca vio al entrenar).")
    como_se_calcula("Modelo de evaluación: aprendió con contratos de 2021–2022, se ajustó con 2023 y se midió una sola "
                    "vez con 2024. El detalle está en las páginas técnicas «Entrenamiento y prueba» e «Impacto».")

    st.subheader("3. ¿Dónde mirar hoy?")
    tt = pd.DataFrame(get("/territorio"))
    if not tt.empty:
        total_al = int(tt["alertas_vigentes"].fillna(0).sum())
        top = tt[tt.departamento != "No Definido"].sort_values("alertas_vigentes", ascending=False).head(8)[::-1]
        region_de = {ft["id"]: ft["properties"]["region"] for ft in geojson_departamentos()["features"]}
        a, b = st.columns([1.5, 1])
        with a:
            mapa_departamentos(tt.assign(region=tt["departamento"].map(region_de)), "alertas_vigentes", False, None,
                               "Alertas abiertas", alto=560, ancho=430)
        fig = go.Figure(go.Bar(x=top["alertas_vigentes"], y=top["departamento"], orientation="h", marker_color=NARANJAS[2],
                               text=[num(v) for v in top["alertas_vigentes"]], textposition="outside",
                               hovertemplate="%{y}: %{x:,} alertas abiertas<extra></extra>"))
        fig.update_layout(title=f"Hay {num(total_al)} alertas abiertas; {pct(top['alertas_vigentes'].sum() / max(total_al, 1))} "
                                f"están en estos {len(top)} departamentos", height=540, showlegend=False,
                          xaxis=dict(title="Alertas abiertas", range=[0, top["alertas_vigentes"].max() * 1.25]),
                          yaxis=dict(automargin=True))
        with b:
            grafico(fig, ancho=34)
        como_se_calcula(AYUDA_ALERTAS + " Mapa: pase el cursor por un departamento para ver sus cifras y los botones "
                        "+ y − (arriba a la derecha del mapa) para acercar. Para ver sus entidades y contratos, vaya a «Priorizar auditorías» → "
                        "Departamentos.")

    st.subheader("4. Qué hacer")
    a, b, c = st.columns(3)
    for col_, destino, texto in ((a, "Contratos nuevos", "Revisar lo que acaba de llegar"),
                                 (b, "Priorizar auditorías", "Planear por entidad o departamento"),
                                 (c, "Consultar un contrato", "Consultar un contrato puntual")):
        col_.button(texto, use_container_width=True, key=f"ir_{destino}",
                    on_click=lambda d=destino: st.session_state.update(pagina=d))

elif pagina == "Contratos nuevos":
    st.title("Contratos nuevos")
    c = st.columns([1.4, 1, 1, 1.2])
    dias = c[0].radio("Llegados en", [1, 7, 30], index=1, horizontal=True, format_func=lambda d: "el último día" if d == 1
                      else f"{d} días", help="Ventana contada desde el último día con contratos nuevos.")
    tipo = c[1].selectbox("Tipo", ["Todos"] + f_["tipo_de_contrato"])
    dep = c[2].selectbox("Departamento", ["Todos"] + f_["departamento"])
    est = c[3].selectbox("Estado", ["Todos", "Sin adición ni prórroga", "Ya desviados"])
    b = get("/bandeja", dias=dias, tipo=tipo, departamento=dep, estado={"Sin adición ni prórroga": "alerta",
                                                                       "Ya desviados": "desviado"}.get(est), limite=3000)
    rs, df = b["resumen"], pd.DataFrame(b["contratos"])
    if df.empty:
        st.info("No llegaron contratos con esos filtros en esa ventana.")
        st.stop()
    df = preparar(df)
    st.caption(f"Llegaron entre el {fecha(rs['desde'])} y el {fecha(rs['hasta'])} · de mayor a menor riesgo")
    cuenta = df["nivel"].value_counts()
    n_alto, n_desv = int(cuenta.get("Alto", 0)), int(df["ya_desviado"].sum())
    c_dona, c_cifras = st.columns([1.4, 1])
    with c_dona:
        grafico(dona([("Alto", int(cuenta.get("Alto", 0)), NARANJAS[2], "white"),
                      ("Medio", int(cuenta.get("Medio", 0)), NARANJAS[1], TINTA),
                      ("Bajo", int(cuenta.get("Bajo", 0)), NARANJAS[0], TINTA)],
                     f"{num(n_alto)} de {num(len(df))} contratos nuevos tienen riesgo alto",
                     f"<b>{num(len(df))}</b><br>contratos"), ancho=48)
    c_cifras.metric("Riesgo alto", num(n_alto), help=AYUDA_NIVEL.format(habitual=pct(TASA_HABITUAL)))
    c_cifras.metric("Ya registran adición o prórroga", num(n_desv),
                    help="Llegaron hace poco y SECOP II ya muestra una adición en valor o una prórroga.")
    sel = tabla_seleccionable(df, "nuevos", archivo="contratos_nuevos.csv")
    st.divider()
    if sel is None:
        st.caption("Seleccione una fila para ver la ficha del contrato.")
    else:
        mostrar_ficha(sel["id_contrato"], "nuevos")

elif pagina == "Consultar un contrato":
    st.title("Consultar un contrato")
    ref = st.text_input("ID del contrato o enlace del proceso en SECOP II",
                        placeholder="CO1.PCCNTR.10185638   o   https://community.secop.gov.co/...noticeUID=CO1.NTC...",
                        help="Se busca en SECOP II en este momento. Si el enlace es de un proceso con varios contratos, "
                             "se muestran todos (hasta 10).")
    if st.button("Consultar", type="primary") and ref:
        st.session_state["consulta_ref"] = ref.strip()
    ref_ok = st.session_state.get("consulta_ref")
    if ref_ok:
        with st.spinner("Consultando SECOP II en vivo…"):
            try:
                cod, data = consultar_vivo(ref_ok)
            except requests.RequestException as e:
                cod, data = 0, {"detail": f"No pude conectar con la API: {e}"}
        if cod != 200:
            st.warning(data.get("detail", "No se pudo consultar."))
        else:
            for i, r in enumerate(data["resultados"]):
                st.divider()
                if r.get("fuera_de_alcance"):
                    st.subheader(r["ficha"]["id_contrato"])
                    st.warning(r["mensaje"])
                    continue
                mostrar_ficha(r["ficha"]["id_contrato"], f"c{i}", vivo=r)

elif pagina == "Priorizar auditorías":
    st.title("Priorizar auditorías")
    # Los filtros de arriba cambian TODO lo de la página (cifras, pestañas y mapa). El estado solo filtra listas de
    # contratos, por eso va junto a cada lista y no arriba (antes las cifras no cambiaban con él y confundía).
    c = st.columns(3)
    anio = c[0].selectbox("Año de firma", ["Todos"] + f_["anio_firma"])
    tipo = c[1].selectbox("Tipo", ["Todos"] + f_["tipo_de_contrato"])
    dep = c[2].selectbox("Departamento", ["Todos"] + f_["departamento"])
    ESTADOS = {"En ejecución, sin desviación": "abierto", "Ya desviados": "desviado", "Sobre el tope legal": "tope",
               "Todos": None}

    def elegir_estado(clave):
        return ESTADOS[st.radio("Mostrar", list(ESTADOS), horizontal=True, key=clave, help=AYUDA_ALERTAS)]
    terr = pd.DataFrame(get("/territorio", anio=anio, tipo=tipo))
    dsel = terr if dep == "Todos" else terr[terr["departamento"] == dep]
    n_con, n_desv = int(dsel["contratos"].sum()), int(dsel["ya_desviados"].sum())
    vig = dsel["vigentes"].fillna(0)
    n_vig_sin = int(round((vig * (1 - dsel["vigentes_ya_desviados"].fillna(0))).sum()))
    c_dona, c_cifras = st.columns([1.4, 1])
    with c_dona:
        grafico(dona([("Ya desviados", n_desv, AZUL, "white"),
                      ("En ejecución, sin desviación", n_vig_sin, GRIS, TINTA),
                      ("Terminados sin desviación", max(n_con - n_desv - n_vig_sin, 0), GRIS_CLARO, TINTA)],
                     f"{pct(n_desv / max(n_con, 1))} de los contratos ya registra adición o prórroga",
                     f"<b>{num(n_con)}</b><br>contratos"), ancho=48)
    k1, k2 = c_cifras.columns(2)
    k1.metric("Contratos", num(n_con), help="Contratos del alcance con estos filtros.")
    k2.metric("Ya desviados", num(n_desv), help="Tienen al menos una adición en valor o prórroga.")
    k1.metric("Alertas abiertas", num(dsel["alertas_vigentes"].sum()), help=AYUDA_ALERTAS)
    k2.metric("Sobre tope legal", num(dsel["excede_tope"].sum()), help=AYUDA_TOPE)
    t_con, t_ent, t_dep = st.tabs(["Contratos", "Entidades", "Departamentos"])

    with t_con:
        est = elegir_estado("estado_ranking")
        df = pd.DataFrame(get("/ranking", anio=anio, tipo=tipo, departamento=dep, estado=est, limite=500))
        if df.empty:
            st.info("Sin contratos con esos filtros.")
        else:
            st.caption(f"Los {num(len(df))} de mayor riesgo con estos filtros")
            sel = tabla_seleccionable(preparar(df), "ranking", archivo="priorizacion.csv")
            if sel is not None:
                st.divider()
                mostrar_ficha(sel["id_contrato"], "ranking")
            else:
                st.caption("Seleccione una fila para ver la ficha del contrato.")

    with t_ent:
        minc = st.slider("Mínimo de contratos de la entidad", 5, 200, 10, step=5,
                         help="Entidades con pocos contratos dan porcentajes inestables (1 de 2 = 50 %).")
        e = pd.DataFrame(get("/entidades", anio=anio, tipo=tipo, departamento=dep, min_contratos=minc, limite=300))
        if e.empty:
            st.info(f"Sin entidades con al menos {minc} contratos con esos filtros.")
        else:
            top = e.sort_values("alertas_abiertas", ascending=False).head(15)
            top = top[top["alertas_abiertas"] > 0][::-1]
            if len(top):
                total = e["alertas_abiertas"].sum()
                fig = go.Figure(go.Bar(x=top["alertas_abiertas"], y=top["nombre_entidad"].str.slice(0, 60), orientation="h",
                                       marker_color=NARANJAS[2], text=[num(v) for v in top["alertas_abiertas"]],
                                       textposition="outside", customdata=top[["contratos", "departamento"]],
                                       hovertemplate="%{y}<br>%{x} alertas abiertas de %{customdata[0]} contratos"
                                                     "<br>%{customdata[1]}<extra></extra>"))
                fig.update_layout(title=f"{len(top)} entidades concentran {pct(top['alertas_abiertas'].sum() / total)} de las "
                                        f"alertas abiertas", height=120 + 30 * len(top), showlegend=False,
                                  xaxis=dict(title="Alertas abiertas", range=[0, top["alertas_abiertas"].max() * 1.18]),
                                  yaxis=dict(automargin=True))
                grafico(fig)
            explorar_entidades(e, "ent", anio, tipo, elegir_estado)

    with t_dep:
        METRICAS = {"Alertas abiertas": ("alertas_vigentes", False, None),
                    "Sobre tope legal": ("excede_tope", False, None),
                    "Riesgo medio al firmar": ("riesgo_medio", True, "contratos"),
                    "Se desviaron (terminados)": ("tasa_observada", True, "terminados")}
        met = st.radio("Colorear por", list(METRICAS), horizontal=True)
        col, es_tasa, peso = METRICAS[met]
        region_de = {ft["id"]: ft["properties"]["region"] for ft in geojson_departamentos()["features"]}
        d = terr.copy()
        d["region"] = d["departamento"].map(region_de)
        if d["region"].notna().sum() == 0:
            st.info("Sin datos para esa selección.")
        else:
            mapa_departamentos(d, col, es_tasa, peso, met, ancho=900)
            como_se_calcula("Cada departamento agrupa los contratos por la columna «departamento» de SECOP II, con los "
                            "filtros de año y tipo. Conteos: 5 grupos con igual número de departamentos (quintiles). "
                            "Porcentajes: diferencia con el promedio nacional ponderado por contratos. «Riesgo medio» "
                            "es el promedio del riesgo al firmar; «Se desviaron» es la parte de los contratos ya "
                            "terminados (fin pactado al menos 90 días antes del corte) con adición o prórroga. Un "
                            "departamento con pocos contratos da cifras inestables: revise la columna «Contratos». Los "
                            "contratos con departamento «No Definido» no aparecen en el mapa. Botones + y − (arriba a la derecha "
                            "del mapa): acercar.")
            d["riesgo_medio_pct"] = 100 * pd.to_numeric(d["riesgo_medio"], errors="coerce")
            d["tasa_pct"] = 100 * pd.to_numeric(d["tasa_observada"], errors="coerce")
            cfg_d = {"departamento": "Departamento", "region": "Región",
                     "contratos": st.column_config.NumberColumn("Contratos", format="%d"),
                     "alertas_vigentes": st.column_config.NumberColumn("Alertas abiertas", format="%d", help=AYUDA_ALERTAS),
                     "excede_tope": st.column_config.NumberColumn("Sobre tope legal", format="%d", help=AYUDA_TOPE),
                     "riesgo_medio_pct": st.column_config.ProgressColumn("Riesgo medio al firmar", format="%.0f %%",
                                                                          min_value=0, max_value=100),
                     "tasa_pct": st.column_config.ProgressColumn("Se desviaron (terminados)", format="%.0f %%",
                                                                 min_value=0, max_value=100)}
            todo = st.toggle("Ver todas las columnas", key="todo_dep")
            visible = {"riesgo_medio": "riesgo_medio_pct", "tasa_observada": "tasa_pct"}.get(col, col)
            cols = (["departamento", "region", "contratos", "alertas_vigentes", "excede_tope", "riesgo_medio_pct", "tasa_pct"]
                    if todo else ["departamento", "contratos", visible])
            dord = d.sort_values(col, ascending=False).reset_index(drop=True)
            ev = st.dataframe(dord[cols], column_config=cfg_d, hide_index=True, use_container_width=True, height=360,
                              on_select="rerun", selection_mode="single-row", key="tabla_dep")
            if todo:
                st.download_button("Descargar (CSV)", d[cols].to_csv(index=False).encode("utf-8"), "departamentos.csv")
            # Profundización: departamento -> sus entidades -> sus contratos -> ficha.
            if ev["selection"]["rows"]:
                depto = dord.iloc[ev["selection"]["rows"][0]]["departamento"]
                st.divider()
                st.subheader(f"Entidades de {depto}")
                ed = pd.DataFrame(get("/entidades", anio=anio, tipo=tipo, departamento=depto, min_contratos=5, limite=300))
                if ed.empty:
                    st.info("Sin entidades con al menos 5 contratos en ese departamento con estos filtros.")
                else:
                    explorar_entidades(ed, "dep_ent", anio, tipo, elegir_estado)
            else:
                st.caption("Seleccione un departamento en la tabla para ver sus entidades y, en ellas, sus contratos.")

# ====================================================================== páginas del EQUIPO TÉCNICO
elif pagina == "Modelo: entrenamiento y prueba":
    st.title("Entrenamiento y prueba del modelo")
    fl, op = m["filas"], m.get("operativo") or {}
    ETAPAS = {"Entrenar": (GRIS_OSC, "white", "El modelo aprende con estos contratos ya terminados (desenlace conocido)."),
              "Ajustar": (GRIS_CLARO, TINTA, "Se eligen la configuración y el número de árboles (se deja de agregar "
                                             "árboles cuando este año deja de mejorar) y se calibran las probabilidades. "
                                             "No se usa para medir."),
              "Probar": (AZUL, "white", "Se mide una sola vez, al final, con contratos que el modelo nunca vio."),
              "En uso": (NARANJAS[1], TINTA, "Contratos firmados después del corte: su desenlace aún no se conoce. Se "
                                             "puntúan al llegar y se siguen dos veces al día.")}
    filas_t = [("Modelo de evaluación", "Entrenar", 2021, 2023, f"Entrenar 2021–2022 · {num(fl['entrenamiento'])}"),
               ("Modelo de evaluación", "Ajustar", 2023, 2024, f"Ajustar 2023 · {num(fl['validacion'])}"),
               ("Modelo de evaluación", "Probar", 2024, 2025, f"Probar 2024 · {num(fl['prueba'])}")]
    if op:
        filas_t += [("Modelo en uso", "Entrenar", 2021, 2024, f"Entrenar 2021–2023 · {num(op.get('n_entrenamiento'))}"),
                    ("Modelo en uso", "Ajustar", 2024, 2025, "Ajustar 2024"),
                    ("Modelo en uso", "Probar", 2025, 2026.88, f"Probar 2025–2026 · {num(vo.get('n'))}"),
                    ("Modelo en uso", "En uso", 2026.88, 2027.4, "Nuevos")]
    fig = go.Figure()
    for fila, etapa, x0, x1, texto in filas_t:
        color, tinta, ayuda = ETAPAS[etapa]
        fig.add_bar(x=[x1 - x0], base=[x0], y=[fila], orientation="h", name=etapa, showlegend=False,
                    marker=dict(color=color, line=dict(color="white", width=2)), text=[texto], textposition="inside",
                    insidetextanchor="middle", textfont=dict(color=tinta, size=12),
                    hovertemplate=f"<b>{texto}</b><br>{ayuda}<extra></extra>")
    fig.update_layout(barmode="overlay", height=230, title="Cada modelo se mide con contratos posteriores a los que aprendió",
                      uniformtext=dict(minsize=11, mode="hide"),
                      xaxis=dict(range=[2021, 2027.4], tickvals=[2021, 2022, 2023, 2024, 2025, 2026, 2027], tickformat="d",
                                 title="Año de firma de los contratos"), yaxis=dict(autorange="reversed"))
    grafico(fig)
    leyenda = st.columns(4)
    for col_, (etapa, (_, _, ayuda)) in zip(leyenda, ETAPAS.items()):
        col_.markdown(f"**{etapa}**")
        col_.caption(ayuda)

    st.divider()
    grafico(cuadricula(gbm["tasa_base"], gbm["precision_top10"], "revisando al azar", "revisando con el modelo",
                       f"Revisando 1 de cada 10 contratos de 2024, el modelo encuentra {round(100 * gbm['precision_top10'])} "
                       f"desviados por cada 100 revisados; al azar, {round(100 * gbm['tasa_base'])}"))
    k10 = round(fl["prueba"] * 0.1)
    como_se_calcula(f"Se ordenan los {num(fl['prueba'])} contratos de 2024 ya terminados de mayor a menor riesgo y se "
                    f"toman los {num(k10)} de arriba (1 de cada 10, la capacidad supuesta de una oficina de control). "
                    f"De ellos, {num(round(k10 * gbm['precision_top10']))} tuvieron adición o prórroga: "
                    f"{pct(gbm['precision_top10'], 1)}. Revisando al azar se encontraría la tasa del año, "
                    f"{pct(gbm['tasa_base'], 1)}. Fuente: archivo de métricas del entrenamiento, sección prueba_2024.")

    # Sin el punto «Azar»: su valor simulado (20,3 %) difiere por sorteo de la tasa del año (21,2 %) que ya muestra la
    # línea punteada; dos cifras para lo mismo confunden.
    orden = ["Regla: historial de la entidad", "Regla: tipo de contrato", "Regresión logística", "Random Forest", "LightGBM"]
    filas = [modelos[o] for o in orden if o in modelos]
    mejor_otro = max((r for r in filas if r["modelo"] != "LightGBM"), key=lambda r: r["precision_top10"])
    grafico(puntos_modelos(filas, "precision_top10",
                           f"Con el mismo esfuerzo, el modelo encuentra {round(100 * gbm['precision_top10'])} desviados por "
                           f"cada 100; la mejor alternativa ({NOMBRES_MODELO.get(mejor_otro['modelo'], mejor_otro['modelo']).lower()}), "
                           f"{round(100 * mejor_otro['precision_top10'])}", gbm["tasa_base"]))

    ck = m["curva_k"]
    fr_ = ck["fracciones"]
    fig = go.Figure()
    for n_, (color, ancho, guion) in {"Azar": (GRIS_CLARO, 2, "dot"), "Regla: historial de la entidad": (GRIS, 2, None),
                                      "Regresión logística": (GRIS_OSC, 2, None), "Random Forest": (GRIS_OSC, 2, "dash"),
                                      "LightGBM": (AZUL, 4, None)}.items():
        if n_ in ck:
            rec = [p * f / gbm["tasa_base"] for p, f in zip(ck[n_], fr_)]
            fig.add_scatter(x=fr_, y=rec, name=NOMBRES_MODELO.get(n_, n_), mode="lines", line=dict(color=color, width=ancho, dash=guion),
                            hovertemplate="Revisando el %{x:.0%}: se encuentra el %{y:.0%} de los desviados<extra>"
                                          + NOMBRES_MODELO.get(n_, n_) + "</extra>")
    fig.add_vline(x=0.10, line_dash="dot", line_color=GRIS, annotation_text="1 de cada 10", annotation_font_color=TINTA_2)
    fig.update_layout(title=f"Revisando el 10 % de los contratos se encuentra el {pct(gbm['recall_top10'])} de todos los "
                            f"desviados del año; al azar, el 10 %", height=440, hovermode="x unified",
                      xaxis=dict(title="Parte de los contratos revisados (los de mayor riesgo primero)", tickformat=".0%"),
                      yaxis=dict(title="Parte de todos los desviados encontrados", tickformat=".0%"))
    grafico(fig)

    bq = m.get("busqueda")
    if bq and bq.get("lightgbm"):
        fams = [("LightGBM", pd.DataFrame(bq["lightgbm"])), ("Random Forest", pd.DataFrame(bq.get("random_forest", []))),
                ("Regresión logística", pd.DataFrame(bq.get("logistica", [])))]
        fams = [(n_, t_) for n_, t_ in fams if not t_.empty]
        fig = go.Figure()
        mejores = {}
        for n_, t_ in fams:
            etiqueta = f"{n_} ({len(t_)})"
            mejor_i = int(t_["pr_auc_2023"].idxmax())
            mejores[n_] = float(t_.loc[mejor_i, "pr_auc_2023"])
            desc = t_.drop(columns=["pr_auc_2023", "anterior"], errors="ignore").astype(str).apply(
                lambda r: ", ".join(f"{k}={v}" for k, v in r.items()), axis=1)
            fig.add_scatter(x=t_["pr_auc_2023"], y=[etiqueta] * len(t_), mode="markers", showlegend=False,
                            marker=dict(size=11, color=[COLOR_MODELO.get(n_, GRIS) if i == mejor_i else GRIS_CLARO
                                                        for i in t_.index], line=dict(color="white", width=1.5),
                                        opacity=0.9), customdata=desc,
                            hovertemplate="PR-AUC 2023: %{x:.3f}<br>%{customdata}<extra>" + n_ + "</extra>")
        anterior = pd.DataFrame(bq["lightgbm"]).query("anterior == True") if "anterior" in pd.DataFrame(bq["lightgbm"]) else None
        if anterior is not None and len(anterior):
            fig.add_scatter(x=anterior["pr_auc_2023"], y=[f"LightGBM ({len(bq['lightgbm'])})"], mode="markers",
                            name="Configuración anterior", marker=dict(size=16, symbol="circle-open", color=TINTA_2,
                                                                       line=dict(width=2)),
                            hovertemplate="Configuración anterior: %{x:.3f}<extra></extra>")
        otros = [f"de {'Random Forest' if n_ == 'Random Forest' else 'la regresión logística'} ({num(v, 3)})"
                 for n_, v in mejores.items() if n_ != "LightGBM"]
        fig.update_layout(title=f"Se probaron {sum(len(t_) for _, t_ in fams)} configuraciones eligiendo con 2023: la mejor de "
                                f"LightGBM ({num(mejores.get('LightGBM'), 3)}) supera a la mejor " + " y a la mejor ".join(otros),
                          height=300, xaxis=dict(title="PR-AUC en 2023 (validación)", tickformat=".3f"),
                          yaxis=dict(automargin=True), legend=dict(y=-0.35))
        grafico(fig)
        como_se_calcula("Todas las configuraciones se entrenan con 2021–2022 y se comparan en 2023; 2024 no se mira. "
                        "Regresión logística: C en 8 valores de 0,001 a 3. Random Forest: hoja mínima 25 o 100 × variables "
                        "por corte raíz o 1/3 (300 árboles). LightGBM: 40 configuraciones al azar (hojas 15–255, contratos "
                        "por hoja 20–1.000, tasa de aprendizaje 0,01–0,1, muestreo de filas y columnas 0,5–1, "
                        "regularización L2 0,001–30) más la configuración anterior; el número de árboles lo fija el freno "
                        "temprano. Búsqueda al azar en vez de cuadrícula: con el mismo presupuesto cubre mejor las "
                        "perillas que importan (Bergstra y Bengio, 2012). Pase el cursor por cada punto para ver su "
                        "configuración.")

    pt = pd.DataFrame(m["por_tipo_lightgbm"]).sort_values("tasa_base")
    razon = pt.precision_top10 / pt.tasa_base
    grafico(pesas(pt.tipo.tolist(), pt.tasa_base.tolist(), pt.precision_top10.tolist(), "Revisando al azar dentro del tipo",
                  "Revisando 1 de cada 10 con el modelo",
                  f"Dentro de cada tipo de contrato, el modelo encuentra entre {num(razon.min(), 1)} y {num(razon.max(), 1)} "
                  "veces más desviados que el azar (2024)"))

    dg = get_opcional("/diagnostico")
    if dg:
        st.divider()
        a, b = st.columns(2)
        ap = pd.DataFrame(dg["aprendizaje"])
        ganancia = ap["pr_auc_2023"].iloc[-1] - ap["pr_auc_2023"].iloc[-2]
        brecha = ap["pr_auc_entrenamiento"].iloc[-1] - ap["pr_auc_2023"].iloc[-1]
        fig = go.Figure()
        fig.add_scatter(x=ap["n"], y=ap["pr_auc_entrenamiento"], name="Contratos de entrenamiento", mode="lines+markers",
                        line=dict(color=GRIS_OSC, width=2), marker=dict(size=8))
        fig.add_scatter(x=ap["n"], y=ap["pr_auc_2023"], name="Contratos de 2023 (no vistos)", mode="lines+markers",
                        line=dict(color=AZUL, width=3), marker=dict(size=9))
        fig.update_layout(title=("Más datos ya casi no mejoran 2023" if ganancia < 0.005 else
                                 "Con más datos, 2023 sigue mejorando"), height=400,
                          xaxis=dict(title="Contratos de entrenamiento", tickformat=",d"),
                          yaxis=dict(title="PR-AUC", tickformat=".2f"))
        with a:
            grafico(fig, ancho=38)
            como_se_calcula(f"El mismo LightGBM entrenado con el 10, 25, 50, 75 y 100 % de 2021–2022. PR-AUC resume la "
                            f"precisión en todos los cortes (al azar sería la tasa base). Con todos los datos, la brecha "
                            f"entre entrenamiento y 2023 es {num(brecha, 3)}: lo que el modelo memoriza y no generaliza. "
                            f"Pasar del 75 % al 100 % mejora 2023 en {num(ganancia, 3)}. Archivo diagnostico.json.")
        vc = dg["validacion"]
        fig = go.Figure()
        fig.add_scatter(x=vc["arboles"], y=vc["pr_auc_entrenamiento"], name="Contratos de entrenamiento", mode="lines",
                        line=dict(color=GRIS_OSC, width=2))
        fig.add_scatter(x=vc["arboles"], y=vc["pr_auc_2023"], name="Contratos de 2023 (no vistos)", mode="lines",
                        line=dict(color=AZUL, width=3))
        fig.add_vline(x=vc["arboles_elegidos"], line_dash="dot", line_color=TINTA_2,
                      annotation_text=f"elegidos: {vc['arboles_elegidos']}", annotation_font_color=TINTA_2)
        fig.update_layout(title=f"Con más de ~{vc['mejor_2023']} árboles, 2023 ya no mejora",
                          height=400, xaxis=dict(title="Número de árboles"), yaxis=dict(title="PR-AUC", tickformat=".2f"))
        with b:
            grafico(fig, ancho=38)
            como_se_calcula("Se entrena con 2021–2022 y se mide la PR-AUC en entrenamiento y en 2023 cada 10 árboles. Se "
                            "eligió parar cuando 2023 dejó de mejorar en 150 árboles seguidos: agregar más solo aprende "
                            "detalles de los datos de entrenamiento (sobreajuste).")
        sg = pd.DataFrame(dg["segmentos_2024"])
        if not sg.empty:
            # El tipo de contrato ya tiene su gráfico arriba: aquí solo lo que no se ve en otro lado.
            sg = sg[sg["dimension"] != "Tipo de contrato"].copy()
            corto = {"Tamaño del contrato": "Tamaño", "Historial de la entidad": "Historial",
                     "Régimen de contratación": "Régimen"}
            sg["etiqueta"] = sg["dimension"].map(corto).fillna(sg["dimension"]) + ": " + sg["segmento"]
            debiles = sg.sort_values("precision_top10").head(2)
            siempre = bool((sg["precision_top10"] > sg["tasa_base"]).all())
            sg = sg.sort_values(["dimension", "tasa_base"])
            grafico(pesas(sg["etiqueta"].tolist(), sg["tasa_base"].tolist(), sg["precision_top10"].tolist(),
                          "Revisando al azar dentro del segmento", "Revisando 1 de cada 10 con el modelo",
                          "Acierta menos en " + " y ".join(f"{frase_segmento(r.dimension, r.segmento)} "
                                                         f"({pct(r.precision_top10)})" for r in debiles.itertuples())
                          + ("; en todos supera al azar" if siempre else ""), n=sg["n"].tolist()))
            como_se_calcula("Contratos de 2024 (prueba). Dentro de cada segmento se ordenan por riesgo y se revisa 1 de cada "
                            "10; se compara con la tasa del segmento. Solo segmentos con al menos 200 contratos.")

    with st.expander("Tabla completa de métricas (prueba 2024)"):
        t = pd.DataFrame(m["prueba_2024"]).set_index("modelo").rename(index=NOMBRES_MODELO)
        t = t[["pr_auc", "roc_auc", "precision_top5", "precision_top10", "recall_top10", "lift_top10"]]
        t.columns = ["PR-AUC", "ROC-AUC", "Precisión revisando 1 de 20", "Precisión revisando 1 de 10",
                     "Desviados encontrados revisando 1 de 10", "Veces el azar (1 de 10)"]
        st.dataframe(t.style.format(precision=3, decimal=",", thousands="."), use_container_width=True)
        st.caption("PR-AUC: precisión promedio en todos los cortes (al azar = tasa base). ROC-AUC: probabilidad de que un "
                   "desviado quede por encima de uno no desviado (al azar = 0,5).")

elif pagina == "Modelo: en uso":
    st.title("El modelo en uso")
    if vo:
        mg = {r["modelo"]: r for r in vo["tabla"]}
        g = mg["LightGBM operativo (2021-2023)"]
        orden = ["Regla: historial de la entidad", "Regla: tipo de contrato", "LightGBM de evaluación (2021-2022)",
                 "LightGBM operativo (2021-2023)"]
        grafico(puntos_modelos([mg[o] for o in orden if o in mg], "precision_top10",
                               f"Con contratos de 2025–2026 que no vio, encuentra {round(100 * g['precision_top10'])} desviados "
                               f"por cada 100 revisados; al azar, {round(100 * g['tasa_base'])}", g["tasa_base"]))
        como_se_calcula(f"Los {num(vo['n'])} contratos firmados en 2025–2026 con fin pactado al menos 90 días antes del "
                        f"corte ({m['fecha_corte']}). Ningún modelo los usó para entrenar ni para ajustar. Se revisa 1 de "
                        "cada 10, de mayor a menor riesgo.")
        rc = (m.get("operativo") or {}).get("recalibracion")
        if rc:
            tr = pd.DataFrame(rc["tabla"])
            err = {n_: (abs(t_.predicho - t_.observado) * t_.n).sum() / t_.n.sum() for n_, t_ in tr.groupby("calibracion")}
            fig = go.Figure()
            fig.add_scatter(x=[0, 1], y=[0, 1], mode="lines", line=dict(color=GRIS_CLARO, dash="dot"),
                            name="Dice lo que pasa", hoverinfo="skip")
            for nombre, color, etiqueta in (("calibrado con 2024", GRIS, "Calibrado con 2024"),
                                            ("recalibrado con 2025-S1", AZUL, "Recalibrado con 2025 (1.er semestre)")):
                t_ = tr[tr.calibracion == nombre]
                fig.add_scatter(x=t_.predicho, y=t_.observado, mode="lines+markers", name=etiqueta,
                                line=dict(color=color, width=3), marker=dict(size=10), customdata=t_.n,
                                hovertemplate="Dijo %{x:.0%} → pasó %{y:.0%} (%{customdata:,} contratos)<extra></extra>")
            a_, b_ = err.get("calibrado con 2024"), err.get("recalibrado con 2025-S1")
            fig.update_layout(height=440, title=(f"Tras recalibrar, lo que dice el modelo se aleja {num(100 * b_, 1)} puntos de "
                                                 f"lo que pasa (antes {num(100 * a_, 1)})" if a_ and b_ else "Calibración"),
                              xaxis=dict(title="Riesgo que dijo el modelo", tickformat=".0%", range=[0, 1]),
                              yaxis=dict(title="Parte que se desvió de verdad", tickformat=".0%", range=[0, 1]))
            grafico(fig)
            como_se_calcula(f"Los contratos se agrupan por franja de riesgo; cada punto compara el riesgo promedio que dijo "
                            f"el modelo con la parte que se desvió. Se comprueba con {rc['comprueba_con']}, que no se usaron "
                            f"para recalibrar. Brier: {num(rc['brier_calibrado_2024'], 4)} → {num(rc['brier_recalibrado'], 4)}. "
                            "Recalibrar no cambia el orden de los contratos, solo lo que significa cada porcentaje.")
    mc = m.get("monitoreo_comparable")
    if mc:
        a_, b_ = mc[0], mc[1]
        tramos = [x["tramo"] for x in a_["por_tramo"]]
        grafico(pesas(tramos, [x["tasa"] for x in a_["por_tramo"]], [x["tasa"] for x in b_["por_tramo"]],
                      "Firmados en 2024", "Firmados en 2025",
                      (f"La desviación subió en 2025 en todos los plazos: de {pct(a_['tasa'])} a {pct(b_['tasa'])}"
                       if all(y["tasa"] > x["tasa"] for x, y in zip(a_["por_tramo"], b_["por_tramo"])) else
                       f"La desviación pasó de {pct(a_['tasa'])} en 2024 a {pct(b_['tasa'])} en 2025"),
                      n=[x["n"] for x in b_["por_tramo"]]))
        como_se_calcula("Misma regla de «terminado» para los dos años: firmados en 2024 con fin pactado antes del "
                        "18-ago-2025 y firmados en 2025 con fin pactado antes del 18-ago-2026. Así ambos tuvieron el mismo "
                        f"tiempo para desviarse. Prórrogas: {pct(a_['tasa_prorroga'], 1)} → {pct(b_['tasa_prorroga'], 1)}; "
                        f"adiciones en valor: {pct(a_['tasa_adicion'], 1)} → {pct(b_['tasa_adicion'], 1)}. Por eso se recalibró.")

    s = get("/seguimiento")
    fr_ = pd.DataFrame(s["por_franja"])
    k = st.columns(3)
    k[0].metric("Vigilados", num(s["vigentes_y_nuevos"]["n"]),
                help="Contratos vigentes al corte o llegados después: nadie conocía su desenlace cuando se puntuaron.")
    k[1].metric("Ya se desviaron (todos)", pct(s["vigentes_y_nuevos"]["tasa"], 1),
                help="Parte de los vigilados que ya registra adición en valor o prórroga. Sube cada día.")
    k[2].metric("Ya se desviaron (10 % más riesgoso)", pct(s["top10_por_riesgo"]["tasa"], 1),
                delta=f"{num(100 * (s['top10_por_riesgo']['tasa'] - s['vigentes_y_nuevos']['tasa']), 1)} pts frente a todos",
                help="Lo mismo, solo en el 10 % de los vigilados con mayor riesgo al firmar.")
    if not fr_.empty:
        fr_ = fr_.sort_values("desde")
        fr_["etiqueta"] = fr_["franja"].str.split(" ").str[0]
        alto, bajo = fr_.iloc[-1], fr_.iloc[0]
        fig = go.Figure(go.Bar(x=fr_["etiqueta"], y=fr_["tasa"], marker_color=NARANJAS[:len(fr_)],
                               text=[pct(v, 1) for v in fr_["tasa"]], textposition="outside",
                               customdata=fr_[["contratos", "ya_desviados"]],
                               hovertemplate="Riesgo %{x}: %{customdata[1]:,} de %{customdata[0]:,} ya se desviaron<extra></extra>"))
        fig.update_layout(title=f"De los contratos aún en ejecución, ya se desvió el {pct(alto['tasa'])} de los de riesgo alto "
                                f"y el {pct(bajo['tasa'])} de los de riesgo bajo", height=380, showlegend=False,
                          xaxis_title="Riesgo estimado al firmar", yaxis=dict(tickformat=".0%", range=[0, fr_["tasa"].max() * 1.2],
                                                                               title="Ya se desviaron (a hoy)"))
        grafico(fig)
        como_se_calcula(f"{num(s['vigentes_y_nuevos']['n'])} contratos vigentes al corte o llegados después: nadie conocía "
                        "su desenlace cuando se puntuaron. La tasa aún no es final; sube a medida que avanzan.")

    anios = f_["anio_firma"]
    c1, _ = st.columns([1, 3])
    anio = c1.selectbox("Año de firma", anios, index=anios.index(2025) if 2025 in anios else len(anios) - 1,
                        help="2021–2024 se usaron para entrenar o ajustar: ahí la coincidencia es esperada. Use 2025 o 2026.")
    d = pd.DataFrame(get("/territorio", anio=anio))
    if not d.empty and "riesgo_medio_terminados" in d:
        dd = d[(d.terminados >= 100) & (d.departamento != "No Definido")].copy()
        if len(dd) > 2:
            r_ = float(np.corrcoef(dd.riesgo_medio_terminados, dd.tasa_observada)[0, 1])
            tope = max(dd.riesgo_medio_terminados.max(), dd.tasa_observada.max()) * 1.1
            fig = go.Figure()
            fig.add_scatter(x=[0, tope], y=[0, tope], mode="lines", line=dict(color=GRIS_CLARO, dash="dot"),
                            name="Estimado = ocurrido", hoverinfo="skip")
            fig.add_scatter(x=dd.riesgo_medio_terminados, y=dd.tasa_observada, mode="markers", name="Departamento",
                            marker=dict(color=AZUL, size=(dd.terminados ** 0.5).clip(8, 40), opacity=0.7,
                                        line=dict(color="white", width=1)), text=dd.departamento, customdata=dd.terminados,
                            hovertemplate="<b>%{text}</b><br>Estimado: %{x:.1%}<br>Ocurrido: %{y:.1%}<br>"
                                          "%{customdata:,} terminados<extra></extra>")
            fig.update_layout(height=460, title=(f"Por departamento, lo estimado sigue a lo ocurrido en {anio} (correlación "
                                                 f"{num(r_, 2)})" if r_ >= 0.5 else f"Por departamento, lo estimado sigue "
                                                 f"poco a lo ocurrido en {anio} (correlación {num(r_, 2)})"),
                              xaxis=dict(title="Riesgo medio estimado al firmar", tickformat=".0%"),
                              yaxis=dict(title="Parte que se desvió de verdad", tickformat=".0%"))
            grafico(fig)
            como_se_calcula("Solo contratos ya terminados del año elegido. Eje horizontal: promedio del riesgo al firmar de "
                            "esos contratos; eje vertical: qué parte de esos mismos contratos tuvo adición o prórroga. "
                            "Burbuja más grande = más contratos; solo departamentos con 100 o más terminados.")

elif pagina == "Modelo: impacto para el auditor":
    st.title("Impacto para quien decide")
    im = get_opcional("/impacto")
    if not im:
        st.info("Aún no se ha corrido modelo/impacto.py en el servidor.")
        st.stop()
    p_, mo_ = im["prueba_2024"], im["monitoreo_2025_2026"]
    caps = p_["capacidades"]
    c10 = next(c for c in caps if abs(c["capacidad"] - 0.10) < 1e-9)
    cm = c10["cobertura_modelo"]
    grafico(pesas(["Desviados encontrados", "Pesos adicionados", "Días de prórroga"], [0.10] * 3,
                  [cm["desviados"], cm["pesos"], cm["dias"]], "Sin modelo (al azar)", "Con el modelo",
                  f"Revisando 1 de cada 10 contratos de 2024, el modelo cubre el {pct(cm['desviados'])} de los desviados, "
                  f"el {pct(cm['pesos'])} de los pesos adicionados y el {pct(cm['dias'])} de los días de prórroga; sin "
                  "modelo, el 10 % de cada uno"))
    como_se_calcula(f"Modelo de evaluación (aprendió con 2021–2022; nunca vio 2024). Se ordenan los {num(p_['n'])} contratos "
                    f"de 2024 ya terminados por riesgo y se toman los {num(c10['revisiones'])} de arriba. Pesos adicionados = "
                    f"valor hoy en SECOP II menos el valor inicial, en los {num(p_['pesos_medibles'])} contratos con adición "
                    f"medible (de {num(p_['con_adicion'])} con adición). Al azar se espera el 10 % de cada total.")
    k = st.columns(3)
    k[0].metric("Desviados de más frente al azar", f"+{num(c10['modelo']['desviados'] - c10['azar']['desviados'])}",
                help=f"Con {num(c10['revisiones'])} revisiones en 2024: {num(c10['modelo']['desviados'])} con el modelo, "
                     f"{num(c10['azar']['desviados'])} al azar.")
    k[1].metric("Revisiones al azar para igualarlo", num(c10["revisiones_azar_para_igualar"]),
                help="Cuántos contratos habría que revisar al azar para encontrar los mismos desviados que el modelo con "
                     f"{num(c10['revisiones'])}.")
    k[2].metric("Horas de auditoría ahorradas", num(c10["horas_ahorradas"]),
                help=f"SUPUESTO, no medido: {im['supuestos']['horas_por_revision']} horas por revisión. Horas = (revisiones al "
                     "azar para igualarlo − revisiones con el modelo) × horas por revisión.")

    tb = pd.DataFrame([{
        "Capacidad": pct(c["capacidad"]), "Revisiones": c["revisiones"],
        "Desviados: modelo": c["modelo"]["desviados"], "Desviados: regla por tipo": c["regla_tipo"]["desviados"],
        "Desviados: al azar": round(c["azar"]["desviados"]),
        "Pesos cubiertos": pct(c["cobertura_modelo"]["pesos"]), "Revisiones por hallazgo": num(c["revisiones_por_hallazgo"]["modelo"], 1),
    } for c in caps])
    st.markdown("**Según cuántos contratos se puedan revisar**")
    st.dataframe(tb, hide_index=True, use_container_width=True,
                 column_config={"Revisiones por hallazgo": st.column_config.TextColumn(
                     help=f"Contratos revisados por cada desviado encontrado. Al azar: {num(caps[0]['revisiones_por_hallazgo']['azar'], 1)}.")})
    m10 = next(c for c in mo_["capacidades"] if abs(c["capacidad"] - 0.10) < 1e-9)
    st.caption(f"Se repite en 2025–2026 (contratos ya terminados, tampoco vistos): con 1 de cada 10 revisiones cubre el "
               f"{pct(m10['cobertura_modelo']['desviados'])} de los desviados y el {pct(m10['cobertura_modelo']['pesos'])} de "
               "los pesos adicionados.")

    st.divider()
    nv = pd.DataFrame(im["umbrales_2024"]["niveles"])
    alto_ = nv[nv.nivel == "Alto"].iloc[0]
    fig = go.Figure()
    fig.add_bar(x=nv["nivel"], y=nv["pct"], name="Parte de los contratos", marker_color=GRIS,
                text=[pct(v) for v in nv["pct"]], textposition="outside")
    fig.add_bar(x=nv["nivel"], y=nv["pct_desviados"], name="Parte de los desviados", marker_color=AZUL,
                text=[pct(v) for v in nv["pct_desviados"]], textposition="outside", customdata=nv["tasa_observada"],
                hovertemplate="%{x}: %{y:.0%} de los desviados; se desvió el %{customdata:.0%} de este nivel<extra></extra>")
    fig.update_layout(barmode="group", height=380, title=f"El nivel Alto marca el {pct(alto_['pct'])} de los contratos de "
                                                         f"2024 y reúne el {pct(alto_['pct_desviados'])} de los desviados "
                                                         f"(se desvió el {pct(alto_['tasa_observada'])})",
                      yaxis=dict(tickformat=".0%", range=[0, max(nv["pct"].max(), nv["pct_desviados"].max()) * 1.2]),
                      xaxis_title="Nivel de riesgo al firmar")
    grafico(fig)
    cortes = pd.DataFrame(im["umbrales_2024"]["cortes"])
    como_se_calcula("Dos formas de decidir a cuáles revisar: (1) por capacidad, los k de mayor riesgo (la tabla de arriba): "
                    "es la recomendada, porque el número de revisiones lo fija el equipo; (2) por umbral de probabilidad: "
                    "los niveles del tablero. Alto = 50 % o más (es más probable que se desvíe a que no); Medio = 30 % a 50 % "
                    "(por encima de lo habitual). Qué implica cada corte en 2024: " + "; ".join(
                        f"≥ {pct(r.umbral)} marca {pct(r.pct_marcados)} de los contratos, acierta {pct(r.precision)} y cubre "
                        f"{pct(r.cobertura)} de los desviados" for r in cortes.itertuples()) + ".")

elif pagina == "Modelo: casos aplicados":
    st.title("El modelo en casos concretos")
    im = get_opcional("/impacto")
    if not im or not im.get("casos_2024"):
        st.info("Aún no se ha corrido modelo/impacto.py en el servidor.")
        st.stop()
    TITULOS = {"acierto": "Acierto: el de mayor riesgo de 2024, y sí se desvió",
               "falsa_alarma": "Falsa alarma: el de mayor riesgo que no se desvió",
               "no_detectado": "Desviado que el modelo dejó abajo (el de más pesos adicionados)",
               "entidad_nueva": "Entidad sin historia: el de mayor riesgo"}
    como_se_calcula("Contratos de 2024 (prueba) puntuados con el modelo de evaluación, que nunca los vio. No se escogieron a "
                    "mano: cada uno sale de una regla fija (el de mayor riesgo que se desvió, el de mayor riesgo que no, el "
                    "desviado con más pesos adicionados en la mitad de menor riesgo y el de mayor riesgo de una entidad sin "
                    "contratos previos). Los motivos son los valores SHAP del modelo, escritos con una plantilla fija.")
    for c in im["casos_2024"]:
        st.divider()
        st.subheader(TITULOS.get(c["caso"], c["regla"]))
        st.caption(" · ".join(str(x) for x in (c["id_contrato"], c["entidad"], c["tipo"], c["modalidad"], c["departamento"],
                                                f"firmado el {fecha(c['fecha_de_firma'])}") if x))
        partes = []
        if c["y_adicion"]:
            partes.append("adición en valor" + (f" de {pct(c['pct_valor'])}" if not vacio(c.get("pct_valor")) else ""))
        if c["y_prorroga"]:
            partes.append(f"prórroga de {num(c['dias_prorroga'])} días")
        paso = " y ".join(partes) if partes else "sin adición ni prórroga"
        k = st.columns(3)
        k[0].metric(f"Riesgo al firmar · {nivel(c['riesgo'])}", pct_riesgo(c["riesgo"]), help=AYUDA_RIESGO)
        k[1].metric("Lugar en 2024", f"más riesgoso que el {pct(c['percentil'])}",
                    help="Percentil del contrato entre los de 2024: 99 % = solo el 1 % tenía más riesgo.")
        k[2].metric("Qué pasó", paso.capitalize() if len(paso) < 28 else ("Se desvió" if c["y"] else "No se desvió"),
                    help=paso.capitalize() + (f". Valor inicial: {pesos(c['valor_inicial'])}." if c.get("valor_inicial") else ""))
        a, b = st.columns(2)
        a.markdown("**Subían el riesgo**")
        for x in c["suben"]:
            a.markdown(f"- {x}")
        b.markdown("**Lo bajaban**")
        for x in c["bajan"]:
            b.markdown(f"- {x}")
        sh = pd.DataFrame(c["shap"]).iloc[::-1]
        fig = go.Figure(go.Bar(x=sh["aporte"], y=sh["variable"], orientation="h",
                               marker_color=[ROJO if v > 0 else AZUL for v in sh["aporte"]],
                               hovertemplate="%{y}: %{x:+.2f}<extra></extra>"))
        lim = float(sh["aporte"].abs().max()) * 1.1
        fig.add_vline(x=0, line_color=GRIS_OSC)
        principal = sh.iloc[-1]
        fig.update_layout(title=f"Lo que más movió su riesgo: {principal['variable'].lower()} "
                                f"({'lo subió' if principal['aporte'] > 0 else 'lo bajó'})", height=320, showlegend=False,
                          xaxis=dict(range=[-lim, lim], showticklabels=False, title="← baja el riesgo      sube el riesgo →"),
                          yaxis=dict(automargin=True))
        grafico(fig)
        suben = "; ".join(x.rstrip(".").lower() for x in c["suben"][:2]) or "sus características"
        bajan = "; ".join(x.rstrip(".").lower() for x in c["bajan"][:2]) or "sus características"
        lectura = {
            "acierto": f"El modelo lo puso arriba por {suben}, y terminó con {paso}. Uso: revisarlo primero y empezar por "
                       "lo que la ficha señala.",
            "falsa_alarma": f"Tenía lo que el modelo asocia con desviación ({suben}) y no se desvió. Es el costo de una "
                            "falsa alarma: una revisión. Por eso es una alerta para priorizar, no una acusación.",
            "no_detectado": f"Quedó abajo porque pesaba más lo que bajaba su riesgo ({bajan}). El modelo solo ve lo que se "
                            "sabe al firmar: lo que pasó durante la ejecución no está en sus variables.",
            "entidad_nueva": f"Sin historia de la entidad, el modelo usó la tasa general y se apoyó en {suben}. Terminó con "
                             f"{paso}."}.get(c["caso"], "")
        st.markdown(f"**Lectura.** {lectura}")

elif pagina == "Modelo: costo-beneficio":
    st.title("Costo-beneficio: LightGBM frente a regresión logística")
    cb = get_opcional("/costo_beneficio")
    if not cb:
        st.info("Aún no se ha corrido modelo/costo_beneficio.py en el servidor.")
        st.stop()
    p, mo, co, bs = cb["prueba_2024"], cb["monitoreo_2025_2026"], cb["costo"], cb["bootstrap_2024"]
    ic = bs["dif_precision_top10"]["ic95"]
    L, G = co["logistica"], co["lightgbm"]
    etiquetas = ["2024 · revisando 1 de 20", "2024 · revisando 1 de 10", "2025–26 · revisando 1 de 20",
                 "2025–26 · revisando 1 de 10"]
    lr_v = [p["logistica"]["top5"]["encontrados"], p["logistica"]["top10"]["encontrados"],
            mo["logistica"]["top5"]["encontrados"], mo["logistica"]["top10"]["encontrados"]]
    gb_v = [p["lightgbm"]["top5"]["encontrados"], p["lightgbm"]["top10"]["encontrados"],
            mo["lightgbm"]["top5"]["encontrados"], mo["lightgbm"]["top10"]["encontrados"]]
    # El mensaje es la diferencia: barras de «desviados de más» (desde cero). Con puntos de 0 a 4.000 la distancia
    # entre los dos modelos casi no se veía. Las cifras de cada modelo quedan en el pase del cursor.
    extra = [g - l for l, g in zip(lr_v, gb_v)]
    fig = go.Figure(go.Bar(x=extra, y=etiquetas, orientation="h", marker_color=AZUL, text=[f"+{num(v)}" for v in extra],
                           textposition="outside", customdata=list(zip(gb_v, lr_v)),
                           hovertemplate="%{y}<br>LightGBM: %{customdata[0]:,} desviados<br>Regresión logística: "
                                         "%{customdata[1]:,}<extra></extra>"))
    fig.update_layout(title=f"Con las mismas revisiones, LightGBM encuentra {num(p['extra_encontrados_top10'])} desviados "
                            f"más en 2024 y {num(mo['extra_encontrados_top10'])} más en 2025–2026",
                      height=300, showlegend=False,
                      xaxis=dict(title="Desviados que encuentra LightGBM de más", range=[0, max(extra) * 1.25]),
                      yaxis=dict(automargin=True, autorange="reversed"))
    grafico(fig)
    como_se_calcula(f"Los dos modelos con la misma partición (entrenan 2021–2022, se ajustan y calibran con 2023) y las "
                    f"mismas variables. Revisar 1 de cada 10 en 2024 = {num(p['lightgbm']['top10']['revisados'])} contratos. "
                    f"Para encontrar los mismos desviados que LightGBM, la logística tendría que revisar "
                    f"{num(p['revisiones_extra_logistica'])} contratos más. ¿Es suerte? Se repitió la comparación "
                    f"{num(bs['remuestreos'])} veces remuestreando los contratos de 2024 (bootstrap pareado): LightGBM ganó en "
                    f"el {pct(bs['dif_precision_top10']['veces_lightgbm_gana'])} y su ventaja está entre {num(100 * ic[0], 1)} y "
                    f"{num(100 * ic[1], 1)} puntos con 95 % de confianza. Archivo costo_beneficio.json.")
    # Solo lo que no está en la tabla de abajo (costo y tiempos ya están allí).
    k = st.columns(2)
    k[0].metric("Revisiones extra para igualarlo", num(p["revisiones_extra_logistica"]),
                help="Contratos de más que tendría que revisar la logística en 2024 para encontrar los mismos desviados "
                     "que LightGBM revisando 1 de cada 10.")
    k[1].metric("Ventaja (95 % de confianza)", f"+{num(100 * ic[0], 1)} a +{num(100 * ic[1], 1)} pts",
                help="Desviados de más por cada 100 revisados, con bootstrap pareado en 2024.")
    filas = [("Ajustar la configuración", f"{num(L['segundos_elegir'], 0)} s ({L['hiperparametros_probados']} opciones)",
              f"{num(G['segundos_elegir'], 0)} s ({G['hiperparametros_probados']} opciones)"),
             ("Entrenar el modelo final", f"{num(L['segundos_entrenar'], 1)} s", f"{num(G['segundos_entrenar'], 1)} s"),
             ("Costo en el servidor (ajustar + entrenar)", f"US$ {num(L['usd_elegir_y_entrenar'], 4)}",
              f"US$ {num(G['usd_elegir_y_entrenar'], 4)}"),
             ("Puntuar un contrato", f"{num(L['ms_puntuar_un_contrato'], 1)} ms", f"{num(G['ms_puntuar_un_contrato'], 1)} ms"),
             ("Explicar los contratos de 2024", f"{num(L['segundos_explicar_2024'], 1)} s", f"{num(G['segundos_explicar_2024'], 0)} s"),
             ("Tamaño del modelo", f"{num(L['bytes_modelo'] / 1e6, 2)} MB", f"{num(G['bytes_modelo'] / 1e6, 2)} MB"),
             ("Qué guarda", f"{num(L['parametros'])} coeficientes", f"{num(G['arboles'])} árboles, {num(G['parametros'])} hojas"),
             ("Error de las probabilidades (Brier 2024)", num(p["logistica"]["brier_calibrado"], 4),
              num(p["lightgbm"]["brier_calibrado"], 4)),
             ("PR-AUC 2024", num(p["logistica"]["pr_auc"], 3), num(p["lightgbm"]["pr_auc"], 3))]
    st.dataframe(pd.DataFrame(filas, columns=["", "Regresión logística", "LightGBM"]), use_container_width=True,
                 hide_index=True)
    real, sostiene = ic[0] > 0, mo["extra_encontrados_top10"] > 0
    st.subheader("Decisión")
    if real and sostiene:
        st.markdown(f"Se queda **LightGBM**: encuentra más desviados con el mismo equipo, la ventaja se repite en "
                    f"2025–2026 y no es suerte (todo el intervalo está por encima de cero). Cuesta fracciones de centavo y "
                    f"segundos más; su costo real es de explicación ({num(G['segundos_explicar_2024'], 0)} s para todo 2024), "
                    f"que en una consulta individual no se nota. La logística se conserva como comparación en cada "
                    f"reentrenamiento. Si una revisión cuesta C pesos, igualar a LightGBM con la logística cuesta "
                    f"{num(p['revisiones_extra_logistica'])} × C más.")
    else:
        st.markdown("Con esta evidencia la regresión logística sería suficiente y más simple: la ventaja de LightGBM no es "
                    "clara o no se repite en contratos recientes.")

else:   # Datos y arquitectura
    st.title("Datos y arquitectura")
    st.markdown("**De SECOP II al tablero: data lake por zonas con arquitectura Lambda**")
    st.graphviz_chart("""
digraph {
  rankdir=LR; bgcolor="transparent"; node [shape=box, style="rounded,filled", fillcolor="#f4f3ef", color="#9a9890",
  fontname="Helvetica", fontsize=10]; edge [color="#52514e", fontname="Helvetica", fontsize=9];
  secop [label="datos.gov.co\nAPI SODA\n3 datasets", fillcolor="#ffffff"];
  ing [label="Ingesta por lotes\nEC2 efímero\nconteos + _SUCCESS"];
  raw [label="S3 raw\nCSV.gz por mes", shape=cylinder];
  subgraph cluster_sfn { label="Step Functions: senal-pipeline-lotes"; fontname="Helvetica"; fontsize=10; color="#c3c2b7";
    ver [label="¿3 _SUCCESS?", shape=diamond]; tr [label="EMR Serverless\nPySpark trusted"];
    rf [label="EMR Serverless\nPySpark refined"]; cr [label="Glue crawlers"]; }
  tru [label="S3 trusted\nParquet por año", shape=cylinder]; ref [label="S3 refined\nParquet por conjunto", shape=cylinder];
  cat [label="Glue Data Catalog"]; ath [label="Athena\nSQL ad hoc"];
  subgraph cluster_app { label="EC2 senal-app · Docker Compose"; fontname="Helvetica"; fontsize=10; color="#c3c2b7";
    ent [label="entrenamiento\nLightGBM + SHAP"]; db [label="PostgreSQL", shape=cylinder];
    act [label="actualizador\n6:00 y 16:00"]; api [label="FastAPI"]; tab [label="Streamlit\nHTTPS"]; }
  mod [label="S3 artifacts/modelos\nversión por corte", shape=cylinder];
  aud [label="Auditor", shape=ellipse, fillcolor="#ffffff"];
  secop -> ing -> raw -> ver -> tr -> rf -> cr; tr -> tru; rf -> ref; cr -> cat -> ath;
  ref -> ent -> db; ent -> mod; secop -> act [style=dashed, label="velocidad"]; act -> db;
  secop -> api [style=dashed, label="consulta en vivo"]; db -> api -> tab -> aud;
}""", use_container_width=True)
    como_se_calcula("Capa por lotes: reprocesa todo el historial con Spark y reentrena (Step Functions la encadena y no "
                    "arranca si la ingesta no cuadró). Capa de velocidad: dos veces al día trae lo nuevo de SECOP II y lo "
                    "puntúa con el mismo modelo. Capa de servicio: PostgreSQL + FastAPI. Por qué Lambda y no Kappa o "
                    "streaming: la fuente publica una vez al día, así que un flujo continuo no daría más frescura. Detalle "
                    "en docs/arquitectura.md.")

    lg_ = get_opcional("/lago")
    if lg_:
        st.divider()
        ath = lg_.get("athena") or {}
        par = [ath.get(k, {}).get("bytes_leidos") for k in ("2A_adiciones_2024_con_particion", "2B_adiciones_2024_sin_particion",
                                                             "3C_contratos_una_columna", "3D_contratos_ocho_columnas")]
        if all(par):
            fig = go.Figure()
            fig.add_bar(y=["Partición: adiciones de 2024", "Columnas: contratos"], x=[par[1] / 1e6, par[3] / 1e6],
                        orientation="h", name="Sin aprovecharla (todo el año / 8 columnas)", marker_color=GRIS,
                        text=[f"{num(par[1] / 1e6, 1)} MB", f"{num(par[3] / 1e6, 0)} MB"], textposition="outside")
            fig.add_bar(y=["Partición: adiciones de 2024", "Columnas: contratos"], x=[par[0] / 1e6, par[2] / 1e6],
                        orientation="h", name="Aprovechándola (filtro por año / 1 columna)", marker_color=AZUL,
                        text=[f"{num(par[0] / 1e6, 1)} MB", f"{num(par[2] / 1e6, 1)} MB"], textposition="outside")
            fig.update_layout(barmode="group", height=300, xaxis=dict(type="log", title="MB leídos por Athena (escala log)"),
                              title=f"Filtrar por la partición del año lee {num(par[1] / par[0], 0)} veces menos (mismo resultado) y "
                                    f"leer 1 columna en vez de 8, {num(par[3] / par[2], 0)} veces menos",
                              yaxis=dict(automargin=True), legend=dict(y=-0.35))
            grafico(fig)
            como_se_calcula("Misma pregunta en Athena con y sin filtro de partición (anio), y la misma tabla leyendo 1 o 8 "
                            "columnas. Athena cobra por byte leído (US$ 5 por TB) y el grupo de trabajo corta cualquier "
                            "consulta de más de 10 GB. Script infra/13b_consultas_athena.sh.")
        co = pd.DataFrame(lg_.get("corridas") or [])
        if not co.empty:
            st.markdown("**Orquestación y escalabilidad (corridas reales de Step Functions)**")
            co_v = co.rename(columns={"ejecutores": "Ejecutores (4 vCPU c/u)", "trusted_s": "Trusted (s)",
                                      "refined_s": "Refined (s)", "total_s": "Corrida completa (s)", "vcpu_h": "vCPU-hora",
                                      "usd": "Costo Spark (US$)", "inicio": "Inicio", "estado": "Estado"})
            st.dataframe(co_v, hide_index=True, use_container_width=True)
            como_se_calcula("Cada fila es una corrida de la máquina de estados (verificar ingesta → trusted → refined → "
                            "catálogo) sobre los mismos 23,2 millones de filas, cambiando solo el número de ejecutores de "
                            "Spark. Costo con el precio de lista de EMR Serverless en us-east-2 (vCPU-hora y GB-hora).")
        cat_ = pd.DataFrame(lg_.get("catalogo") or [])
        if not cat_.empty:
            with st.expander("Tablas del catálogo (Glue Data Catalog)"):
                st.dataframe(cat_, hide_index=True, use_container_width=True)

    eda_ = get_opcional("/eda")
    if eda_:
        st.divider()
        st.markdown("**Exploración de los datos (EDA, solo contratos de 2021–2022)**")
        tb_ = eda_["tasa_base"]
        nombres_b = {"oferente_unico": "Un solo oferente", "cierre_vigencia": "Firmado en noviembre–diciembre",
                     "ley_garantias": "Firmado en Ley de Garantías", "regimen_especial": "Régimen especial",
                     "es_grupo": "Consorcio o unión temporal", "pago_adelantado": "Con pago adelantado",
                     "recursos_regalias": "Con recursos de regalías"}
        filas_b = []
        for var, nombre_ in nombres_b.items():
            g_ = {int(r["valor"]): r for r in eda_["relacion_binarias"].get(var, []) if r["valor"] is not None}
            if 0 in g_ and 1 in g_:
                filas_b.append((nombre_, g_[0]["tasa"], g_[1]["tasa"], g_[1]["n"]))
        if filas_b:
            filas_b.sort(key=lambda r: r[2] - r[1])
            mayor = filas_b[-1]
            grafico(pesas([r[0] for r in filas_b], [r[1] for r in filas_b], [r[2] for r in filas_b], "Sin la condición",
                          "Con la condición", f"La condición que más sube la desviación: {mayor[0].lower()} "
                          f"({pct(mayor[1])} → {pct(mayor[2])})", n=[r[3] for r in filas_b]))
            como_se_calcula("Hipótesis de la propuesta probadas con los contratos de entrenamiento: tasa de desviación con y "
                            "sin cada condición. Solo 2021–2022: mirar las etiquetas de 2023 o 2024 para decidir variables "
                            "contaminaría la evaluación.")
        a, b = st.columns(2)
        pu = pd.DataFrame(eda_["h13_poder_univariado"]).head(10).iloc[::-1]
        _NB = {"precio_base": "Precio base", "duracion_pactada_dias": "Duración pactada", "descuento_adjudicacion":
               "Descuento frente al precio base", "dias_publicacion_a_firma": "Días de publicación a firma",
               "dias_publicacion_a_adjudicacion": "Días de publicación a adjudicación", "proveedores_invitados":
               "Proveedores invitados", "proveedores_que_manifestaron": "Proveedores que manifestaron interés",
               "respuestas_al_procedimiento": "Respuestas al procedimiento", "proveedores_unicos_con": "Oferentes",
               "numero_de_lotes": "Número de lotes", "ent_contratos_previos": "Contratos previos de la entidad",
               "prov_contratos_previos": "Contratos previos del proveedor", "ent_tasa_cruda": "Tasa histórica de la entidad",
               "prov_tasa_cruda": "Tasa histórica del proveedor", **nombres_b}
        fig = go.Figure(go.Bar(x=pu["pr_auc"], y=[_NB.get(v, v) for v in pu["variable"]], orientation="h",
                               marker_color=AZUL, hovertemplate="%{y}: PR-AUC %{x:.3f}<extra></extra>"))
        fig.add_vline(x=tb_, line_dash="dot", line_color=GRIS_OSC, annotation_text=f"al azar: {num(tb_, 2)}",
                      annotation_font_color=TINTA_2)
        fig.update_layout(title=f"Sola, la variable que más separa es {_NB.get(pu['variable'].iloc[-1], pu['variable'].iloc[-1]).lower()}",
                          height=420, showlegend=False, xaxis=dict(title="PR-AUC de la variable sola", tickformat=".2f"),
                          yaxis=dict(automargin=True))
        with a:
            grafico(fig, ancho=38)
        exp_ = get_opcional("/suavizado")
        if exp_:      # la prueba que decide: el modelo completo con cada m, medido en 2023
            sm = pd.DataFrame(exp_["filas"])
            col_, eje_ = "pr_auc_2023", "PR-AUC del modelo en 2023"
            dif_ = exp_["diferencia_mejor_vs_en_uso"]
            titulo_ = (f"Dentro del modelo, m = {exp_['mejor_m']} da la mejor PR-AUC en 2023; m = 20 (en uso) queda "
                       f"a {num(abs(dif_), 4)}" if exp_["mejor_m"] != 20 else "Dentro del modelo, m = 20 (en uso) da la mejor PR-AUC en 2023")
        else:         # solo el EDA: la tasa de la entidad como variable sola
            sm = pd.DataFrame(eda_["h10_suavizado_m"])
            col_, eje_ = "pr_auc_univariada", "PR-AUC de la tasa sola (2021-2022)"
            mejor_ = int(sm.loc[sm[col_].idxmax(), "m"])
            titulo_ = f"Como variable sola, la tasa de la entidad ordena mejor con m = {mejor_}"
        fig = go.Figure(go.Scatter(x=sm["m"].astype(str), y=sm[col_], mode="lines+markers",
                                   line=dict(color=AZUL, width=3), marker=dict(size=10),
                                   hovertemplate="m = %{x}: PR-AUC %{y:.4f}<extra></extra>"))
        fig.update_layout(title=titulo_, height=420, xaxis_title="Contratos imaginarios m (0 = tasa cruda)",
                          yaxis=dict(title=eje_, tickformat=".3f"))
        with b:
            grafico(fig, ancho=38)
        como_se_calcula("Izquierda: qué tan bien ordena cada variable por sí sola (precisión promedio con empates "
                        "agrupados, la misma medida del modelo; al azar sería la tasa base). Derecha: suavizado de la tasa "
                        "histórica, (desviaciones + m × tasa general) ÷ (contratos + m). Con m = 0, una entidad con 1 "
                        "contrato desviado de 1 tendría 100 %: la tasa cruda es más ruidosa con pocos contratos, pero sola "
                        "ordena un poco mejor; por eso m se decide con el modelo completo en 2023 "
                        "(modelo/experimento_suavizado.py). Todo el EDA está en docs/fase2_eda.md.")

    st.divider()
    imp = pd.DataFrame(get("/importancia")).head(15)[::-1]
    fig = go.Figure(go.Bar(x=imp["importancia_shap"], y=imp["nombre"], orientation="h", marker_color=AZUL,
                           hovertemplate="%{y}: %{x:.3f}<extra></extra>"))
    fig.update_layout(title=f"En el modelo, lo que más pesa en el riesgo: {str(imp['nombre'].iloc[-1]).lower()}",
                      height=560, showlegend=False, xaxis_title="Peso medio en el riesgo (SHAP medio absoluto)",
                      yaxis=dict(automargin=True))
    grafico(fig)
    como_se_calcula("Promedio del valor absoluto de SHAP de cada variable sobre los contratos de 2024 (ajuste del modelo "
                    "en uso). Dice cuánto mueve cada variable el riesgo, no hacia dónde.")
    st.subheader("Fuentes")
    st.dataframe(pd.DataFrame([
        ("Contratos", "jbjy-vk9h", "Contrato, entidad, fechas, plazo, valor de hoy, días de prórroga", "Diaria (~13:30 COT)"),
        ("Procesos", "p6dx-8zbt", "Precio base, oferentes, modalidad, fechas del proceso", "Diaria"),
        ("Adiciones", "cb9c-h8sn", "Cada «Adición en el valor» con su fecha de registro", "Diaria (~01:00 COT)"),
        ("Salario mínimo", "Decretos anuales", "SMMLV 2021–2026 para medir el tope legal", "Anual"),
        ("Límites departamentales", "DANE (Marco Geoestadístico)", "Mapa por departamento", "Fija"),
    ], columns=["Fuente", "Identificador", "Qué aporta", "Actualización"]), use_container_width=True, hide_index=True)
    st.subheader("Límites legales de las desviaciones")
    st.dataframe(pd.DataFrame([
        ("Obra", "50 % del valor inicial en SMMLV", "Ley 80/1993 art. 40", "Mayores cantidades de obra a precios unitarios no "
                                                                         "cuentan (C-017 de 2025)"),
        ("Interventoría", "Sin tope del 50 % si se prorroga con el contrato vigilado", "Ley 1474/2011 art. 85", "Su valor se "
                                                                                       "ajusta a las nuevas obligaciones"),
        ("Consultoría, suministros, compraventa", "50 % del valor inicial en SMMLV", "Ley 80/1993 art. 40", "—"),
        ("Régimen especial (cualquier tipo)", "No aplica la Ley 80", "Manual de contratación de la entidad", "ESP, ESE, "
                                                                                                           "universidades, etc."),
        ("Prórrogas (plazo)", "Sin porcentaje máximo", "Ley 80/1993", "Antes del vencimiento, justificadas, sin cambiar el objeto"),
    ], columns=["Tipo", "Tope", "Norma", "Nota"]), use_container_width=True, hide_index=True)
    st.subheader("Limitaciones")
    st.markdown("""
- Es una alerta para priorizar, no una acusación: muchas adiciones y prórrogas son legítimas.
- Solo se ve lo que las entidades registran en SECOP II: una entidad que no registra parece sana (sesgo de transparencia).
- El valor inicial se reconstruye (precio base menos descuento): SECOP II no lo publica aparte.
- El tope en salarios mínimos usa el año de la primera adición: si hubo adiciones en años posteriores, el % real es igual o menor.
- «Probar otro escenario» y el por qué del riesgo muestran asociaciones del modelo, no causas.
""")
