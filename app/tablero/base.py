"""Piezas comunes del tablero: acceso a la API, formatos colombianos, colores, gráficos, tablas y filtros.

Reglas de diseño que siguen todas las páginas (rúbrica de Visualización y pedido del profesor):
  * Cada gráfico responde una pregunta de una decisión del auditor; si no responde ninguna, no va.
  * Título corto, explícito y declarativo (dice el hallazgo, con la cifra calculada), nunca una pregunta.
  * Ejes con etiqueta y, como mucho, una anotación discreta. La interpretación va en el ícono de ayuda del título
    (escrita para alguien sin contexto), no en párrafos sobre el gráfico.
  * Ningún gráfico repite a otro. La única repetición permitida es la vista alternativa (íconos sobre el gráfico),
    que muestra los mismos datos en otra forma para quien prefiera leerlos así.
  * Los gráficos filtran las tablas: un clic o una selección cambia lo que se lista debajo.
  * Colores con función fija:
      - tinta #173452: texto y RESULTADOS OBSERVADOS (lo que registró SECOP II después de la firma);
      - turquesa #00847E: PREDICCIONES (probabilidad al firmar); rampa de un tono para el nivel (bajo, medio, alto);
      - gris claro #F3F6F8: fondo de los filtros;
      - ámbar: alertas definidas (alerta abierta, posible exceso del tope), siempre con ícono y la palabra «Alerta»;
      - azul/gris/terracota: por debajo/cerca/encima del promedio nacional (divergente, solo en el mapa);
      - rampa de tinta: estado observado de los contratos (oscuro = ya se desvió).
    Validados con el validador de paletas (contraste y daltonismo).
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
DATOS = Path(__file__).parent / "datos"

# ---------------------------------------------------------------------- colores
# Contraste sobre blanco: tinta 12,7:1 · secundario 6,8:1 · tenue 5,2:1 · turquesa 4,6:1 (AA en texto normal).
TINTA, TINTA_2, TENUE = "#173452", "#4a5d70", "#5f6f7f"
REJILLA, EJE, SUPERFICIE, VACIO = "#e6eaee", "#c5ced6", "#ffffff", "#eef2f5"
FONDO_FILTROS = "#F3F6F8"
MARCA = TINTA                                         # encabezado y acentos
PREDICCION = "#00847E"                                # turquesa: todo lo que es estimación del modelo
OBSERVADO = TINTA                                     # tinta: lo que pasó de verdad (SECOP II después de la firma)
AMBAR, AMBAR_TEXTO, AMBAR_FONDO = "#c98a00", "#8a5a00", "#fff4dc"   # alerta definida (texto 5,4:1 sobre su fondo)
AZUL, GRIS_OSC, GRIS, GRIS_CLARO = "#2a78d6", "#52606d", "#9aa5b1", "#cdd5dc"
FONDO_ELEGIDA = "#d9efed"          # fila elegida en las tablas: turquesa muy claro, texto en tinta legible
ROJO = AMBAR_TEXTO                                    # compatibilidad: las alertas ya no van en rojo sino en ámbar
NARANJAS = ["#f0a06a", "#e0703c", "#bb4a1f", "#7f2a0e"]
# Nivel de probabilidad: rampa ordinal turquesa de un tono (validada: monótona, pasos visibles, el más claro 2,1:1).
NIVEL_COLOR = {"Bajo": "#6fbdb6", "Medio": "#00847e", "Alto": "#00504b"}
NIVEL_TEXTO = {"Bajo": TINTA, "Medio": "#ffffff", "Alto": "#ffffff"}
# Frente al promedio nacional: azul debajo, gris cerca, naranja encima (divergente con punto medio gris, validada).
# Azul y terracota (no naranja: el ámbar queda solo para alertas). Validada: cada lado monótono y CVD ≥ 12 entre lados.
CLASES_TASA = ["#2b5c8a", "#8fb3d6", "#dde3e8", "#e3a07f", "#9a3f1f"]
# Estado observado de los contratos (rampa de tinta, validada): oscuro = ya se desvió.
ESTADO_COLOR = ["#173452", "#3f6286", "#6c8bab", "#a0b5ca"]
COLOR_MODELO = {"Azar": GRIS_CLARO, "Regla: tipo de contrato": GRIS, "Regla: historial de la entidad": GRIS,
                "Regresión logística": GRIS_OSC, "Random Forest": GRIS_OSC, "LightGBM": AZUL, "LightGBM operativo (2021-2023)": AZUL,
                "LightGBM de evaluación (2021-2022)": GRIS_OSC}
NOMBRES_MODELO = {"Azar": "Revisar al azar", "LightGBM": "Señal Temprana (LightGBM)",
                  "Regla: tipo de contrato": "Regla: según el tipo de contrato",
                  "Regla: historial de la entidad": "Regla: según el historial de la entidad",
                  "LightGBM operativo (2021-2023)": "Señal Temprana en uso (2021–2023)",
                  "LightGBM de evaluación (2021-2022)": "Señal Temprana de evaluación (2021–2022)"}
FUENTE = "IBM Plex Sans, system-ui, -apple-system, Segoe UI, sans-serif"

pio.templates["senal"] = go.layout.Template(data=dict(bar=[go.Bar(cliponaxis=False, textfont=dict(color=TINTA))]), layout=dict(
    separators=",.", font=dict(family=FUENTE, size=13, color=TINTA), title=dict(text=""),
    colorway=[PREDICCION, TINTA, GRIS, AMBAR], plot_bgcolor=SUPERFICIE, paper_bgcolor=SUPERFICIE,
    xaxis=dict(gridcolor=REJILLA, linecolor=EJE, zerolinecolor=EJE, tickfont=dict(color=TINTA_2),
               title=dict(font=dict(color=TINTA_2, size=12))),
    yaxis=dict(gridcolor=REJILLA, linecolor=EJE, zerolinecolor=EJE, tickfont=dict(color=TINTA_2),
               title=dict(font=dict(color=TINTA_2, size=12))),
    legend=dict(orientation="h", y=1.02, yanchor="bottom", x=0, font=dict(color=TINTA_2), title_text=""),
    margin=dict(t=16, l=10, r=10, b=10), hoverlabel=dict(font_size=13, font_family=FUENTE, bgcolor="white",
                                                         bordercolor=EJE), bargap=0.25))
pio.templates.default = "plotly_white+senal"


# ---------------------------------------------------------------------- acceso a la API
@st.cache_data(ttl=1800, show_spinner=False)   # los datos cambian dos veces al día: 30 min basta
def get(ruta, **params):
    r = requests.get(f"{API}{ruta}", params={k: v for k, v in params.items() if v not in (None, "Todos", "Todas")},
                     timeout=60)
    r.raise_for_status()
    return r.json()


def get_opcional(ruta, **params):
    try:
        return get(ruta, **params)
    except requests.RequestException:
        return None


def post(ruta, cuerpo):
    r = requests.post(f"{API}{ruta}", json=cuerpo, timeout=60)
    r.raise_for_status()
    return r.json()


@st.cache_data(ttl=600, show_spinner=False)
def consultar_vivo(ref):
    r = requests.get(f"{API}/consultar", params={"ref": ref}, timeout=180)
    try:
        return r.status_code, r.json()
    except ValueError:
        return r.status_code, {"detail": r.text[:300]}


def metricas():
    return get("/metricas")


def tasa_habitual():
    """Lo habitual: tasa de desviación de los terminados de 2025-2026 (validación del modelo en uso)."""
    m = metricas()
    vo = (m.get("operativo") or {}).get("validacion") or {}
    op = {r["modelo"]: r for r in vo.get("tabla", [])}.get("LightGBM operativo (2021-2023)")
    return op["tasa_base"] if op else {r["modelo"]: r for r in m["prueba_2024"]}["LightGBM"]["tasa_base"]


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


def calculo(c, vivo=False):
    """Cuándo se calculó la probabilidad de un contrato (verificado en código y datos, 20 nov 2026):
      * origen='diario': la puntuó el actualizador el día que apareció en SECOP II -> columna `cargado`;
      * origen='corte' (la gran mayoría, `cargado` vacío): la puntuó el modelo en la última carga masiva del corte;
      * consulta en vivo: se calcula en este momento.
    En los tres casos el modelo usa solo lo que se sabía el día de la firma, y la probabilidad no cambia después."""
    if vivo:
        return "Calculada ahora, en vivo"
    if c.get("cargado"):
        return f"Calculada el {fecha_hora(c['cargado'])}, cuando el contrato apareció en SECOP II"
    fr = get_opcional("/frescura") or {}
    cuando = fr.get("corte_calculado")
    corte = fr.get("fecha_corte_modelo")
    return (f"Calculada el {fecha(pd.Timestamp(cuando).tz_convert('America/Bogota'))}" if cuando else "Calculada") + \
        (f" con el modelo del corte {fecha(corte)}" if corte else "")


DEFINICION_DESVIACION = ("Que el contrato termine con al menos una adición en valor o una prórroga registrada en "
                         "SECOP II. No implica irregularidad: es la señal que el sistema anticipa.")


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
AYUDA_VALOR_INICIAL = ("Valor con que se firmó el contrato. SECOP II no lo publica aparte, porque su campo «valor del "
                       "contrato» se sobrescribe con cada adición; se reconstruye con el proceso: precio base menos el "
                       "descuento con que se adjudicó. Si el proceso no pasó por adjudicación formal (contratación directa, "
                       "régimen especial), SECOP publica el valor adjudicado como 0; ese 0 no es un valor, y se usa el "
                       "precio base, que en esas modalidades es la cuantía firmada. Si el proceso terminó en varios "
                       "contratos (lotes o varios adjudicatarios), su total no es el de este contrato: sin adiciones, se "
                       "usa el valor del contrato en SECOP II; con adiciones, el valor inicial no se puede reconstruir y "
                       "queda vacío.")
AYUDA_PLAZO = ("Plazo pactado al firmar, sin prórrogas. Sale del proceso; si el proceso no lo reporta (SECOP lo publica "
               "como 0), se usa la duración que registra el contrato.")
AYUDA_VALOR_HOY = ("Valor del contrato que publica SECOP II hoy, tal cual. Si hubo adiciones en valor, ya las incluye; si "
                   "no, es el valor con que se firmó.")
AYUDA_ALERTAS = ("Contratos todavía en ejecución, con riesgo alto (50 % o más) y que aún no tienen adición ni prórroga: "
                 "donde una auditoría todavía llega a tiempo.")
AYUDA_TOPE = ("Contratos cuya adición en valor pasa del 50 % del valor inicial medido en salarios mínimos (Ley 80 de "
              "1993, art. 40). No se cuentan los de régimen especial (no se rigen por la Ley 80) ni las interventorías "
              "(Ley 1474, art. 85 permite ajustar su valor si se prorrogan con el contrato vigilado). En obra a precios "
              "unitarios puede tratarse de mayores cantidades de obra, que no cuentan (concepto C-017 de 2025): es un "
              "exceso posible, para revisar.")




# ---------------------------------------------------------------------- gráficos
def grafico(fig, ancho=70, clave=None, seleccion=("points",), alto=None, al_elegir="rerun"):
    """Dibuja un gráfico de Plotly. Con `clave`, el clic o la selección vuelve a la página (filtra tablas).
    La rueda del ratón baja la página; no hace zoom."""
    fig.update_layout(plot_bgcolor=SUPERFICIE, paper_bgcolor=SUPERFICIE)
    if alto:
        fig.update_layout(height=alto)
    titulo = fig.layout.title.text
    if titulo:   # páginas técnicas: título dentro del gráfico
        fig.update_layout(title=dict(x=0, xanchor="left", font=dict(size=15, color=TINTA)),
                          margin_t=max(fig.layout.margin.t or 0, 56))
    if titulo and "<br>" not in titulo and len(titulo) > ancho:
        lineas = textwrap.wrap(titulo, ancho)
        arriba = fig.layout.margin.t if fig.layout.margin.t is not None else 60
        fig.update_layout(title_text="<br>".join(lineas), margin_t=arriba + 20 * (len(lineas) - 1))
    cfg = {"scrollZoom": False, "displaylogo": False, "displayModeBar": False}
    if clave:
        return st.plotly_chart(fig, use_container_width=True, theme=None, config=cfg, key=clave, on_select=al_elegir,
                               selection_mode=seleccion)
    st.plotly_chart(fig, use_container_width=True, theme=None, config=cfg)
    return None


_N_TARJETA = {"n": 0}


def tarjeta(etiqueta, valor, nota=None, ayuda=None, contenedor=None, clase=""):
    """Cifra con nota en texto (st.metric pone una flecha a todo «delta», aunque la nota no sea un cambio).
    clase="pred": cifra del modelo (turquesa); "obs": resultado observado (tinta)."""
    _N_TARJETA["n"] += 1
    with (contenedor or st).container(border=True, key=f"tarjeta_{_N_TARJETA['n']}"):
        st.markdown(f"<span class='t-et'>{etiqueta}</span>", unsafe_allow_html=True, help=ayuda)
        st.markdown(f"<div class='t-val {clase}'>{valor}</div>" + (f"<div class='t-nota'>{nota}</div>" if nota else ""),
                    unsafe_allow_html=True)


def alerta(texto):
    """Alerta definida: ámbar, con ícono y la palabra «Alerta» (nunca solo color)."""
    return (f'<span class="alerta">⚠ Alerta · {texto}</span>')


def titulo(texto, ayuda=None, nivel_titulo=4):
    """Título de un gráfico o bloque: corto y declarativo; la interpretación va en el ícono de ayuda."""
    st.markdown(f"{'#' * nivel_titulo} {texto}", help=ayuda)


def vista(clave, opciones):
    """Vista alternativa de un gráfico: íconos discretos (p. ej. mapa / ranking). opciones = {nombre: ícono}."""
    nombres = list(opciones)
    v = st.segmented_control(f"Vista de {clave}", nombres, default=nombres[0], key=f"vista_{clave}",
                             format_func=lambda n: opciones[n], label_visibility="collapsed",
                             help="Los mismos datos en otra forma.")
    return v or nombres[0]


def como_se_calcula(texto):
    """Ayuda de activación voluntaria (páginas técnicas): no ocupa pantalla hasta que se pide."""
    with st.popover("Cómo se calcula", icon=":material/info:"):
        st.markdown(texto)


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


def porcentajes_enteros(valores):
    """Porcentajes enteros que suman exactamente 100 (método del mayor residuo). Evita el 13 + 18 + 70 = 101 % de
    redondear cada parte por separado, y que el título y el gráfico citen cifras distintas para la misma parte."""
    total = sum(valores)
    if not total:
        return [0] * len(valores)
    exactos = [100 * v / total for v in valores]
    base_ = [int(e) for e in exactos]
    faltan = 100 - sum(base_)
    for i in sorted(range(len(valores)), key=lambda i: exactos[i] - base_[i], reverse=True)[:faltan]:
        base_[i] += 1
    return base_


def circular_o_barras(partes, clave, unidad="contratos", alto=300, leyenda_abajo=False):
    """Una parte de un todo, en circular o en barras horizontales equivalentes (mismos datos, colores y orden).
    partes = [(nombre, cantidad, color, color_del_texto)]. Las categorías deben ser EXCLUYENTES y sumar el total:
    quien llama lo garantiza (p. ej. niveles por umbral de probabilidad). El selector queda visible encima.
    leyenda_abajo: para columnas angostas (panel lateral), la leyenda va debajo del circular y no le quita ancho."""
    total = sum(x[1] for x in partes)
    forma = filtro("segmented_control", "Forma del gráfico", f"forma_{clave}", ["Circular", "Barras"], "Circular",
                   label_visibility="collapsed", help="Los mismos datos en otra forma.") or "Circular"
    nombres, valores = [x[0] for x in partes], [x[1] for x in partes]
    # Un solo redondeo para las dos formas y para quien cite la cifra: enteros que suman 100 (porcentajes_enteros).
    pcts = porcentajes_enteros(valores)
    textos = [f"{num(v)} ({p_} %)" if total else num(v) for v, p_ in zip(valores, pcts)]
    if forma == "Circular":
        fig = go.Figure(go.Pie(
            labels=nombres, values=valores, sort=False, direction="clockwise", hole=0,
            marker=dict(colors=[x[2] for x in partes], line=dict(color="white", width=2)),
            text=[f"{p_} %" for p_ in pcts], customdata=textos, texttemplate="%{text}", textposition="inside",
            insidetextorientation="horizontal", insidetextfont=dict(color=[x[3] for x in partes], size=14),
            hovertemplate="%{label}: %{customdata} " + unidad + "<extra></extra>"))
        fig.update_layout(height=alto, margin=dict(t=10, b=10, l=10, r=10),
                          legend=dict(orientation="v", y=-0.04, x=0.5, xanchor="center", yanchor="top",
                                      traceorder="normal") if leyenda_abajo else
                          dict(orientation="v", y=0.5, x=1.02, yanchor="middle", traceorder="normal"))
    else:
        fig = go.Figure(go.Bar(
            y=nombres, x=valores, orientation="h", marker=dict(color=[x[2] for x in partes]), width=0.6,
            text=textos, textposition="outside", cliponaxis=False,
            hovertemplate="%{y}: %{x:,.0f} " + unidad + "<extra></extra>"))
        fig.update_layout(height=alto, showlegend=False, margin=dict(t=10, b=10, l=10, r=90),
                          xaxis=dict(title=f"{unidad.capitalize()} (total {num(total)})", rangemode="tozero"),
                          yaxis=dict(categoryorder="array", categoryarray=nombres[::-1], title=None, showgrid=False))
    grafico(fig)


def ponderado(d, v, w):
    w_ = d[w].fillna(0)
    return (d[v].fillna(0) * w_).sum() / w_.sum() if w_.sum() else None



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



def chip(texto, fondo=VACIO, color=TINTA, borde=None):
    """Etiqueta de color en línea (HTML): nivel, estado, tipo."""
    b = f"border:1px solid {borde};" if borde else ""
    return (f'<span style="background:{fondo};color:{color};{b}padding:.12rem .55rem;border-radius:999px;'
            f'font-size:.8rem;font-weight:600;white-space:nowrap;display:inline-block;margin:0 .25rem .25rem 0">{texto}</span>')


def chip_nivel(r):
    n = nivel(r)
    femenino = {"Alto": "alta", "Medio": "media", "Bajo": "baja"}
    return chip(f"Probabilidad {femenino.get(n, n.lower())}", NIVEL_COLOR.get(n, VACIO), NIVEL_TEXTO.get(n, TINTA))


# ---------------------------------------------------------------------- tablas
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
        texto = ("⚠ Alerta: posible exceso del tope · " if r.get("tipo_de_contrato") == "Obra"
                 else "⚠ Alerta: supera el tope legal · ") + texto
    return texto


def preparar(df):
    df = df.copy()
    df["nivel"] = df["riesgo"].map(nivel)
    df["que_paso"] = df.apply(lambda r: que_paso(r.to_dict()), axis=1)
    df["riesgo_pct"] = 100 * pd.to_numeric(df["riesgo"], errors="coerce").clip(0.01, 0.99)  # ver pct_riesgo
    for c in ("fecha_de_firma", "llegada", "fecha_desviacion", "fin_pactado", "primera_adicion_valor"):
        if c in df:
            df[c] = pd.to_datetime(df[c], errors="coerce", utc=True, format="ISO8601").dt.tz_convert(None)
    for c in ("valor_inicial", "valor_actual"):
        if c in df:
            df[c + "_m"] = pd.to_numeric(df[c], errors="coerce") / 1e6
    return df


def config_columnas():
    return {
        "puesto": st.column_config.NumberColumn("#", format="%d", width="small", help="Puesto en la cola de revisión."),
        # Número en turquesa (predicción) y no barra: en Streamlit 1.50 la barra toma el color primario del tema.
        "riesgo_pct": st.column_config.NumberColumn("Probabilidad", format="%.0f %%", help=AYUDA_RIESGO, width="small"),
        "nivel": st.column_config.TextColumn("Nivel", help=AYUDA_NIVEL.format(habitual=pct(tasa_habitual())), width="small"),
        "nombre_entidad": st.column_config.TextColumn("Entidad", width="medium", help="Entidad pública que firmó."),
        "tipo_de_contrato": st.column_config.TextColumn("Tipo", help="Tipo de contrato según SECOP II."),
        "valor_inicial_m": st.column_config.NumberColumn("Valor al firmar (M$)", format="%.0f", help=AYUDA_VALOR_INICIAL),
        "valor_actual_m": st.column_config.NumberColumn("Valor hoy en SECOP II (M$)", format="%.0f",
                                                        help=AYUDA_VALOR_HOY + " M$ = millones de pesos."),
        "que_paso": st.column_config.TextColumn("Qué ha pasado", width="medium", help=AYUDA_ESTADO),
        "departamento": st.column_config.TextColumn("Departamento", help="Departamento de la entidad según SECOP II."),
        "modalidad_de_contratacion": st.column_config.TextColumn("Modalidad", help="Cómo se escogió al contratista."),
        "fecha_de_firma": st.column_config.DateColumn("Firma", format="DD/MM/YYYY", help="Fecha de firma del contrato."),
        "llegada": st.column_config.DateColumn("Llegó", format="DD/MM/YYYY",
                                               help="Día en que el sistema lo encontró publicado en SECOP II. Si es "
                                                    "muy posterior a la firma, la entidad lo publicó tarde."),
        "plazo_dias": st.column_config.NumberColumn("Plazo (días)", format="%d", help=AYUDA_PLAZO),
        "motivo_1": st.column_config.TextColumn("Motivo principal", width="large", help=AYUDA_MOTIVO),
        "motivo_2": st.column_config.TextColumn("Segundo motivo", width="large", help=AYUDA_MOTIVO),
        "motivo_3": st.column_config.TextColumn("Tercer motivo", width="large", help=AYUDA_MOTIVO),
        "id_contrato": st.column_config.TextColumn("ID en SECOP II", help="Identificador del contrato (CO1.PCCNTR…)."),
        "anio_firma": st.column_config.NumberColumn("Año", format="%d", help="Año de firma."),
    }


def _estilo_tabla(df, fila_resaltada=None):
    """Etiquetas de color: nivel con la rampa de riesgo y «qué ha pasado» en rojo si pasa el tope legal. La fila
    elegida (fila_resaltada = posición) va con fondo turquesa claro: sigue marcada al volver del expediente."""
    def color_nivel(v):
        return (f"background-color: {NIVEL_COLOR[v]}; color: {NIVEL_TEXTO[v]}; font-weight: 600"
                if v in NIVEL_COLOR else "")

    def color_estado(v):
        if not isinstance(v, str):
            return ""
        if "tope" in v:
            return f"color: {AMBAR_TEXTO}; background-color: {AMBAR_FONDO}; font-weight: 600"
        return f"color: {TINTA}" if v != "Sin adición ni prórroga" else f"color: {TENUE}"
    s = df.style
    if "riesgo_pct" in df:
        s = s.map(lambda v: f"color: {PREDICCION}; font-weight: 700", subset=["riesgo_pct"])
    if "nivel" in df:
        s = s.map(color_nivel, subset=["nivel"])
    if "que_paso" in df:
        s = s.map(color_estado, subset=["que_paso"])
    if fila_resaltada is not None:
        s = s.apply(lambda r: [f"background-color: {FONDO_ELEGIDA}"] * len(r) if r.name == fila_resaltada
                    else [""] * len(r), axis=1)
    return s


CORTAS = ["riesgo_pct", "nivel", "nombre_entidad", "tipo_de_contrato", "valor_actual_m", "que_paso"]
TODAS = ["riesgo_pct", "nivel", "nombre_entidad", "tipo_de_contrato", "valor_actual_m", "valor_inicial_m", "que_paso",
         "departamento", "modalidad_de_contratacion", "fecha_de_firma", "llegada", "plazo_dias", "motivo_1",
         "motivo_2", "motivo_3", "id_contrato"]


def tabla_contratos(df, clave, cortas=CORTAS, alto=None, al_elegir="expediente", todas=None, resaltar=None,
                    destino=None, **_):
    """Tabla corta con etiquetas de color y un interruptor «Ver todas las columnas».
    al_elegir="expediente": seleccionar una fila abre su expediente; "devolver": devuelve el ID elegido (o None).
    Con `destino`, la elección se guarda en st.session_state[destino] solo cuando el usuario cambia la selección
    (callback): así un cambio de datos no reasigna la fila elegida. `resaltar` = ID a marcar. `todas` = el valor del
    interruptor si quien llama lo pone en su propia barra de controles."""
    if todas is None:
        todas = interruptor("Ver todas las columnas", f"todas_{clave}",
                            help="Muestra todas las columnas disponibles de estos contratos (desplace la tabla a la derecha).")
    cols = [c for c in (([x for x in cortas if x not in TODAS] + TODAS) if todas else cortas) if c in df]
    vista, config = df[cols].reset_index(drop=True), config_columnas()
    for c in ("valor_inicial_m", "valor_actual_m"):
        # Streamlit pinta «None» en las celdas numéricas vacías (valor no comparable): se pasa a texto con «—» y punto
        # de miles. Son listas cortas, ordenar por valor no hace falta.
        if c in vista:
            vista[c] = vista[c].map(lambda v: "—" if pd.isna(v) else f"{v:,.0f}".replace(",", "."))
            config[c] = st.column_config.TextColumn(config[c]["label"], help=config[c]["help"])
    ids = df["id_contrato"].tolist() if "id_contrato" in df else []
    on_select = "rerun"
    if destino:
        def elegir():
            filas_ = st.session_state[f"tabla_{clave}"]["selection"]["rows"]
            if filas_:
                st.session_state[destino] = ids[filas_[0]]
        on_select = elegir
    fila = ids.index(resaltar) if resaltar in ids else None
    ev = st.dataframe(_estilo_tabla(vista, fila), column_config=config, hide_index=True,
                      width="stretch", on_select=on_select, selection_mode="single-row", key=f"tabla_{clave}",
                      height=alto or min(38 + 35 * max(len(df), 1), 420))
    filas = ev["selection"]["rows"]
    if al_elegir == "devolver":
        return df.iloc[filas[0]]["id_contrato"] if filas else None
    if filas:
        abrir_expediente(df.iloc[filas[0]]["id_contrato"])
    return None


# ---------------------------------------------------------------------- navegación entre páginas
PAGINAS = {}          # las llena app.py: nombre -> st.Page


def abrir_expediente(id_contrato):
    """Abre el expediente y recuerda la página de origen para el botón «Volver» (los filtros viven en f_*)."""
    st.session_state["expediente_id"] = id_contrato
    st.session_state["volver_a"] = st.session_state.get("_pagina", "revision")
    st.switch_page(PAGINAS["expediente"])


# ---------------------------------------------------------------------- filtros compartidos entre páginas
# Streamlit borra el estado de un control cuando se cambia de página; se guarda aparte para que la jurisdicción y
# los filtros sigan puestos al pasar de una página a otra.
def filtro(control, etiqueta, clave, opciones=None, defecto=None, contenedor=st, despues=None, **kw):
    guardado = st.session_state.get(f"f_{clave}", defecto)

    def guardar():
        st.session_state[f"f_{clave}"] = st.session_state[f"w_{clave}"]
        if despues:
            despues()
    puestos = st.session_state.setdefault("_puestos", set())
    if opciones is not None and clave not in puestos:   # recién fijado por un clic (poner): no se repite el valor
        if control in ("selectbox", "radio"):
            kw["index"] = opciones.index(guardado) if guardado in opciones else 0
        elif control in ("pills", "segmented_control", "multiselect"):
            kw["default"] = guardado
        elif control == "select_slider":
            kw["value"] = guardado
    puestos.discard(clave)
    return getattr(contenedor, control)(etiqueta, opciones, key=f"w_{clave}", on_change=guardar, **kw) \
        if opciones is not None else getattr(contenedor, control)(etiqueta, key=f"w_{clave}", on_change=guardar, **kw)


def interruptor(etiqueta, clave, defecto=False, **kw):
    """st.toggle que conserva su valor al ir a otra página y volver (Streamlit borra el estado de los widgets que no
    se dibujan; el valor se guarda aparte en f_<clave>, como los filtros)."""
    def guardar():
        st.session_state[f"f_{clave}"] = st.session_state[f"w_{clave}"]
    if f"w_{clave}" not in st.session_state:
        kw["value"] = st.session_state.get(f"f_{clave}", defecto)
    return st.toggle(etiqueta, key=f"w_{clave}", on_change=guardar, **kw)


def separador_arrastrable(clave, inicial=70, minimo=45, maximo=85):
    """Convierte las dos columnas del contenedor st.container(key=clave) en una división con separador arrastrable
    (ratón, tacto o flechas del teclado; doble clic vuelve al inicial). Solo en pantallas de 641 px o más: en móvil
    Streamlit apila las columnas y la ficha queda debajo. El ancho elegido se recuerda en el navegador.
    Streamlit no trae un divisor redimensionable: un componente HTML (iframe del mismo origen) agrega el separador
    a la página y una regla CSS con una variable fija el ancho, así sobrevive a cada recarga de la página."""
    import streamlit.components.v1 as componentes
    with st.container(key=f"js_{clave}"):
        componentes.html(f"""<script>
(() => {{
  const doc = window.parent.document, raiz = doc.documentElement, VAR = "--split-{clave}", MEM = "split-{clave}";
  const fijar = (p) => {{ p = Math.round(Math.max({minimo}, Math.min({maximo}, p)) * 10) / 10;
                          raiz.style.setProperty(VAR, p + "%");
                          try {{ window.parent.localStorage.setItem(MEM, p); }} catch (e) {{}} return p; }};
  let ini = {inicial};
  try {{ const g = parseFloat(window.parent.localStorage.getItem(MEM)); if (g) ini = g; }} catch (e) {{}}
  if (!raiz.style.getPropertyValue(VAR)) fijar(ini);
  if (!doc.getElementById("css-{clave}")) {{
    const st_ = doc.createElement("style"); st_.id = "css-{clave}";
    st_.textContent = `
      @media (min-width: 641px) {{
        .st-key-{clave} > div > [data-testid="stHorizontalBlock"], .st-key-{clave} > [data-testid="stHorizontalBlock"] {{
          gap: 0 !important; flex-wrap: nowrap !important; }}
        .st-key-{clave} [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:first-of-type {{
          flex: 0 0 calc(var({{VAR}}, {inicial}%) - 9px) !important; width: auto !important; min-width: 0 !important; }}
        .st-key-{clave} [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:last-of-type {{
          flex: 1 1 0 !important; width: auto !important; min-width: 0 !important; }}
      }}
      .divisor-split {{ flex: 0 0 18px; align-self: stretch; cursor: col-resize; display: flex; justify-content: center;
        touch-action: none; outline: none; }}
      .divisor-split::before {{ content: ""; width: 4px; border-radius: 4px; background: #dde1e5; margin: 4px 0;
        transition: background .15s; }}
      .divisor-split:hover::before, .divisor-split:focus-visible::before, .divisor-split.activo::before {{
        background: {PREDICCION}; }}
      @media (max-width: 640px) {{ .divisor-split {{ display: none; }} }}`.replaceAll("{{VAR}}", VAR);
    doc.head.appendChild(st_);
  }}
  const montar = () => {{
    const cont = doc.querySelector(".st-key-{clave}");
    const fila = cont && cont.querySelector('[data-testid="stHorizontalBlock"]');
    if (!fila || fila.querySelector(":scope > .divisor-split")) return;
    const cols = fila.querySelectorAll(':scope > [data-testid="stColumn"]');
    if (cols.length < 2) return;
    const d = doc.createElement("div");
    d.className = "divisor-split"; d.tabIndex = 0; d.setAttribute("role", "separator");
    d.setAttribute("aria-orientation", "vertical");
    d.setAttribute("aria-label", "Arrastre para cambiar el ancho de la tabla y de la ficha");
    d.title = "Arrastre para cambiar el ancho · doble clic: 70/30";
    const actual = () => parseFloat(raiz.style.getPropertyValue(VAR)) || {inicial};
    const valor = () => d.setAttribute("aria-valuenow", Math.round(actual()));
    valor();
    d.addEventListener("pointerdown", (e) => {{
      e.preventDefault(); d.setPointerCapture(e.pointerId); d.classList.add("activo");
      const mover = (ev) => {{ const r = fila.getBoundingClientRect(); fijar((ev.clientX - r.left) / r.width * 100); valor(); }};
      const soltar = () => {{ d.classList.remove("activo"); d.removeEventListener("pointermove", mover);
                             d.removeEventListener("pointerup", soltar); }};
      d.addEventListener("pointermove", mover); d.addEventListener("pointerup", soltar);
    }});
    d.addEventListener("keydown", (e) => {{
      if (e.key === "ArrowLeft" || e.key === "ArrowRight") {{
        e.preventDefault(); fijar(actual() + (e.key === "ArrowRight" ? 2 : -2)); valor(); }}
    }});
    d.addEventListener("dblclick", () => {{ fijar({inicial}); valor(); }});
    fila.insertBefore(d, cols[1]);
  }};
  montar(); setInterval(montar, 400);
}})();
</script>""", height=0)


@st.cache_data
def geojson_departamentos():
    """Límites departamentales (DANE). Fuente y tratamiento en el propio archivo (campo "fuente")."""
    return json.loads((DATOS / "colombia_departamentos.geojson").read_text(encoding="utf-8"))


@st.cache_data
def region_de():
    return {ft["id"]: ft["properties"]["region"] for ft in geojson_departamentos()["features"]}


def poner(clave, valor):
    """Cambia un filtro desde un clic (mapa, gráfico, migas de pan). Solo dentro de una función de respuesta
    (on_click / on_select), que corre antes de dibujar los controles."""
    st.session_state[f"f_{clave}"] = valor
    st.session_state[f"w_{clave}"] = valor
    st.session_state.setdefault("_puestos", set()).add(clave)


def _cambio_region():
    """Al cambiar de región, el departamento y la entidad elegidos dejan de valer."""
    poner("departamento", "Todos")
    st.session_state.pop("f_entidad", None)


REGIONES = ["Andina", "Caribe", "Pacífica", "Orinoquía", "Amazonía", "Insular"]


def jurisdiccion(contenedor=st, con_departamento=True, contenedor_dep=None):
    """Región natural y departamento (la jurisdicción de quien consulta). Devuelve (región, departamento, lista de
    departamentos para la API separada por «|» o None)."""
    deps_todos = sorted(region_de())
    reg = filtro("selectbox", "Región", "region", ["Todas"] + REGIONES, "Todas", contenedor, despues=_cambio_region)
    deps = deps_todos if reg == "Todas" else [d for d in deps_todos if region_de()[d] == reg]
    dep = "Todos"
    if con_departamento:
        dep = filtro("selectbox", "Departamento", "departamento", ["Todos"] + deps, "Todos", contenedor_dep or contenedor,
                     despues=lambda: st.session_state.pop("f_entidad", None))
    if dep != "Todos":
        return reg, dep, dep
    return reg, dep, None if reg == "Todas" else "|".join(deps)
