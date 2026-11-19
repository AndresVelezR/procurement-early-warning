"""Páginas del auditor. Cada una responde una decisión y cada gráfico una pregunta de esa decisión (ver base.py).

  Panorama nacional ............ cifras de la semana, ventana de auditoría y las alertas más urgentes.
  Alertas de contratos nuevos .. lo que acaba de llegar: cuándo, de qué nivel y cuánto vale (riesgo ESTIMADO).
  Plan de auditoría por entidad  dónde y a quién auditar (desviación OBSERVADA): mapa › patrones › embudo › entidad.
  Expediente del contrato ...... por qué este riesgo, qué ha pasado en la ejecución y el historial de los actores.
"""
import math
import re
import textwrap

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import pydeck as pdk
import requests
import streamlit as st

from base import *  # noqa: F401,F403
from base import (AYUDA_ALERTAS, AYUDA_ESTADO, AYUDA_RIESGO, AYUDA_TOPE, AYUDA_VALOR_INICIAL, CLASES_TASA, EJE, GRIS,
                  GRIS_CLARO, GRIS_OSC, MARCA, NARANJAS, NIVEL_COLOR, PAGINAS, REJILLA, ROJO, TENUE, TINTA, TINTA_2,
                  VACIO, AZUL, abrir_expediente, chip, chip_nivel, consultar_vivo, fecha, filtro, geojson_departamentos,
                  get, get_opcional, grafico, jurisdiccion, millones, nivel, num, pct, pct_riesgo, pesos, poner, post,
                  preparar, region_de, tabla_contratos, tasa_habitual, titulo, vacio, vista)

NIVELES = ["Alto", "Medio", "Bajo"]
MIN_TERMINADOS = 30          # por debajo, una tasa observada no es confiable: se pinta en gris


def _opciones():
    return get("/filtros")


def _tipo(contenedor):
    return filtro("selectbox", "Tipo de contrato", "tipo", ["Todos"] + _opciones()["tipo_de_contrato"], "Todos", contenedor)


def _modalidad(contenedor):
    return filtro("selectbox", "Modalidad", "modalidad", ["Todas"] + _opciones()["modalidad_de_contratacion"], "Todas",
                  contenedor)


def _barra(anchos):
    return st.container(key="filtros").columns(anchos, vertical_alignment="bottom")


def _delta(actual, antes, texto):
    d = int(actual) - int(antes)
    return f"{'+' if d >= 0 else '-'}{num(abs(d))} {texto}"


def _rgb(h, a=255):
    h = h.lstrip("#")
    return [int(h[i:i + 2], 16) for i in (0, 2, 4)] + [a]


# ====================================================================== 1. PANORAMA NACIONAL
def panorama():
    c = _barra([1, 1.3, 1.1, 1.6])
    _, _, deps = jurisdiccion(c[0], contenedor_dep=c[1])
    tipo, mod = _tipo(c[2]), _modalidad(c[3])
    q = dict(tipo=tipo, modalidad=mod, deps=deps)

    s = pd.DataFrame(get("/serie", semanas=26, **q))
    b7 = get("/bandeja", dias=7, limite=1, **q)["resumen"]
    b14 = get("/bandeja", dias=14, limite=1, **q)["resumen"]
    t = pd.DataFrame(get("/territorio", tipo=tipo, modalidad=mod))
    if deps and not t.empty:
        t = t[t["departamento"].isin(deps.split("|"))]
    ult = s.tail(12)

    k = st.columns(4)
    k[0].metric("Contratos recibidos · 7 días", num(b7["firmados"]),
                delta=_delta(b7["firmados"], b14["firmados"] - b7["firmados"], "frente a los 7 días anteriores"),
                delta_color="off", chart_data=ult["llegados"].tolist(), chart_type="bar", border=True,
                help="Contratos que el sistema encontró publicados en SECOP II en los últimos 7 días (firmas recientes "
                     "y publicaciones tardías). Barras: contratos recibidos por semana, últimas 12 semanas.")
    k[1].metric("Alertas abiertas", num(t["alertas_vigentes"].sum() if not t.empty else 0),
                delta=f"+{num(s['alertas_nuevas'].iloc[-1])} nuevas esta semana", delta_color="inverse",
                chart_data=ult["alertas_nuevas"].tolist(), chart_type="area", border=True,
                help=AYUDA_ALERTAS + " Línea: alertas nuevas por semana (contratos que llegaron con riesgo alto).")
    k[2].metric("Desviaciones detectadas · semana", num(s["desviaciones"].iloc[-1]),
                delta=_delta(s["desviaciones"].iloc[-1], s["desviaciones"].iloc[-2], "frente a la semana anterior"),
                delta_color="inverse", chart_data=ult["desviaciones"].tolist(), chart_type="line", border=True,
                help="Contratos a los que se les registró en SECOP II una adición en valor o una prórroga durante la "
                     "semana (lunes a domingo) de la revisión más reciente. Línea: últimas 12 semanas.")
    k[3].metric("Adiciones sobre el tope legal", num(t["excede_tope"].sum() if not t.empty else 0),
                delta=f"+{num(s['sobre_tope'].iloc[-1])} esta semana", delta_color="inverse",
                chart_data=ult["sobre_tope"].tolist(), chart_type="bar", border=True,
                help=AYUDA_TOPE + " Barras: casos nuevos por semana.")
    ir = st.columns(4)
    if ir[0].button("Ver lo que llegó", icon=":material/arrow_forward:", type="tertiary", key="ir_llegadas"):
        st.session_state["f_ventana"], st.session_state["f_estado"] = 7, "Todos"
        st.switch_page(PAGINAS["alertas"])
    if ir[1].button("Ver alertas abiertas", icon=":material/arrow_forward:", type="tertiary", key="ir_alertas"):
        st.session_state["f_ventana"], st.session_state["f_estado"] = 90, "Sin adición ni prórroga"
        st.session_state["f_niveles"] = ["Alto"]
        st.switch_page(PAGINAS["alertas"])
    if ir[2].button("Ver entidades", icon=":material/arrow_forward:", type="tertiary", key="ir_plan"):
        st.switch_page(PAGINAS["plan"])
    if ir[3].button("Ver casos sobre el tope", icon=":material/arrow_forward:", type="tertiary", key="ir_tope"):
        st.session_state["f_ventana"], st.session_state["f_estado"] = 90, "Sobre el tope legal"
        st.session_state["f_niveles"] = NIVELES
        st.switch_page(PAGINAS["alertas"])

    izq, der = st.columns([1.05, 1], gap="large")
    with izq:
        _ventana(q)
    with der:
        top = get("/ranking", estado="abierto", limite=10, **q)
        titulo("Atención inmediata: las 10 alertas abiertas de mayor riesgo",
               "Contratos en ejecución, con riesgo alto y todavía sin adición ni prórroga, ordenados de mayor a menor "
               "riesgo. Seleccione una fila para abrir su expediente.")
        if top:
            tabla_contratos(preparar(pd.DataFrame(top)), "atencion", alto=420,
                            cortas=["riesgo_pct", "nivel", "nombre_entidad", "tipo_de_contrato", "valor_inicial_m"])
        else:
            st.info("No hay alertas abiertas con estos filtros.", icon=":material/check_circle:")


def _ventana(q):
    """Incidencia acumulada: en qué punto del plazo se conoce la desviación, por nivel de riesgo al firmar."""
    v = get("/ventana", **q)
    tot = {r["nivel"]: r["terminados"] for r in v["terminados"]}
    tr = pd.DataFrame(v["tramos"])
    if tr.empty:
        st.info("Aún no hay contratos terminados con estos filtros.")
        return
    tr["tramo"] = tr["tramo"].clip(lower=10).astype(int)
    tramos = list(range(10, 120, 10))
    etiquetas = [f"{x} %" if x % 20 == 0 else "" for x in tramos[:-1]] + ["Después<br>del fin"]
    todas = tr.groupby("tramo")["desviados"].sum().reindex(tramos, fill_value=0).cumsum()
    p50 = next(x for x in tramos if todas[x] >= todas.iloc[-1] / 2)
    fig = go.Figure()
    for niv in NIVELES:
        if not tot.get(niv):
            continue
        d = tr[tr["nivel"] == niv].groupby("tramo")["desviados"].sum().reindex(tramos, fill_value=0).cumsum()
        y = d / tot[niv]
        fig.add_scatter(x=tramos, y=y, mode="lines+markers", name=f"Riesgo {niv.lower()}",
                        line=dict(color=NIVEL_COLOR[niv], width=2.5), marker=dict(size=8, line=dict(color="white", width=1.5)),
                        customdata=np.c_[d.values, [tot[niv]] * len(d)],
                        hovertemplate=(f"<b>Riesgo {niv.lower()}</b><br>Hasta %{{x}} % del plazo: %{{y:.0%}} de los "
                                       "terminados ya se había desviado<br>(%{customdata[0]:,.0f} de %{customdata[1]:,.0f})"
                                       "<extra></extra>"))
        fig.add_annotation(x=tramos[-1], y=y.iloc[-1], text=f"{niv} · {pct(y.iloc[-1])}", xanchor="left", xshift=8,
                           showarrow=False, font=dict(color=TINTA, size=12))
    fig.add_vline(x=p50, line_dash="dot", line_color=GRIS_OSC, annotation_text="mitad de las desviaciones",
                  annotation_position="top left", annotation_font=dict(color=TINTA_2, size=11))
    fig.update_layout(height=420, showlegend=False, margin=dict(r=90, t=24),
                      xaxis=dict(title="Plazo pactado transcurrido", tickvals=tramos, ticktext=etiquetas, range=[5, 113],
                                 tickangle=0),
                      yaxis=dict(title="Terminados que ya se habían desviado", tickformat=".0%", rangemode="tozero"))
    if p50 >= 100:
        texto = "La mayoría de las desviaciones se conoce al final del plazo"
    else:
        texto = f"La mitad de las desviaciones se conoce antes de cumplir el {p50} % del plazo"
    titulo(texto, "Contratos ya terminados: en qué momento de su plazo se registró la adición o la prórroga, según el "
                  "nivel de riesgo que tenían al firmar. Cada línea acumula: en «100 %», la parte de los contratos de ese "
                  "nivel que ya se había desviado al llegar a su fin pactado. La auditoría sirve antes de que la línea "
                  "suba: ese es el tiempo disponible para revisar un contrato que acaba de llegar.")
    grafico(fig)


# ====================================================================== 2. ALERTAS DE CONTRATOS NUEVOS
ESTADOS = {"Todos": None, "Sin adición ni prórroga": "alerta", "Ya desviado": "desviado", "Sobre el tope legal": "tope"}


def alertas():
    c = _barra([2.1, 1, 1.25, 1.05, 1.35, 1.75, 1.3])
    dias = filtro("segmented_control", "Llegaron en", "ventana", [1, 7, 30, 90], 7, c[0],
                  format_func=lambda d: f"{d} {'día' if d == 1 else 'días'}",
                  help="Contratos que el sistema encontró publicados en SECOP II en los últimos días.") or 7
    _, _, deps = jurisdiccion(c[1], contenedor_dep=c[2])
    tipo, mod = _tipo(c[3]), _modalidad(c[4])
    niveles = filtro("pills", "Nivel de riesgo", "niveles", NIVELES, NIVELES, c[5], selection_mode="multi") or NIVELES
    estado = filtro("selectbox", "Estado hoy", "estado", list(ESTADOS), "Todos", c[6], help=AYUDA_ESTADO)

    r = get("/bandeja", dias=dias, tipo=tipo, modalidad=mod, deps=deps, estado=ESTADOS[estado], limite=5000)
    df = pd.DataFrame(r["contratos"])
    if df.empty:
        st.info("No llegaron contratos con estos filtros en la ventana elegida.", icon=":material/inbox:")
        return
    df = preparar(df)
    df = df[df["nivel"].isin(niveles)].reset_index(drop=True)
    if df.empty:
        st.info("Ningún contrato de los niveles elegidos.", icon=":material/inbox:")
        return
    cargado = pd.to_datetime(df.get("cargado"), errors="coerce", utc=True).dt.tz_convert(None)
    tarde = int(((df["origen"] == "diario") & (df["fecha_de_firma"] < cargado - pd.Timedelta(days=3))).sum())
    n_alto = int((df["nivel"] == "Alto").sum())
    st.markdown(chip(f"{num(len(df))} contratos", "#ffffff", TINTA, EJE)
                + chip(f"{num(n_alto)} de riesgo alto", NIVEL_COLOR["Alto"], "#ffffff")
                + chip(f"{num(int(df['ya_desviado'].sum()))} ya con adición o prórroga", "#ffffff", TINTA, EJE)
                + chip(f"{num(tarde)} publicados con más de 3 días de retraso", "#ffffff", TINTA_2, EJE),
                unsafe_allow_html=True)

    izq, der = st.columns(2, gap="large")
    with izq:
        sel_dia = _llegadas(df, dias)
    with der:
        sel_ids = _riesgo_valor(df)

    t = df
    filtros_ = []
    if sel_dia is not None:
        dia, niv = sel_dia
        t = t[(t["_periodo"] == dia) & ((t["nivel"] == niv) if niv else True)]
        filtros_.append(f"llegada {fecha(dia)}" + (f" · nivel {niv.lower()}" if niv else ""))
    if sel_ids:
        t = t[t["id_contrato"].isin(sel_ids)]
        filtros_.append(f"{num(len(sel_ids))} seleccionados en el gráfico")
    titulo(f"Contratos para revisar · {num(len(t))}",
           "Ordenados de mayor a menor riesgo. Un clic en una barra o una selección en el gráfico de puntos filtran "
           "esta lista (doble clic en el gráfico para quitar la selección). Seleccione una fila para abrir el expediente.")
    if filtros_:
        st.caption("Filtrado por: " + " · ".join(filtros_))
    tabla_contratos(t, "alertas", archivo="alertas_contratos_nuevos.csv",
                    cortas=["riesgo_pct", "nivel", "nombre_entidad", "tipo_de_contrato", "valor_inicial_m", "llegada",
                            "que_paso"])


def _llegadas(df, dias):
    """Barras apiladas por día (o semana) de llegada y nivel. Vista alternativa: proporción de cada nivel."""
    semanal = dias >= 60
    df["_periodo"] = (df["llegada"].dt.to_period("W").dt.start_time if semanal else df["llegada"].dt.floor("D"))
    tabla = df.groupby(["_periodo", "nivel"]).size().unstack(fill_value=0).reindex(columns=NIVELES, fill_value=0)
    modo = vista("llegadas", {"Cantidad": ":material/bar_chart:", "Proporción": ":material/percent:"})
    fig = go.Figure()
    total = tabla.sum(axis=1)
    for niv in NIVELES:
        fig.add_bar(x=tabla.index, y=tabla[niv], name=niv, marker=dict(color=NIVEL_COLOR[niv], line=dict(color="white", width=1)),
                    customdata=np.c_[tabla[niv] / total.replace(0, np.nan)],
                    hovertemplate=(f"<b>{'Semana del ' if semanal else ''}%{{x|%d/%m/%Y}}</b><br>Riesgo {niv.lower()}: "
                                   "%{y:,.0f} contratos (%{customdata[0]:.0%})<extra></extra>") if modo == "Cantidad" else
                    (f"<b>%{{x|%d/%m/%Y}}</b><br>Riesgo {niv.lower()}: %{{y:.0%}}<extra></extra>"))
    n, alto = int(total.sum()), int(tabla["Alto"].sum())
    if modo == "Proporción":
        fig.update_layout(barnorm="fraction")
        texto = f"El {pct(alto / max(n, 1))} de lo que llegó tiene riesgo alto"
        ejey = dict(title="Parte de los contratos que llegaron", tickformat=".0%")
    else:
        texto = f"Llegaron {num(n)} contratos; {num(alto)} con riesgo alto"
        ejey = dict(title="Contratos que llegaron")
    fig.update_layout(barmode="stack", height=380, bargap=0.15, yaxis=ejey, legend=dict(traceorder="normal"),
                      xaxis=dict(title="Semana de llegada" if semanal else "Día de llegada", tickformat="%d/%m"))
    titulo(texto, "Contratos que llegaron al sistema por " + ("semana" if semanal else "día") + ", según su nivel de "
           "riesgo al firmar. Un clic en un segmento filtra la tabla por ese día y nivel. El ícono de porcentaje "
           "muestra la proporción de cada nivel en lugar de la cantidad.")
    ev = grafico(fig, clave="g_llegadas")
    puntos = (ev or {}).get("selection", {}).get("points", []) if ev else []
    if puntos:
        p = puntos[0]
        dia = pd.Timestamp(p["x"]).tz_localize(None) if pd.Timestamp(p["x"]).tzinfo else pd.Timestamp(p["x"])
        cn = p.get("curve_number")
        return dia, (NIVELES[cn] if cn is not None and cn < len(NIVELES) else None)
    return None


def _riesgo_valor(df):
    """Dispersión riesgo × valor inicial (escala logarítmica) con cuadrantes: dónde se juntan riesgo y plata."""
    d = df[pd.to_numeric(df["valor_inicial"], errors="coerce") > 0].copy()
    if d.empty:
        st.info("Sin valor inicial para graficar.")
        return []
    d["r"] = pd.to_numeric(d["riesgo"]).clip(0.01, 0.99)
    med = float(d["valor_inicial"].median())
    q = int(((d["r"] >= 0.5) & (d["valor_inicial"] >= med)).sum())
    fig = go.Figure()
    ids = {}
    tipo_traza = go.Scattergl if len(d) > 3000 else go.Scatter
    for i, niv in enumerate(NIVELES[::-1]):
        s_ = d[d["nivel"] == niv]
        ids[i] = s_["id_contrato"].tolist()
        fig.add_trace(tipo_traza(
            x=s_["valor_inicial"], y=s_["r"], mode="markers", name=niv,
            marker=dict(color=NIVEL_COLOR[niv], size=9, opacity=0.85, line=dict(color="white", width=1)),
            customdata=np.c_[s_["nombre_entidad"], s_["tipo_de_contrato"], s_["valor_inicial"] / 1e6, s_["id_contrato"]],
            hovertemplate="<b>%{customdata[0]}</b><br>%{customdata[1]} · %{customdata[3]}<br>Valor inicial: $ "
                          "%{customdata[2]:,.0f} M<br>Riesgo: %{y:.0%}<extra></extra>"))
    st.session_state["_ids_dispersion"] = ids
    xmin, xmax = d["valor_inicial"].min(), d["valor_inicial"].max()
    fig.add_hline(y=0.5, line_dash="dot", line_color=GRIS_OSC)
    fig.add_vline(x=med, line_dash="dot", line_color=GRIS_OSC)
    for x_, y_, ax, txt in ((xmax, 0.98, "right", "Riesgo alto · valor alto"), (xmin, 0.98, "left", "Riesgo alto · valor bajo"),
                            (xmax, 0.02, "right", "Riesgo bajo · valor alto")):
        fig.add_annotation(x=math.log10(x_), y=y_, text=txt, showarrow=False, xanchor=ax, yanchor="top" if y_ > .5 else "bottom",
                           font=dict(size=11, color=TENUE))
    marcas = [10 ** e for e in range(5, 13)]
    fig.update_layout(height=380, dragmode="select", legend=dict(traceorder="reversed"),
                      xaxis=dict(type="log", title="Valor inicial (escala logarítmica)", tickvals=marcas,
                                 ticktext=["0,1 M", "1 M", "10 M", "100 M", "1.000 M", "10.000 M", "100.000 M", "1 billón"]),
                      yaxis=dict(title="Riesgo al firmar", tickformat=".0%", range=[0, 1.02]))
    titulo(f"{num(q)} contratos combinan riesgo alto y valor sobre la mediana ($ {millones(med)} M)",
           "Cada punto es un contrato. Arriba a la derecha: riesgo alto (50 % o más) y valor inicial mayor que la mediana "
           "de lo que llegó: donde una desviación costaría más. Arrastre para seleccionar un grupo de puntos y la tabla "
           "mostrará solo esos contratos. M = millones de pesos.")
    ev = grafico(fig, clave="g_dispersion", seleccion=("points", "box", "lasso"))
    puntos = (ev or {}).get("selection", {}).get("points", []) if ev else []
    sel = []
    for p in puntos:
        lista = ids.get(p.get("curve_number"), [])
        i = p.get("point_index", p.get("point_number"))
        if i is not None and i < len(lista):
            sel.append(lista[i])
    return sel


# ====================================================================== 3. PLAN DE AUDITORÍA POR ENTIDAD
def _clase(dif, n):
    """Clase frente al país (puntos porcentuales): 0 muy por debajo … 4 muy por encima; None sin datos suficientes."""
    if vacio(dif) or n is None or n < MIN_TERMINADOS:
        return None
    return 0 if dif <= -0.06 else 1 if dif <= -0.02 else 2 if dif < 0.02 else 3 if dif < 0.06 else 4


ETIQUETAS_CLASE = ["6 pp o más por debajo", "2 a 6 pp por debajo", "Similar al país (± 2 pp)", "2 a 6 pp por encima",
                   "6 pp o más por encima"]


def _leyenda_clases():
    cuadros = "".join(f'<span style="display:inline-flex;align-items:center;gap:.3rem;margin-right:.8rem">'
                      f'<span style="width:14px;height:14px;border-radius:3px;background:{c}"></span>{e}</span>'
                      for c, e in zip(CLASES_TASA, ETIQUETAS_CLASE))
    cuadros += (f'<span style="display:inline-flex;align-items:center;gap:.3rem;margin-right:.8rem">'
                f'<span style="width:14px;height:14px;border-radius:3px;background:{VACIO};border:1px solid {EJE}"></span>'
                f'Menos de {MIN_TERMINADOS} terminados</span>')
    return f'<div style="font-size:.78rem;color:{TINTA_2};line-height:1.9">{cuadros}</div>'


@st.cache_data
def _centroides():
    """Centro del polígono más grande de cada departamento (para los círculos de alertas)."""
    salida = {}
    for ft in geojson_departamentos()["features"]:
        g = ft["geometry"]
        poligonos = g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
        mejor, area_max = None, -1
        for pol in poligonos:
            anillo = np.array(pol[0])
            x, y = anillo[:, 0], anillo[:, 1]
            a = 0.5 * (np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))
            if abs(a) > area_max and a != 0:
                cx = ((x + np.roll(x, -1)) * (x * np.roll(y, -1) - np.roll(x, -1) * y)).sum() / (6 * a)
                cy = ((y + np.roll(y, -1)) * (x * np.roll(y, -1) - np.roll(x, -1) * y)).sum() / (6 * a)
                mejor, area_max = (float(cx), float(cy)), abs(a)
        salida[ft["id"]] = mejor
    return salida


def _encuadre(features, ancho=640, alto=520):
    xs, ys = [], []
    for ft in features:
        g = ft["geometry"]
        for pol in (g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]):
            a = np.array(pol[0])
            if a[:, 0].min() < -80:      # San Andrés queda fuera del encuadre nacional
                continue
            xs += [a[:, 0].min(), a[:, 0].max()]
            ys += [a[:, 1].min(), a[:, 1].max()]
    if not xs:
        return pdk.ViewState(latitude=12.5, longitude=-81.7, zoom=8.5)
    dx, dy = max(max(xs) - min(xs), 0.2), max(max(ys) - min(ys), 0.2)
    zoom = math.log2(min(360 * ancho / (512 * dx), 360 * alto / (512 * dy))) - 0.2   # deck.gl: mundo de 512 px en zoom 0
    return pdk.ViewState(longitude=(min(xs) + max(xs)) / 2, latitude=(min(ys) + max(ys)) / 2, zoom=min(zoom, 8.5))


def _clic_mapa():
    ev = st.session_state.get("mapa_plan") or {}
    objetos = (ev.get("selection") or {}).get("objects") or {}
    for capa in ("alertas", "deptos"):
        o = (objetos.get(capa) or [None])[0]
        if o:
            dep = (o.get("properties") or o).get("departamento")
            if dep in region_de():
                poner("region", region_de()[dep])
                poner("departamento", dep)
                st.session_state.pop("f_entidad", None)
            return


def _clic_ranking():
    ev = st.session_state.get("g_ranking_deps") or {}
    puntos = (ev.get("selection") or {}).get("points") or []
    if puntos:
        dep = puntos[0].get("y")
        if dep in region_de():
            poner("region", region_de()[dep])
            poner("departamento", dep)
            st.session_state.pop("f_entidad", None)


def _mapa(terr, p0, reg, dep):
    t = terr[terr["departamento"].isin(region_de())].set_index("departamento")
    gj = geojson_departamentos()
    cent = _centroides()
    feats, puntos = [], []
    for ft in gj["features"]:
        d = ft["id"]
        fila = t.loc[d] if d in t.index else None
        tasa = None if fila is None else fila["tasa_observada"]
        n = 0 if fila is None else int(fila["terminados"] or 0)
        al = 0 if fila is None else int(fila["alertas_vigentes"] or 0)
        k = _clase(None if vacio(tasa) else tasa - p0, n)
        fuera = reg != "Todas" and region_de()[d] != reg
        props = dict(departamento=d, region=region_de()[d],
                     tasa_txt=pct(tasa, 1) if k is not None else f"sin datos suficientes ({num(n)} terminados)",
                     dif_txt=("—" if k is None else f"{'+' if tasa - p0 >= 0 else '−'}{num(abs(tasa - p0) * 100, 1)} pp"),
                     term_txt=num(n), al_txt=num(al),
                     color=_rgb(CLASES_TASA[k] if k is not None else VACIO, 70 if fuera else 235),
                     borde=_rgb(TINTA, 255) if d == dep else _rgb("#ffffff", 255), ancho=3 if d == dep else 1)
        feats.append({"type": "Feature", "id": d, "properties": props, "geometry": ft["geometry"]})
        if al > 0 and cent.get(d):
            puntos.append({**{k_: props[k_] for k_ in ("departamento", "tasa_txt", "dif_txt", "term_txt", "al_txt")},
                           "lon": cent[d][0], "lat": cent[d][1], "n": al, "fuera": fuera})
    tope = max([p["n"] for p in puntos] or [1])
    for p in puntos:
        p["radio"] = 9000 + 55000 * math.sqrt(p["n"] / tope)
        p["relleno"] = _rgb(MARCA, 60 if p["fuera"] else 175)
    capas = [
        pdk.Layer("GeoJsonLayer", {"type": "FeatureCollection", "features": feats}, id="deptos", pickable=True,
                  stroked=True, filled=True, get_fill_color="properties.color", get_line_color="properties.borde",
                  get_line_width="properties.ancho", line_width_units="pixels", auto_highlight=True,
                  highlight_color=[20, 32, 43, 40]),
        pdk.Layer("ScatterplotLayer", puntos, id="alertas", pickable=True, get_position=["lon", "lat"],
                  get_radius="radio", get_fill_color="relleno", stroked=True, get_line_color=[255, 255, 255, 230],
                  line_width_min_pixels=1.5),
    ]
    if dep != "Todos":
        vista_ = _encuadre([f for f in gj["features"] if f["id"] == dep])
    elif reg != "Todas":
        vista_ = _encuadre([f for f in gj["features"] if region_de()[f["id"]] == reg])
    else:
        vista_ = pdk.ViewState(latitude=4.2, longitude=-73.4, zoom=4.35)
    deck = pdk.Deck(layers=capas, initial_view_state=vista_, map_provider="carto", map_style="light",
                    tooltip={"html": "<b>{departamento}</b><br/>Desviación observada: {tasa_txt}<br/>Frente al país: "
                                     "{dif_txt}<br/>Terminados: {term_txt}<br/>Alertas abiertas: {al_txt}",
                             "style": {"backgroundColor": "white", "color": TINTA, "fontFamily": "IBM Plex Sans",
                                       "fontSize": "13px", "border": f"1px solid {EJE}", "borderRadius": "6px"}})
    st.pydeck_chart(deck, on_select=_clic_mapa, selection_mode="single-object", key="mapa_plan", height=520)
    st.markdown(_leyenda_clases() + f'<div style="font-size:.78rem;color:{TINTA_2}">'
                f'<span style="display:inline-block;width:12px;height:12px;border-radius:50%;background:{MARCA};'
                f'opacity:.75;vertical-align:middle"></span> Círculo: alertas abiertas (área proporcional; máximo '
                f'{num(tope)})</div>', unsafe_allow_html=True)


def _ranking_deps(terr, p0, dep):
    t = terr[terr["departamento"].isin(region_de()) & (terr["terminados"] >= MIN_TERMINADOS)].copy()
    t = t.sort_values("tasa_observada")
    t["k"] = [_clase(r - p0, n) for r, n in zip(t["tasa_observada"], t["terminados"])]
    fig = go.Figure()
    for _, r in t.iterrows():
        fig.add_shape(type="line", x0=p0, x1=r["tasa_observada"], y0=r["departamento"], y1=r["departamento"],
                      line=dict(color=REJILLA, width=2))
    fig.add_scatter(x=t["tasa_observada"], y=t["departamento"], mode="markers",
                    marker=dict(size=np.clip(np.sqrt(t["terminados"]) * 0.9, 8, 26), color=[CLASES_TASA[k] for k in t["k"]],
                                line=dict(color=[TINTA if d == dep else "white" for d in t["departamento"]],
                                          width=[3 if d == dep else 1.5 for d in t["departamento"]])),
                    customdata=np.c_[t["terminados"], t["alertas_vigentes"]],
                    hovertemplate="<b>%{y}</b><br>Desviación observada: %{x:.1%}<br>Terminados: %{customdata[0]:,.0f}"
                                  "<br>Alertas abiertas: %{customdata[1]:,.0f}<extra></extra>", showlegend=False)
    fig.add_vline(x=p0, line_dash="dot", line_color=GRIS_OSC, annotation_text=f"País {pct(p0, 1)}",
                  annotation_position="top", annotation_font=dict(color=TINTA_2, size=11))
    fig.update_layout(height=max(380, 22 * len(t) + 60), xaxis=dict(title="Tasa de desviación observada", tickformat=".0%"),
                      yaxis=dict(automargin=True, title=None))
    grafico(fig, clave="g_ranking_deps", al_elegir=_clic_ranking)
    st.markdown(_leyenda_clases(), unsafe_allow_html=True)


def _ir_a(nivel_):
    """Migas de pan: volver a Colombia, a la región o al departamento."""
    if nivel_ == "colombia":
        poner("region", "Todas")
    if nivel_ in ("colombia", "region"):
        poner("departamento", "Todos")
    st.session_state.pop("f_entidad", None)
    st.session_state.pop("tabla_entidades", None)


def _clic_patron():
    ev = st.session_state.get("g_patrones") or {}
    puntos = (ev.get("selection") or {}).get("points") or []
    celdas = st.session_state.get("_celdas_patrones") or []
    if puntos:
        i = puntos[0].get("point_index", puntos[0].get("point_number"))
        if i is not None and i < len(celdas):
            tipo_, mod_ = celdas[i]
            mismo = st.session_state.get("f_tipo") == tipo_ and st.session_state.get("f_modalidad") == mod_
            poner("tipo", "Todos" if mismo else tipo_)
            poner("modalidad", "Todas" if mismo else mod_)


def _patrones(q, deps, nit, p0):
    pt = pd.DataFrame(get("/patrones", desde=q["desde"], hasta=q["hasta"], deps=deps, nit=nit))
    if pt.empty:
        st.info("Sin contratos terminados en este alcance.")
        return
    tipos = [t_ for t_ in ["Obra", "Interventoría", "Consultoría", "Suministros", "Compraventa"]
             if t_ in set(pt["tipo_de_contrato"])] + sorted(set(pt["tipo_de_contrato"]) - {"Obra", "Interventoría",
                                                                                           "Consultoría", "Suministros", "Compraventa"})
    por_mod = pt.groupby("modalidad_de_contratacion")["terminados"].sum().sort_values()
    mods = por_mod.index.tolist()
    corta = {m_: "<br>".join(textwrap.wrap(m_, 22)) for m_ in mods}
    z, txt, col_txt = [], [], []
    celdas, hx, hy, hc = [], [], [], []
    k_vals = []
    for m_ in mods:
        fila_z, fila_t = [], []
        for t_ in tipos:
            r = pt[(pt["tipo_de_contrato"] == t_) & (pt["modalidad_de_contratacion"] == m_)]
            n = int(r["terminados"].iloc[0]) if len(r) else 0
            tasa = float(r["tasa"].iloc[0]) if len(r) and not vacio(r["tasa"].iloc[0]) else None
            k = _clase(None if tasa is None else tasa - p0, n)
            fila_z.append(5 if k is None else k)
            fila_t.append(("—" if n == 0 else f"n={n}") if k is None else pct(tasa))
            k_vals.append(k)
            celdas.append((t_, m_))
            hx.append(t_), hy.append(m_)
            hc.append(f"<b>{t_} · {m_}</b><br>" + (f"Desviación observada: {pct(tasa, 1)} de {num(n)} terminados"
                                                  if tasa is not None else "Sin terminados")
                      + ("" if k is not None or n == 0 else f"<br>Menos de {MIN_TERMINADOS} terminados: no confiable"))
        z.append(fila_z), txt.append(fila_t)
    st.session_state["_celdas_patrones"] = celdas
    colores = CLASES_TASA + [VACIO]
    escala = []
    for i, c in enumerate(colores):
        escala += [[i / 6, c], [(i + 1) / 6, c]]
    fig = go.Figure(go.Heatmap(z=z, x=tipos, y=[corta[m_] for m_ in mods], zmin=-0.5, zmax=5.5, colorscale=escala, showscale=False, xgap=3,
                               ygap=3, hoverinfo="skip"))
    for i, m_ in enumerate(mods):
        for j, t_ in enumerate(tipos):
            fig.add_annotation(x=t_, y=corta[m_], text=txt[i][j], showarrow=False,
                               font=dict(size=12, color="#ffffff" if z[i][j] in (0, 4) else TINTA))
    elegido = (st.session_state.get("f_tipo"), st.session_state.get("f_modalidad"))
    fig.add_scatter(x=hx, y=[corta[m_] for m_ in hy], mode="markers", marker=dict(symbol="square", size=34, color="rgba(0,0,0,0)",
                                                           line=dict(color=[TINTA if (a, b) == elegido else "rgba(0,0,0,0)"
                                                                            for a, b in celdas], width=2.5)),
                    hovertext=hc, hovertemplate="%{hovertext}<extra></extra>", showlegend=False)
    fig.update_layout(height=max(300, 46 * len(mods) + 80), plot_bgcolor="#ffffff",
                      xaxis=dict(side="top", title=None, showgrid=False, fixedrange=True, tickangle=0,
                                 tickfont=dict(size=11)),
                      yaxis=dict(automargin=True, title=None, showgrid=False, fixedrange=True))
    fiables = pt[pt["terminados"] >= MIN_TERMINADOS]
    if len(fiables):
        mx = fiables.loc[fiables["tasa"].idxmax()]
        texto = f"La desviación más alta: {mx['tipo_de_contrato'].lower()} por {mx['modalidad_de_contratacion'].lower()} ({pct(mx['tasa'])})"
    else:
        texto = "Sin combinaciones con suficientes contratos terminados"
    titulo(texto, "Tasa de desviación observada de los contratos ya terminados, por tipo de contrato y modalidad, en el "
                  "alcance elegido (país, región, departamento o entidad). El color compara con el país, igual que el "
                  f"mapa. En gris, las combinaciones con menos de {MIN_TERMINADOS} terminados. Un clic en una celda "
                  "filtra el embudo y la tabla de entidades por ese tipo y esa modalidad (otro clic la quita).")
    grafico(fig, clave="g_patrones", al_elegir=_clic_patron)


def _clic_embudo():
    ev = st.session_state.get("g_embudo") or {}
    puntos = (ev.get("selection") or {}).get("points") or []
    nits = st.session_state.get("_nits_embudo") or {}
    if puntos:
        lista = nits.get(puntos[0].get("curve_number"), [])
        i = puntos[0].get("point_index", puntos[0].get("point_number"))
        if i is not None and i < len(lista):
            st.session_state["f_entidad"] = lista[i]


def _senal(r, n, p0):
    se = math.sqrt(p0 * (1 - p0) / max(n, 1))
    if r > p0 + 3.09 * se:
        return "Muy alta"
    if r > p0 + 1.96 * se:
        return "Alta"
    if r < p0 - 1.96 * se:
        return "Baja"
    return "Esperable"


COLOR_SENAL = {"Muy alta": CLASES_TASA[4], "Alta": CLASES_TASA[3], "Esperable": GRIS, "Baja": CLASES_TASA[1]}


def _embudo(e, p0, nit):
    fig = go.Figure()
    nmax = max(float(e["terminados"].max()), 50)
    nn = np.geomspace(5, nmax * 1.15, 120)
    se = np.sqrt(p0 * (1 - p0) / nn)
    for z_, estilo, nombre in ((3.09, "solid", "99,8 %"), (1.96, "dash", "95 %")):
        for signo in (1, -1):
            fig.add_scatter(x=nn, y=np.clip(p0 + signo * z_ * se, 0, 1), mode="lines", hoverinfo="skip", showlegend=False,
                            line=dict(color=GRIS_OSC if z_ > 3 else GRIS, width=1.2, dash=estilo))
        fig.add_annotation(x=math.log10(nn[-1]), y=min(1, p0 + z_ * se[-1]), text=nombre, showarrow=False, xanchor="left",
                           xshift=4, font=dict(size=11, color=TINTA_2))
    fig.add_hline(y=p0, line_dash="dot", line_color=GRIS_OSC, annotation_text=f"País {pct(p0, 1)}",
                  annotation_position="bottom right", annotation_font=dict(size=11, color=TINTA_2))
    nits = {}
    tope = max(float(e["alertas_abiertas"].max()), 1)
    curva = len(fig.data)
    for s_ in ["Esperable", "Baja", "Alta", "Muy alta"]:
        g = e[e["senal"] == s_]
        if g.empty:
            continue
        nits[curva] = g["nit_entidad"].tolist()
        curva += 1
        fig.add_scatter(
            x=g["terminados"], y=g["tasa_observada"], mode="markers", name=s_,
            marker=dict(size=7 + 24 * np.sqrt(g["alertas_abiertas"] / tope), color=COLOR_SENAL[s_], opacity=0.85,
                        line=dict(color=[TINTA if x == nit else "white" for x in g["nit_entidad"]],
                                  width=[3 if x == nit else 1 for x in g["nit_entidad"]])),
            customdata=np.c_[g["nombre_entidad"], g["departamento"], g["alertas_abiertas"], g["desviados_terminados"]],
            hovertemplate="<b>%{customdata[0]}</b><br>%{customdata[1]}<br>Desviación observada: %{y:.1%} "
                          "(%{customdata[3]:,.0f} de %{x:,.0f} terminados)<br>Alertas abiertas: %{customdata[2]:,.0f}"
                          "<extra></extra>")
    st.session_state["_nits_embudo"] = nits
    fig.update_layout(height=470, legend=dict(title_text="Desviación frente a lo esperable: "),
                      xaxis=dict(type="log", title="Contratos terminados (escala logarítmica)"),
                      yaxis=dict(title="Tasa de desviación observada", tickformat=".0%", range=[0, min(1.02, e["tasa_observada"].max() * 1.1 + .05)]))
    k = int((e["senal"] == "Muy alta").sum())
    texto = (f"{num(k)} entidades se desvían mucho más de lo esperable para su tamaño" if k
             else "Ninguna entidad supera el límite de control del 99,8 %")
    titulo(texto, "Gráfico de embudo: cada punto es una entidad. Con pocos contratos, una tasa alta puede ser azar; por "
                  "eso los límites se abren a la izquierda. Fuera de la línea continua (99,8 %) la diferencia con el país "
                  "difícilmente es casualidad. El tamaño del punto es el número de alertas abiertas: arriba a la "
                  "derecha y grande = entidad para auditar ya. Un clic en un punto abre la entidad abajo.")
    grafico(fig, clave="g_embudo", al_elegir=_clic_embudo)


def _clic_tabla_ent():
    ev = st.session_state.get("tabla_entidades") or {}
    filas = (ev.get("selection") or {}).get("rows") or []
    orden = st.session_state.get("_orden_entidades") or []
    if filas and filas[0] < len(orden):
        st.session_state["f_entidad"] = orden[filas[0]]


def _tabla_entidades(e):
    t = e.sort_values(["alertas_abiertas", "tasa_observada"], ascending=False).reset_index(drop=True)
    st.session_state["_orden_entidades"] = t["nit_entidad"].tolist()
    v = pd.DataFrame({"Entidad": t["nombre_entidad"], "Frente a lo esperable": t["senal"],
                      "Alertas abiertas": t["alertas_abiertas"], "Desviación observada": 100 * t["tasa_observada"],
                      "Terminados": t["terminados"], "Departamento": t["departamento"], "Sobre el tope": t["excede_tope"],
                      "Adicionado (M$)": t["pesos_adicionados"].fillna(0) / 1e6})

    def color(s_):
        c = COLOR_SENAL.get(s_)
        if not c:
            return ""
        texto = "#ffffff" if s_ in ("Muy alta", "Baja") else TINTA
        return f"background-color: {c}; color: {texto}; font-weight: 600" if s_ != "Esperable" else f"color: {TINTA_2}"
    estilo = v.style.map(color, subset=["Frente a lo esperable"]).map(
        lambda x: f"color: {ROJO}; font-weight: 600" if x and x > 0 else f"color: {TENUE}", subset=["Sobre el tope"])
    st.dataframe(estilo, hide_index=True, width="stretch", height=420, key="tabla_entidades",
                 on_select=_clic_tabla_ent, selection_mode="single-row",
                 column_config={
                     "Entidad": st.column_config.TextColumn(width="medium"),
                     "Desviación observada": st.column_config.ProgressColumn(
                         "Desviación obs.", format="%.0f %%", min_value=0, max_value=100,
                         help="De sus contratos terminados, los que tuvieron adición o prórroga."),
                     "Frente a lo esperable": st.column_config.TextColumn("Frente a lo esperable", width="small",
                                                                          help="Según los límites del gráfico de embudo."),
                     "Alertas abiertas": st.column_config.NumberColumn(format="%d", help=AYUDA_ALERTAS),
                     "Sobre el tope": st.column_config.NumberColumn(format="%d", help=AYUDA_TOPE),
                     "Adicionado (M$)": st.column_config.NumberColumn(format="%.0f", help="Pesos agregados por adiciones "
                                                                                           "en valor (millones)."),
                 })
    st.download_button("Descargar CSV", v.to_csv(index=False).encode("utf-8"), "entidades.csv", icon=":material/download:",
                       key="csv_entidades", type="tertiary")


def plan():
    anios = sorted(_opciones()["anio_firma"])
    c = _barra([1, 1.3, 1.7, 1.05, 1.5])
    reg, dep, deps = jurisdiccion(c[0], contenedor_dep=c[1])
    a0, a1 = filtro("select_slider", "Firmados entre", "anios", anios, (anios[0], anios[-1]), c[2],
                    help="Años de firma de los contratos que se cuentan en el mapa, los patrones y las entidades.")
    tipo, mod = _tipo(c[3]), _modalidad(c[4])
    q = dict(tipo=tipo, modalidad=mod, desde=f"{a0}-01-01", hasta=f"{a1}-12-31")

    terr = pd.DataFrame(get("/territorio", **q))
    if terr.empty or terr["terminados"].fillna(0).sum() == 0:
        st.info("No hay contratos terminados con estos filtros.")
        return
    p0 = float((terr["tasa_observada"].fillna(0) * terr["terminados"].fillna(0)).sum() / terr["terminados"].fillna(0).sum())
    e = pd.DataFrame(get("/entidades", limite=1000, min_contratos=10, deps=deps, **q))
    if not e.empty:
        e = e[e["terminados"] >= 5].copy()
        e["senal"] = [_senal(r, n, p0) for r, n in zip(e["tasa_observada"], e["terminados"])]
    nit = st.session_state.get("f_entidad")
    nombre_ent = None
    if nit:
        fila = e[e["nit_entidad"] == nit] if not e.empty else e
        if len(fila):
            nombre_ent = fila["nombre_entidad"].iloc[0]
        else:
            nit = None
            st.session_state.pop("f_entidad", None)

    with st.container(horizontal=True, vertical_alignment="center", gap="small"):
        st.button("Colombia", icon=":material/public:", type="tertiary", on_click=_ir_a, args=("colombia",), key="miga_co")
        if reg != "Todas":
            st.markdown(f"<span style='color:{TENUE}'>›</span>", unsafe_allow_html=True, width="content")
            st.button(f"Región {reg}", type="tertiary", on_click=_ir_a, args=("region",), key="miga_reg")
        if dep != "Todos":
            st.markdown(f"<span style='color:{TENUE}'>›</span>", unsafe_allow_html=True, width="content")
            st.button(dep, type="tertiary", on_click=_ir_a, args=("departamento",), key="miga_dep")
        if nombre_ent:
            st.markdown(f"<span style='color:{TENUE}'>›</span>&nbsp; <b>{nombre_ent}</b>", unsafe_allow_html=True,
                        width="content")

    izq, der = st.columns([1.1, 1], gap="large")
    with izq:
        t_ = terr[terr["departamento"].isin(region_de())]
        k = sum(1 for r, n in zip(t_["tasa_observada"], t_["terminados"]) if _clase(None if vacio(r) else r - p0, n) in (3, 4))
        titulo(f"{k} departamentos se desvían más que el país ({pct(p0, 1)})",
               "Color: tasa de desviación observada de los contratos terminados frente a la del país, en puntos "
               "porcentuales (pp). Círculos: alertas abiertas, donde una auditoría todavía llega a tiempo. Un clic en un "
               "departamento lo elige y filtra todo lo demás. El ícono de lista muestra los mismos datos como ranking.")
        if vista("mapa", {"Mapa": ":material/map:", "Ranking": ":material/format_list_numbered:"}) == "Mapa":
            _mapa(terr, p0, reg, dep)
        else:
            _ranking_deps(terr, p0, dep)
    with der:
        # La matriz cruza todos los tipos y modalidades: se compara con el país completo (sin el filtro de tipo y
        # modalidad), no con la tasa de la celda elegida.
        tg = pd.DataFrame(get("/territorio", desde=q["desde"], hasta=q["hasta"]))
        p0_total = float((tg["tasa_observada"].fillna(0) * tg["terminados"].fillna(0)).sum() / tg["terminados"].fillna(0).sum())
        _patrones(q, deps, nit, p0_total)

    if e.empty:
        st.info("Ninguna entidad con al menos 10 contratos en este alcance.")
        return
    izq, der = st.columns([1.1, 1], gap="large")
    with izq:
        _embudo(e, p0, nit)
    with der:
        titulo(f"Entidades · {num(len(e))}", "Ordenadas por alertas abiertas. Seleccione una fila para ver la línea de "
                                            "tiempo de sus contratos.")
        _tabla_entidades(e)

    if nit:
        _entidad(nit, nombre_ent, e[e["nit_entidad"] == nit].iloc[0], p0)
    else:
        st.info("Elija una entidad en el embudo o en la tabla para ver la línea de tiempo de sus contratos.",
                icon=":material/touch_app:")


def _entidad(nit, nombre, fila, p0):
    st.divider()
    st.markdown(f"### {nombre}")
    st.caption(f"NIT {nit} · {fila['departamento']}")
    k = st.columns(4)
    k[0].metric("Contratos", num(fila["contratos"]), border=True, help="Contratos en el alcance y periodo elegidos.")
    k[1].metric("Desviación observada", pct(fila["tasa_observada"], 1), border=True, delta_color="inverse",
                delta=f"{'+' if fila['tasa_observada'] >= p0 else '-'}{num(abs(fila['tasa_observada'] - p0) * 100, 1)} pp frente al país",
                help=f"De sus {num(fila['terminados'])} contratos terminados, los que tuvieron adición o prórroga.")
    k[2].metric("Alertas abiertas", num(fila["alertas_abiertas"]), border=True, help=AYUDA_ALERTAS)
    k[3].metric("Adicionado", f"$ {millones(fila['pesos_adicionados'])} M" if not vacio(fila["pesos_adicionados"]) else "—",
                border=True, help="Pesos agregados por adiciones en valor a sus contratos. M = millones de pesos.")

    c = pd.DataFrame(get(f"/entidades/{nit}/contratos", limite=400))
    if c.empty:
        return
    c = preparar(c)
    hoy = pd.Timestamp.now().normalize()
    c = c.dropna(subset=["fecha_de_firma"])
    c["fin"] = c["fin_pactado"].fillna(c["fecha_de_firma"] + pd.to_timedelta(c["duracion_pactada_dias"].fillna(30), unit="D"))
    vig = c[c["censurado"] == 1]
    c = pd.concat([vig, c[c["censurado"] == 0]]).head(40).sort_values("fecha_de_firma")
    c["etq"] = [f"{t_} · {i.split('.')[-1]}" for t_, i in zip(c["tipo_de_contrato"], c["id_contrato"])]
    fig = go.Figure()
    curvas = {}
    for niv in NIVELES:
        g = c[c["nivel"] == niv]
        if g.empty:
            continue
        curvas[len(fig.data)] = g["id_contrato"].tolist()
        dur = (g["fin"] - g["fecha_de_firma"]).dt.total_seconds() * 1000
        fig.add_bar(y=g["etq"], x=dur, base=g["fecha_de_firma"], orientation="h", name=f"Riesgo {niv.lower()}",
                    marker=dict(color=NIVEL_COLOR[niv], line=dict(color="white", width=1)),
                    customdata=np.c_[g["riesgo_pct"], g["que_paso"], g["fecha_de_firma"].dt.strftime("%d/%m/%Y"),
                                     g["fin"].dt.strftime("%d/%m/%Y")],
                    hovertemplate="<b>%{y}</b><br>Firma %{customdata[2]} → fin pactado %{customdata[3]}<br>Riesgo "
                                  "%{customdata[0]:.0f} %<br>%{customdata[1]}<extra></extra>")
    pr = c[c["dias_adicionados"].fillna(0) > 0]
    if len(pr):
        fig.add_bar(y=pr["etq"], x=pr["dias_adicionados"] * 86400000, base=pr["fin"], orientation="h", name="Prórroga",
                    marker=dict(color="#ffffff", line=dict(color=GRIS_OSC, width=1), pattern=dict(shape="/", fgcolor=GRIS_OSC, size=6)),
                    customdata=pr["dias_adicionados"], hovertemplate="<b>%{y}</b><br>Prórroga de %{customdata:,.0f} días<extra></extra>")
    ad = c.dropna(subset=["primera_adicion_valor"])
    if len(ad):
        sobre = ad["excede_tope"].fillna(False).astype(bool)
        for mask, nombre_, color in ((~sobre, "Adición en valor", TINTA), (sobre, "Adición sobre el tope", ROJO)):
            g = ad[mask]
            if len(g):
                fig.add_scatter(y=g["etq"], x=g["primera_adicion_valor"], mode="markers", name=nombre_,
                                marker=dict(symbol="diamond", size=11, color=color, line=dict(color="white", width=1.5)),
                                customdata=g["que_paso"], hovertemplate="<b>%{y}</b><br>Primera adición: %{x|%d/%m/%Y}"
                                                                        "<br>%{customdata}<extra></extra>")
    fig.add_vline(x=hoy.timestamp() * 1000, line_color=TINTA, line_width=1.5, annotation_text="Hoy",
                  annotation_position="top", annotation_font=dict(color=TINTA, size=11))
    fig.update_layout(barmode="overlay", height=max(320, 24 * len(c) + 110), bargap=0.3,
                      xaxis=dict(type="date", title=None, tickformat="%m/%Y"),
                      yaxis=dict(type="category", categoryorder="array", categoryarray=c["etq"].tolist()[::-1],
                                 automargin=True, title=None))
    n_vig, n_al = len(vig), int(((vig["riesgo"] >= 0.5) & ~vig["ya_desviado"].astype(bool)).sum())
    titulo(f"{num(n_vig)} contratos en ejecución; {num(n_al)} son alertas abiertas",
           "Línea de tiempo de los contratos de la entidad (los que están en ejecución y los últimos terminados, hasta "
           "40): cada barra va de la firma al fin pactado y su color es el nivel de riesgo al firmar. La parte rayada es "
           "la prórroga y el rombo, la primera adición en valor (rojo si pasa el tope legal). Un clic en una barra abre "
           "el expediente del contrato.")
    ev = grafico(fig, clave=f"g_linea_{nit}")
    puntos = (ev or {}).get("selection", {}).get("points", []) if ev else []
    if puntos:
        lista = curvas.get(puntos[0].get("curve_number"), [])
        i = puntos[0].get("point_index", puntos[0].get("point_number"))
        if i is not None and i < len(lista):
            abrir_expediente(lista[i])


# ====================================================================== 4. EXPEDIENTE DEL CONTRATO
def _resultado_vivo(ref, idc=None):
    try:
        cod, cuerpo = consultar_vivo(ref)
    except requests.RequestException:
        return []
    if cod != 200:
        return []
    res = [r for r in cuerpo.get("resultados", []) if not r.get("fuera_de_alcance")]
    return [r for r in res if r["ficha"].get("id_contrato") == idc] if idc else res


def _buscar():
    st.session_state["expediente_id"] = None
    st.session_state["expediente_ref"] = st.session_state.get("w_buscar", "").strip()


def expediente():
    with st.container(key="filtros"):
        st.text_input("Buscar un contrato", key="w_buscar", on_change=_buscar,
                      value=st.session_state.get("expediente_id") or st.session_state.get("expediente_ref") or "",
                      placeholder="ID del contrato (CO1.PCCNTR…) o enlace del proceso en SECOP II, y Enter",
                      help="Si el contrato no está en la base (llegó hoy o es de fuera del corte), se busca en SECOP II en "
                           "este momento y se puntúa con el mismo modelo.")
    idc = st.session_state.get("expediente_id")
    ref = st.session_state.get("expediente_ref")
    vivo = None
    if not idc and ref:
        m_ = re.search(r"CO1\.PCCNTR\.\d+", ref)
        if m_ and get_opcional(f"/contratos/{m_.group(0)}"):
            idc = m_.group(0)
        else:
            with st.spinner("Buscando en SECOP II en vivo…"):
                res = _resultado_vivo(ref)
            if not res:
                st.warning("No se encontró ese contrato en la base ni en SECOP II.", icon=":material/search_off:")
                return
            if len(res) > 1:
                ops = {r["ficha"]["id_contrato"]: r for r in res}
                idc = st.selectbox("El proceso tiene varios contratos", list(ops),
                                   format_func=lambda i: f"{i} · {ops[i]['ficha'].get('nombre_proveedor') or ''}")
            else:
                idc = res[0]["ficha"]["id_contrato"]
            vivo = next(r for r in res if r["ficha"]["id_contrato"] == idc)
    if not idc:
        st.markdown(f"""<div style="text-align:center;padding:4rem 1rem;color:{TINTA_2}">
            <div style="font-size:2.4rem;color:{MARCA}">⌕</div>
            <div style="font-size:1.1rem;font-weight:600;color:{TINTA}">Ningún contrato abierto</div>
            <div>Busque por ID o enlace de SECOP II, o abra un contrato desde cualquier tabla o gráfico del tablero.</div>
            </div>""", unsafe_allow_html=True)
        return
    _mostrar(idc, vivo)


def _valores(c, va_vivo):
    """Valor y plazo frente a lo pactado. Corrige el valor inicial: si el precio base del proceso cubre varios
    contratos (lotes), «valor hoy / valor inicial» no se puede comparar y no se muestra como adición."""
    if va_vivo:
        va = dict(va_vivo)
    else:
        ini = c.get("valor_inicial")
        tiene = (c.get("n_adiciones_valor") or 0) > 0
        act = c.get("valor_actual") if tiene else ini
        va = {"valor_inicial": ini, "valor_actual": act, "pct_valor": c.get("pct_valor_adicionado"),
              "pct_valor_smmlv": c.get("pct_valor_smmlv"), "plazo_inicial_dias": c.get("duracion_pactada_dias"),
              "dias_prorroga": c.get("dias_adicionados") or 0, "pct_plazo": c.get("pct_plazo_adicionado"),
              "tope": c.get("tope") or {}, "con_adicion": tiene}
    va.setdefault("con_adicion", not vacio(va.get("pct_valor")) or (va.get("valor_actual") or 0) != (va.get("valor_inicial") or 0))
    va["comparable"] = not (va["con_adicion"] and vacio(va.get("pct_valor")))
    return va


def _cascada(contrib, variables, nombres, crudo, riesgo, k=8):
    s = pd.Series({k_: v for k_, v in (contrib or {}).items() if not vacio(v)}, dtype=float)
    if s.empty:
        return None, None
    sig = lambda x: 1 / (1 + math.exp(-x))  # noqa: E731
    crudo = min(max(crudo if not vacio(crudo) else riesgo, 1e-4), 1 - 1e-4)
    base = math.log(crudo / (1 - crudo)) - s.sum()
    orden = s.abs().sort_values(ascending=False).index
    pasos = [(_etiqueta(v, variables, nombres), s[v]) for v in orden[:k]]
    resto = s[orden[k:]].sum()
    if len(orden) > k:
        pasos.append((f"Otras {len(orden) - k} características", resto))
    y, x, medida, texto = ["Punto de partida: contrato típico"], [sig(base)], ["absolute"], [pct(sig(base))]
    acum = base
    for etq, v in pasos:
        d = sig(acum + v) - sig(acum)
        acum += v
        y.append(etq), x.append(d), medida.append("relative"), texto.append(f"{'+' if d >= 0 else '−'}{num(abs(d) * 100, 1)} pp")
    cal = min(max(riesgo, 0.01), 0.99) - sig(acum)
    y += ["Ajuste de calibración", "Riesgo al firmar"]
    x += [cal, 0]
    medida += ["relative", "total"]
    texto += [f"{'+' if cal >= 0 else '−'}{num(abs(cal) * 100, 1)} pp", pct_riesgo(riesgo)]
    fig = go.Figure(go.Waterfall(
        orientation="h", y=y, x=x, measure=medida, text=texto, textposition="outside", cliponaxis=False,
        increasing=dict(marker=dict(color=NARANJAS[2])), decreasing=dict(marker=dict(color=AZUL)),
        totals=dict(marker=dict(color=MARCA)), connector=dict(line=dict(color=EJE, width=1, dash="dot")),
        hovertemplate="%{y}<br>%{text}<extra></extra>"))
    fig.update_layout(height=110 + 34 * len(y), showlegend=False, margin=dict(r=60),
                      xaxis=dict(title="Probabilidad de adición o prórroga", tickformat=".0%", rangemode="tozero"),
                      yaxis=dict(autorange="reversed", automargin=True, title=None))
    return fig, pasos[0][0] if pasos else None


def _barras_shap(contrib, variables, nombres, k=10):
    s = pd.Series({k_: v for k_, v in (contrib or {}).items() if not vacio(v)}, dtype=float)
    s = s.reindex(s.abs().sort_values(ascending=False).index).head(k)[::-1]
    fig = go.Figure(go.Bar(x=s.values, y=[_etiqueta(v, variables, nombres) for v in s.index], orientation="h",
                           marker_color=[NARANJAS[2] if v > 0 else AZUL for v in s.values],
                           hovertemplate="%{y}<extra></extra>"))
    fig.add_vline(x=0, line_color=GRIS_OSC)
    lim = float(s.abs().max()) * 1.1
    fig.update_layout(height=400, showlegend=False, yaxis=dict(automargin=True),
                      xaxis=dict(range=[-lim, lim], showticklabels=False, title="← baja el riesgo      sube el riesgo →"))
    return fig


def _etiqueta(var, variables, nombres):
    v = (variables or {}).get(var)
    n = nombres.get(var, var)
    if vacio(v):
        return f"{n}: no reportado"
    if var == "log_precio_base":
        return f"{n}: $ {millones(math.expm1(v))} M"
    if var in ("prov_tasa_hist", "ent_tasa_hist", "descuento_adjudicacion"):
        return f"{n}: {pct(v)}"
    if isinstance(v, float):
        return f"{n}: {num(v, 0 if abs(v) >= 10 or v == int(v) else 2)}"
    return f"{n}: {v}"


def _ejecucion(va, c, tipo):
    tope = va.get("tope") or {}
    filas = []
    hoy = pd.Timestamp.now()
    p_val = va.get("pct_valor_smmlv") if not vacio(va.get("pct_valor_smmlv")) else va.get("pct_valor")
    if va["con_adicion"] and va["comparable"] and not vacio(p_val):
        color = ROJO if tope.get("estado") in ("excede", "posible_exceso") else NARANJAS[1]
        filas.append(("Valor", 1 + p_val, color, f"+{pct(p_val)}"))
    plazo = va.get("plazo_inicial_dias")
    dias = va.get("dias_prorroga") or 0
    if dias and plazo:
        filas.append(("Plazo", 1 + dias / plazo, NARANJAS[1], f"+{num(dias)} días ({pct(dias / plazo)})"))
    elif plazo and c.get("fecha_de_firma"):
        trans = (hoy - pd.Timestamp(c["fecha_de_firma"]).tz_localize(None)).days / plazo
        filas.append(("Plazo", min(max(trans, 0), 1.6), GRIS, f"{pct(min(trans, 9.99))} transcurrido"))
    if not filas:
        return
    fig = go.Figure()
    fig.add_bar(y=[f[0] for f in filas], x=[1] * len(filas), orientation="h", marker_color=VACIO, width=0.55,
                hoverinfo="skip", showlegend=False)
    fig.add_bar(y=[f[0] for f in filas], x=[f[1] for f in filas], orientation="h", width=0.3,
                marker_color=[f[2] for f in filas], text=[f[3] for f in filas], textposition="outside", cliponaxis=False,
                hovertemplate="%{y}: %{x:.0%} de lo pactado<extra></extra>", showlegend=False)
    fig.add_vline(x=1, line_color=GRIS_OSC, line_width=1)
    con_tope = any(f[0] == "Valor" for f in filas) and tope.get("estado") != "no_aplica"
    if con_tope:
        i_val = [f[0] for f in filas][::-1].index("Valor")
        fig.add_shape(type="line", x0=1.5, x1=1.5, y0=i_val - 0.4, y1=i_val + 0.4, line=dict(color=ROJO, width=2.5))
    xmax = max(1.75, max(f[1] for f in filas) * 1.3)
    marcas = [0, 0.5, 1] + ([1.5] if con_tope else []) + [x / 2 for x in range(4 if con_tope else 3, int(xmax * 2) + 1)]
    textos = {0: "0", 0.5: "50 %", 1: "<b>Pactado</b>", 1.5: "<b>Tope 150 %</b>" if con_tope else "150 %"}
    fig.update_layout(barmode="overlay", height=90 + 60 * len(filas), margin=dict(t=30, r=20),
                      xaxis=dict(range=[0, xmax], tickvals=marcas, ticktext=[textos.get(x, f"{int(x * 100)} %") for x in marcas],
                                 title="Frente a lo pactado al firmar"),
                      yaxis=dict(categoryorder="array", categoryarray=[f[0] for f in filas][::-1], title=None))
    if va["con_adicion"] and va["comparable"]:
        texto = (f"La adición pasa el tope legal: +{pct(p_val)} del valor inicial" if tope.get("estado") in ("excede", "posible_exceso")
                 else f"El valor creció {pct(p_val)}" + (f" y el plazo {pct(dias / plazo)}" if dias and plazo else ""))
    elif dias and plazo:
        texto = f"El plazo se extendió {num(dias)} días ({pct(dias / plazo)})"
    else:
        texto = "Sin adición ni prórroga hasta hoy"
    titulo(texto, "Valor y plazo de hoy frente a lo pactado al firmar (100 %). La línea roja es el tope legal de las "
                  "adiciones: 50 % del valor inicial medido en salarios mínimos (Ley 80, art. 40). " + (tope.get("texto") or "")
                  + " Sin desviación, la barra gris muestra cuánto del plazo ya pasó.")
    grafico(fig)


def _historial(variables, habitual):
    filas = []
    for pref, nombre in (("ent", "Esta entidad"), ("prov", "Este contratista")):
        tasa = variables.get(f"{pref}_tasa_hist")
        n = variables.get(f"{pref}_contratos_previos")
        d = variables.get(f"{pref}_desviaciones_previas")
        if not vacio(tasa):
            filas.append((f"{nombre} ({num(n or 0)} contratos previos)", tasa, n, d))
    if not filas:
        return
    fig = go.Figure()
    for etq, tasa, n, d in filas:
        fig.add_shape(type="line", x0=habitual, x1=tasa, y0=etq, y1=etq, line=dict(color=REJILLA, width=3))
    fig.add_scatter(x=[f[1] for f in filas], y=[f[0] for f in filas], mode="markers+text",
                    text=[pct(f[1]) for f in filas], textposition="middle right",
                    marker=dict(size=15, color=[CLASES_TASA[3] if f[1] > habitual + 0.02 else CLASES_TASA[1]
                                                if f[1] < habitual - 0.02 else GRIS for f in filas],
                                line=dict(color="white", width=2)),
                    customdata=[[num(f[3] or 0), num(f[2] or 0)] for f in filas],
                    hovertemplate="%{y}<br>Tasa suavizada: %{x:.1%}<br>%{customdata[0]} desviaciones en "
                                  "%{customdata[1]} contratos previos<extra></extra>", showlegend=False)
    fig.add_vline(x=habitual, line_dash="dot", line_color=GRIS_OSC, annotation_text=f"Lo habitual {pct(habitual)}",
                  annotation_position="top", annotation_font=dict(size=11, color=TINTA_2))
    fig.update_layout(height=200, margin=dict(t=34, r=40),
                      xaxis=dict(tickformat=".0%", range=[0, max(max(f[1] for f in filas), habitual) * 1.35],
                                 title="Desviaciones previas a esta firma"), yaxis=dict(automargin=True, title=None))
    ent = next((f for f in filas if f[0].startswith("Esta entidad")), None)
    if ent:
        comp = "más" if ent[1] > habitual + 0.02 else "menos" if ent[1] < habitual - 0.02 else "lo mismo"
        texto = f"Antes de firmar, la entidad se desviaba {comp} que lo habitual ({pct(ent[1])})"
    else:
        texto = "Historial del contratista antes de esta firma"
    titulo(texto, "Parte de los contratos anteriores a esta firma que terminaron con adición o prórroga, para la entidad "
                  "y para el contratista. Es una tasa suavizada: con pocos contratos previos se acerca a lo habitual para "
                  "no exagerar por azar. Es la variable que más pesa en el modelo.")
    grafico(fig)


def _simulador(variables, clave):
    with st.expander("Probar otro escenario", icon=":material/tune:"):
        v = variables
        sin_plazo = vacio(v.get("duracion_pactada_dias"))
        dur0 = 180 if sin_plazo else int(v["duracion_pactada_dias"])
        ofe0 = max(1, int(v.get("proveedores_unicos_con") or 1))
        pb0 = float(math.expm1(v["log_precio_base"]) / 1e6) if not vacio(v.get("log_precio_base")) else 100.0
        a, b, c, d = st.columns([1, 1, 1, 1.1], vertical_alignment="bottom")
        dur = a.number_input("Plazo pactado (días)", 1, 7300, min(dur0, 7300), key=f"d{clave}",
                             help="Este contrato no reportó plazo; 180 es solo un punto de partida." if sin_plazo else
                             "Plazo pactado al firmar. Plazos largos se asocian con más prórrogas.")
        ofe = b.number_input("Oferentes", 1, max(1000, ofe0), ofe0, key=f"o{clave}",
                             help="Personas o empresas que presentaron oferta. 1 = sin competencia.")
        pb = c.number_input("Precio base (millones $)", 0.0, max(1e7, pb0), float(round(pb0)), step=1.0, format="%.0f",
                            key=f"p{clave}", help=f"Presupuesto oficial del proceso. Valor real: {pesos(pb0 * 1e6)}.")
        if d.button("Recalcular", key=f"b{clave}", icon=":material/refresh:", width="stretch"):
            sim = post("/simular", {"variables": v, "cambios": {"duracion_pactada_dias": dur, "proveedores_unicos_con": ofe,
                                                                "log_precio_base": math.log1p(max(pb, 0.001) * 1e6)}})
            st.metric("Riesgo con estos cambios", pct_riesgo(sim["riesgo_simulado"]),
                      delta=f"{'+' if sim['cambio'] >= 0 else '-'}{num(abs(100 * sim['cambio']), 0)} pp", delta_color="inverse",
                      help="Lo que el modelo asocia con esas condiciones en los datos; no es una relación de causa y efecto.")


def _mostrar(idc, vivo=None):
    db = get_opcional(f"/contratos/{idc}")
    if vivo is None:
        with st.spinner("Consultando SECOP II en vivo…"):
            res = _resultado_vivo(idc, idc)
        vivo = res[0] if res else None
    if not db and not vivo:
        st.warning("No se encontró el contrato en la base ni en SECOP II.", icon=":material/search_off:")
        return
    c = (db or {}).get("contrato") or {}
    fi, d = (vivo or {}).get("ficha") or {}, (vivo or {}).get("desenlace") or {}
    variables = (db or {}).get("variables") or (vivo or {}).get("variables") or {}
    contrib = (db or {}).get("contribuciones") or (vivo or {}).get("contribuciones")
    va = _valores(c, (vivo or {}).get("valores"))
    tipo = c.get("tipo_de_contrato") or variables.get("tipo_de_contrato")
    riesgo = c["riesgo"] if c else vivo["riesgo"]
    crudo = c.get("puntaje_crudo") if c else vivo.get("puntaje_crudo")
    if c:
        c = {**c, "fecha_de_firma": c.get("fecha_de_firma")}

    # Encabezado: quién, qué, cuándo y el estado, en etiquetas.
    st.markdown(f"### {fi.get('nombre_entidad') or c.get('nombre_entidad') or idc}")
    estado = None
    if c:
        from base import que_paso
        estado = que_paso(c)
    elif d:
        estado = "Con adición o prórroga" if d.get("ya_desviado") else "Sin adición ni prórroga"
    chips = [chip_nivel(riesgo)]
    if estado:
        chips.append(chip(estado, "#fdecec" if "tope" in estado else "#ffffff", ROJO if "tope" in estado else TINTA, EJE))
    for x in (tipo, c.get("modalidad_de_contratacion") or variables.get("modalidad_de_contratacion"),
              c.get("departamento") or variables.get("departamento"),
              f"Firmado el {fecha(fi.get('fecha_de_firma') or c.get('fecha_de_firma'))}",
              f"SECOP: {d['estado_contrato']}" if d.get("estado_contrato") else None, idc):
        if x:
            chips.append(chip(x, "#ffffff", TINTA_2, EJE))
    st.markdown("".join(chips), unsafe_allow_html=True)
    if fi.get("objeto"):
        st.caption(f"Objeto: {fi['objeto'][:300]}{'…' if len(fi['objeto']) > 300 else ''}")
    a, b = st.columns([1, 4], vertical_alignment="center")
    if fi.get("url_secop"):
        a.link_button("Abrir en SECOP II", fi["url_secop"], icon=":material/open_in_new:")
    if not vivo:
        b.caption("SECOP II no respondió: el estado es el de la última revisión del sistema.")

    k = st.columns(4)
    ini, act = va.get("valor_inicial"), va.get("valor_actual")
    k[0].metric("Valor inicial", f"$ {millones(ini)} M" if not vacio(ini) and va["comparable"] else "No comparable",
                border=True, help=AYUDA_VALOR_INICIAL + (f" Cifra completa: {pesos(ini)}." if va["comparable"] else
                                                         " Este proceso tiene un precio base que cubre varios contratos "
                                                         "(lotes): el valor inicial de este contrato no se puede calcular "
                                                         "y no se compara con el valor de hoy."))
    k[1].metric("Valor hoy", f"$ {millones(act)} M" if not vacio(act) else "—", border=True,
                help=f"Valor del contrato hoy en SECOP II, con las adiciones. Cifra completa: {pesos(act)}.")
    k[2].metric("Plazo pactado", f"{num(va.get('plazo_inicial_dias'))} días" if not vacio(va.get("plazo_inicial_dias")) else "—",
                border=True, help="Plazo pactado al firmar. «—» = SECOP II no registra el plazo de este contrato.")
    k[3].metric("Prórroga", f"+{num(va.get('dias_prorroga'))} días" if va.get("dias_prorroga") else "Ninguna", border=True,
                help="Días agregados al plazo por prórrogas registradas en SECOP II.")

    nombres = {x["variable"]: x["nombre"] for x in get("/importancia")}
    izq, der = st.columns([1.15, 1], gap="large")
    with izq:
        if contrib:
            fig, principal = _cascada(contrib, variables, nombres, crudo, riesgo)
            texto = f"Riesgo de {pct_riesgo(riesgo)}: lo que más lo mueve es {principal.split(':')[0].lower()}" if principal \
                else f"Riesgo de {pct_riesgo(riesgo)}"
            titulo(texto, AYUDA_RIESGO + " La cascada parte de un contrato típico y suma, una a una, las características "
                          "que más mueven el riesgo de este contrato (valores SHAP): naranja sube, azul baja. El ajuste de "
                          "calibración convierte el puntaje del modelo en una probabilidad que se cumple en los datos. "
                          "Muestra lo que el modelo asocia, no causas, y no prueba ninguna irregularidad. El ícono de "
                          "barras muestra las mismas contribuciones sin acumular.")
            if vista("explicacion", {"Cascada": ":material/waterfall_chart:", "Barras": ":material/align_horizontal_center:"}) == "Cascada":
                grafico(fig)
            else:
                grafico(_barras_shap(contrib, variables, nombres))
    with der:
        _ejecucion(va, c or {"fecha_de_firma": fi.get("fecha_de_firma")}, tipo)
        _historial(variables, tasa_habitual())
    if variables:
        _simulador(variables, idc)
