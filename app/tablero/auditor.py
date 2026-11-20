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


DEFECTO = {"ventana": 7, "region": "Todas", "departamento": "Todos", "tipo": "Todos", "modalidad": "Todas",
           "niveles": NIVELES}


def _quitar(clave):
    """× de una etiqueta de filtro: vuelve ese filtro a su valor por defecto."""
    if clave == "entidad":
        st.session_state.pop("f_entidad", None)
        return
    if clave == "anios":
        st.session_state.pop("f_anios", None)
        st.session_state.pop("w_anios", None)
        return
    poner(clave, DEFECTO[clave])
    if clave == "region":
        poner("departamento", "Todos")
    if clave in ("region", "departamento"):
        st.session_state.pop("f_entidad", None)


def _filtros(campos):
    """Un solo botón «Filtros». Lo que está activo se ve al lado como etiquetas que se quitan con ×."""
    v = {}
    with st.container(horizontal=True, vertical_alignment="center", gap="small", key="barra_filtros"):
        with st.popover("Filtros", icon=":material/tune:"):
            if "ventana" in campos:
                v["dias"] = filtro("segmented_control", "Llegaron en los últimos", "ventana", [1, 7, 30, 90], 7,
                                   format_func=lambda d: f"{d} {'día' if d == 1 else 'días'}") or 7
            if "anios" in campos:
                anios = sorted(_opciones()["anio_firma"])
                v["anios"] = filtro("select_slider", "Firmados entre", "anios", anios, (anios[0], anios[-1]))
            v["reg"], v["dep"], v["deps"] = jurisdiccion()
            v["tipo"], v["modalidad"] = _tipo(st), _modalidad(st)
            if "niveles" in campos:
                v["niveles"] = filtro("pills", "Nivel de riesgo", "niveles", NIVELES, NIVELES,
                                      selection_mode="multi") or NIVELES
        if "ventana" in campos:
            st.markdown(chip(f"Últimos {v['dias']} {'día' if v['dias'] == 1 else 'días'}", "#ffffff", TINTA_2, EJE),
                        unsafe_allow_html=True, width="content")
        activos = []
        if v["reg"] != "Todas":
            activos.append(("region", f"Región {v['reg']}"))
        if v["dep"] != "Todos":
            activos.append(("departamento", v["dep"]))
        if v["tipo"] != "Todos":
            activos.append(("tipo", v["tipo"]))
        if v["modalidad"] != "Todas":
            activos.append(("modalidad", v["modalidad"]))
        if "niveles" in campos and set(v["niveles"]) != set(NIVELES):
            activos.append(("niveles", "Nivel " + ", ".join(n.lower() for n in NIVELES if n in v["niveles"])))
        if "anios" in campos and tuple(v["anios"]) != (min(_opciones()["anio_firma"]), max(_opciones()["anio_firma"])):
            activos.append(("anios", f"{v['anios'][0]}–{v['anios'][1]}"))
        if "entidad" in campos and st.session_state.get("f_entidad"):
            nombre = (st.session_state.get("_nombres_entidades") or {}).get(st.session_state["f_entidad"], "Entidad")
            activos.append(("entidad", nombre))
        for clave, texto in activos:
            st.button(texto, icon=":material/close:", key=f"x_{clave}", on_click=_quitar, args=(clave,))
    return v


def _rgb(h, a=255):
    h = h.lstrip("#")
    return [int(h[i:i + 2], 16) for i in (0, 2, 4)] + [a]


# ====================================================================== 1. PANORAMA NACIONAL
def panorama():
    v = _filtros(["region", "tipo", "modalidad"])
    q = dict(tipo=v["tipo"], modalidad=v["modalidad"], deps=v["deps"])
    b7 = get("/bandeja", dias=7, limite=1, **q)["resumen"]
    b14 = get("/bandeja", dias=14, limite=1, **q)["resumen"]
    t = pd.DataFrame(get("/territorio", tipo=v["tipo"], modalidad=v["modalidad"]))
    if v["deps"] and not t.empty:
        t = t[t["departamento"].isin(v["deps"].split("|"))]

    # Titular de la página: el hallazgo de la semana, calculado (cambia con los filtros).
    n7, a7 = b7["firmados"], b7["riesgo_alto"]
    n_ant = b14["firmados"] - n7
    if n7:
        titulo(f"{num(a7)} de los {num(n7)} contratos que llegaron esta semana tienen riesgo alto",
               f"Riesgo alto: 50 % o más de probabilidad de terminar con adición o prórroga. {AYUDA_RIESGO}")
    else:
        titulo("Esta semana no llegaron contratos con estos filtros")
    k = st.columns(3)
    k[0].metric("Alertas abiertas", num(t["alertas_vigentes"].sum() if not t.empty else 0), border=True,
                help=AYUDA_ALERTAS)
    k[1].metric("Contratos nuevos · 7 días", num(n7), border=True, delta_color="off",
                delta=(f"{'+' if n7 >= n_ant else '-'}{num(abs(n7 - n_ant))} frente a la semana anterior" if n_ant > 0
                       else None),
                help="Contratos que el sistema encontró publicados en SECOP II en los últimos 7 días.")
    k[2].metric("Sobre el tope legal · desde 2021", num(t["excede_tope"].sum() if not t.empty else 0), border=True,
                help="Contratos firmados desde 2021 cuyas adiciones en valor superan el 50 % del valor inicial. "
                     + AYUDA_TOPE)

    top = get("/ranking", estado="abierto", limite=10, **q)
    if not top:
        titulo("Ninguna alerta abierta con estos filtros")
        return
    d = preparar(pd.DataFrame(top))
    titulo(_titular_urgentes(d), "Las 10 alertas abiertas de mayor riesgo: contratos en ejecución con riesgo alto y "
                                 "todavía sin adición ni prórroga, cuando una revisión aún llega a tiempo. Un clic en "
                                 "una fila abre el expediente.")
    cortas = ["riesgo_pct", "nombre_entidad"] + [c for c in ("tipo_de_contrato", "departamento")
                                                 if d[c].nunique() > 1] + ["valor_inicial_m"]
    tabla_contratos(d, "atencion", cortas=cortas)


def _titular_urgentes(d):
    """«Las 10 alertas más urgentes: 10 de interventoría, 7 en Bogotá». Solo nombra lo que se repite."""
    partes = []
    for col, prep in (("tipo_de_contrato", "de"), ("departamento", "en")):
        moda = d[col].mode()
        if len(moda):
            n = int((d[col] == moda.iloc[0]).sum())
            if n >= len(d) / 2:
                nombre = moda.iloc[0] if col == "departamento" else moda.iloc[0].lower()
                partes.append(f"{n} {prep} {nombre.replace('Distrito Capital de ', '')}")
    cab = f"Las {len(d)} alertas más urgentes"
    return f"{cab}: {', '.join(partes)}" if partes else f"{cab}, de mayor a menor riesgo"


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
    v = _filtros(["ventana", "region", "tipo", "modalidad", "niveles"])
    r = get("/bandeja", dias=v["dias"], tipo=v["tipo"], modalidad=v["modalidad"], deps=v["deps"], limite=5000)
    df = pd.DataFrame(r["contratos"])
    if df.empty:
        st.info("No llegaron contratos con estos filtros.", icon=":material/inbox:")
        return
    df = preparar(df)
    df = df[df["nivel"].isin(v["niveles"])].reset_index(drop=True)
    if df.empty:
        st.info("Ningún contrato de los niveles elegidos.", icon=":material/inbox:")
        return
    izq, der = st.columns([1, 1.3], gap="large")
    with izq:
        titulo(_titular_riesgo_valor(df), "Cada punto es un contrato que llegó en la ventana elegida. Arriba de la línea, "
                                          "riesgo alto (50 % o más). Arrastre sobre el gráfico para filtrar la lista.")
        sel = _riesgo_valor(df)
    with der:
        t = df[df["id_contrato"].isin(sel)] if sel else df
        t = t.sort_values("riesgo", ascending=False)
        if sel:
            titulo(f"{num(len(t))} contratos seleccionados en el gráfico")
        else:
            p = t.iloc[0]
            titulo(f"El de mayor riesgo: {_corto(p['nombre_entidad'])} ({pct_riesgo(p['riesgo'])})",
                   "Ordenados de mayor a menor riesgo. Un clic en una fila abre el expediente.")
        tabla_contratos(t, "alertas", alto=440, cortas=["riesgo_pct", "nivel", "nombre_entidad", "valor_inicial_m"])


def _corto(nombre, n=38):
    return textwrap.shorten(str(nombre), n, placeholder="…")


def _titular_riesgo_valor(df):
    """Cuántos tienen riesgo alto y, si el riesgo crece con el valor, dice que se concentra en los grandes."""
    n, alto = len(df), int((df["nivel"] == "Alto").sum())
    base = (f"{num(alto)} de {num(n)} contratos nuevos tienen riesgo alto" if alto
            else f"Ninguno de los {num(n)} contratos nuevos tiene riesgo alto")
    d = df[pd.to_numeric(df["valor_inicial"], errors="coerce") > 0]
    if alto and len(d) >= 30:
        rho = pd.to_numeric(d["riesgo"]).rank().corr(pd.to_numeric(d["valor_inicial"]).rank())
        if rho >= 0.25:
            return base + ", sobre todo los de mayor valor"
        if rho <= -0.25:
            return base + ", sobre todo los de menor valor"
    return base


def _riesgo_valor(df):
    """Riesgo contra valor inicial (escala logarítmica). Solo el riesgo alto lleva color (el nivel ya lo dice el eje
    vertical: colorear los tres niveles repetiría la misma información). Arrastrar sobre el gráfico filtra la lista."""
    d = df[pd.to_numeric(df["valor_inicial"], errors="coerce") > 0].copy()
    if d.empty:
        return []
    d["r"] = pd.to_numeric(d["riesgo"]).clip(0.01, 0.99)
    fig = go.Figure()
    ids = {}
    tipo_traza = go.Scattergl if len(d) > 3000 else go.Scatter
    grupos = ((d["nivel"] != "Alto", GRIS, 0.55), (d["nivel"] == "Alto", NIVEL_COLOR["Alto"], 0.9))
    for i, (mask, color, opac) in enumerate(grupos):
        s_ = d[mask]
        ids[i] = s_["id_contrato"].tolist()
        fig.add_trace(tipo_traza(
            x=s_["valor_inicial"], y=s_["r"], mode="markers", showlegend=False,
            marker=dict(color=color, size=9, opacity=opac, line=dict(color="white", width=1)),
            customdata=np.c_[s_["nombre_entidad"], s_["tipo_de_contrato"], s_["valor_inicial"] / 1e6],
            hovertemplate="<b>%{customdata[0]}</b><br>%{customdata[1]}<br>$ %{customdata[2]:,.0f} M · riesgo "
                          "%{y:.0%}<extra></extra>"))
    fig.add_hline(y=0.5, line_dash="dot", line_color=GRIS_OSC, annotation_text="Riesgo alto: 50 % o más",
                  annotation_position="top left", annotation_font=dict(size=11, color=TINTA_2))
    p = d.loc[d["r"].idxmax()]
    fig.add_annotation(x=math.log10(p["valor_inicial"]), y=p["r"], text=_corto(p["nombre_entidad"], 28), showarrow=True,
                       arrowhead=0, arrowcolor=GRIS_OSC, ax=0, ay=-22, font=dict(size=11, color=TINTA))
    marcas = [10 ** e for e in range(5, 13)]
    fig.update_layout(height=440, dragmode="select", margin=dict(t=30),
                      xaxis=dict(type="log", title="Valor inicial", tickvals=marcas, showgrid=False,
                                 ticktext=["0,1 M", "1 M", "10 M", "100 M", "1.000 M", "10.000 M", "100.000 M", "1 B"]),
                      yaxis=dict(title="Riesgo al firmar", tickformat=".0%", range=[0, 1.08]))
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




def _leyenda_clases():
    cuadros = "".join(f'<span style="width:22px;height:10px;background:{c};display:inline-block"></span>' for c in CLASES_TASA)
    return (f'<div style="font-size:.78rem;color:{TINTA_2};display:flex;align-items:center;gap:.4rem;flex-wrap:wrap">'
            f'Menos que el país {cuadros} Más que el país <span style="width:14px;height:10px;background:{VACIO};'
            f'border:1px solid {EJE};display:inline-block;margin-left:.6rem"></span> Pocos datos</div>')


@st.cache_data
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
    for capa in ("deptos",):
        o = (objetos.get(capa) or [None])[0]
        if o:
            dep = (o.get("properties") or o).get("departamento")
            if dep in region_de():
                poner("region", region_de()[dep])
                poner("departamento", dep)
                st.session_state.pop("f_entidad", None)
            return


def _mapa(terr, p0, reg, dep):
    t = terr[terr["departamento"].isin(region_de())].set_index("departamento")
    gj = geojson_departamentos()
    feats = []
    for ft in gj["features"]:
        d = ft["id"]
        fila = t.loc[d] if d in t.index else None
        tasa = None if fila is None else fila["tasa_observada"]
        n = 0 if fila is None else int(fila["terminados"] or 0)
        al = 0 if fila is None else int(fila["alertas_vigentes"] or 0)
        k = _clase(None if vacio(tasa) else tasa - p0, n)
        fuera = reg != "Todas" and region_de()[d] != reg
        props = dict(departamento=d,
                     tasa_txt=pct(tasa) if k is not None else "pocos datos",
                     dif_txt=("" if k is None else f" ({'+' if tasa - p0 >= 0 else '−'}{num(abs(tasa - p0) * 100)} pp)"),
                     al_txt=num(al),
                     color=_rgb(CLASES_TASA[k] if k is not None else VACIO, 70 if fuera else 235),
                     borde=_rgb(TINTA, 255) if d == dep else _rgb("#ffffff", 255), ancho=3 if d == dep else 1)
        feats.append({"type": "Feature", "id": d, "properties": props, "geometry": ft["geometry"]})
    capa = pdk.Layer("GeoJsonLayer", {"type": "FeatureCollection", "features": feats}, id="deptos", pickable=True,
                     stroked=True, filled=True, get_fill_color="properties.color", get_line_color="properties.borde",
                     get_line_width="properties.ancho", line_width_units="pixels", auto_highlight=True,
                     highlight_color=[20, 32, 43, 40])
    if dep != "Todos":
        vista_ = _encuadre([f for f in gj["features"] if f["id"] == dep])
    elif reg != "Todas":
        vista_ = _encuadre([f for f in gj["features"] if region_de()[f["id"]] == reg])
    else:
        vista_ = pdk.ViewState(latitude=4.2, longitude=-73.4, zoom=4.35)
    deck = pdk.Deck(layers=[capa], initial_view_state=vista_, map_provider="carto", map_style="light",
                    tooltip={"html": "<b>{departamento}</b><br/>Desviación: {tasa_txt}{dif_txt}<br/>Alertas abiertas: {al_txt}",
                             "style": {"backgroundColor": "white", "color": TINTA, "fontFamily": "IBM Plex Sans",
                                       "fontSize": "13px", "border": f"1px solid {EJE}", "borderRadius": "6px"}})
    st.pydeck_chart(deck, on_select=_clic_mapa, selection_mode="single-object", key="mapa_plan", height=500)
    st.markdown(_leyenda_clases(), unsafe_allow_html=True)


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


def _patrones(q, deps, nit, p0, interactivo=False):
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
    grafico(fig, clave="g_patrones", al_elegir=_clic_patron) if interactivo else grafico(fig)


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


def _embudo(e, p0, nit, interactivo=False):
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
    grafico(fig, clave="g_embudo", al_elegir=_clic_embudo) if interactivo else grafico(fig)


def _clic_tabla_ent():
    ev = st.session_state.get("tabla_entidades") or {}
    filas = (ev.get("selection") or {}).get("rows") or []
    orden = st.session_state.get("_orden_entidades") or []
    if filas and filas[0] < len(orden):
        st.session_state["f_entidad"] = orden[filas[0]]


AYUDA_DE_MAS = ("Contratos terminados con adición o prórroga por encima de los que tendría si se desviara como el país. "
                "Combina tasa y tamaño: es lo que una auditoría a esa entidad puede encontrar de más. Negativo = se "
                "desvía menos que el país.")


def _tabla_entidades(e):
    """Ordenada por desviaciones de más (no por alertas: contar alertas pone siempre primero a las más grandes)."""
    t = e.sort_values(["de_mas", "alertas_abiertas"], ascending=False).reset_index(drop=True)
    st.session_state["_orden_entidades"] = t["nit_entidad"].tolist()
    st.session_state["_nombres_entidades"] = dict(zip(t["nit_entidad"], t["nombre_entidad"]))
    v = pd.DataFrame({"Entidad": t["nombre_entidad"], "Departamento": t["departamento"],
                      "Desviación": 100 * t["tasa_observada"], "De más": t["de_mas"].round(),
                      "Alertas abiertas": t["alertas_abiertas"]})
    st.dataframe(v, hide_index=True, width="stretch", height=500,
                 key="tabla_entidades", on_select=_clic_tabla_ent, selection_mode="single-row",
                 column_config={
                     "Entidad": st.column_config.TextColumn(width="medium"),
                     "Departamento": st.column_config.TextColumn(width="small"),
                     "De más": st.column_config.NumberColumn(format="%+d", width="small", help=AYUDA_DE_MAS),
                     "Alertas abiertas": st.column_config.NumberColumn("Alertas", format="%d", width="small",
                                                                       help=AYUDA_ALERTAS),
                     "Desviación": st.column_config.ProgressColumn(format="%.0f %%", width="small", min_value=0, max_value=100,
                                                                   help="De sus contratos terminados, los que tuvieron "
                                                                        "adición o prórroga."),
                 })


def _titular_mapa(terr, p0, dep):
    t = terr[terr["departamento"].isin(region_de()) & (terr["terminados"].fillna(0) >= MIN_TERMINADOS)]
    if dep != "Todos" and dep in set(t["departamento"]):
        r = t.set_index("departamento").loc[dep, "tasa_observada"]
        return f"{dep}: {pct(r)} de desviación frente a {pct(p0)} del país"
    if t.empty:
        return f"Desviación por departamento · país {pct(p0)}"
    m = t.loc[t["tasa_observada"].idxmax()]
    return f"{m['departamento']} es el que más se desvía: {pct(m['tasa_observada'])} frente a {pct(p0)} del país"


def plan():
    v = _filtros(["anios", "region", "tipo", "modalidad", "entidad"])
    a0, a1 = v["anios"]
    q = dict(tipo=v["tipo"], modalidad=v["modalidad"], desde=f"{a0}-01-01", hasta=f"{a1}-12-31")
    terr = pd.DataFrame(get("/territorio", **q))
    if terr.empty or terr["terminados"].fillna(0).sum() == 0:
        st.info("No hay contratos terminados con estos filtros.")
        return
    p0 = float((terr["tasa_observada"].fillna(0) * terr["terminados"].fillna(0)).sum() / terr["terminados"].fillna(0).sum())
    e = pd.DataFrame(get("/entidades", limite=1000, min_contratos=10, deps=v["deps"], **q))
    if not e.empty:
        e = e[e["terminados"] >= 5].copy()
        e["senal"] = [_senal(r, n, p0) for r, n in zip(e["tasa_observada"], e["terminados"])]
        e["de_mas"] = e["desviados_terminados"] - p0 * e["terminados"]
    nit = st.session_state.get("f_entidad")
    if nit and (e.empty or nit not in set(e["nit_entidad"])):
        nit = None
        st.session_state.pop("f_entidad", None)

    izq, der = st.columns([1, 1.15], gap="large")
    with izq:
        titulo(_titular_mapa(terr, p0, v["dep"]),
               "Tasa de desviación observada de los contratos ya terminados, comparada con el país. Naranja: más que el "
               f"país; azul: menos; gris: menos de {MIN_TERMINADOS} terminados. Un clic en un departamento filtra la "
               "lista de entidades.")
        _mapa(terr, p0, v["reg"], v["dep"])
    with der:
        if e.empty:
            titulo("Ninguna entidad con al menos 10 contratos en este alcance")
        else:
            m = e.loc[e["de_mas"].idxmax()]
            titulo(f"{_corto(m['nombre_entidad'], 34)}: {num(m['de_mas'])} desviaciones más de lo esperable"
                   if m["de_mas"] > 0 else "Ninguna entidad se desvía más que el país",
                   f"{num(len(e))} entidades con al menos 10 contratos. {AYUDA_DE_MAS} Un clic en una fila muestra "
                   "sus contratos abajo.")
            _tabla_entidades(e)
    if nit:
        _entidad(nit, e[e["nit_entidad"] == nit].iloc[0], p0)


def _entidad(nit, fila, p0):
    st.divider()
    st.markdown(f"### {fila['nombre_entidad']}")
    st.caption(f"NIT {nit} · {fila['departamento']} · {num(fila['contratos'])} contratos")
    k = st.columns(3)
    k[0].metric("Desviación observada", pct(fila["tasa_observada"], 1), border=True, delta_color="inverse",
                delta=f"{'+' if fila['tasa_observada'] >= p0 else '-'}{num(abs(fila['tasa_observada'] - p0) * 100, 1)} pp frente al país",
                help=f"De sus {num(fila['terminados'])} contratos terminados, los que tuvieron adición o prórroga.")
    k[1].metric("Alertas abiertas", num(fila["alertas_abiertas"]), border=True, help=AYUDA_ALERTAS)
    k[2].metric("Adicionado", f"$ {millones(fila['pesos_adicionados'])} M" if not vacio(fila["pesos_adicionados"]) else "—",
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
    titulo(f"{num(n_al)} de sus {num(n_vig)} contratos en ejecución tienen alerta abierta" if n_vig
           else "No tiene contratos en ejecución",
           "Sus contratos en el tiempo, de la firma al fin pactado (los en ejecución primero). Color: nivel de riesgo al "
           "firmar; rayado: prórroga; rombo: primera adición en valor (rojo si pasa el tope legal). Un clic en una "
           "barra abre el expediente.")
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
    fig.update_layout(barmode="overlay", height=60 + 56 * len(filas), margin=dict(t=10, r=20),
                      xaxis=dict(range=[0, xmax], tickvals=marcas, ticktext=[textos.get(x, f"{int(x * 100)} %") for x in marcas],
                                 title=None, showgrid=False),
                      yaxis=dict(categoryorder="array", categoryarray=[f[0] for f in filas][::-1], title=None))
    grafico(fig)


def _factores(contrib, variables, nombres, crudo, riesgo, k=5):
    """Las 5 características que más mueven el riesgo de este contrato (SHAP), en puntos porcentuales: cuánto
    cambiaría el riesgo sin esa característica. Naranja sube, azul baja."""
    s_ = pd.Series({k_: v for k_, v in (contrib or {}).items() if not vacio(v)}, dtype=float)
    if s_.empty:
        return None
    sig = lambda x: 1 / (1 + math.exp(-x))  # noqa: E731
    p = min(max(crudo if not vacio(crudo) else riesgo, 1e-4), 1 - 1e-4)
    logit = math.log(p / (1 - p))
    efecto = pd.Series({v: sig(logit) - sig(logit - s_[v]) for v in s_.index})
    top = efecto.reindex(efecto.abs().sort_values(ascending=False).index).head(k)[::-1]
    fig = go.Figure(go.Bar(
        x=top.values, y=[_etiqueta(v, variables, nombres) for v in top.index], orientation="h", width=0.55,
        marker_color=[NARANJAS[2] if x > 0 else AZUL for x in top.values], cliponaxis=False,
        text=[f"{'+' if x >= 0 else '−'}{num(abs(x) * 100)} pp" for x in top.values], textposition="outside",
        hovertemplate="%{y}<extra></extra>"))
    lim = float(top.abs().max()) * 1.35
    fig.update_layout(height=60 + 46 * len(top), showlegend=False, margin=dict(t=10, r=40),
                      xaxis=dict(visible=False, range=[min(0, top.min()) * 1.35 - 0.001, max(0, top.max()) + lim * 0.3]),
                      yaxis=dict(automargin=True, title=None, showgrid=False))
    v0, x0 = top.index[-1], float(top.iloc[-1])           # el de mayor efecto (la barra de arriba)
    texto = (f"Lo que más {'sube' if x0 > 0 else 'baja'} su riesgo: {nombres.get(v0, v0).lower()} "
             f"({'+' if x0 >= 0 else '−'}{num(abs(x0) * 100)} pp)")
    return fig, texto


def _titular_ejecucion(va):
    partes = []
    p_val = va.get("pct_valor_smmlv") if not vacio(va.get("pct_valor_smmlv")) else va.get("pct_valor")
    if va["con_adicion"] and va["comparable"] and not vacio(p_val):
        sobre = (va.get("tope") or {}).get("estado") in ("excede", "posible_exceso")
        partes.append(f"adicionó {pct(p_val)} del valor" + (", sobre el tope legal" if sobre else ""))
    dias, plazo = va.get("dias_prorroga") or 0, va.get("plazo_inicial_dias")
    if dias:
        partes.append(f"se prorrogó {num(dias)} días" + (f" ({pct(dias / plazo)} del plazo)" if plazo else ""))
    return ("Ya " + " y ".join(partes)) if partes else "Ejecución frente a lo pactado"


def _titular_historial(variables, habitual):
    def lado(pref):
        t_ = variables.get(f"{pref}_tasa_hist")
        if vacio(t_):
            return "sin historial"
        return "por encima de lo habitual" if t_ > habitual + 0.02 else (
            "por debajo de lo habitual" if t_ < habitual - 0.02 else "como lo habitual")

    e_, p_ = lado("ent"), lado("prov")
    if e_ == p_:
        return f"Entidad y contratista: historial {e_}"
    return f"Historial: entidad {e_}, contratista {p_}"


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
        with st.spinner("Consultando SECOP II…"):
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

    # Encabezado: entidad, etiquetas y enlace a SECOP II.
    a, b = st.columns([5, 1], vertical_alignment="bottom")
    a.markdown(f"### {fi.get('nombre_entidad') or c.get('nombre_entidad') or idc}")
    if fi.get("url_secop"):
        b.link_button("SECOP II", fi["url_secop"], icon=":material/open_in_new:", width="stretch")
    estado = que_paso(c) if c else ("Con adición o prórroga" if d.get("ya_desviado") else "Sin adición ni prórroga")
    chips = [chip_nivel(riesgo),
             chip(estado, "#fdecec" if "tope" in estado else "#ffffff", ROJO if "tope" in estado else TINTA, EJE)]
    for x in (tipo, c.get("departamento") or variables.get("departamento"),
              f"Firmado el {fecha(fi.get('fecha_de_firma') or c.get('fecha_de_firma'))}", idc):
        if x:
            chips.append(chip(x, "#ffffff", TINTA_2, EJE))
    st.markdown("".join(chips), unsafe_allow_html=True)

    k = st.columns(4)
    ini, act = va.get("valor_inicial"), va.get("valor_actual")
    k[0].metric("Valor inicial", f"$ {millones(ini)} M" if not vacio(ini) and va["comparable"] else "No comparable",
                border=True, help=AYUDA_VALOR_INICIAL + ("" if va["comparable"] else
                                                         " Este proceso tiene un precio base que cubre varios contratos "
                                                         "(lotes): el valor inicial de este contrato no se puede calcular."))
    k[1].metric("Valor hoy", f"$ {millones(act)} M" if not vacio(act) else "—", border=True)
    k[2].metric("Plazo pactado", f"{num(va.get('plazo_inicial_dias'))} días" if not vacio(va.get("plazo_inicial_dias")) else "—",
                border=True)
    k[3].metric("Prórroga", f"+{num(va.get('dias_prorroga'))} días" if va.get("dias_prorroga") else "Ninguna", border=True)

    nombres = {x["variable"]: x["nombre"] for x in get("/importancia")}
    izq, der = st.columns([1.2, 1], gap="large")
    with izq:
        res = _factores(contrib, variables, nombres, crudo, riesgo)
        if res is not None:
            fig, texto = res
            titulo(texto, "Las 5 características que más suben (naranja) o bajan (azul) el riesgo de este contrato según "
                          "el modelo, en puntos porcentuales. Muestran asociación, no causa.")
            grafico(fig)
    with der:
        if va["con_adicion"] or va.get("dias_prorroga"):
            titulo(_titular_ejecucion(va), "Valor y plazo de hoy frente a lo pactado al firmar. La marca roja es el tope "
                                           "legal de las adiciones en valor (150 % del valor inicial).")
            _ejecucion(va, c, tipo)
        habitual = tasa_habitual()
        titulo(_titular_historial(variables, habitual),
               "Parte de los contratos anteriores a esta firma que terminó con adición o prórroga, para la entidad y "
               f"para el contratista. Lo habitual: {pct(habitual)}.")
        h = st.columns(2)
        for col, pref, nombre in ((h[0], "ent", "Entidad"), (h[1], "prov", "Contratista")):
            tasa = variables.get(f"{pref}_tasa_hist")
            col.metric(f"{nombre} · {num(variables.get(f'{pref}_contratos_previos') or 0)} contratos",
                       "—" if vacio(tasa) else pct(tasa), border=True, delta_color="inverse",
                       delta=None if vacio(tasa) else f"{'+' if tasa >= habitual else '-'}{num(abs(tasa - habitual) * 100)} pp "
                                                       "frente a lo habitual",
                       help="Parte de sus contratos anteriores a esta firma que terminó con adición o prórroga (suavizada: "
                            "con pocos contratos se acerca a lo habitual).")
    if variables:
        _simulador(variables, idc)