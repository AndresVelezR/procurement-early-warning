"""Tablero de Señal Temprana. Solo habla con la API (nunca con la base): separa presentación de datos.

Dos públicos en la misma aplicación:
  AUDITORÍA (lo que ve el cliente): bandeja, consulta, priorización, mapa, entidades y cómo leer el tablero.
  EQUIPO TÉCNICO (oculto): evidencia del modelo, operación, costo-beneficio, qué aprende y metodología.
  Se muestra con ?vista=tecnica en la dirección o con el interruptor al pie de la barra lateral. Es una separación de
  uso, no de seguridad: todo el tablero ya está detrás de la contraseña.

Cada cifra lleva debajo "De dónde sale": qué contratos entran, qué columna se cuenta y de qué tabla o archivo viene.

Colores (validados con un simulador de daltonismo; el gris no compite, solo da contexto):
  azul  = el modelo Señal Temprana y "lo que de verdad pasó"   gris oscuro = regresión logística
  gris  = reglas simples y "lo estimado"                        gris claro  = azar
  rojo/azul = sube/baja el riesgo                                naranjas    = escala de menor a mayor (riesgo, tamaño)
"""
import json
import math
import os
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import plotly.io as pio
import requests
import streamlit as st

API = os.environ.get("API_URL", "http://api:8000")
st.set_page_config(page_title="Señal Temprana", page_icon="🚦", layout="wide")

AZUL, GRIS_OSC, GRIS, GRIS_CLARO, ROJO = "#2a78d6", "#52514e", "#9a9890", "#c3c2b7", "#e34948"
NARANJAS = ["#f0a06a", "#e0703c", "#bb4a1f", "#7f2a0e"]
TINTA, TINTA_2, REJILLA = "#0b0b0b", "#52514e", "#e1e0d9"
COLOR_MODELO = {"Azar": GRIS_CLARO, "Regla: tipo de contrato": GRIS, "Regla: historial de la entidad": GRIS,
                "Regresión logística": GRIS_OSC, "LightGBM": AZUL, "LightGBM operativo (2021-2023)": AZUL,
                "LightGBM de evaluación (2021-2022)": GRIS_OSC}
NOMBRES_MODELO = {"Azar": "Azar (auditar sin criterio)", "LightGBM": "Señal Temprana (LightGBM)",
                  "LightGBM operativo (2021-2023)": "Señal Temprana operativo (2021-2023)",
                  "LightGBM de evaluación (2021-2022)": "Señal Temprana de evaluación (2021-2022)"}

# Formato colombiano en todos los gráficos (coma decimal, punto de miles) y estilo sobrio: rejilla tenue, texto en tinta.
pio.templates["senal"] = go.layout.Template(data=dict(bar=[go.Bar(cliponaxis=False, textfont=dict(color=TINTA))]), layout=dict(
    separators=",.", font=dict(size=13, color=TINTA), title=dict(font=dict(size=15, color=TINTA)),
    colorway=[AZUL, GRIS_OSC, GRIS, NARANJAS[1]], plot_bgcolor="#fcfcfb", paper_bgcolor="#ffffff",
    xaxis=dict(gridcolor=REJILLA, linecolor=GRIS_CLARO, zerolinecolor=GRIS_CLARO, tickfont=dict(color=TINTA_2)),
    yaxis=dict(gridcolor=REJILLA, linecolor=GRIS_CLARO, zerolinecolor=GRIS_CLARO, tickfont=dict(color=TINTA_2)),
    legend=dict(orientation="h", y=-0.22, font=dict(color=TINTA_2)), margin=dict(t=60, l=10, r=10, b=10),
    hoverlabel=dict(font_size=13), bargap=0.25))
pio.templates.default = "plotly_white+senal"


@st.cache_data(ttl=300)
def get(ruta, **params):
    r = requests.get(f"{API}{ruta}", params={k: v for k, v in params.items() if v not in (None, "", "Todos")}, timeout=90)
    r.raise_for_status()
    return r.json()


def get_opcional(ruta):
    try:
        return get(ruta)
    except requests.HTTPError:
        return None


def post(ruta, cuerpo):
    r = requests.post(f"{API}{ruta}", json=cuerpo, timeout=90)
    r.raise_for_status()
    return r.json()


def grafico(fig, **kw):
    """Todos los gráficos pasan por aquí: tema propio (no el de Streamlit) y sin zoom con la rueda del ratón."""
    st.plotly_chart(fig, use_container_width=True, theme=None, config={"scrollZoom": False, "displaylogo": False}, **kw)


def fuente(txt):
    st.caption(f"📐 **De dónde sale:** {txt}")


# ---------------------------------------------------------------------- formatos
def vacio(x):
    return x is None or (isinstance(x, float) and math.isnan(x))


def num(x, dec=0):
    """Formato colombiano: punto de miles y coma decimal (1.234.567,8). Evita leer 1,234 como "uno coma dos"."""
    if vacio(x):
        return "—"
    return f"{x:,.{dec}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def pct(x, dec=0):
    return "—" if vacio(x) else f"{num(100 * x, dec)} %"


def pesos(x):
    return "—" if vacio(x) else f"$ {num(x)}"


def en_millones(x):
    """Para tarjetas cortas: «$ 4.192» con la etiqueta «(millones de pesos)»; la cifra completa va en la ayuda."""
    return "—" if vacio(x) else f"$ {num(x / 1e6, 1 if abs(x) < 1e8 else 0)}"


def nivel(r):
    if r is None:
        return "—"
    return "🔴 Alto" if r >= 0.5 else "🟠 Medio" if r >= 0.3 else "🟢 Bajo"


PORCENTUALES = {"riesgo", "riesgo_medio", "tasa_observada", "vigentes_ya_desviados"}


def barra(titulo):
    return st.column_config.ProgressColumn(titulo, format="%.0f %%", min_value=0, max_value=100)


def tabla(df, column_config=None, height=None, **kw):
    """Tabla que se recorre completa (desplazamiento vertical y horizontal). Precios en pesos con formato colombiano;
    tasas en %; conteos sin separador de miles (Streamlit usaría la coma de EE. UU., que aquí se lee como decimal)."""
    df = df.copy()
    config = dict(column_config or {})
    for c in ("precio_base", "precio_base_total"):
        if c in df:
            df[c] = df[c].map(pesos)
    for c in PORCENTUALES & set(df.columns):
        df[c] = pd.to_numeric(df[c], errors="coerce") * 100
    for c in df.columns:
        if c not in config and pd.api.types.is_numeric_dtype(df[c]) and c not in PORCENTUALES:
            config[c] = st.column_config.NumberColumn(format="%d")
        elif isinstance(config.get(c), str) and pd.api.types.is_numeric_dtype(df[c]) and c not in PORCENTUALES:
            config[c] = st.column_config.NumberColumn(config[c], format="%d")
    alto = height or min(38 + 35 * max(len(df), 1), 560)
    st.dataframe(df, use_container_width=True, hide_index=kw.pop("hide_index", True), column_config=config,
                 height=alto, **kw)


def barras_h(etiquetas, valores, colores, titulo, formato=pct, linea=None, texto_linea=None, alto=None):
    """Barras horizontales con el valor escrito al final de cada una (la cifra se lee sin adivinar en el eje)."""
    fig = go.Figure(go.Bar(x=valores, y=etiquetas, orientation="h", marker_color=colores,
                           text=[formato(v) for v in valores], textposition="outside", cliponaxis=False,
                           textfont=dict(color=TINTA), hovertemplate="%{y}: %{text}<extra></extra>"))
    if linea is not None:
        fig.add_vline(x=linea, line_dash="dot", line_color=GRIS_OSC,
                      annotation_text=texto_linea, annotation_position="top", annotation_font_color=TINTA_2)
    fig.update_layout(title=titulo, height=alto or 90 + 46 * len(etiquetas), showlegend=False,
                      xaxis=dict(tickformat=".0%" if formato is pct else None, range=[0, max(valores) * 1.25]),
                      yaxis=dict(automargin=True))
    return fig


# ---------------------------------------------------------------------- tamaño de la desviación
TAMANOS = ["Leve", "Moderada", "Alta", "Muy alta"]
EXPLICA_TAMANO = ("**Tamaño de la desviación** (la más grave entre valor y plazo agregados): "
                  "**Leve** < 10 % · **Moderada** 10–30 % · **Alta** 30–45 % del valor o 30–100 % del plazo · "
                  "**Muy alta** ≥ 45 % del valor (cerca del tope legal del 50 %, Ley 80 art. 40) o el plazo se duplicó.")


def banda(pv, pp):
    nv = None if vacio(pv) else 1 if pv < .10 else 2 if pv < .30 else 3 if pv < .45 else 4
    npl = None if vacio(pp) else 1 if pp < .10 else 2 if pp < .30 else 3 if pp < 1 else 4
    n = max([x for x in (nv, npl) if x is not None], default=None)
    return "Sin medir" if n is None else TAMANOS[n - 1]


def estado_hoy(r):
    """Lo que pasó DESPUÉS de la firma (seguimiento diario), separado del riesgo estimado AL FIRMAR."""
    if not r.get("ya_desviado"):
        return "🔔 Alerta: aún sin desviación"
    partes = []
    if (r.get("n_adiciones_valor") or 0) > 0:
        partes.append("adición" + ("" if vacio(r.get("pct_valor_adicionado")) else f" +{100 * r['pct_valor_adicionado']:.0f} % valor"))
    if (r.get("dias_adicionados") or 0) > 0:
        partes.append("prórroga" + ("" if vacio(r.get("pct_plazo_adicionado")) else f" +{100 * r['pct_plazo_adicionado']:.0f} % plazo"))
    tam = r.get("tamano") or banda(r.get("pct_valor_adicionado"), r.get("pct_plazo_adicionado"))
    return f"✔ Ya se desvió ({tam}): " + ", ".join(partes)


COLS_TABLA = {"riesgo": barra("Riesgo al firmar"),
              "precio_base": st.column_config.TextColumn("Precio base (pesos)", width="medium"),
              "fecha_de_firma": st.column_config.DatetimeColumn("Firma", format="YYYY-MM-DD"),
              "motivo_1": st.column_config.TextColumn("Motivo principal", width="large"),
              "nombre_entidad": "Entidad", "tipo_de_contrato": "Tipo", "departamento": "Departamento",
              "anio_firma": "Año", "id_contrato": "ID contrato",
              "Estado hoy": st.column_config.TextColumn("Estado hoy", width="large")}
TXT_RIESGO = ("probabilidad calibrada que da el modelo operativo (LightGBM entrenado con 2021–2023) usando solo lo que "
              "se sabía el día de la firma; columna `riesgo` de la tabla `contratos_riesgo`")
TXT_DESVIO = ("tiene en SECOP II al menos una «Adición en el valor» (dataset Adiciones, cb9c-h8sn) o días de prórroga "
              "(dataset Contratos, jbjy-vk9h); lo revisa cada madrugada el seguimiento (tabla `desviaciones_observadas`)")

# ---------------------------------------------------------------------- barra lateral: dos públicos
AUDITOR = ["Bandeja de hoy", "Consultar un contrato", "Priorizar auditorías", "Mapa por departamento", "Entidades",
           "Cómo leer este tablero"]
TECNICO = ["🔧 Evidencia: prueba 2024", "🔧 Modelo en operación", "🔧 Costo-beneficio del modelo",
           "🔧 Qué aprende el modelo", "🔧 Metodología y fuentes"]
if "vista_tecnica" not in st.session_state:
    st.session_state["vista_tecnica"] = st.query_params.get("vista") == "tecnica"
st.sidebar.title("🚦 Señal Temprana")
st.sidebar.caption("Riesgo de adición en valor o prórroga, estimado **el día de la firma** · SECOP II")
pagina = st.sidebar.radio("Sección", AUDITOR + (TECNICO if st.session_state["vista_tecnica"] else []))
fr = get("/frescura")
ua, us = fr.get("ultima_actualizacion") or {}, fr.get("ultimo_seguimiento") or {}
st.sidebar.divider()
st.sidebar.markdown(f"**Datos al día:** última firma cargada **{str(fr.get('ultima_firma'))[:10]}**  \n"
                    f"Contratos nuevos: {str(ua.get('ejecutada', ''))[:16].replace('T', ' ')} ({ua.get('tipo', '—')})  \n"
                    f"Seguimiento de desviaciones: {str(us.get('ejecutada', 'pendiente'))[:16].replace('T', ' ')}  \n"
                    f"Vigentes vigilados: **{num(fr.get('contratos_vigentes', 0))}** · ya desviados: "
                    f"**{num(fr.get('vigentes_ya_desviados', 0))}**  \n"
                    f"Modelo: corte {fr.get('fecha_corte_modelo')}")
try:   # vigilancia mínima de la operación: si la corrida diaria no ha pasado en 30 horas, se avisa en pantalla
    _ult = pd.Timestamp((us or ua).get("ejecutada"))
    if (pd.Timestamp.now(tz="UTC") - _ult.tz_convert("UTC")).total_seconds() > 30 * 3600:
        st.sidebar.error("⚠️ La actualización diaria no ha corrido en más de 30 horas: los datos pueden estar atrasados.")
except (TypeError, ValueError):
    pass
with st.sidebar.expander("Equipo técnico"):
    st.toggle("Mostrar las páginas del modelo", key="vista_tecnica",
              help="Desempeño, costo-beneficio y metodología. Pensado para el equipo de datos, no para el auditor. "
                   "También se abre con ?vista=tecnica al final de la dirección.")

m = get("/metricas")
modelos = {r["modelo"]: r for r in m["prueba_2024"]}
gbm, azar = modelos["LightGBM"], modelos["Azar"]
vo = (m.get("operativo") or {}).get("validacion") or {}
_op = {r["modelo"]: r for r in vo.get("tabla", [])}.get("LightGBM operativo (2021-2023)")
TASA_HABITUAL = _op["tasa_base"] if _op else gbm["tasa_base"]
TXT_HABITUAL = ("contratos firmados en 2025–2026 que ya terminaron" if _op else "contratos de 2024")


def grafico_por_que(idc):
    """Por qué el modelo dio ese riesgo: contribuciones SHAP del contrato (solo si está en la base)."""
    try:
        r = get(f"/contratos/{idc}")
    except requests.HTTPError:
        return
    imp = {x["variable"]: x["nombre"] for x in get("/importancia")}
    s = pd.Series(r["contribuciones"]).drop("id_contrato", errors="ignore").astype(float)
    s = s.rename(index=imp).sort_values(key=abs, ascending=False).head(10)[::-1]
    fig = go.Figure(go.Bar(x=s.values, y=s.index, orientation="h", marker_color=[ROJO if v > 0 else AZUL for v in s.values],
                           hovertemplate="%{y}: %{x:+.2f}<extra></extra>"))
    fig.add_vline(x=0, line_color=GRIS_CLARO)
    fig.update_layout(title="Por qué: en rojo lo que sube el riesgo, en azul lo que lo baja", height=420, showlegend=False,
                      xaxis_title="Empuje sobre el riesgo (más largo = pesa más)", yaxis=dict(automargin=True))
    grafico(fig)
    fuente("valores SHAP del modelo operativo para este contrato (tabla `contribuciones_shap`, los calcula LightGBM "
           "con `pred_contrib`). Están en log-odds: no son puntos porcentuales, sirven para comparar qué pesa más. "
           "Explican la estimación del modelo; no prueban irregularidad.")


def mostrar_resultado(r, clave):
    """Tarjeta de un contrato puntuado (consulta en vivo)."""
    f = r["ficha"]
    a = st.columns([1.2, 1, 1, 1])
    a[0].metric("Riesgo de adición o prórroga", pct(r["riesgo"]), help="De 100 contratos con este puntaje, "
                "aproximadamente este número terminó con adición en valor o prórroga.")
    a[1].metric("Nivel", nivel(r["riesgo"]), help="Alto ≥ 50 % · Medio 30–50 % · Bajo < 30 %.")
    a[2].metric("Tasa habitual", pct(TASA_HABITUAL), help=f"Qué parte de los {TXT_HABITUAL} se desvió.")
    a[3].metric("Precio base (millones de pesos)", en_millones(f.get("precio_base")),
                help=f"Presupuesto oficial del proceso: {pesos(f.get('precio_base'))}")
    fuente(f"riesgo = {TXT_RIESGO}; aquí las variables se calcularon EN ESTE MOMENTO con SECOP (datasets Contratos "
           f"jbjy-vk9h y Procesos p6dx-8zbt) con el mismo código del entrenamiento. Tasa habitual = {TXT_HABITUAL} "
           "con adición o prórroga (archivo de métricas del modelo).")
    st.markdown(f"**{f.get('nombre_entidad')}** · firmado {str(f.get('fecha_de_firma'))[:10]} · "
                f"{r['variables'].get('tipo_de_contrato')} · {r['variables'].get('modalidad_de_contratacion')} · "
                f"{r['variables'].get('departamento')}")
    if f.get("objeto"):
        st.caption(f"Objeto: {f['objeto'][:300]}")
    if f.get("url_secop"):
        st.markdown(f"[Abrir el expediente en SECOP II ↗]({f['url_secop']})")
    c1, c2 = st.columns(2)
    c1.markdown("**Lo que SUBE el riesgo**")
    for t in r.get("motivos_sube", []):
        c1.markdown(f"- 🔺 {t}")
    c2.markdown("**Lo que lo BAJA**")
    for t in r.get("motivos_baja", []):
        c2.markdown(f"- 🔻 {t}")
    st.caption("Los motivos son las 3 variables que más empujan el riesgo de este contrato (SHAP), escritas con plantillas "
               "de texto fijas (archivo `comun/explicaciones.py`) y el valor real del contrato. No las redacta una IA.")
    d = r.get("desenlace")
    if d:
        v0 = r["variables"]
        valor_adj = (f.get("precio_base") or 0) * (1 - (v0.get("descuento_adjudicacion") or 0))
        pv = (d["valor_actual"] / valor_adj - 1) if d.get("adiciones_en_valor") and d.get("valor_actual") and valor_adj > 0 else None
        pv = pv if pv is not None and 0 <= pv <= 5 else None
        dur = v0.get("duracion_pactada_dias")
        pp = (d["dias_adicionados"] / dur) if d.get("dias_adicionados") and dur else None
        if d.get("ya_desviado"):
            txt = (f"**Estado hoy (SECOP en este momento): ✔ ya se desvió.** {d['adiciones_en_valor']} adición(es) en valor"
                   + (f" (≈ +{100 * pv:.0f} % del valor adjudicado)" if pv is not None else "")
                   + f" · {int(d.get('dias_adicionados') or 0)} días de prórroga"
                   + (f" (+{100 * pp:.0f} % del plazo)" if pp is not None else "") + f" · estado: {d.get('estado_contrato')}.")
            txt += f" **Tamaño: {banda(pv, pp)}.**"
            if pv is not None and pv >= 0.45:
                txt += " ⚠️ **Cerca o por encima del tope legal de adición del 50 %** (Ley 80 de 1993, art. 40)."
            st.warning(txt)
            st.caption(EXPLICA_TAMANO)
        else:
            st.success(f"**Estado hoy (SECOP en este momento): 🔔 aún sin adición ni prórroga** · estado: "
                       f"{d.get('estado_contrato')}. Si el riesgo es alto, todavía se está a tiempo de hacer seguimiento.")
        fuente("% del valor = valor actual del contrato ÷ valor adjudicado (precio base × (1 − descuento)) − 1. "
               "% del plazo = días de prórroga ÷ plazo pactado. Consultado en vivo en Adiciones y Contratos.")
    with st.expander("🔍 ¿Qué pesa en esta alerta? Explorar cambiando condiciones", expanded=False):
        st.caption("Los tres campos traen los datos REALES de este contrato. Cambie uno, pulse Recalcular y vea cuánto "
                   "se mueve el riesgo: así se entiende qué pesa en la alerta. Sirve también para revisar procesos "
                   "parecidos ANTES de firmar. Es lo que el modelo asocia en los datos, no una relación causal.")
        v = r["variables"]
        sin_plazo = vacio(v.get("duracion_pactada_dias"))
        dur0 = 180 if sin_plazo else int(v["duracion_pactada_dias"])
        ofe0 = int(v.get("proveedores_unicos_con") or 1)
        pb0 = float(math.expm1(v["log_precio_base"]) / 1e6) if v.get("log_precio_base") else 100.0
        s1, s2, s3 = st.columns(3)
        dur = s1.number_input("Plazo pactado (días)" + (" · NO REPORTADO, pruebe un valor" if sin_plazo else ""),
                              1, 7300, min(dur0, 7300), key=f"d{clave}",
                              help="Cuánto tiempo se pactó para ejecutar el contrato al firmarlo. Plazos largos se "
                                   "asocian con más prórrogas." + (" Este proceso no lo reportó en SECOP: 180 es solo un "
                                                                   "valor de partida para explorar." if sin_plazo else ""))
        ofe = s2.number_input("Oferentes que se presentaron", 1, max(1000, ofe0), ofe0, key=f"o{clave}",
                              help="Cuántas empresas o personas distintas presentaron oferta en el proceso "
                                   "(campo proveedores_unicos_con de SECOP). 1 = oferente único, sin competencia.")
        pb = s3.number_input("Precio base (millones de pesos)", 0.0, max(1e7, pb0), float(round(pb0)), step=1.0,
                             key=f"p{clave}", format="%.0f",
                             help="Presupuesto oficial del proceso antes de ofertar, en millones de pesos (sin "
                                  f"decimales). Ejemplo: 250 = $ 250.000.000. Valor real: {pesos(pb0 * 1e6)}.")
        if st.button("Recalcular", key=f"b{clave}"):
            sim = post("/simular", {"variables": v, "cambios": {"duracion_pactada_dias": dur, "proveedores_unicos_con": ofe,
                                                                 "log_precio_base": math.log1p(max(pb, 0.001) * 1e6)}})
            st.metric("Riesgo simulado", pct(sim["riesgo_simulado"]), delta=f"{num(100 * sim['cambio'], 0)} puntos",
                      delta_color="inverse")
            st.caption(sim["advertencia"])


# ---------------------------------------------------------------------- mapa
REGIONES = ["Andina", "Caribe", "Pacífica", "Orinoquía", "Amazonía", "Insular"]
METRICAS_MAPA = {
    "Riesgo medio estimado al firmar": ("riesgo_medio", True,
                                        "promedio de la columna `riesgo` de TODOS los contratos del departamento "
                                        "(terminados y en ejecución) con los filtros elegidos."),
    "Alertas abiertas (en ejecución, riesgo alto, aún sin desviación)": (
        "alertas_vigentes", False, "conteo de contratos aún en ejecución (`censurado = 1`) con riesgo ≥ 50 % que hoy NO "
                                   "tienen adición ni prórroga: donde todavía se está a tiempo."),
    "Se desviaron de verdad (contratos terminados)": (
        "tasa_observada", True, "de los contratos que ya terminaron (fin pactado ≥ 90 días antes del corte del modelo), "
                                "qué parte tuvo adición en valor o prórroga registrada en SECOP (columna `y`)."),
    "Vigentes que ya se desviaron": ("vigentes_ya_desviados", True,
                                     "de los contratos aún en ejecución, qué parte ya tiene adición o prórroga hoy "
                                     "(seguimiento diario)."),
    "Número de contratos": ("contratos", False, "cuántos contratos del alcance hay en cada departamento."),
}


@st.cache_data
def geojson_departamentos():
    """Límites departamentales (DANE). Fuente y tratamiento en el propio archivo (campo "fuente")."""
    return json.loads((Path(__file__).parent / "datos" / "colombia_departamentos.geojson").read_text(encoding="utf-8"))


def encuadre(features, ancho_px=680, alto_px=640):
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


def ponderado(d, v, w):
    w_ = d[w].fillna(0)
    return (d[v].fillna(0) * w_).sum() / w_.sum() if w_.sum() else None


def aviso_en_muestra(anio):
    """Los años 2021-2023 los vio el modelo operativo al entrenar: ahí lo estimado se parece a lo observado por
    construcción. La comparación honesta es con contratos que no usó (2025-2026)."""
    if anio in (None, "Todos") or int(anio) <= 2024:
        st.warning("⚠️ Con contratos de 2021–2023 (entrenamiento) o 2024 (calibración), lo estimado se parece a lo "
                   "observado porque el modelo YA los vio. Para juzgar al modelo use 2025 o 2026.")


# ====================================================================== páginas del AUDITOR
if pagina == "Bandeja de hoy":
    st.title("Bandeja de hoy: contratos que llegaron a SECOP II")
    st.caption("Se actualiza sola cada madrugada: trae los contratos nuevos (también los que se publicaron tarde) y "
               "revisa cuáles ya tuvieron adición o prórroga. Ordenada de mayor a menor riesgo: empiece por arriba.")
    c = st.columns([1, 1, 1, 1.4])
    dias = c[0].selectbox("Llegados en los últimos", [1, 3, 7, 15, 30], index=2, format_func=lambda d: f"{d} días")
    f = get("/filtros")
    tipo = c[1].selectbox("Tipo", ["Todos"] + f["tipo_de_contrato"])
    dep = c[2].selectbox("Departamento", ["Todos"] + f["departamento"])
    est = c[3].radio("Mostrar", ["Solo alertas (aún sin desviación)", "Todos", "Ya desviados"], horizontal=False)
    estado = {"Solo alertas (aún sin desviación)": "alerta", "Ya desviados": "desviado"}.get(est)
    b = get("/bandeja", dias=dias, tipo=tipo, departamento=dep, estado=estado, limite=1000)
    rs = b["resumen"]
    k = st.columns(4)
    k[0].metric("Contratos en la ventana", f"{num(rs['firmados'])}")
    k[1].metric("Riesgo alto (≥ 50 %)", f"{num(rs['riesgo_alto'])}")
    k[2].metric("Publicados tarde", f"{num(rs.get('publicados_tarde') or 0)}", help="Firmados más de 3 días antes de llegar a SECOP II.")
    k[3].metric("Ya se desviaron", f"{num(rs.get('ya_desviados') or 0)}")
    fuente(f"contratos cuya llegada (el día en que el sistema los cargó; si venían en el corte, su firma) cae entre el "
           f"{str(rs['desde'])[:10]} y el {str(rs['hasta'])[:10]}. Riesgo = {TXT_RIESGO}. «Ya se desviaron» = {TXT_DESVIO}. "
           f"Tasa habitual de desviación: {pct(TASA_HABITUAL)} ({TXT_HABITUAL}).")
    df = pd.DataFrame(b["contratos"])
    if df.empty:
        st.info("No hay contratos en esa ventana con esos filtros.")
    else:
        df["Nivel"] = df["riesgo"].map(nivel)
        df["Estado hoy"] = df.apply(lambda r: estado_hoy(r.to_dict()), axis=1)
        vista = df[["id_contrato", "Nivel", "riesgo", "Estado hoy", "nombre_entidad", "tipo_de_contrato", "departamento",
                    "fecha_de_firma", "precio_base", "motivo_1"]]
        tabla(vista, COLS_TABLA, height=520)
        st.download_button("Descargar la bandeja (CSV)", vista.to_csv(index=False).encode("utf-8"), "bandeja_senal_temprana.csv")
        st.caption("Para ver el detalle y explorar, copie el ID en «Consultar un contrato».")

elif pagina == "Consultar un contrato":
    st.title("Consultar cualquier contrato de SECOP II")
    st.caption("Pegue el ID del contrato (CO1.PCCNTR…) o el enlace del proceso en SECOP. El sistema lo busca **en este "
               "momento** en datos.gov.co, calcula sus variables con el mismo código del entrenamiento y lo puntúa.")
    ref = st.text_input("ID o enlace", placeholder="CO1.PCCNTR.10185638  ·  https://community.secop.gov.co/...noticeUID=CO1.NTC...")
    if st.button("Consultar", type="primary") and ref:
        with st.spinner("Consultando SECOP II en vivo…"):
            try:
                st.session_state["consulta"] = requests.get(f"{API}/consultar", params={"ref": ref}, timeout=120)
            except requests.RequestException as e:
                st.session_state["consulta"] = None
                st.error(f"No pude conectar con la API: {e}")
    resp = st.session_state.get("consulta")
    if resp is not None:
        if resp.status_code != 200:
            st.warning(resp.json().get("detail", "No se pudo consultar."))
        else:
            data = resp.json()
            st.caption(f"Consultado en vivo: {data['consultado']}")
            for i, r in enumerate(data["resultados"]):
                st.divider()
                st.subheader(r["ficha"]["id_contrato"])
                if r.get("fuera_de_alcance"):
                    st.warning(r["mensaje"])
                    continue
                mostrar_resultado(r, f"c{i}")
                if r.get("en_base"):
                    eb = r["en_base"]
                    st.caption(f"Este contrato también está en la base (origen: {eb['origen']}), con riesgo "
                               f"{pct(eb['riesgo'])} calculado con el historial exacto a su fecha de firma. "
                               "El riesgo es lo que se podía saber al firmar; el estado hoy es lo que pasó después.")
                    grafico_por_que(r["ficha"]["id_contrato"])

elif pagina == "Priorizar auditorías":
    st.title("Priorizar auditorías: contratos de mayor a menor riesgo")
    st.caption("La lista que una oficina de control usaría para planear: filtre y descargue. Para hacer seguimiento "
               "a tiempo, marque «Solo vigentes» y «Solo los que aún no se han desviado».")
    f = get("/filtros")
    c = st.columns(4)
    anio = c[0].selectbox("Año de firma", ["Todos"] + f["anio_firma"], index=len(f["anio_firma"]))
    tipo = c[1].selectbox("Tipo", ["Todos"] + f["tipo_de_contrato"])
    dep = c[2].selectbox("Departamento", ["Todos"] + f["departamento"])
    n = c[3].number_input("Cuántos", 10, 5000, 200, step=50)
    v1, v2 = st.columns(2)
    vig = v1.checkbox("Solo contratos vigentes (aún en ejecución)")
    alerta = v2.checkbox("Solo los que aún no se han desviado")
    df = pd.DataFrame(get("/ranking", anio=anio, tipo=tipo, departamento=dep, limite=n, solo_vigentes=vig,
                          estado="alerta" if alerta else None))
    if df.empty:
        st.info("Sin contratos con esos filtros.")
    else:
        df["Nivel"] = df["riesgo"].map(nivel)
        df["Estado hoy"] = df.apply(lambda r: estado_hoy(r.to_dict()), axis=1)
        vista = df[["id_contrato", "Nivel", "riesgo", "Estado hoy", "nombre_entidad", "tipo_de_contrato", "departamento",
                    "anio_firma", "precio_base", "motivo_1"]]
        tabla(vista, COLS_TABLA)
        st.download_button("Descargar CSV", vista.to_csv(index=False).encode("utf-8"), "ranking_senal_temprana.csv")
        hist = df[df.censurado == 0]
        if len(hist):
            st.markdown(f"De estos **{num(len(hist))}** contratos que ya terminaron, **{pct(hist.y.mean())}** se desvió "
                        f"(tasa habitual: {pct(TASA_HABITUAL)}).")
            fuente("contratos de la lista con fin pactado al menos 90 días antes del corte del modelo; se cuenta la "
                   "columna `y` (1 = tuvo adición en valor o prórroga en SECOP al corte).")
            if anio in ("Todos",) or int(anio) <= 2024:
                st.caption("⚠️ Para 2021–2024 esta cifra es optimista: el modelo operativo entrenó o se calibró con "
                           "esos años. La prueba honesta está en las páginas técnicas.")
        st.subheader("Ver el detalle de un contrato de la lista")
        idc = st.selectbox("Contrato", df["id_contrato"], format_func=lambda i: f"{i} · {nivel(df.set_index('id_contrato').riesgo[i])}")
        c = df.set_index("id_contrato").loc[idc]
        st.markdown(f"**{c['nombre_entidad']}** · {c['tipo_de_contrato']} · {c['departamento']} · firmado "
                    f"{str(c['fecha_de_firma'])[:10]} · riesgo **{pct(c['riesgo'])}** · {estado_hoy(c.to_dict())}")
        for t in (c.get("motivo_1"), c.get("motivo_2"), c.get("motivo_3")):
            if t:
                st.markdown(f"- 🔺 {t}")
        grafico_por_que(idc)

elif pagina == "Mapa por departamento":
    st.title("Mapa del riesgo por departamento")
    st.caption("Escoja qué colorear, filtre por año y tipo, y seleccione regiones o departamentos para compararlos. "
               "Pase el cursor sobre un departamento para ver sus cifras.")
    gj = geojson_departamentos()
    region_de = {ft["id"]: ft["properties"]["region"] for ft in gj["features"]}
    f = get("/filtros")
    c = st.columns([1, 1, 2])
    anio = c[0].selectbox("Año de firma", ["Todos"] + f["anio_firma"])
    tipo = c[1].selectbox("Tipo de contrato", ["Todos"] + f["tipo_de_contrato"])
    met = c[2].selectbox("Qué colorear", list(METRICAS_MAPA))
    col, es_tasa, ayuda = METRICAS_MAPA[met]
    s1, s2 = st.columns([1, 2])
    regiones = s1.multiselect("Regiones", REGIONES, default=REGIONES)
    candidatos = sorted(d for d, r in region_de.items() if r in regiones)
    elegidos = s2.multiselect("Departamentos (vacío = todos los de las regiones elegidas)", candidatos)
    sel = elegidos or candidatos
    d = pd.DataFrame(get("/territorio", anio=anio, tipo=tipo))
    if d.empty or not sel:
        st.info("Sin datos para esa selección.")
        st.stop()
    d["region"] = d["departamento"].map(region_de)
    sin_mapa = d[d["region"].isna()]
    d_sel = d[d["departamento"].isin(sel)].copy()

    k = st.columns(5)
    k[0].metric("Contratos", num(d_sel["contratos"].sum()))
    k[1].metric("Riesgo medio al firmar", pct(ponderado(d_sel, "riesgo_medio", "contratos")))
    k[2].metric("Se desviaron (terminados)", pct(ponderado(d_sel, "tasa_observada", "terminados")))
    k[3].metric("Alertas abiertas", num(d_sel["alertas_vigentes"].sum()),
                help="Contratos en ejecución con riesgo alto (≥ 50 %) que aún no tienen adición ni prórroga.")
    k[4].metric("Vigentes que ya se desviaron", pct(ponderado(d_sel, "vigentes_ya_desviados", "vigentes")))
    fuente("endpoint `/territorio` sobre la vista `v_contratos`, agrupado por la columna `departamento` de SECOP. "
           "Las tarjetas de la selección son promedios ponderados por el número de contratos de cada departamento "
           "(un departamento grande pesa más que uno pequeño).")

    fig = go.Figure()
    fondo = [x for x in candidatos if x not in set(d_sel["departamento"])]
    if fondo:
        fig.add_trace(go.Choroplethmapbox(geojson=gj, locations=fondo, z=[0] * len(fondo), showscale=False,
                                          colorscale=[[0, "#e1e0d9"], [1, "#e1e0d9"]], marker_opacity=0.7,
                                          marker_line_color="white", marker_line_width=0.6, hoverinfo="skip"))
    hover = ("<b>%{location}</b> · %{customdata[0]}<br>Contratos: %{customdata[1]:,.0f}<br>"
             "Riesgo medio al firmar: %{customdata[2]:.0%}<br>Se desviaron (terminados): %{customdata[3]:.0%}<br>"
             "Alertas abiertas: %{customdata[4]:,.0f}<br>Vigentes ya desviados: %{customdata[5]:.0%}<extra></extra>")
    fig.add_trace(go.Choroplethmapbox(
        geojson=gj, locations=d_sel["departamento"], z=d_sel[col], colorscale="OrRd", marker_opacity=0.85,
        marker_line_color="white", marker_line_width=0.8,
        colorbar=dict(title=met.split(" (")[0], tickformat=".0%" if es_tasa else ",.0f", len=0.75),
        customdata=d_sel[["region", "contratos", "riesgo_medio", "tasa_observada", "alertas_vigentes",
                          "vigentes_ya_desviados"]].fillna(0).values,
        hovertemplate=hover))
    centro, zoom = encuadre([ft for ft in gj["features"] if ft["id"] in set(sel) | set(fondo)])
    fig.update_layout(height=640, margin=dict(l=0, r=0, t=0, b=0), mapbox_style="white-bg",
                      mapbox_center=centro, mapbox_zoom=zoom, paper_bgcolor="rgba(0,0,0,0)")
    grafico(fig)
    fuente(f"color = {ayuda} Más oscuro = más alto. Límites departamentales del DANE (simplificados).")
    if len(sin_mapa):
        st.caption(f"{num(sin_mapa['contratos'].sum())} contratos con departamento «No Definido» en SECOP no aparecen "
                   "en el mapa (sí se cuentan en la tabla).")

    st.subheader("Comparación de la selección")
    reg = d_sel.assign(_v=d_sel[col].fillna(0) * (d_sel["contratos"] if es_tasa else 1))
    reg = reg.groupby("region", as_index=False)[["_v", "contratos"]].sum()
    reg["valor"] = reg["_v"] / reg["contratos"] if es_tasa else reg["_v"]
    reg = reg.sort_values("valor")
    if len(reg) > 1:
        grafico(barras_h(reg["region"].tolist(), reg["valor"].tolist(), NARANJAS[2], f"Por región: {met.split(' (')[0].lower()}",
                         formato=pct if es_tasa else num))
    vista = d_sel.sort_values(col, ascending=False)[
        ["departamento", "region", "contratos", "riesgo_medio", "tasa_observada", "alertas_vigentes",
         "vigentes_ya_desviados", "desviaciones_muy_altas", "precio_base_total"]]
    tabla(vista, {"departamento": "Departamento", "region": "Región", "contratos": "Contratos",
                  "riesgo_medio": barra("Riesgo medio al firmar"), "tasa_observada": barra("Se desviaron (terminados)"),
                  "alertas_vigentes": "Alertas abiertas", "vigentes_ya_desviados": barra("Vigentes ya desviados"),
                  "desviaciones_muy_altas": "Desviaciones muy altas",
                  "precio_base_total": st.column_config.TextColumn("Precio base total (pesos)", width="medium")})
    st.download_button("Descargar (CSV)", vista.to_csv(index=False).encode("utf-8"), "territorio_senal_temprana.csv")
    st.caption("Un departamento con pocos contratos tiene cifras inestables: mire la columna «Contratos» antes de "
               "comparar. «Desviaciones muy altas» = adición ≥ 45 % del valor o plazo duplicado.")

elif pagina == "Entidades":
    st.title("Entidades con mayor riesgo medio")
    mc = st.slider("Mínimo de contratos de la entidad", 5, 200, 30)
    e = pd.DataFrame(get("/entidades", min_contratos=mc, limite=100))
    tabla(e, {"nombre_entidad": st.column_config.TextColumn("Entidad", width="large"), "nit_entidad": "NIT",
              "departamento": "Departamento", "contratos": "Contratos",
              "riesgo_medio": barra("Riesgo medio"), "tasa_observada": barra("Se desvió (terminados)"),
              "contratos_top10": "En el 10 % más riesgoso de su año"})
    fuente("vista `resumen_entidades`, agrupada por NIT de la entidad. Riesgo medio = promedio de `riesgo` de todos "
           "sus contratos; «Se desvió» = qué parte de sus contratos terminados tuvo adición o prórroga (`y`); "
           "«En el 10 % más riesgoso» = cuántos de sus contratos quedaron en el percentil 90 o más de su año de firma.")
    if not e.empty:
        nit = st.selectbox("Ver detalle", e.nit_entidad, format_func=lambda n: e.set_index("nit_entidad").nombre_entidad[n])
        tabla(pd.DataFrame(get(f"/entidades/{nit}")["top_contratos"]), COLS_TABLA)

elif pagina == "Cómo leer este tablero":
    st.title("Cómo leer este tablero")
    st.markdown(f"""
**Qué hace.** Para cada contrato de obra, interventoría, consultoría, suministros o compraventa de SECOP II estima, con
lo que se sabía **el día de la firma**, la probabilidad de que termine con **adición en valor** o **prórroga**.

**Dos datos distintos por contrato.**
- **Riesgo al firmar**: lo calcula el modelo una vez y no cambia. Es una alerta para priorizar, no una acusación.
- **Estado hoy**: lo que pasó después. 🔔 *Alerta* = aún sin adición ni prórroga (todavía se puede actuar).
  ✔ *Ya se desvió* = ya tiene adición o prórroga en SECOP, con su tamaño.

**Niveles.** 🔴 Alto ≥ 50 % · 🟠 Medio 30–50 % · 🟢 Bajo < 30 %. Como referencia, el {pct(TASA_HABITUAL)} de los
{TXT_HABITUAL} se desvió.

**Tamaño de la desviación.** {EXPLICA_TAMANO.replace('**Tamaño de la desviación** ', '')}

**Por dónde empezar.**
1. *Bandeja de hoy* con «Solo alertas»: lo que llegó en la semana y aún está a tiempo.
2. *Consultar un contrato*: cualquier ID o enlace de SECOP, en vivo; muestra por qué el riesgo es alto.
3. *Priorizar auditorías* y *Mapa*: para planear dónde y qué revisar; ambos se descargan en CSV.

**Cómo leer «De dónde sale».** Debajo de cada cifra se dice qué contratos entran, qué se cuenta y de qué tabla viene.

**Límites.** Muchas adiciones son legítimas. El sistema solo ve lo que las entidades registran en SECOP: una entidad
que no registra parece sana. La exploración «¿qué pesa?» muestra asociaciones del modelo, no causas.
""")

# ====================================================================== páginas del EQUIPO TÉCNICO
elif pagina == "🔧 Evidencia: prueba 2024":
    st.title("Evidencia: ¿qué tan bien anticipa el modelo? (prueba 2024)")
    st.markdown("El **modelo de evaluación** se entrenó con 2021–2022, eligió su configuración con 2023 y se midió "
                f"**una sola vez** con los {num(m['filas']['prueba'])} contratos de 2024 ya terminados, que nunca vio.")
    c = st.columns(4)
    c[0].metric("Tasa base 2024", pct(gbm["tasa_base"]), help="Lo que acierta el azar.")
    c[1].metric("Precisión en el 10 % más riesgoso", pct(gbm["precision_top10"], 1), delta=f"{num(gbm['lift_top10'], 1)}× el azar")
    c[2].metric("Precisión en el 5 % más riesgoso", pct(gbm["precision_top5"], 1), delta=f"{num(gbm['lift_top5'], 1)}× el azar")
    c[3].metric("Desviaciones capturadas auditando el 10 %", pct(gbm["recall_top10"]))
    st.markdown(f"**En palabras simples:** revisando 1 de cada 10 contratos, escogidos con el modelo, se encuentran "
                f"**{100 * gbm['precision_top10']:.0f} desviados de cada 100 revisados**; al azar, **{100 * azar['precision_top10']:.0f}**.")
    fuente("archivo `metricas.json` del entrenamiento (sección `prueba_2024`). Precisión top 10 % = se ordenan los "
           f"{num(m['filas']['prueba'])} contratos de 2024 por puntaje, se toman los {num(round(m['filas']['prueba'] * 0.1))} "
           "de arriba y se cuenta qué parte tiene `y = 1`. Recall = qué parte de TODOS los desviados del año quedó en ese 10 %.")
    orden = ["Azar", "Regla: historial de la entidad", "Regla: tipo de contrato", "Regresión logística", "LightGBM"]
    filas = [modelos[o] for o in orden if o in modelos]
    grafico(barras_h([NOMBRES_MODELO.get(r["modelo"], r["modelo"]) for r in filas], [r["precision_top10"] for r in filas],
                     [COLOR_MODELO[r["modelo"]] for r in filas], "Desviados por cada 100 revisados (10 % más riesgoso, 2024)",
                     formato=lambda v: pct(v, 1), linea=gbm["tasa_base"], texto_linea="tasa base"))
    st.caption("Azul = el modelo; gris oscuro = regresión logística; gris = reglas simples que un auditor aplicaría sin modelo.")

    ck = m["curva_k"]
    fig = go.Figure()
    estilos = {"Azar": (GRIS_CLARO, 2, "dot"), "Regla: historial de la entidad": (GRIS, 2, None),
               "Regresión logística": (GRIS_OSC, 2, None), "LightGBM": (AZUL, 4, None)}
    for n_, (color, ancho, guion) in estilos.items():
        if n_ in ck:
            fig.add_scatter(x=[100 * f for f in ck["fracciones"]], y=ck[n_], name=NOMBRES_MODELO.get(n_, n_), mode="lines",
                            line=dict(color=color, width=ancho, dash=guion),
                            hovertemplate="Auditando el %{x:.0f} %: %{y:.1%}<extra>" + NOMBRES_MODELO.get(n_, n_) + "</extra>")
    fig.add_vline(x=10, line_dash="dot", line_color=GRIS, annotation_text="10 %", annotation_font_color=TINTA_2)
    fig.update_layout(title="Si se audita más, la precisión baja: ¿cuánto? (2024)", xaxis_title="% de contratos auditados (los de mayor riesgo)",
                      yaxis_title="% que se desvió", yaxis_tickformat=".0%", height=420, hovermode="x unified")
    grafico(fig)
    fuente("`metricas.json` → `curva_k`: la misma cuenta de arriba repetida para auditar del 1 % al 50 % de 2024.")

    pt = pd.DataFrame(m["por_tipo_lightgbm"]).sort_values("tasa_base")
    fig = go.Figure()
    for _, r in pt.iterrows():
        fig.add_scatter(x=[r.tasa_base, r.precision_top10], y=[r.tipo] * 2, mode="lines", line=dict(color=GRIS_CLARO, width=3),
                        showlegend=False, hoverinfo="skip")
    fig.add_scatter(x=pt.tasa_base, y=pt.tipo, mode="markers", name="Tasa del tipo (auditar al azar dentro del tipo)",
                    marker=dict(color=GRIS, size=12), hovertemplate="%{y}: %{x:.1%}<extra>tasa del tipo</extra>")
    fig.add_scatter(x=pt.precision_top10, y=pt.tipo, mode="markers+text", name="10 % más riesgoso del tipo, según el modelo",
                    marker=dict(color=AZUL, size=12), text=[pct(v) for v in pt.precision_top10], textposition="middle right",
                    hovertemplate="%{y}: %{x:.1%}<extra>top 10 % del modelo</extra>")
    fig.update_layout(title="No solo aprende el tipo: dentro de cada tipo duplica la tasa (2024)", xaxis_tickformat=".0%",
                      xaxis_range=[0, 1], height=380, yaxis=dict(automargin=True))
    grafico(fig)
    fuente("`metricas.json` → `por_tipo_lightgbm`: para cada tipo, los contratos de 2024 de ese tipo y su 10 % más riesgoso.")
    with st.expander("Ver la tabla completa de métricas (2024)"):
        t = pd.DataFrame(m["prueba_2024"]).set_index("modelo").rename(index=NOMBRES_MODELO)
        t = t[["pr_auc", "roc_auc", "precision_top5", "precision_top10", "recall_top10", "lift_top10"]]
        t.columns = ["PR-AUC", "ROC-AUC", "Precisión top 5 %", "Precisión top 10 %", "Recall top 10 %", "Lift top 10 %"]
        st.dataframe(t.style.format(precision=3, decimal=",", thousands="."), use_container_width=True)
        st.caption("PR-AUC resume la precisión en todos los cortes posibles (azar = tasa base). ROC-AUC = probabilidad de "
                   "que un desviado quede por encima de uno no desviado (azar = 0,5). Lift = precisión ÷ tasa base.")

elif pagina == "🔧 Modelo en operación":
    st.title("El modelo que puntúa hoy: validación y aciertos en vivo")
    st.markdown("El **operativo** usa la misma configuración del de evaluación, pero reentrenado con 2021–2023; 2024 "
                "decide cuántos árboles y lo calibra; se valida con los contratos de 2025–2026 que ya terminaron.")
    if vo:
        mg = {r["modelo"]: r for r in vo["tabla"]}
        g = mg["LightGBM operativo (2021-2023)"]
        k = st.columns(4)
        k[0].metric("Contratos validados", num(vo["n"]))
        k[1].metric("Tasa base 2025–2026", pct(g["tasa_base"]))
        k[2].metric("Precisión top 10 %", pct(g["precision_top10"], 1), delta=f"{num(g['lift_top10'], 1)}× el azar")
        k[3].metric("Brier (error de las probabilidades)", num(vo["brier_operativo"], 3),
                    help="Promedio de (probabilidad − desenlace)². 0 = perfecto; más bajo es mejor.")
        orden = ["Azar", "Regla: historial de la entidad", "Regla: tipo de contrato", "LightGBM de evaluación (2021-2022)",
                 "LightGBM operativo (2021-2023)"]
        filas = [mg[o] for o in orden if o in mg]
        grafico(barras_h([NOMBRES_MODELO.get(r["modelo"], r["modelo"]) for r in filas], [r["precision_top10"] for r in filas],
                         [COLOR_MODELO[r["modelo"]] for r in filas], "Desviados por cada 100 revisados (10 % más riesgoso, 2025–2026)",
                         formato=lambda v: pct(v, 1), linea=g["tasa_base"], texto_linea="tasa base"))
        fuente(f"`metricas.json` → `operativo.validacion`: los {num(vo['n'])} contratos firmados en 2025–2026 con fin "
               "pactado ≥ 90 días antes del corte (2026-11-16). Ningún modelo los usó para entrenar ni para elegir árboles.")
        rc = (m.get("operativo") or {}).get("recalibracion")
        if rc:
            st.subheader("¿Cuando dice X %, se desvía X %? (calibración)")
            tr = pd.DataFrame(rc["tabla"])
            fig = go.Figure()
            fig.add_scatter(x=[0, 1], y=[0, 1], mode="lines", line=dict(color=GRIS_CLARO, dash="dot"), name="Calibración perfecta",
                            hoverinfo="skip")
            for nombre, color in (("calibrado con 2024", GRIS), ("recalibrado con 2025-S1", AZUL)):
                t_ = tr[tr.calibracion == nombre]
                fig.add_scatter(x=t_.predicho, y=t_.observado, mode="lines+markers", name=nombre.capitalize(),
                                line=dict(color=color, width=3), marker=dict(size=10), customdata=t_.n,
                                hovertemplate="Dijo %{x:.0%} → pasó %{y:.0%} (%{customdata:,} contratos)<extra></extra>")
            fig.update_layout(height=420, xaxis=dict(title="Riesgo que dijo el modelo (promedio de la franja)", tickformat=".0%", range=[0, 1]),
                              yaxis=dict(title="Qué parte se desvió de verdad", tickformat=".0%", range=[0, 1]))
            grafico(fig)
            usada = (m.get("operativo") or {}).get("calibracion_usada", "2024")
            st.markdown(f"La tasa subió en 2025, así que con la calibración de 2024 el modelo **se quedaba corto** (puntos sobre "
                        f"la diagonal). Se recalibró con los firmados en el 1.er semestre de 2025 y se comprobó con los del 2.º: "
                        f"el Brier bajó de **{num(rc['brier_calibrado_2024'], 4)}** a **{num(rc['brier_recalibrado'], 4)}**. "
                        f"En uso: **{usada}**. Recalibrar no cambia el orden del ranking, solo lo que significa cada número.")
            fuente(f"`metricas.json` → `operativo.recalibracion`: comprobación con {rc['comprueba_con']}, que no se usaron "
                   "para recalibrar. Cada punto agrupa los contratos de una franja de riesgo (0–10 %, 10–20 %, 20–30 %, "
                   "30–50 %, 50–70 %, 70–100 %).")

    mc = m.get("monitoreo_comparable")
    if mc:
        st.subheader("¿Subió de verdad la desviación en 2025?")
        fig = go.Figure()
        for gr, color in zip(mc, (GRIS, AZUL)):
            tr_ = gr["por_tramo"]
            fig.add_bar(x=[x["tramo"] for x in tr_], y=[x["tasa"] for x in tr_], name=f"{gr['grupo']} ({pct(gr['tasa'], 1)} global)",
                        marker_color=color, text=[pct(x["tasa"]) for x in tr_], textposition="outside",
                        customdata=[x["n"] for x in tr_], hovertemplate="%{x}: %{y:.1%} (%{customdata:,} contratos)<extra></extra>")
        tope = max(x["tasa"] for gr in mc for x in gr["por_tramo"]) * 1.18
        fig.update_layout(barmode="group", height=400, yaxis=dict(tickformat=".0%", range=[0, tope]), xaxis_title="Duración pactada",
                          title="Misma regla de medición, por duración del contrato")
        grafico(fig)
        st.markdown(f"Si fuera solo que en 2025 han terminado los contratos cortos, las barras por duración se parecerían. "
                    f"No: sube en todos los tramos. Prórrogas: {pct(mc[0]['tasa_prorroga'], 1)} → {pct(mc[1]['tasa_prorroga'], 1)}; "
                    f"adiciones en valor: {pct(mc[0]['tasa_adicion'], 1)} → {pct(mc[1]['tasa_adicion'], 1)}.")
        fuente("`metricas.json` → `monitoreo_comparable`. Gris: firmados en 2024 con fin pactado antes del 18-ago-2025 "
               "(la misma regla de «terminado», un año antes). Azul: firmados en 2025 con fin pactado antes del "
               "18-ago-2026. Así los dos grupos tuvieron el mismo tiempo para mostrar la desviación.")

    s = get("/seguimiento")
    st.subheader("Aciertos en vivo (crece cada día)")
    fr_ = pd.DataFrame(s["por_franja"])
    k = st.columns(3)
    k[0].metric("Vigilados", num(s["vigentes_y_nuevos"]["n"]))
    k[1].metric("Ya se desviaron (todos)", pct(s["vigentes_y_nuevos"]["tasa"], 1))
    k[2].metric("Ya se desviaron (10 % más riesgoso)", pct(s["top10_por_riesgo"]["tasa"], 1))
    if not fr_.empty:
        fr_ = fr_.sort_values("desde")
        fig = go.Figure(go.Bar(x=fr_["franja"], y=fr_["tasa"], marker_color=NARANJAS[:3][:len(fr_)] if len(fr_) <= 3 else NARANJAS[1],
                               text=[pct(v, 1) for v in fr_["tasa"]], textposition="outside", customdata=fr_[["contratos", "ya_desviados"]],
                               hovertemplate="%{x}: %{customdata[1]:,} de %{customdata[0]:,} ya se desviaron<extra></extra>"))
        fig.add_hline(y=s["vigentes_y_nuevos"]["tasa"], line_dash="dot", line_color=GRIS_OSC,
                      annotation_text=f"todos los vigilados: {pct(s['vigentes_y_nuevos']['tasa'], 1)}",
                      annotation_position="top left", annotation_font_color=TINTA_2)
        fig.update_layout(title="Entre más alto el riesgo al firmar, más contratos ya se desviaron", height=380,
                          yaxis=dict(tickformat=".0%", range=[0, fr_["tasa"].max() * 1.18]), xaxis_title="Riesgo estimado al firmar",
                          showlegend=False)
        grafico(fig)
    fuente("endpoint `/seguimiento` sobre `v_contratos`: contratos aún en ejecución al corte o llegados después "
           "(`censurado = 1`), cuyo desenlace nadie conocía al puntuarlos. «Ya se desviaron» = aparecen hoy en "
           "`desviaciones_observadas`. No es la tasa final: sube a medida que avanzan los contratos.")
    bt = pd.DataFrame(s.get("por_tamano") or [])
    if not bt.empty:
        colores = [dict(zip(TAMANOS, NARANJAS)).get(t, GRIS_CLARO) for t in bt["tamano"]]
        fig = go.Figure(go.Bar(x=bt["tamano"], y=bt["contratos"], marker_color=colores, text=[num(v) for v in bt["contratos"]],
                               textposition="outside", hovertemplate="%{x}: %{y:,} contratos<extra></extra>"))
        fig.update_layout(title="No es lo mismo una desviación pequeña que una grande", height=360, showlegend=False,
                          yaxis=dict(title="Contratos desviados", range=[0, bt["contratos"].max() * 1.18]))
        grafico(fig)
        st.caption(EXPLICA_TAMANO)
        fuente("todos los contratos con `ya_desviado` en `v_contratos`, clasificados por la columna `tamano`. «Sin medir»: "
               "se desvió pero no hay precio o plazo para calcular el porcentaje.")

    st.subheader("Lo estimado frente a lo que pasó, por departamento")
    f = get("/filtros")
    anios = [a for a in f["anio_firma"]]
    anio = st.selectbox("Año de firma", ["Todos"] + anios, index=(anios.index(2025) + 1) if 2025 in anios else 0)
    aviso_en_muestra(anio)
    d = pd.DataFrame(get("/territorio", anio=anio))
    if not d.empty and "riesgo_medio_terminados" in d:
        dd = d[(d.terminados >= 100) & (d.departamento != "No Definido")]
        tope = max(dd.riesgo_medio_terminados.max(), dd.tasa_observada.max()) * 1.1 if len(dd) else 1
        fig = go.Figure()
        fig.add_scatter(x=[0, tope], y=[0, tope], mode="lines", line=dict(color=GRIS_CLARO, dash="dot"), name="Estimado = observado",
                        hoverinfo="skip")
        fig.add_scatter(x=dd.riesgo_medio_terminados, y=dd.tasa_observada, mode="markers", name="Departamento",
                        marker=dict(color=AZUL, size=(dd.terminados ** 0.5).clip(8, 40), opacity=0.7, line=dict(color="white", width=1)),
                        text=dd.departamento, customdata=dd.terminados,
                        hovertemplate="<b>%{text}</b><br>Estimado: %{x:.1%}<br>Observado: %{y:.1%}<br>%{customdata:,} terminados<extra></extra>")
        fig.update_layout(height=460, xaxis=dict(title="Riesgo medio estimado al firmar", tickformat=".0%"),
                          yaxis=dict(title="Se desviaron de verdad", tickformat=".0%"))
        grafico(fig)
        fuente("endpoint `/territorio`. Eje x = promedio de `riesgo` SOLO de los contratos terminados del departamento; "
               "eje y = qué parte de esos MISMOS contratos tuvo `y = 1`. Se comparan los mismos contratos (antes se "
               "comparaba el riesgo de todos, incluidos los vigentes, con la tasa de los terminados: no era justo). "
               "Burbuja más grande = más contratos; solo departamentos con ≥ 100 terminados.")

elif pagina == "🔧 Costo-beneficio del modelo":
    st.title("¿Vale la pena LightGBM frente a una regresión logística?")
    cb = get_opcional("/costo_beneficio")
    if not cb:
        st.info("Aún no se ha corrido `modelo/costo_beneficio.py` en el servidor.")
        st.stop()
    p, mo, co, bs = cb["prueba_2024"], cb["monitoreo_2025_2026"], cb["costo"], cb["bootstrap_2024"]
    lr10, gb10 = p["logistica"]["top10"], p["lightgbm"]["top10"]
    ic = bs["dif_precision_top10"]["ic95"]
    st.markdown(f"Con el **mismo esfuerzo** (auditar el 10 % de 2024, {num(gb10['revisados'])} contratos), LightGBM encuentra "
                f"**{num(gb10['encontrados'])}** contratos desviados y la logística **{num(lr10['encontrados'])}**: "
                f"**{num(p['extra_encontrados_top10'])} más**. Para encontrar los mismos, la logística tendría que revisar "
                f"**{num(p['revisiones_extra_logistica'])} contratos más**.")
    k = st.columns(4)
    k[0].metric("Desviados extra encontrados (2024)", f"+{num(p['extra_encontrados_top10'])}", help="Auditando el 10 % más riesgoso.")
    k[1].metric("Desviados extra (2025–2026)", f"+{num(mo['extra_encontrados_top10'])}")
    k[2].metric("Ventaja en precisión (2024)", f"+{num(100 * bs['dif_precision_top10']['media'], 1)} pts",
                help=f"Intervalo de confianza 95 %: {num(100 * ic[0], 1)} a {num(100 * ic[1], 1)} puntos.")
    k[3].metric("Costo extra de entrenar", f"US$ {num(co['lightgbm']['usd_elegir_y_entrenar'] - co['logistica']['usd_elegir_y_entrenar'], 3)}",
                help="Elegir la configuración + entrenar, en el mismo servidor t3.large.")
    fig = go.Figure()
    for nombre, clave, color in (("Regresión logística", "logistica", GRIS_OSC), ("Señal Temprana (LightGBM)", "lightgbm", AZUL)):
        vals = [p[clave]["top5"]["encontrados"], p[clave]["top10"]["encontrados"], mo[clave]["top5"]["encontrados"],
                mo[clave]["top10"]["encontrados"]]
        fig.add_bar(x=["2024<br>auditar 5 %", "2024<br>auditar 10 %", "2025–26<br>auditar 5 %", "2025–26<br>auditar 10 %"], y=vals,
                    name=nombre, marker_color=color, text=[num(v) for v in vals], textposition="outside",
                    hovertemplate="%{x}: %{y:,} desviados encontrados<extra>" + nombre + "</extra>")
    tope_y = max(p["lightgbm"]["top10"]["encontrados"], mo["lightgbm"]["top10"]["encontrados"],
                 p["logistica"]["top10"]["encontrados"], mo["logistica"]["top10"]["encontrados"]) * 1.15
    fig.update_layout(barmode="group", height=420, title="Contratos desviados encontrados con el mismo número de revisiones",
                      yaxis=dict(title="Desviados encontrados", range=[0, tope_y]))
    grafico(fig)
    fuente("archivo `costo_beneficio.json` (lo genera `modelo/costo_beneficio.py` en el servidor). Ambos modelos con la "
           "misma partición: entrenan 2021–2022, eligen y calibran con 2023; se miden en 2024 y en 2025–2026 terminados.")
    st.markdown(f"**¿Es suerte?** Se repitió la comparación {num(bs['remuestreos'])} veces remuestreando los contratos de 2024 "
                f"(bootstrap pareado: los dos modelos sobre la misma muestra). LightGBM ganó en el "
                f"**{pct(bs['dif_precision_top10']['veces_lightgbm_gana'], 1)}** de las veces; la ventaja en precisión top 10 % "
                f"está entre **{num(100 * ic[0], 1)}** y **{num(100 * ic[1], 1)} puntos** (95 % de confianza). "
                f"PR-AUC: {num(p['logistica']['pr_auc'], 3)} → {num(p['lightgbm']['pr_auc'], 3)}.")
    st.subheader("Lo que cuesta cada uno")
    L, G = co["logistica"], co["lightgbm"]
    filas = [("Tiempo de elegir la configuración", f"{num(L['segundos_elegir'], 0)} s ({L['hiperparametros_probados']} opciones)",
              f"{num(G['segundos_elegir'], 0)} s ({G['hiperparametros_probados']} opciones)"),
             ("Tiempo de entrenar el modelo final", f"{num(L['segundos_entrenar'], 1)} s", f"{num(G['segundos_entrenar'], 1)} s"),
             ("Costo en servidor (elegir + entrenar)", f"US$ {num(L['usd_elegir_y_entrenar'], 4)}", f"US$ {num(G['usd_elegir_y_entrenar'], 4)}"),
             ("Puntuar los 43 mil contratos de 2024", f"{num(L['segundos_puntuar_2024'], 2)} s", f"{num(G['segundos_puntuar_2024'], 2)} s"),
             ("Puntuar un contrato (consulta en vivo)", f"{num(L['ms_puntuar_un_contrato'], 1)} ms", f"{num(G['ms_puntuar_un_contrato'], 1)} ms"),
             ("Explicar los 43 mil contratos", f"{num(L['segundos_explicar_2024'], 2)} s", f"{num(G['segundos_explicar_2024'], 2)} s"),
             ("Tamaño del modelo", f"{num(L['bytes_modelo'] / 1e6, 2)} MB", f"{num(G['bytes_modelo'] / 1e6, 2)} MB"),
             ("Qué guarda", f"{num(L['parametros'])} coeficientes", f"{num(G['arboles'])} árboles, {num(G['parametros'])} hojas"),
             ("Cómo se explica", L["como_explica"], G["como_explica"]),
             ("Error de las probabilidades (Brier 2024, calibradas)", num(p["logistica"]["brier_calibrado"], 4),
              num(p["lightgbm"]["brier_calibrado"], 4))]
    st.dataframe(pd.DataFrame(filas, columns=["", "Regresión logística", "LightGBM"]), use_container_width=True, hide_index=True)
    fuente(f"tiempos medidos en el servidor del proyecto ({co['servidor']}), precio de lista {num(co['usd_hora'], 4)} USD/h. "
           "«Puntuar un contrato» = mediana de 300 contratos puntuados uno por uno. En la consulta en vivo lo que más tarda "
           "es traer el contrato de datos.gov.co (~1 s), no el modelo.")
    st.subheader("Conclusión")
    real = ic[0] > 0
    sostiene = mo["extra_encontrados_top10"] > 0
    st.markdown(f"""
- **Beneficio:** {num(p['extra_encontrados_top10'])} desviados más por año con el mismo equipo de auditoría (2024), y
  {num(mo['extra_encontrados_top10'])} más en 2025–2026. {"La ventaja se repite en contratos más recientes" if sostiene
  else "En 2025–2026 la ventaja no se repite"} y {"no es suerte: todo el intervalo de confianza está por encima de cero"
  if real else "no se puede descartar que sea suerte: el intervalo de confianza incluye el cero"}.
- **Costo en dinero y tiempo:** despreciable. Ambos corren en el mismo servidor; la diferencia es de segundos y de
  fracciones de centavo de dólar por entrenamiento.
- **El costo real es de complejidad y de explicación:** la logística se explica sola (cada coeficiente dice cuánto sube o
  baja el riesgo) y guarda {num(L['parametros'])} números; LightGBM guarda {num(G['arboles'])} árboles y necesita SHAP para
  explicarse. Explicar es lo más pesado: {num(G['segundos_explicar_2024'], 0)} s para los contratos de 2024
  (≈ {num(1000 * G['segundos_explicar_2024'] / max(p['n'], 1), 0)} ms cada uno) frente a {num(L['segundos_explicar_2024'], 1)} s
  de la logística. En una consulta en vivo no se nota; en un reentrenamiento suma minutos.
- **Decisión:** {"se queda LightGBM; la regresión logística se conserva como punto de comparación en cada "
  "reentrenamiento y como respaldo si algún día se exige un modelo lineal por norma" if real and sostiene else
  "con esta evidencia la regresión logística sería suficiente y más simple; LightGBM solo se justificaría si una "
  "medición más grande muestra una ventaja clara"}.
- **Lo que no se mide aquí:** el costo de una auditoría y el valor de detectar a tiempo una desviación. Si una revisión
  cuesta C pesos, encontrar los mismos desviados con la logística cuesta {num(p['revisiones_extra_logistica'])} × C más.
""")

elif pagina == "🔧 Qué aprende el modelo":
    st.title("Qué aprende el modelo")
    imp = pd.DataFrame(get("/importancia")).head(15)[::-1]
    fig = go.Figure(go.Bar(x=imp["importancia_shap"], y=imp["nombre"], orientation="h", marker_color=AZUL,
                           hovertemplate="%{y}: %{x:.3f}<extra></extra>"))
    fig.update_layout(title="Qué pesa más en el riesgo (modelo operativo)", height=560, showlegend=False,
                      xaxis_title="Peso medio en el riesgo (SHAP medio absoluto, log-odds)", yaxis=dict(automargin=True))
    grafico(fig)
    fuente("tabla `importancia_variables`: promedio del valor absoluto de SHAP de cada variable sobre los contratos de "
           "2024 (calibración del operativo). Dice cuánto mueve cada variable el riesgo en promedio, no hacia dónde.")
    st.markdown("""
**Cómo leerlo.** SHAP reparte el puntaje de cada contrato entre sus variables: la suma de los empujes más un valor base da
exactamente el puntaje del modelo. Por eso sirve para explicar un contrato puntual (página *Consultar*) y, promediado,
para ver qué pesa en general (este gráfico).

**Por qué la historia de la entidad pesa tanto.** Es la tasa de desviaciones previas de la entidad con suavizado
bayesiano: (desviaciones + 20 × tasa general) ÷ (contratos + 20). Una entidad con 1 contrato desviado de 1 no queda en
100 %: con poca historia, la tasa se acerca a la general.
""")

else:   # 🔧 Metodología y fuentes
    st.title("Metodología y fuentes de cada cifra")
    st.markdown(f"""
**Pregunta.** Al firmar un contrato de obra, interventoría, consultoría, suministros o compraventa, ¿qué tan probable es
que termine con **adición en valor** o **prórroga**?

**Datos.** SECOP II en datos.gov.co: Contratos (jbjy-vk9h), Procesos (p6dx-8zbt) y Adiciones (cb9c-h8sn), descargados
completos a un data lake en S3 (raw → trusted → refined) y procesados con PySpark en EMR Serverless. Corte del modelo:
{m['fecha_corte']}.

**Etiqueta (`y`).** 1 si el contrato tiene al menos una «Adición en el valor» o días de prórroga. **Terminado** = fin
pactado al menos 90 días antes del corte; los demás son **vigentes** (censurados): se puntúan y se siguen, pero no se usan
para entrenar ni para medir.

**Sin fuga de información.** Solo variables conocidas al firmar (precio base del proceso, no el valor del contrato que se
actualiza con las adiciones); historial de entidad y proveedor con eventos estrictamente anteriores a la firma.

**Partición temporal.** Evaluación: entrena 2021–2022 ({num(m['filas']['entrenamiento'])}), elige con 2023
({num(m['filas']['validacion'])}), mide una vez en 2024 ({num(m['filas']['prueba'])}). Operativo: misma configuración,
entrena 2021–2023, calibra con 2024, valida con 2025–2026 y se recalibra con 2025-S1 si mejora en 2025-S2.
""")
    st.subheader("De dónde sale cada cifra")
    st.dataframe(pd.DataFrame([
        ("Riesgo de un contrato", "Modelo operativo + calibración", "contratos_riesgo.riesgo", "Entrenamiento o actualizador diario"),
        ("Estado hoy / ya se desvió", "Datasets Adiciones y Contratos", "desviaciones_observadas", "Seguimiento cada madrugada"),
        ("Tamaño de la desviación", "Valor actual vs adjudicado; días vs plazo", "v_contratos.tamano", "Seguimiento cada madrugada"),
        ("Se desvió (terminados)", "Etiqueta y al corte", "contratos_riesgo.y", "Corte del modelo (Spark)"),
        ("Precisión top 10 %, PR-AUC, lift", "Prueba 2024 / validación 2025–2026", "metricas.json", "Entrenamiento"),
        ("Costo-beneficio", "Medición en el servidor", "costo_beneficio.json", "modelo/costo_beneficio.py"),
        ("Motivos en texto", "SHAP + plantillas fijas", "contratos_riesgo.motivo_1..3", "comun/explicaciones.py"),
        ("Mapa", "Columna departamento de SECOP + límites DANE", "/territorio", "Cada consulta"),
    ], columns=["Cifra", "Qué la produce", "Dónde está", "Cuándo se actualiza"]), use_container_width=True, hide_index=True)
    st.markdown("""
**Limitaciones y sesgos.** Es una alerta de priorización, no una acusación: muchas adiciones son legítimas. La etiqueta
mide desviaciones *registradas* en SECOP II: una entidad que registra con juicio parece más riesgosa que una que no
registra (sesgo de transparencia). La etiqueta es sí/no; el tamaño se muestra aparte. Para los años con los que entrenó
o se calibró, lo estimado se parece a lo observado por construcción: el juicio honesto es con 2024 (evaluación) y
2025–2026 (operativo). La exploración «¿qué pesa?» muestra asociaciones del modelo, no causas.
""")
