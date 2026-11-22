"""Páginas del auditor. Cada una responde una decisión y cada gráfico una pregunta de esa decisión (ver base.py).

  Resumen ...... la pregunta principal en una pantalla: KPIs de los últimos 7 días y P1, P2, P4 y P5 (P3 a un clic).
  Revisión ..... la cola de la semana: k cupos, elegibles, desviaciones esperadas frente al azar (riesgo ESTIMADO).
  Expediente ... al firmar (riesgo y por qué) | después de la firma (SECOP II); historial del contratista.
  Territorios .. dónde y en qué entidades (desviación OBSERVADA, frente a lo esperable por tipo de contrato).
  Evidencia .... la prueba 2024: mismos cupos con el modelo, una regla simple y el azar; casos reales.
"""
import math
import re
import textwrap
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import pydeck as pdk
from pydeck.types import String
import requests
import streamlit as st

from base import *  # noqa: F401,F403
from base import tarjeta  # noqa: E402
from base import (AYUDA_ALERTAS, AYUDA_ESTADO, AYUDA_PLAZO, AYUDA_RIESGO, AYUDA_TOPE, AYUDA_VALOR_HOY, AYUDA_VALOR_INICIAL,
                  CLASES_TASA, EJE, GRIS, GRIS_CLARO, GRIS_OSC, MARCA, NARANJAS, NIVEL_COLOR, PAGINAS, REJILLA, ROJO,
                  TENUE, TINTA, TINTA_2, VACIO, AZUL, abrir_expediente, chip, chip_nivel, consultar_vivo, fecha, filtro,
                  geojson_departamentos, get, get_opcional, grafico, interruptor, jurisdiccion, millones, nivel, num,
                  pct, pct_riesgo, pesos, poner, porcentajes_enteros, post, preparar, region_de, separador_arrastrable,
                  tabla_contratos, tasa_habitual, titulo, vacio, vista)
from base import (AMBAR, AMBAR_FONDO, AMBAR_TEXTO, DEFINICION_DESVIACION, ESTADO_COLOR, OBSERVADO, PREDICCION, alerta,
                  calculo, barra_100)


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
        if "cupos" in campos:
            v["cupos"] = filtro("segmented_control", "Cupos de revisión", "cupos", CUPOS, 10,
                                format_func=lambda k: f"{k} cupos", label_visibility="collapsed",
                                help="Cuántos contratos puede revisar su equipo en el periodo.") or 10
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
            st.markdown(chip(f"Llegaron en los últimos {v['dias']} {'día' if v['dias'] == 1 else 'días'}", "#ffffff",
                             TINTA_2, EJE), unsafe_allow_html=True, width="content")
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


# ====================================================================== 1. REVISIÓN DE LA SEMANA
# La decisión del auditor: tiene k cupos de revisión por periodo. Elegibles = contratos que llegaron en la ventana y
# todavía no tienen adición ni prórroga (aún hay algo que prevenir). Se asignan los k de mayor riesgo, con desempate
# reproducible (API: riesgo, puntaje crudo, ID). Como el riesgo está calibrado, la suma de los riesgos de la lista es
# el número de desviaciones que se espera encontrar; al azar se esperaría k × el riesgo medio de los elegibles.
CUPOS = [5, 10, 20, 50]
AYUDA_ELEGIBLES = ("Contratos que llegaron a SECOP II en el periodo elegido y todavía no tienen adición ni prórroga: "
                   "donde una revisión aún puede prevenir. Los que ya llegaron desviados no entran a la cola.")
AYUDA_ESPERADAS = ("Desviaciones esperadas en la lista = suma de las probabilidades de sus contratos. «Al azar» = los "
                   "mismos cupos × la probabilidad promedio de todos los elegibles. La razón entre las dos es cuántas veces "
                   "rinde más la lista. Comprobado en contratos ya terminados firmados desde julio de 2025: el orden se "
                   "sostiene (el décimo de mayor probabilidad se desvió 9 veces más que el de menor), pero la suma absoluta "
                   "se quedó corta (hubo más desviaciones de las esperadas). Lea la cifra como una estimación conservadora.")


# ====================================================================== 0. RESUMEN: LA PREGUNTA PRINCIPAL EN UNA PANTALLA
# Estructura del manual de dashboards: título + pregunta principal + filtros; una fila de KPIs del MISMO periodo (los
# últimos 7 días), cada uno con su referencia; y cuatro gráficos en Z que responden P1, P2, P4 y P5 con la respuesta
# escrita como título. P3 (por qué un contrato) se abre con un clic en P1. Las preguntas y sus definiciones viven en
# docs/formulacion.md («Preguntas de negocio que responde el tablero»).
DIAS_RESUMEN = 7
CONDICIONES = {"es_grupo": "Consorcio o unión temporal", "pago_adelantado": "Con pago adelantado",
               "recursos_regalias": "Con recursos de regalías", "ley_garantias": "Firmado en Ley de Garantías",
               "cierre_vigencia": "Firmado en noviembre–diciembre", "oferente_unico": "Un solo oferente",
               "regimen_especial": "Régimen especial"}
NOMBRE_CORTO_DEP = {"Distrito Capital de Bogotá": "Bogotá D. C.",
                    "San Andrés, Providencia y Santa Catalina": "San Andrés",
                    "Archipiélago de San Andrés, Providencia y Santa Catalina": "San Andrés"}
AYUDA_KPI_PREVIO = ("Referencia: los {d} días anteriores, con la misma definición (contratos que llegaron entre {d2} y "
                    "{d1} días antes de la última llegada y que hoy siguen sin adición ni prórroga). La línea muestra las "
                    "ventanas anteriores de {d} días, la más reciente a la derecha.")


def _elegibles(dias, q):
    """Resumen de los elegibles: llegaron en los últimos `dias` días (desde la llegada más reciente) y hoy no tienen
    adición ni prórroga. Es el mismo conjunto de la Bandeja de entrada."""
    return get("/bandeja", estado="alerta", limite=1, dias=dias, **q)["resumen"]


def _ventanas(q, dias, n=9):
    """Conteos de elegibles y de probabilidad alta en ventanas consecutivas de `dias` días, de la más reciente hacia
    atrás. La API cuenta desde la última llegada, así que la ventana i es (acumulado de i·dias) − (acumulado de
    (i−1)·dias): exactamente la misma definición en todas. Máximo 90 días hacia atrás (límite de la API)."""
    acum = [_elegibles(dias * i, q) for i in range(1, n + 1) if dias * i <= 90]
    firm = [int(a["firmados"] or 0) for a in acum]
    alto = [int(a["riesgo_alto"] or 0) for a in acum]
    vent = lambda xs: [xs[0]] + [xs[i] - xs[i - 1] for i in range(1, len(xs))]  # noqa: E731
    return vent(firm), vent(alto)


def _cambio(actual, anterior, dias, mejor=None):
    """Comparación con la ventana anterior: flecha, porcentaje, palabra y el valor anterior. Ámbar solo si empeora."""
    if anterior is None:
        return f"<span style='color:{TENUE}'>Sin {dias} días anteriores para comparar</span>"
    if actual == anterior:
        return f"<span style='color:{TINTA_2}'>= igual que los {dias} días anteriores ({num(anterior)})</span>"
    sube = actual > anterior
    peor = (mejor == "baja" and sube) or (mejor == "sube" and not sube)
    cambio = f"{pct(abs(actual - anterior) / anterior)} " if anterior else ""
    texto = (f"{'▲' if sube else '▼'} {cambio}{'más' if sube else 'menos'} que los {dias} días anteriores "
             f"({num(anterior)})")
    return f"<span style='color:{AMBAR_TEXTO if peor else TINTA_2};font-weight:{600 if peor else 400}'>{texto}</span>"


def _linea_kpi(serie, clave):
    """Minilínea de tendencia (sparkline): ventanas de la más antigua a la más reciente; el último punto resaltado."""
    ys = serie[::-1]
    fig = go.Figure(go.Scatter(y=ys, mode="lines+markers", line=dict(color=GRIS_OSC, width=2),
                               marker=dict(size=[0] * (len(ys) - 1) + [7], color=TINTA),
                               hovertemplate="%{y:,.0f}<extra></extra>"))
    fig.update_layout(height=46, margin=dict(t=4, b=4, l=4, r=4), showlegend=False,
                      xaxis=dict(visible=False), yaxis=dict(visible=False, rangemode="tozero"))
    st.plotly_chart(fig, use_container_width=True, theme=None, key=f"linea_{clave}",
                    config={"displayModeBar": False, "staticPlot": False})


def _kpi(col, clave, etiqueta, valor, comparacion, ayuda, serie=None, clase=""):
    """Tarjeta KPI del manual: 1) nombre y periodo, 2) valor, 3) comparación con referencia (ícono + texto + color),
    4) tendencia."""
    with col.container(border=True, key=f"tarjeta_kpi_{clave}"):
        st.markdown(f"<span class='t-et'>{etiqueta}</span>", unsafe_allow_html=True, help=ayuda)
        # Valor y comparación en bloques separados: en uno solo, Streamlit recorta el alto y la línea se monta encima.
        st.markdown(f"<div class='t-val {clase}'>{valor}</div>", unsafe_allow_html=True)
        st.markdown(f"<div class='t-nota'>{comparacion}</div>", unsafe_allow_html=True)
        if serie and len(serie) > 1:
            _linea_kpi(serie, clave)


def _fila_kpis(r, sel, k, q, dias, clave):
    """Los tres KPIs de la pregunta principal (ficha técnica en docs/formulacion.md), todos del mismo periodo."""
    n, alto = int(r["firmados"] or 0), int(r["riesgo_alto"] or 0)
    k_ef = len(sel)
    esperadas, azar = float(sel["riesgo"].sum()), k_ef * float(r["riesgo_medio"] or 0)
    serie_n, serie_alto = _ventanas(q, dias)
    previo = (lambda s: s[1] if len(s) > 1 else None)
    ayuda_previo = AYUDA_KPI_PREVIO.format(d=dias, d1=dias + 1, d2=2 * dias)
    c1, c2, c3 = st.columns(3, gap="medium")
    _kpi(c1, f"{clave}_n", f"Contratos por revisar · últimos {dias} días", num(n),
         _cambio(n, previo(serie_n), dias),
         f"Llegaron a SECOP II del {fecha(r['desde'])} al {fecha(r['hasta'])} y hoy no tienen adición ni prórroga: aún "
         f"se puede prevenir. Mide la carga: no es bueno ni malo. {ayuda_previo}", serie_n)
    _kpi(c2, f"{clave}_alto", f"Con probabilidad alta (50 % o más) · últimos {dias} días",
         f"{num(alto)} <span style='font-size:1rem;font-weight:500'>({pct(alto / n) if n else '—'} de {num(n)})</span>",
         _cambio(alto, previo(serie_alto), dias, mejor="baja"),
         f"{AYUDA_RIESGO} Alta: 50 % o más, es más probable que se desvíe a que no. Mejor si baja. {ayuda_previo}",
         serie_alto)
    veces = esperadas / azar if azar else None
    nota = (f"<span style='color:{TINTA_2}'>{'▲ ' + num(veces, 1) + ' veces' if veces else '—'} lo esperado al "
            f"escoger {k_ef} al azar ({num(azar, 1)})</span>")
    if n < k:
        nota += f"<br><span style='color:{AMBAR_TEXTO}'>Solo hay {num(n)} elegibles: sobran {k - n} cupos.</span>"
    _kpi(c3, f"{clave}_esp", f"Desviaciones esperadas en sus {k} cupos", num(esperadas, 1), nota,
         AYUDA_ESPERADAS + " Mejor si sube: la lista rinde más que el azar.", clase="pred")


def _pts(d):
    """Diferencia de tasas en puntos con signo explícito: +8, −3, 0."""
    p_ = round(d * 100)
    return f"{'+' if p_ > 0 else '−' if p_ < 0 else ''}{num(abs(p_))}"


def _p1_contratos(sel, r, k):
    """P1: los k primeros en barras ordenadas con el umbral de probabilidad alta. Un clic abre el expediente (P3)."""
    n, alto = int(r["firmados"] or 0), int(r["riesgo_alto"] or 0)
    if alto == 0:
        resp = "ninguno tiene probabilidad alta"
    elif alto <= k:
        resp = f"{num(alto)} tienen probabilidad alta y sus {k} cupos los cubren"
    else:
        resp = f"{num(alto)} tienen probabilidad alta: sus {k} cupos cubren {k} y quedan {num(alto - k)} por fuera"
    titulo(f"P1 · De {num(n)} contratos por revisar, {resp}",
           f"¿Cuántos de los elegibles tienen probabilidad alta y cuáles son los {k} primeros, para saber si los cupos "
           "alcanzan? Barras: probabilidad estimada al firmar de cada contrato, de mayor a menor; turquesa = alta "
           "(50 % o más). Un clic en una barra abre su expediente (P3: por qué).")
    vis = sel.head(15)
    etiquetas = [f"{i}. {textwrap.shorten(str(e), 34, placeholder='…')}" for i, e in
                 enumerate(vis["nombre_entidad"], start=1)]
    fig = go.Figure(go.Bar(
        y=etiquetas, x=vis["riesgo"], orientation="h", width=0.7,
        marker_color=[PREDICCION if x >= 0.5 else GRIS for x in vis["riesgo"]],
        text=[pct_riesgo(x) for x in vis["riesgo"]], textposition="outside", cliponaxis=False,
        customdata=np.stack([vis["id_contrato"], vis["tipo_de_contrato"], vis["departamento"].fillna("—")], axis=-1),
        hovertemplate="%{y}<br>%{customdata[0]} · %{customdata[1]} · %{customdata[2]}<br>Probabilidad: %{text}"
                      "<br><i>Clic para abrir el expediente</i><extra></extra>"))
    fig.add_vline(x=0.5, line_dash="dash", line_color=TINTA, line_width=1.5, annotation_text="Alta: 50 %",
                  annotation_position="top", annotation_font_color=TINTA)
    fig.update_layout(height=70 + 24 * len(vis), margin=dict(t=24, b=36, l=10, r=44), showlegend=False,
                      xaxis=dict(range=[0, 1.04], tickformat=".0%", title="Probabilidad de desviación al firmar"),
                      yaxis=dict(autorange="reversed", automargin=True, title=None, showgrid=False))
    grafico(fig, clave="g_p1_resumen")
    puntos = ((st.session_state.get("g_p1_resumen") or {}).get("selection") or {}).get("points") or []
    if puntos:
        i = puntos[0].get("point_index", puntos[0].get("point_number"))
        if i is not None and i < len(vis):
            abrir_expediente(vis["id_contrato"].iloc[i])
    extra = f"Se muestran los 15 primeros de sus {k} cupos. " if k > 15 else ""
    st.caption(f"{extra}Clic en una barra: por qué tiene esa probabilidad (P3). La lista completa, con filtros, está en "
               "Bandeja de entrada.")


def _p2_territorio(v, q):
    """P2: departamentos frente al país (barras divergentes, en puntos) y la entidad con más desviaciones de más."""
    terr = pd.DataFrame(get("/territorio", tipo=v["tipo"], modalidad=v["modalidad"]))
    if terr.empty or terr["terminados"].fillna(0).sum() == 0:
        titulo("P2 · No hay contratos terminados con estos filtros")
        return
    p0 = float((terr["tasa_observada"].fillna(0) * terr["terminados"].fillna(0)).sum() / terr["terminados"].fillna(0).sum())
    permitidos = set(v["deps"].split("|")) if v["deps"] else set(region_de())
    t = terr[terr["departamento"].isin(permitidos) & (terr["terminados"].fillna(0) >= MIN_TERMINADOS)].copy()
    lugar = v["dep"] if v["dep"] != "Todos" else f"la región {v['reg']}" if v["reg"] != "Todas" else "el país"
    if t.empty:
        titulo(f"P2 · Ningún departamento con al menos {MIN_TERMINADOS} contratos terminados en {lugar}")
        return
    t["dif"] = t["tasa_observada"] - p0
    encima = int((t["dif"] > 0).sum())
    m = t.loc[t["dif"].idxmax()]
    nombre = lambda d: NOMBRE_CORTO_DEP.get(d, d)  # noqa: E731
    resp = (f"{encima} de {len(t)} departamentos se desvían más que el país ({pct(p0)}); el que más, "
            f"{nombre(m['departamento'])}: {pct(m['tasa_observada'])} ({_pts(m['dif'])} puntos)"
            if encima else f"Ningún departamento se desvía más que el país ({pct(p0)})")
    titulo(f"P2 · {resp}",
           "¿Qué departamentos tienen una tasa de desviación observada mayor que la del país? Contratos firmados "
           f"2021–2026 ya terminados, con los filtros de tipo y modalidad. Barras: diferencia en puntos frente al país; "
           f"terracota = más que el país, azul = menos. Solo departamentos con {MIN_TERMINADOS} o más terminados. "
           "Se muestran los 8 que más superan al país y los 4 que más están por debajo.")
    t = t.sort_values("dif", ascending=False)
    vis = pd.concat([t[t["dif"] > 0].head(8), t[t["dif"] <= 0].tail(4)])
    fig = go.Figure(go.Bar(
        y=[nombre(d) for d in vis["departamento"]], x=vis["dif"] * 100, orientation="h", width=0.7,
        marker_color=[CLASES_TASA[4] if x > 0 else CLASES_TASA[0] for x in vis["dif"]],
        text=[f"{_pts(d)} pts · {pct(tasa)}" for d, tasa in zip(vis["dif"], vis["tasa_observada"])],
        textposition="outside", cliponaxis=False, customdata=vis["terminados"],
        hovertemplate="%{y}: %{text}<br>%{customdata:,.0f} contratos terminados<extra></extra>"))
    lim = max(abs(vis["dif"]).max() * 100, 1) * 1.45
    fig.add_vline(x=0, line_color=TINTA, line_width=1.5)
    fig.update_layout(height=70 + 24 * len(vis), margin=dict(t=10, b=36, l=10, r=10), showlegend=False,
                      xaxis=dict(range=[-lim, lim], title=f"Puntos frente al país ({pct(p0)})", zeroline=False),
                      yaxis=dict(autorange="reversed", automargin=True, title=None, showgrid=False))
    grafico(fig)
    e = pd.DataFrame(get("/entidades", limite=1000, min_contratos=10, deps=v["deps"], tipo=v["tipo"],
                         modalidad=v["modalidad"]))
    if not e.empty:
        e = e[e["terminados"] >= 5].copy()
    if not e.empty:
        esperados = e["esperados_por_tipo"] if "esperados_por_tipo" in e else p0 * e["terminados"]
        e["de_mas"] = e["desviados_terminados"] - esperados.fillna(p0 * e["terminados"])
        me = e.loc[e["de_mas"].idxmax()]
        if me["de_mas"] > 0:
            st.markdown(f"<div class='anota'>Entidad con más desviaciones de las esperables en {lugar}: "
                        f"<b>{me['nombre_entidad']}</b>, {num(me['de_mas'])} más de las que tendría si se desviara como "
                        "el país en sus mismos tipos de contrato.</div>", unsafe_allow_html=True, help=AYUDA_DE_MAS)
    st.page_link(PAGINAS["plan"], label="Ver mapa y todas las entidades", icon=":material/map:")


def _p4_condiciones():
    """P4: tasa con y sin cada condición conocida al firmar (EDA, solo 2021–2022). Mayor o menor: se dice tal cual."""
    eda = get_opcional("/eda")
    filas = []
    for var, nombre_ in CONDICIONES.items():
        g_ = {int(x["valor"]): x for x in ((eda or {}).get("relacion_binarias") or {}).get(var, [])
              if x["valor"] is not None}
        if 0 in g_ and 1 in g_:
            filas.append((nombre_, g_[0]["tasa"], g_[1]["tasa"], g_[1]["n"]))
    if not filas:
        titulo("P4 · Aún no hay resultados del análisis exploratorio en el servidor")
        return
    filas.sort(key=lambda x: x[2] - x[1], reverse=True)
    mayor, menor = filas[0], filas[-1]
    titulo(f"P4 · {mayor[0]} es la condición con más desviación ({pct(mayor[2])} frente a {pct(mayor[1])} sin "
           f"ella); {menor[0].lower()}, la de menos ({pct(menor[2])} frente a {pct(menor[1])})",
           f"¿Qué condiciones conocidas al firmar se asocian a más o menos desviación? Tasa de desviación de los "
           f"contratos con la condición (tinta) frente a los que no la tienen (gris). Contratos firmados 2021–2022 ya "
           f"terminados ({num((eda or {}).get('n'))}): no se miran los años de prueba. Es asociación, no causa.")
    fig = go.Figure()
    for nombre_, sin, con, _n in filas:
        fig.add_shape(type="line", x0=sin, x1=con, y0=nombre_, y1=nombre_, line=dict(color=GRIS_CLARO, width=3))
    fig.add_scatter(x=[x[1] for x in filas], y=[x[0] for x in filas], mode="markers", name="Sin la condición",
                    marker=dict(color=GRIS, size=12), hovertemplate="%{y}, sin la condición: %{x:.1%}<extra></extra>")
    fig.add_scatter(x=[x[2] for x in filas], y=[x[0] for x in filas], mode="markers+text", name="Con la condición",
                    marker=dict(color=TINTA, size=12), text=[pct(x[2]) for x in filas],
                    # La etiqueta va del lado libre: a la izquierda si «con» queda por debajo de «sin».
                    textposition=["middle right" if x[2] >= x[1] else "middle left" for x in filas],
                    customdata=[x[3] for x in filas],
                    hovertemplate="%{y}, con la condición: %{x:.1%} (%{customdata:,.0f} contratos)<extra></extra>")
    fig.update_layout(height=320, margin=dict(t=10, b=40, l=10, r=40),
                      legend=dict(orientation="h", y=-0.2, yanchor="top", x=0),
                      xaxis=dict(tickformat=".0%", rangemode="tozero", range=[0, max(x[2] for x in filas) * 1.18],
                                 title="Tasa de desviación observada"),
                      yaxis=dict(autorange="reversed", automargin=True, title=None, showgrid=False))
    grafico(fig)


def _p5_evidencia():
    """P5: mismos cupos (el 10 % de 2024), tres maneras de escoger. Prueba única con contratos que el modelo no vio."""
    im = get_opcional("/impacto")
    if not im or "prueba_2024" not in im:
        titulo("P5 · Aún no se ha generado la evaluación en el servidor")
        return
    bloque = im["prueba_2024"]
    c = min(bloque["capacidades"], key=lambda c_: abs(c_["capacidad"] - 0.1))
    rev, mod, reg, az = c["revisiones"], c["modelo"]["desviados"], c["regla_tipo"]["desviados"], c["azar"]["desviados"]
    titulo(f"P5 · Con {num(rev)} revisiones (el {pct(c['capacidad'])} de 2024), el modelo encontró {num(mod)} "
           f"desviados; la regla por tipo, {num(reg)}; el azar, {num(az)}",
           f"¿Con el mismo número de revisiones, cuántos desviados encuentra la lista del modelo frente al azar y a una "
           f"regla simple? Prueba única con los {num(bloque['n'])} contratos firmados en 2024 ya terminados, que el "
           "modelo nunca vio al entrenar. Regla por tipo: ordenar por la tasa de desviación de cada tipo de contrato "
           "en 2021–2022. Al azar: valor esperado.")
    filas = [("Señal Temprana (modelo)", mod, PREDICCION), ("Regla: según el tipo de contrato", reg, GRIS),
             ("Revisar al azar", az, GRIS_CLARO)]
    fig = go.Figure(go.Bar(
        y=[f[0] for f in filas], x=[f[1] for f in filas], orientation="h", width=0.6,
        marker_color=[f[2] for f in filas],
        text=[f"{num(f[1])} ({pct(f[1] / rev)})" for f in filas], textposition="outside", cliponaxis=False,
        hovertemplate="%{y}: %{x:,.0f} desviados entre " + num(rev) + " revisados<extra></extra>"))
    fig.update_layout(height=220, margin=dict(t=10, b=40, l=10, r=90), showlegend=False,
                      xaxis=dict(title=f"Contratos desviados entre los {num(rev)} revisados", rangemode="tozero",
                                 range=[0, mod * 1.25]),
                      yaxis=dict(autorange="reversed", automargin=True, title=None, showgrid=False))
    grafico(fig)
    st.caption("Se repite en 2025–2026 (segunda prueba, contratos tampoco vistos). Detalle en la vista técnica: "
               "«Resultados en 2024 y 2025» e «Impacto para quien decide».")


def resumen():
    v = _filtros(["cupos", "region", "tipo", "modalidad"])
    k = v["cupos"]
    q = dict(tipo=v["tipo"], modalidad=v["modalidad"], deps=v["deps"])
    el = get("/bandeja", estado="alerta", limite=max(k, 15), dias=DIAS_RESUMEN, **q)
    r = el["resumen"]
    titulo(f"Contratos por revisar · últimos {DIAS_RESUMEN} días", nivel_titulo=3)
    st.markdown(_bajada(
        f"<b>Pregunta principal:</b> ¿cuáles son los {k} contratos con mayor probabilidad de desviación entre los que "
        f"llegaron a SECOP II en los últimos {DIAS_RESUMEN} días y aún no tienen adición ni prórroga, y cuántas "
        f"desviaciones más se esperan en ellos frente a escoger {k} al azar, para decidir a cuáles hacerles seguimiento "
        "preventivo la próxima semana?"), unsafe_allow_html=True,
        help=f"Los {DIAS_RESUMEN} días se cuentan hacia atrás desde la llegada más reciente a la base (SECOP II publica "
             "con uno o dos días de retraso). Desviación: " + DEFINICION_DESVIACION)
    if not int(r["firmados"] or 0):
        st.info(f"En los últimos {DIAS_RESUMEN} días no llegó ningún contrato sin adición ni prórroga con estos filtros.")
        return
    sel = pd.DataFrame(el["contratos"]).head(k)
    _fila_kpis(r, sel, k, q, DIAS_RESUMEN, "resumen")
    a, b = st.columns(2, gap="large")
    with a:
        _p1_contratos(sel, r, k)
    with b:
        _p2_territorio(v, q)
    c, d = st.columns(2, gap="large")
    with c:
        _p4_condiciones()
    with d:
        _p5_evidencia()


def revision():
    v = _filtros(["cupos", "ventana", "region", "tipo", "modalidad"])
    k = v["cupos"]
    q = dict(dias=v["dias"], tipo=v["tipo"], modalidad=v["modalidad"], deps=v["deps"])
    el = get("/bandeja", estado="alerta", limite=max(2 * k, 40), **q)
    todos = get("/bandeja", limite=1, **q)["resumen"]
    r, d = el["resumen"], pd.DataFrame(el["contratos"])
    n = int(r["firmados"] or 0)
    if not n:
        titulo("No hay contratos elegibles con estos filtros", nivel_titulo=3)
        st.markdown(_bajada(f"En los últimos {v['dias']} días no llegó ningún contrato sin adición ni prórroga. Amplíe "
                            "el periodo o quite filtros."), unsafe_allow_html=True)
        return
    d = preparar(d)
    d["puesto"] = range(1, len(d) + 1)
    sel = d.head(k)
    k_ef = len(sel)
    medio = float(r["riesgo_medio"] or 0)
    esperadas, azar = float(sel["riesgo"].sum()), k_ef * medio
    veces = esperadas / azar if azar else None

    # Titular declarativo: lo robusto es la razón frente al azar (el orden); la cifra absoluta tiende a quedarse corta.
    # Debajo, los mismos tres KPIs del Resumen para el periodo elegido (se recalculan con cada filtro y actualización).
    titulo(f"Estos {k_ef} contratos concentran {num(veces, 1)} veces las desviaciones que daría escoger al azar"
           if veces else f"Los {k_ef} contratos con mayor probabilidad de desviación", AYUDA_ESPERADAS, nivel_titulo=3)
    _fila_kpis(r, sel, k, {c_: x for c_, x in q.items() if c_ != "dias"}, v["dias"], "bandeja")

    # Tabla y ficha. La fila elegida vive en session_state["bandeja_sel"] (no en el widget): al volver del expediente
    # sigue elegida y resaltada. La clave de la tabla incluye los cupos: al cambiarlos, la selección vieja del widget
    # no apunta a otra fila.
    ids = sel["id_contrato"].tolist()
    actual = st.session_state.get("bandeja_sel")
    if actual not in ids:
        actual = ids[0]
    with st.container(horizontal=True, gap="medium", vertical_alignment="center", key="controles_tabla"):
        ampliar = interruptor("Ampliar tabla", "ampliar_bandeja", help="Muestra hasta 25 filas a la vez en lugar de 7.")
        todas = interruptor("Ver todas las columnas", "todas_bandeja",
                            help="Agrega valor al firmar, modalidad, fechas y los tres motivos (desplace la tabla a la "
                                 "derecha).")
        ocultar = interruptor("Ocultar gráfico", "ocultar_grafico_bandeja", help="Usa todo el ancho para la tabla.")
    filas_vis = min(k_ef, 25 if ampliar else 7)
    cortas = ["puesto", "riesgo_pct", "id_contrato", "nombre_entidad", "tipo_de_contrato"] + \
             (["departamento"] if sel["departamento"].nunique() > 1 else []) + ["valor_actual_m", "motivo_1"]

    def tabla():
        titulo(f"Probabilidad estimada por contrato: los {k_ef} primeros de la cola",
               "Ordenados de mayor a menor probabilidad de desviación, estimada con lo que se sabía el día de la firma "
               "(empates: puntaje sin calibrar e ID). Seleccione una fila para ver su ficha debajo.")
        tabla_contratos(sel, f"revision_{k}", cortas=cortas, alto=38 + 35 * filas_vis + 3, al_elegir="devolver",
                        todas=todas, resaltar=actual, destino="bandeja_sel")

    # La tabla y, al lado, cómo se reparten TODOS los elegibles por nivel (el contexto de la cola). La ficha del
    # contrato elegido va debajo, a todo el ancho y en horizontal: se lee junto a la tabla de la que sale.
    if ocultar:
        tabla()
    else:
        with st.container(key="split_bandeja"):
            izq, der = st.columns([65, 35], gap="medium")
            with izq:
                tabla()
            with der:
                _niveles(r, n)
        separador_arrastrable("split_bandeja", inicial=65, minimo=45, maximo=80)
    _panel_fila(sel[sel["id_contrato"] == actual].iloc[0], st.session_state.get("bandeja_sel") in ids)
    otros = int(todos["ya_desviados"] or 0)
    if otros:
        st.markdown(_bajada(f"Resultado observado: {num(otros)} contratos de este periodo llegaron ya con adición o "
                            "prórroga. No entran a la cola porque ya no hay qué prevenir."), unsafe_allow_html=True)


def _panel_fila(f, elegida):
    """Ficha del contrato elegido, debajo de la tabla y en horizontal: quién y cuánto (probabilidad), por qué (motivo
    principal), qué pasó después y el acceso al expediente. En móvil las tres partes se apilan."""
    with st.container(border=True, key="panel_fila"):
        st.markdown(f"<div class='columna pred'>Contrato elegido · puesto {int(f['puesto'])}</div>"
                    + ("" if elegida else "<div class='columna-nota'>El primero de la cola. Elija otra fila de la tabla "
                                          "para cambiar.</div>"), unsafe_allow_html=True)
        a, b, c = st.columns([1.15, 1.6, 0.9], gap="medium", vertical_alignment="center")
        with a:
            st.markdown(f"<div class='ficha-entidad'>{f['nombre_entidad']}</div>"
                        f"<div class='t-nota'>{f['id_contrato']} · {f['tipo_de_contrato']}"
                        f"{' · ' + f['departamento'] if not vacio(f.get('departamento')) else ''}</div>"
                        f"<div class='t-et' style='margin-top:.5rem'>Probabilidad de desviación</div>"
                        f"<div class='t-val pred'>{pct_riesgo(f['riesgo'])}</div>"
                        f"<div class='t-nota'>{chip_nivel(f['riesgo'])}</div>", unsafe_allow_html=True,
                        help=AYUDA_RIESGO + " Desviación: " + DEFINICION_DESVIACION)
        with b:
            if not vacio(f.get("motivo_1")):
                st.markdown(f"<div class='anota'><b>Motivo principal:</b> {f['motivo_1']}</div>", unsafe_allow_html=True)
            st.markdown(f"<div class='t-nota'>{calculo(f.to_dict())}, con datos del día de la firma "
                        f"({fecha(f['fecha_de_firma'])}).</div>"
                        f"<div class='columna obs' style='margin-top:.5rem'>Resultado observado hoy</div>"
                        f"<div class='t-nota'>{f['que_paso']} (SECOP II)</div>", unsafe_allow_html=True)
        with c:
            if st.button("Abrir expediente", icon=":material/description:", type="primary", width="stretch",
                         key="abrir_sel"):
                abrir_expediente(f["id_contrato"])


def _niveles(r, n):
    """Todos los elegibles por nivel de probabilidad. Los tres niveles son excluyentes y exhaustivos (umbrales 30 % y
    50 % sobre la misma probabilidad), así que suman el total: barra 100 % apilada (composición, según el manual). El título usa el mismo redondeo
    que el gráfico (porcentajes_enteros)."""
    partes = [("Alta (50 % o más)", int(r.get("riesgo_alto") or 0), NIVEL_COLOR["Alto"], "#ffffff"),
              ("Media (30 % a 50 %)", int(r.get("riesgo_medio_n") or 0), NIVEL_COLOR["Medio"], "#ffffff"),
              ("Baja (menos de 30 %)", int(r.get("riesgo_bajo_n") or 0), NIVEL_COLOR["Bajo"], TINTA)]
    if sum(p_[1] for p_ in partes) != n:      # garantía de que el todo es el 100 %; si no cuadra, no se dibuja
        return
    alto, p_alto = partes[0][1], porcentajes_enteros([x[1] for x in partes])[0]
    titulo(f"De los {num(n)} elegibles, {num(alto)} ({p_alto} %) tienen probabilidad alta",
           "Todos los contratos elegibles del periodo (no solo sus cupos) según su probabilidad de desviación al "
           "firmar. Cada contrato está en un solo nivel, así que las partes suman el 100 %. Si los de probabilidad "
           "alta no llenan sus cupos, los siguientes son de probabilidad media. Porcentajes redondeados para que "
           "sumen 100.")
    barra_100(partes, alto=230)
    st.markdown(_bajada(f"Total: {num(n)} contratos elegibles (100 %)."), unsafe_allow_html=True)


def _bajada(texto):
    return f'<div class="bajada">{texto}</div>'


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


# ====================================================================== 3. PLAN DE AUDITORÍA POR ENTIDAD
def _clase(dif, n):
    """Clase frente al país (puntos porcentuales): 0 muy por debajo … 4 muy por encima; None sin datos suficientes."""
    if vacio(dif) or n is None or n < MIN_TERMINADOS:
        return None
    return 0 if dif <= -0.06 else 1 if dif <= -0.02 else 2 if dif < 0.02 else 3 if dif < 0.06 else 4




def _leyenda_clases():
    cuadros = "".join(f'<span style="width:22px;height:10px;background:{c};display:inline-block"></span>' for c in CLASES_TASA)
    return (f'<div style="font-size:.78rem;color:{TINTA_2};display:flex;align-items:center;gap:.4rem;flex-wrap:wrap">'
            f'Desviación observada: menos que el país {cuadros} más que el país <span style="width:14px;height:10px;'
            f'background:{VACIO};border:1px solid {EJE};display:inline-block;margin-left:.6rem"></span> menos de '
            f'{MIN_TERMINADOS} terminados</div>')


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


@st.cache_data
def _centros():
    """Punto para la etiqueta de cada departamento: el centro del polígono más grande (las islas no lo mueven)."""
    centros = {}
    for ft in geojson_departamentos()["features"]:
        g = ft["geometry"]
        pols = g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
        a = max((np.array(p_[0]) for p_ in pols), key=len)
        centros[ft["id"]] = [float(a[:, 0].mean()), float(a[:, 1].mean())]
    return centros


def _destacado(terr, p0, dep):
    """El departamento del titular: el elegido o, si no hay, el que más se desvía con datos suficientes."""
    t = terr[terr["departamento"].isin(region_de()) & (terr["terminados"].fillna(0) >= MIN_TERMINADOS)]
    if t.empty:
        return None
    if dep != "Todos" and dep in set(t["departamento"]):
        return t.set_index("departamento").loc[dep]
    return t.loc[t["tasa_observada"].idxmax()].rename(t.loc[t["tasa_observada"].idxmax(), "departamento"])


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
    capas = [capa]
    d_ = _destacado(terr, p0, dep)
    if d_ is not None and d_.name in _centros():
        # Anotación junto al dato: el hallazgo del titular, escrito sobre su departamento.
        capas.append(pdk.Layer("TextLayer", [{"pos": _centros()[d_.name],
                                               "txt": f"{d_.name}: {pct(d_['tasa_observada'])} (país {pct(p0)})"}],
                               id="anotacion", get_position="pos", get_text="txt", get_size=13,
                               get_color=_rgb(TINTA), get_text_anchor=String("start"),
                               get_alignment_baseline=String("center"), get_pixel_offset=[8, 0], background=True,
                               get_background_color=[255, 255, 255, 235], background_padding=[6, 3],
                               # pydeck toma cualquier texto como expresión: los literales van con String().
                               character_set=String("auto"), font_family=String("sans-serif"), pickable=False))
    if dep != "Todos":
        vista_ = _encuadre([f for f in gj["features"] if f["id"] == dep])
    elif reg != "Todas":
        vista_ = _encuadre([f for f in gj["features"] if region_de()[f["id"]] == reg])
    else:
        vista_ = pdk.ViewState(latitude=4.2, longitude=-73.4, zoom=4.35)
    deck = pdk.Deck(layers=capas, initial_view_state=vista_, map_provider="carto", map_style="light",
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


AYUDA_DE_MAS = ("Contratos terminados con adición o prórroga por encima de los esperables: los que tendría si cada uno "
                "de sus contratos se desviara como el país en su mismo tipo de contrato (así no se castiga a quien firma "
                "muchas obras o interventorías, que se desvían más en todas partes). Combina tasa y tamaño: es lo que "
                "una auditoría a esa entidad puede encontrar de más. Negativo = se desvía menos de lo esperable. Es "
                "una diferencia para revisar, no una calificación de la gestión.")


def _tabla_entidades(e):
    """Ordenada por desviaciones de más (no por alertas: contar alertas pone siempre primero a las más grandes)."""
    t = e.sort_values(["de_mas", "alertas_abiertas"], ascending=False).reset_index(drop=True)
    st.session_state["_orden_entidades"] = t["nit_entidad"].tolist()
    st.session_state["_nombres_entidades"] = dict(zip(t["nit_entidad"], t["nombre_entidad"]))
    # «De más» va junto al nombre: es la cifra que cita el titular y el orden de la tabla.
    v = pd.DataFrame({"Entidad": t["nombre_entidad"], "De más": t["de_mas"].round(),
                      "Desviación": 100 * t["tasa_observada"],
                      "Desviados": [f"{num(a)} de {num(b)}" for a, b in zip(t["desviados_terminados"], t["terminados"])],
                      "Alertas abiertas": t["alertas_abiertas"], "Departamento": t["departamento"]})
    if st.toggle("Ver todas las columnas", key="todas_entidades",
                 help="Muestra todas las columnas disponibles de las entidades (desplace la tabla a la derecha)."):
        v["Esperables"] = t["esperados_por_tipo"].round(1)
        v["Contratos"] = t["contratos"]
        v["En ejecución"] = t["vigentes"]
        v["Ya desviados"] = t["ya_desviados"]
        v["Posible exceso del tope"] = t["excede_tope"]
        v["Adicionado (M$)"] = (t["pesos_adicionados"] / 1e6).round()
        v["Probabilidad media en ejecución"] = 100 * t["riesgo_medio_vigentes"]
        v["NIT"] = t["nit_entidad"]
    st.dataframe(v, hide_index=True, width="stretch", height=500,
                 key="tabla_entidades", on_select=_clic_tabla_ent, selection_mode="single-row",
                 column_config={
                     "Entidad": st.column_config.TextColumn(width="large", help="Nombre completo al pasar el ratón; la columna se puede ensanchar arrastrando su borde."),
                     "Departamento": st.column_config.TextColumn(width="small"),
                     "Desviados": st.column_config.TextColumn(width="small", help="Terminados con adición o prórroga, de "
                                                                                  "sus contratos terminados."),
                     "De más": st.column_config.NumberColumn(format="%+d", width="small", help=AYUDA_DE_MAS),
                     "Alertas abiertas": st.column_config.NumberColumn("Alertas", format="%d", width="small",
                                                                       help=AYUDA_ALERTAS),
                     "Desviación": st.column_config.ProgressColumn(format="%.0f %%", width="small", min_value=0, max_value=100,
                                                                   help="Observado: de sus contratos terminados, los que "
                                                                        "tuvieron adición o prórroga."),
                     "Esperables": st.column_config.NumberColumn(format="%.1f", help="Desviados que tendría si cada "
                                                                 "contrato terminado se desviara como el país en su tipo."),
                     "Ya desviados": st.column_config.NumberColumn(help="Contratos con adición o prórroga registrada, "
                                                                   "terminados o en ejecución."),
                     "Posible exceso del tope": st.column_config.NumberColumn(help=AYUDA_TOPE),
                     "Adicionado (M$)": st.column_config.NumberColumn(format="%,.0f", help="Pesos agregados por "
                                                                      "adiciones en valor, en millones."),
                     "Probabilidad media en ejecución": st.column_config.NumberColumn(
                         format="%.0f %%", help="Predicción: probabilidad media al firmar de sus contratos en ejecución."),
                 })


def _titular_mapa(terr, p0, dep):
    d_ = _destacado(terr, p0, dep)
    if d_ is None:
        return f"Desviación observada por departamento · país {pct(p0)}"
    if dep != "Todos" and d_.name == dep:
        return f"{dep}: {pct(d_['tasa_observada'])} de desviación frente a {pct(p0)} del país"
    return f"{d_.name} es el que más se desvía: {pct(d_['tasa_observada'])} frente a {pct(p0)} del país"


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
        esperados = e["esperados_por_tipo"] if "esperados_por_tipo" in e else p0 * e["terminados"]
        e["de_mas"] = e["desviados_terminados"] - esperados.fillna(p0 * e["terminados"])
    nit = st.session_state.get("f_entidad")
    if nit and (e.empty or nit not in set(e["nit_entidad"])):
        nit = None
        st.session_state.pop("f_entidad", None)

    n_pais = int(terr["terminados"].fillna(0).sum())
    st.markdown(_bajada(f"Resultado observado. Población: {num(n_pais)} contratos terminados, firmados entre {a0} y {a1}"
                        + ("" if v["tipo"] == "Todos" else f", {v['tipo'].lower()}")
                        + ("" if v["modalidad"] == "Todas" else f", {v['modalidad'].lower()}")
                        + f". País: {pct(p0)} terminó con adición o prórroga."), unsafe_allow_html=True)
    izq, der = st.columns([1, 1.15], gap="large")
    with izq:
        titulo(_titular_mapa(terr, p0, v["dep"]),
               "Tasa de desviación observada de los contratos ya terminados, comparada con el país. Terracota: más que "
               f"el país; azul: menos; gris: menos de {MIN_TERMINADOS} terminados. Un clic en un departamento filtra la "
               "lista de entidades.")
        _mapa(terr, p0, v["reg"], v["dep"])
    with der:
        if e.empty:
            titulo("Ninguna entidad con al menos 10 contratos en este alcance")
        else:
            m = e.loc[e["de_mas"].idxmax()]
            # Nombre completo (el título se parte en varias líneas si hace falta) y el lugar que el auditor eligió.
            lugar = (v["dep"] if v["dep"] != "Todos" else f"la región {v['reg']}" if v["reg"] != "Todas"
                     else "el país")
            titulo(f"En {lugar}, {m['nombre_entidad']} es la entidad que más supera lo esperable: "
                   f"{num(m['de_mas'])} desviaciones más"
                   if m["de_mas"] > 0 else f"En {lugar}, ninguna entidad se desvía más de lo esperable",
                   f"{num(len(e))} entidades con al menos 10 contratos. {AYUDA_DE_MAS} Un clic en una fila muestra "
                   "sus contratos abajo.")
            _tabla_entidades(e)
    if nit:
        _entidad(nit, e[e["nit_entidad"] == nit].iloc[0], p0, q)


# ---------------------------------------------------------------------- piezas de las fichas (entidad y contratista)
# Regla de forma (pedido del auditor): puntos para comparar una tasa con su referencia; líneas para la evolución solo
# si hay historial suficiente; barra 100 % solo para partes excluyentes de un total; barras divergentes solo para aportes
# positivos y negativos cuantificados (en el expediente, no aquí).
MIN_ANIO = 10          # terminados mínimos por año para dibujar ese año en la línea


def _puntos_tasas(filas, alto=None):
    """Gráfico de puntos: una fila por medida, en la misma escala (%). filas = [(etiqueta, valor, nota, color, símbolo)].
    El color dice qué es: tinta = observado, gris = referencia, turquesa = predicción del modelo."""
    filas = [f for f in filas if not vacio(f[1])]
    if not filas:
        return
    fig = go.Figure()
    for etq, val, nota, color, simbolo in filas:
        fig.add_scatter(x=[0, val], y=[etq, etq], mode="lines", line=dict(color=REJILLA, width=2), hoverinfo="skip",
                        showlegend=False)
        fig.add_scatter(x=[val], y=[etq], mode="markers+text", text=[f"<b>{pct(val)}</b>  {nota}"],
                        textposition="middle right", textfont=dict(size=12, color=TINTA),
                        marker=dict(size=14, color=color, symbol=simbolo, line=dict(color="white", width=1.5)),
                        hovertemplate=f"{etq}: %{{x:.1%}}<br>{nota}<extra></extra>", showlegend=False, cliponaxis=False)
    # Escala fija de 0 a 100 %: las cuatro medidas se leen contra la misma regla; el texto sale al margen derecho.
    fig.update_layout(height=alto or 70 + 52 * len(filas), margin=dict(t=10, r=190, l=10, b=40),
                      xaxis=dict(range=[0, 1], tickformat=".0%", title="% de contratos", showgrid=True, zeroline=False,
                                 dtick=0.25),
                      yaxis=dict(categoryorder="array", categoryarray=[f[0] for f in filas][::-1], title=None,
                                 showgrid=False, automargin=True))
    grafico(fig)


def _estado_contratos(e, clave, quien):
    """Estado HOY de los contratos (observado): cuatro categorías excluyentes que suman el total -> barra 100 %."""
    if not e or not e.get("total"):
        return
    partes = [("Terminados con adición o prórroga", int(e["terminados_desviados"]), ESTADO_COLOR[0], "#ffffff"),
              ("En ejecución, ya con adición o prórroga", int(e["en_ejecucion_desviados"]), ESTADO_COLOR[1], "#ffffff"),
              ("En ejecución, sin adición ni prórroga", int(e["en_ejecucion_sin_desviacion"]), ESTADO_COLOR[2], "#ffffff"),
              ("Terminados sin adición ni prórroga", int(e["terminados_sin_desviacion"]), ESTADO_COLOR[3], TINTA)]
    total = int(e["total"])
    if sum(p_[1] for p_ in partes) != total:     # las partes deben ser el 100 %; si no cuadran, no se dibuja
        return
    desviados = partes[0][1] + partes[1][1]
    titulo(f"{num(desviados)} de {quien} {num(total)} contratos ({pct(desviados / total)}) ya tienen adición o prórroga",
           "Resultado observado hoy en SECOP II. Cada contrato está en una sola categoría: terminado o en ejecución, y "
           "con o sin adición o prórroga. Las partes suman el 100 % de sus contratos con los filtros elegidos. Tonos "
           "oscuros: ya se desvió.")
    barra_100(partes, alto=200)
    st.markdown(_bajada(f"Base: {num(total)} contratos (100 %)."), unsafe_allow_html=True)


def _linea_anual(a, clave, quien, min_n=MIN_ANIO):
    """Evolución por año de firma: tasa observada del actor frente a lo esperable por sus tipos y al país. Solo años con
    al menos `min_n` terminados; con menos de dos años así no hay historial y no se dibuja."""
    a = pd.DataFrame(a)
    if a.empty:
        return False
    a = a[a["terminados"].fillna(0) >= min_n].copy()
    if len(a) < 2:
        return False
    a["tasa"] = a["desviados"] / a["terminados"]
    a["esperada"] = a["esperados_por_tipo"] / a["terminados"]
    fig = go.Figure()
    fig.add_scatter(x=a["anio_firma"], y=a["tasa_pais"], mode="lines", name="País (mismos filtros)",
                    line=dict(color=GRIS, width=2, dash="dot"), hovertemplate="País %{x}: %{y:.1%}<extra></extra>")
    fig.add_scatter(x=a["anio_firma"], y=a["esperada"], mode="lines", name="Esperable por sus tipos de contrato",
                    line=dict(color=GRIS_OSC, width=2, dash="dash"),
                    hovertemplate="Esperable %{x}: %{y:.1%}<extra></extra>")
    fig.add_scatter(x=a["anio_firma"], y=a["tasa"], mode="lines+markers+text", name=f"Observado ({quien})",
                    line=dict(color=OBSERVADO, width=2.5), marker=dict(size=8, color=OBSERVADO),
                    text=[pct(x) for x in a["tasa"]], textposition="top center", textfont=dict(size=11, color=TINTA),
                    customdata=np.c_[a["desviados"], a["terminados"]],
                    hovertemplate="%{x}: %{y:.1%} (%{customdata[0]:,.0f} de %{customdata[1]:,.0f} terminados)"
                                  "<extra></extra>")
    fig.update_layout(height=290, margin=dict(t=40, b=40),
                      xaxis=dict(title="Año de firma", dtick=1, showgrid=False),
                      yaxis=dict(title="Desviación observada (% de terminados)", tickformat=".0%",
                                 range=[0, min(1.05, max(a["tasa"].max(), a["esperada"].max(), a["tasa_pais"].max()) * 1.25)]))
    f0, f1 = a.iloc[0], a.iloc[-1]
    titulo(f"Su desviación pasó de {pct(f0['tasa'])} en {int(f0['anio_firma'])} a {pct(f1['tasa'])} en "
           f"{int(f1['anio_firma'])}",
           "Contratos terminados de cada año de firma que tuvieron adición o prórroga (observado), frente a lo que "
           "tendría si cada contrato se desviara como el país en su tipo, y frente al país. Solo años con al menos "
           f"{min_n} terminados. Los años recientes tienen pocos terminados (solo los contratos cortos): léalos con cautela.")
    grafico(fig)
    return True


# ---------------------------------------------------------------------- ficha de la entidad
def _entidad(nit, fila, p0, q):
    st.divider()
    st.markdown(f"### {fila['nombre_entidad']}")
    a0, a1 = q["desde"][:4], q["hasta"][:4]
    filtros_txt = " · ".join(x for x in (q.get("tipo") if q.get("tipo") not in (None, "Todos") else None,
                                         q.get("modalidad") if q.get("modalidad") not in (None, "Todas") else None) if x)
    st.markdown(_bajada(f"NIT {nit} · {fila['departamento']} · {num(fila['contratos'])} contratos firmados entre {a0} y "
                        f"{a1}" + (f" · {filtros_txt}" if filtros_txt else "")), unsafe_allow_html=True)
    perfil = get_opcional(f"/entidades/{nit}/perfil", **q) or {}

    k = st.columns(3)
    tarjeta("⚠ Alertas abiertas", num(fila["alertas_abiertas"]),
            f"de {num(fila['vigentes'])} contratos en ejecución · probabilidad ≥ 50 % y sin desviación aún",
            AYUDA_ALERTAS, k[0], clase="aviso")
    tarjeta("Pesos adicionados", f"$ {millones(fila['pesos_adicionados'])} M" if not vacio(fila["pesos_adicionados"]) else "—",
            "observado: adiciones en valor a sus contratos", "M = millones de pesos.", k[1])
    tarjeta("⚠ Alerta: posible exceso del tope", num(fila.get("excede_tope") or 0), "contratos con adición > 50 % en SMMLV",
            AYUDA_TOPE, k[2], clase="aviso")

    izq, der = st.columns([1.35, 1], gap="large")
    with izq:
        tasa, n_t = fila["tasa_observada"], int(fila["terminados"] or 0)
        esperada = (fila["esperados_por_tipo"] / n_t) if n_t and not vacio(fila.get("esperados_por_tipo")) else None
        dif = None if vacio(tasa) or esperada is None else tasa - esperada
        titulo(f"Se desvió {pct(tasa)}, {num(abs(dif) * 100)} pp {'más' if dif >= 0 else 'menos'} de lo esperable por sus "
               "tipos de contrato" if dif is not None else f"Se desvió {pct(tasa)} de sus contratos terminados",
               "Puntos en la misma escala. Tinta: lo observado (contratos terminados con adición o prórroga). Gris: las "
               "referencias, con los mismos filtros. Esperable por tipo = la tasa que tendría si cada contrato se "
               "desviara como el país en su tipo de contrato. Turquesa: la predicción del modelo para sus contratos en "
               "ejecución (probabilidad media al firmar), que no es un resultado observado.")
        _puntos_tasas([
            ("Esta entidad (observado)", tasa, f"{num(fila['desviados_terminados'])} de {num(n_t)} terminados",
             OBSERVADO, "circle"),
            ("Esperable por sus tipos", esperada, "mismos tipos, tasa del país", GRIS_OSC, "circle-open"),
            ("País (mismos filtros)", p0, "todos los terminados", GRIS, "diamond"),
            ("Predicción: sus contratos en ejecución", fila.get("riesgo_medio_vigentes"),
             f"media de {num(fila['vigentes'])} en ejecución", PREDICCION, "circle"),
        ])
    with der:
        _estado_contratos(perfil.get("estado"), f"estado_ent_{nit}", "sus")
    if not _linea_anual(perfil.get("por_anio") or [], f"anual_{nit}", "entidad"):
        st.markdown(_bajada(f"Sin evolución por año: necesita al menos dos años con {MIN_ANIO} o más contratos terminados."),
                    unsafe_allow_html=True)
    _linea_tiempo(nit, fila, q)


def _linea_tiempo(nit, fila, q):
    resp = get(f"/entidades/{nit}/contratos", limite=40, **q)
    c, total, n_vig = pd.DataFrame(resp["contratos"]), int(resp["total"]), int(resp["vigentes"])
    if c.empty:
        return
    c = preparar(c)
    hoy = pd.Timestamp.now().normalize()
    c = c.dropna(subset=["fecha_de_firma"])
    # Fin = fin pactado o firma + plazo. Sin ninguno de los dos no se inventa: el contrato no se dibuja y se avisa.
    plazo = c["plazo_dias"] if "plazo_dias" in c else c["duracion_pactada_dias"]
    c["fin"] = c["fin_pactado"].fillna(c["fecha_de_firma"] + pd.to_timedelta(plazo, unit="D"))
    sin_plazo = int(c["fin"].isna().sum())
    tabla = c.copy()
    c = c.dropna(subset=["fin"]).sort_values("fecha_de_firma")
    c["etq"] = [f"{t_} · {i.split('.')[-1]}" for t_, i in zip(c["tipo_de_contrato"], c["id_contrato"])]
    fig = go.Figure()
    curvas = {}
    femenino = {"Alto": "alta", "Medio": "media", "Bajo": "baja"}
    for niv in NIVELES:
        g = c[c["nivel"] == niv]
        if g.empty:
            continue
        curvas[len(fig.data)] = g["id_contrato"].tolist()
        dur = (g["fin"] - g["fecha_de_firma"]).dt.total_seconds() * 1000
        fig.add_bar(y=g["etq"], x=dur, base=g["fecha_de_firma"], orientation="h",
                    name=f"Predicción al firmar: probabilidad {femenino[niv]}",
                    marker=dict(color=NIVEL_COLOR[niv], line=dict(color="white", width=1)),
                    customdata=np.c_[g["riesgo_pct"], g["que_paso"], g["fecha_de_firma"].dt.strftime("%d/%m/%Y"),
                                     g["fin"].dt.strftime("%d/%m/%Y")],
                    hovertemplate="<b>%{y}</b><br>Firma %{customdata[2]} → fin pactado %{customdata[3]}<br>Probabilidad "
                                  "al firmar %{customdata[0]:.0f} %<br>Observado: %{customdata[1]}<extra></extra>")
    pr = c[c["dias_adicionados"].fillna(0) > 0]
    if len(pr):
        fig.add_bar(y=pr["etq"], x=pr["dias_adicionados"] * 86400000, base=pr["fin"], orientation="h",
                    name="Observado: prórroga",
                    marker=dict(color="#ffffff", line=dict(color=OBSERVADO, width=1),
                                pattern=dict(shape="/", fgcolor=OBSERVADO, size=6)),
                    customdata=pr["dias_adicionados"], hovertemplate="<b>%{y}</b><br>Prórroga de %{customdata:,.0f} días"
                                                                     "<extra></extra>")
    ad = c.dropna(subset=["primera_adicion_valor"])
    if len(ad):
        sobre = ad["excede_tope"].fillna(False).astype(bool)
        for mask, nombre_, color in ((~sobre, "Observado: adición en valor", OBSERVADO),
                                     (sobre, "⚠ Alerta: posible exceso del tope", AMBAR)):
            g = ad[mask]
            if len(g):
                fig.add_scatter(y=g["etq"], x=g["primera_adicion_valor"], mode="markers", name=nombre_,
                                marker=dict(symbol="diamond", size=11, color=color, line=dict(color="white", width=1.5)),
                                customdata=g["que_paso"], hovertemplate="<b>%{y}</b><br>Primera adición: %{x|%d/%m/%Y}"
                                                                        "<br>%{customdata}<extra></extra>")
    fig.add_vline(x=hoy.timestamp() * 1000, line_color=TINTA, line_width=1.5, annotation_text="Hoy",
                  annotation_position="top", annotation_font=dict(color=TINTA, size=11))
    fig.update_layout(barmode="overlay", height=max(320, 24 * len(c) + 130), bargap=0.3,
                      xaxis=dict(type="date", title="Fecha (firma → fin pactado)", tickformat="%m/%Y"),
                      yaxis=dict(type="category", categoryorder="array", categoryarray=c["etq"].tolist()[::-1],
                                 automargin=True, title=None))
    n_al = int(fila["alertas_abiertas"] or 0)
    titulo(f"{num(n_al)} de sus {num(n_vig)} contratos en ejecución tienen alerta abierta" if n_vig
           else "No tiene contratos en ejecución con estos filtros",
           "Sus contratos en el tiempo, de la firma al fin pactado (primero los en ejecución, luego los más recientes). "
           "Color turquesa: probabilidad al firmar (predicción). En tinta, lo observado después: rayado = prórroga, "
           "rombo = primera adición en valor. Rombo ámbar: alerta de posible exceso del tope legal, para revisar. Un "
           "clic en una barra abre el expediente.")
    st.markdown(_bajada(f"Se dibujan {num(len(c))} de sus {num(total)} contratos con estos filtros"
                        + (f"; {sin_plazo} sin plazo registrado no se pueden dibujar" if sin_plazo else "") + "."),
                unsafe_allow_html=True)
    ev = grafico(fig, clave=f"g_linea_{nit}")
    puntos = (ev or {}).get("selection", {}).get("points", []) if ev else []
    if puntos:
        lista = curvas.get(puntos[0].get("curve_number"), [])
        i = puntos[0].get("point_index", puntos[0].get("point_number"))
        if i is not None and i < len(lista):
            abrir_expediente(lista[i])
    titulo("Los mismos contratos en tabla", "Seleccione una fila para abrir su expediente.")
    tabla_contratos(tabla, f"ent_{nit}", alto=360,
                    cortas=["riesgo_pct", "tipo_de_contrato", "fecha_de_firma", "valor_actual_m", "que_paso"])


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
    """Valor y plazo frente a lo pactado. Si el proceso terminó en varios contratos y este tuvo adiciones, el valor
    inicial no se puede reconstruir: «valor hoy / valor inicial» no se compara y no se muestra como adición."""
    if va_vivo:
        va = dict(va_vivo)
    else:
        ini = c.get("valor_inicial")
        tiene = (c.get("n_adiciones_valor") or 0) > 0
        act = c.get("valor_actual") if tiene else (c.get("valor_actual") or ini)
        va = {"valor_inicial": ini, "valor_inicial_fuente": c.get("valor_inicial_fuente"), "valor_actual": act, "pct_valor": c.get("pct_valor_adicionado"),
              "pct_valor_smmlv": c.get("pct_valor_smmlv"),
              "plazo_inicial_dias": c.get("plazo_dias", c.get("duracion_pactada_dias")), "plazo_fuente": c.get("plazo_fuente"),
              "dias_prorroga": c.get("dias_adicionados") or 0, "pct_plazo": c.get("pct_plazo_adicionado"),
              "tope": c.get("tope") or {}, "con_adicion": tiene}
    va.setdefault("con_adicion", not vacio(va.get("pct_valor")) or (va.get("valor_actual") or 0) != (va.get("valor_inicial") or 0))
    va["comparable"] = not (va["con_adicion"] and vacio(va.get("pct_valor")))
    return va


def _dato(var, variables):
    """El valor de una característica en ESTE contrato, legible."""
    v = (variables or {}).get(var)
    if vacio(v):
        return "no reportado"
    if var == "log_precio_base":
        return f"$ {millones(math.expm1(v))} M"
    if var in ("prov_tasa_hist", "ent_tasa_hist", "descuento_adjudicacion"):
        return pct(v)
    if var == "duracion_pactada_dias":
        return f"{num(v)} días"
    if isinstance(v, float):
        return num(v, 0 if abs(v) >= 10 or v == int(v) else 2)
    return str(v)


def _etiqueta(var, variables, nombres):
    return f"{nombres.get(var, var)}: {_dato(var, variables)}"


def _ejecucion(va, c, tipo):
    tope = va.get("tope") or {}
    filas = []
    hoy = pd.Timestamp.now()
    p_val = va.get("pct_valor_smmlv") if not vacio(va.get("pct_valor_smmlv")) else va.get("pct_valor")
    if va["con_adicion"] and va["comparable"] and not vacio(p_val):
        color = AMBAR if tope.get("estado") in ("excede", "posible_exceso") else OBSERVADO
        filas.append(("Valor", 1 + p_val, color, f"+{pct(p_val)}"))
    plazo = va.get("plazo_inicial_dias")
    dias = va.get("dias_prorroga") or 0
    if dias and plazo:
        filas.append(("Plazo", 1 + dias / plazo, OBSERVADO, f"+{num(dias)} días ({pct(dias / plazo)})"))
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
        fig.add_shape(type="line", x0=1.5, x1=1.5, y0=i_val - 0.4, y1=i_val + 0.4, line=dict(color=AMBAR, width=2.5))
    xmax = max(1.75, max(f[1] for f in filas) * 1.3)
    marcas = [0, 0.5, 1] + ([1.5] if con_tope else []) + [x / 2 for x in range(4 if con_tope else 3, int(xmax * 2) + 1)]
    textos = {0: "0", 0.5: "50 %", 1: "<b>Pactado (100 %)</b>", 1.5: "<b>Tope legal 150 %</b>" if con_tope else "150 %"}
    fig.update_layout(barmode="overlay", height=90 + 56 * len(filas), margin=dict(t=10, r=20, b=40),
                      xaxis=dict(range=[0, xmax], tickvals=marcas, ticktext=[textos.get(x, f"{int(x * 100)} %") for x in marcas],
                                 title="% de lo pactado al firmar", showgrid=False),
                      yaxis=dict(categoryorder="array", categoryarray=[f[0] for f in filas][::-1], title=None))
    grafico(fig)


def _factores(contrib, variables, nombres, efectos, riesgo, k=5):
    """Qué datos de este contrato pesan más en su probabilidad y cuánto. Se eligen los k de mayor |SHAP| (el orden del
    modelo) y cada barra muestra su efecto en PUNTOS de la probabilidad calibrada: la probabilidad del contrato menos la
    que tendría si ese dato no aportara nada (API, comun/puntuacion.efectos_en_probabilidad). Cada dato se mide por
    separado, así que los puntos no se suman. Devuelve (figura, título-síntesis, explicación corta) o None."""
    s_ = pd.Series({k_: v for k_, v in (contrib or {}).items() if not vacio(v)}, dtype=float)
    if s_.empty:
        return None
    top = s_.reindex(s_.abs().sort_values(ascending=False).index).head(k)
    ef = pd.Series({v: (efectos or {}).get(v) for v in top.index}, dtype=float)
    if ef.isna().any():          # sin efectos (API antigua): no se dibuja una escala que el auditor no puede leer
        return None
    pts = (100 * ef).round(0)
    # Orden de lectura: el que más mueve arriba (|puntos|, desempate por |SHAP|).
    orden = sorted(top.index, key=lambda v: (abs(pts[v]), abs(top[v])))
    etiquetas = [f"<b>{nombres.get(v, v)}</b><br>en este contrato: {_dato(v, variables)}" for v in orden]
    x = [pts[v] for v in orden]
    fig = go.Figure(go.Bar(
        x=x, y=etiquetas, orientation="h", width=0.55, cliponaxis=False,
        marker_color=[PREDICCION if v > 0 else GRIS for v in x],
        text=[("≈ 0" if v == 0 else f"{v:+.0f} pts") for v in x], textposition="outside",
        textfont=dict(size=13, color=TINTA),
        hovertemplate="%{y}<br>%{x:+.0f} puntos de probabilidad<extra></extra>"))
    fig.add_vline(x=0, line_color=GRIS_OSC, line_width=1)
    lim = max(5, max(abs(v) for v in x)) * 1.3
    fig.update_layout(height=110 + 56 * len(orden), showlegend=False, margin=dict(t=10, r=40, b=50),
                      xaxis=dict(range=[min(0, min(x)) - (0.35 * lim if min(x) < 0 else 0.05 * lim), max(0, max(x)) + 0.35 * lim],
                                 ticksuffix=" pts", zeroline=False, showgrid=True, gridcolor=REJILLA,
                                 title="◀ resta puntos · suma puntos a la probabilidad ▶"),
                      yaxis=dict(automargin=True, title=None, showgrid=False))
    v0 = orden[-1]
    e0 = float(ef[v0])
    nombre0 = nombres.get(v0, v0)
    sin = min(max(riesgo - e0, 0), 1)
    if abs(pts[v0]) < 1:
        titulo_ = f"Ningún dato aislado mueve mucho su probabilidad ({pct_riesgo(riesgo)})"
    elif e0 > 0:
        titulo_ = (f"Lo que más la sube: {nombre0[0].lower() + nombre0[1:]} ({_dato(v0, variables)}). Sin ese dato, "
                   f"su probabilidad bajaría de {pct_riesgo(riesgo)} a cerca de {pct(sin)}")
    else:
        titulo_ = (f"Lo que más la baja: {nombre0[0].lower() + nombre0[1:]} ({_dato(v0, variables)}). Sin ese dato, "
                   f"su probabilidad subiría de {pct_riesgo(riesgo)} a cerca de {pct(sin)}")
    nota = (f"Cada barra dice cuántos puntos suma (turquesa) o resta (gris) ese dato a la probabilidad de "
            f"{pct_riesgo(riesgo)}, frente a un contrato típico en ese rasgo. Se mide un dato a la vez: los puntos no "
            "se suman entre sí.")
    return fig, titulo_, nota


def _titular_ejecucion(va, c):
    partes = []
    p_val = va.get("pct_valor_smmlv") if not vacio(va.get("pct_valor_smmlv")) else va.get("pct_valor")
    if va["con_adicion"] and va["comparable"] and not vacio(p_val):
        partes.append(f"adicionó {pct(p_val)} del valor inicial")
    dias, plazo = va.get("dias_prorroga") or 0, va.get("plazo_inicial_dias")
    if dias:
        partes.append(f"se prorrogó {num(dias)} días" + (f" ({pct(dias / plazo)} del plazo)" if plazo else ""))
    if partes:
        return "Después de firmar " + " y ".join(partes)
    if c.get("ya_desviado"):
        return "Después de firmar tuvo adición o prórroga (sin magnitud comparable)"
    return "Sin adición ni prórroga registradas en SECOP II"


def _ir_entidad(nit, dep, nombre=None):
    """Abre la entidad en Territorios, con su departamento elegido para que aparezca en la tabla."""
    if dep in region_de():
        for clave, valor in (("region", region_de()[dep]), ("departamento", dep)):
            st.session_state[f"f_{clave}"] = valor
            st.session_state[f"w_{clave}"] = valor
            st.session_state.setdefault("_puestos", set()).add(clave)
    st.session_state["f_entidad"] = nit
    if nombre:
        st.session_state.setdefault("_nombres_entidades", {})[nit] = nombre
    st.switch_page(PAGINAS["plan"])


@st.dialog("Historial del contratista", width="large")
def _dialogo_proveedor(seud, firma):
    """Perfil del contratista (T4 de la propuesta): todos sus contratos en la base, lo que se sabía al firmar el
    contrato abierto y lo que pasó después. Identificador seudonimizado: el documento real nunca está en la base."""
    p = get_opcional(f"/proveedores/{seud}", antes_de=str(firma)[:10] if firma else None)
    if not p:
        st.info("Este contratista no tiene otros contratos en la base.")
        return
    r, habitual = p["resumen"], tasa_habitual()
    tasa = r["desviados_terminados"] / r["terminados"] if r["terminados"] else None
    if tasa is None:
        cab = f"{num(r['contratos'])} contratos, ninguno terminado todavía"
    else:
        cab = (f"Se desvió en {num(r['desviados_terminados'])} de sus {num(r['terminados'])} contratos terminados "
               f"({pct(tasa)}; lo habitual es {pct(habitual)})")
    titulo(cab, "Contratos de este contratista en la base (los cinco tipos del alcance, firmados desde 2021). El "
                "identificador está seudonimizado. El historial que usó el modelo cuenta también contratos anteriores "
                "a 2021, por eso puede ser mayor.", nivel_titulo=3)
    st.markdown(_bajada(f"Contratista {seud[:8]}… · {num(r['entidades'])} {'entidad' if r['entidades'] == 1 else 'entidades'} en "
                        f"{num(r['departamentos'])} {'departamento' if r['departamentos'] == 1 else 'departamentos'} · firmó entre {fecha(r['primera_firma'])} y {fecha(r['ultima_firma'])}"),
                unsafe_allow_html=True)
    k = st.columns(3)
    tarjeta("Al firmar este contrato", f"{num(r['previos'])} previos",
            f"{num(r['previos_desviados_conocidos'])} con desviación ya conocida",
            "Contratos firmados antes de esta firma, y cuántos de ellos ya tenían adición o prórroga conocida en ese "
            "momento (lo que se podía saber, sin mirar el futuro).", k[0])
    tarjeta("⚠ Alertas abiertas", num(r["alertas_abiertas"]), "en ejecución, probabilidad ≥ 50 %, sin desviación aún",
            AYUDA_ALERTAS, k[1], clase="aviso")
    tarjeta("⚠ Alerta: posible exceso del tope", num(r["excede_tope"]), "contratos", AYUDA_TOPE, k[2], clase="aviso")
    izq, der = st.columns([1.3, 1], gap="large")
    n_t = int(r["terminados"] or 0)
    esperada = (r["esperados_por_tipo"] / n_t) if n_t and not vacio(r.get("esperados_por_tipo")) else None
    with izq:
        if not n_t:
            st.markdown(_bajada("Sin contratos terminados: todavía no hay una tasa observada que comparar con lo "
                                "habitual."), unsafe_allow_html=True)
        else:
            titulo(f"Observado {pct(tasa)} frente a {pct(esperada)} esperable por sus tipos de contrato"
                   if esperada is not None else f"Observado {pct(tasa)} frente a {pct(habitual)} habitual",
                   "Puntos en la misma escala. Tinta: lo observado en sus contratos terminados. Gris: referencias "
                   "(esperable si cada contrato se desviara como el país en su tipo; lo habitual en 2025–2026). Con "
                   "pocos terminados, la tasa observada es poco confiable.")
            _puntos_tasas([
                ("Este contratista (observado)", tasa, f"{num(r['desviados_terminados'])} de {num(n_t)} terminados",
                 OBSERVADO, "circle"),
                ("Esperable por sus tipos", esperada, "mismos tipos, tasa del país", GRIS_OSC, "circle-open"),
                ("Lo habitual (país)", habitual, "terminados de 2025–2026", GRIS, "diamond"),
            ])
    with der:
        _estado_contratos(p.get("estado"), f"estado_prov_{seud[:8]}", "sus")
    if not _linea_anual(p["por_anio"], f"anual_prov_{seud[:8]}", "contratista", min_n=5):
        st.markdown(_bajada("Sin evolución por año: necesita al menos dos años con 5 o más contratos terminados."),
                    unsafe_allow_html=True)
    d = preparar(pd.DataFrame(p["contratos"]))
    tabla_contratos(d, f"prov_{seud[:8]}", alto=300,
                    cortas=["riesgo_pct", "nombre_entidad", "tipo_de_contrato", "fecha_de_firma", "que_paso"])


def _encabezado(idc, c, fi, variables, riesgo, vivo):
    a, b = st.columns([5, 1.3], vertical_alignment="bottom")
    a.markdown(f"### {fi.get('nombre_entidad') or c.get('nombre_entidad') or idc}")
    if fi.get("url_secop"):
        b.link_button("Abrir en SECOP II", fi["url_secop"], icon=":material/open_in_new:", width="stretch")
    elif c and b.button("Consultar SECOP II", icon=":material/sync:", width="stretch",
                        help="Trae de SECOP II, en este momento, el estado del contrato y el enlace a su expediente."):
        st.session_state[f"_vivo_{idc}"] = True
        st.rerun()
    chips = []
    for x in (c.get("tipo_de_contrato") or variables.get("tipo_de_contrato"), c.get("modalidad_de_contratacion"),
              c.get("departamento") or variables.get("departamento"),
              f"Firmado el {fecha(fi.get('fecha_de_firma') or c.get('fecha_de_firma'))}", idc):
        if x:
            chips.append(chip(x, "#ffffff", TINTA_2, EJE))
    st.markdown("".join(chips), unsafe_allow_html=True)


def _al_firmar(idc, c, variables, contrib, riesgo, vivo, efectos=None):
    """Columna izquierda: solo lo que se sabía el día de la firma."""
    st.markdown(f'<div class="columna pred">Predicción al firmar</div><div class="columna-nota">{calculo(c, bool(vivo) and not c)}'
                '. Usa solo lo que se sabía el día de la firma; no cambia después.</div>', unsafe_allow_html=True)
    pc = c.get("percentil_en_anio")
    tarjeta("Probabilidad de desviación", f"{pct_riesgo(riesgo)} <span style='font-size:1rem'>{chip_nivel(riesgo)}</span>",
            (f"Entre el 1 % más alto de los contratos firmados en {c.get('anio_firma')}" if pc >= 0.99 else
             f"Mayor que la del {pct(pc)} de los contratos firmados en {c.get('anio_firma')}") if not vacio(pc) else None,
            AYUDA_RIESGO + " Desviación: " + DEFINICION_DESVIACION, clase="pred")
    if vivo and vivo.get("historial") == "recortado_a_la_firma":
        st.caption("Historial de entidad y contratista reconstruido a la fecha de firma con los contratos de la base.")
    nombres = {x["variable"]: x["nombre"] for x in get("/importancia")}
    res = _factores(contrib, variables, nombres, efectos, riesgo)
    if res is not None:
        fig, texto, nota = res
        titulo(texto, "Los 5 datos que más pesan en la probabilidad de este contrato según el modelo (valores SHAP), "
                      "con su valor real. Cada barra es el cambio, en puntos, entre la probabilidad del contrato y la que "
                      "tendría si ese dato no aportara nada (como en un contrato típico en ese rasgo). Se calcula un dato "
                      "a la vez y la calibración del modelo va por escalones: por eso dos datos pueden mover lo mismo y "
                      "los puntos no se suman. Muestran asociación, no causa: indican qué revisar en el expediente.")
        st.markdown(_bajada(nota), unsafe_allow_html=True)
        grafico(fig)
    habitual = tasa_habitual()
    titulo("Historial a la fecha de firma",
           "Parte de los contratos anteriores a esta firma que terminó con adición o prórroga, para la entidad y para el "
           f"contratista, frente a lo habitual ({pct(habitual)} de los contratos terminados se desvía). Con pocos "
           "contratos previos el dato se modera para no exagerar a partir de dos o tres casos.")
    h = st.columns(2)
    for col, pref, nombre in ((h[0], "ent", "Entidad"), (h[1], "prov", "Contratista")):
        tasa = variables.get(f"{pref}_tasa_hist")
        n_prev = variables.get(f"{pref}_contratos_previos") or 0
        sin = not n_prev or vacio(tasa)
        tarjeta(nombre, "Sin historial" if sin else pct(tasa),
                None if sin else f"de sus {num(n_prev)} contratos previos se desvió · lo habitual es {pct(habitual)}",
                "Dato de entrada del modelo, conocido el día de la firma (moderado cuando hay pocos contratos previos).",
                col)
    b = st.columns(2)
    if c.get("nit_entidad"):
        if b[0].button("Ver la entidad", icon=":material/account_balance:", key=f"ent_{idc}", width="stretch"):
            _ir_entidad(c["nit_entidad"], c.get("departamento"), c.get("nombre_entidad"))
    if c.get("documento_proveedor"):
        if b[1].button("Ver el contratista", icon=":material/badge:", key=f"prov_{idc}", width="stretch"):
            _dialogo_proveedor(c["documento_proveedor"], c.get("fecha_de_firma"))


def _despues(c, va, tipo, vivo):
    """Columna derecha: lo que pasó después de la firma (SECOP II hoy). No entra al modelo."""
    seg = ((get_opcional("/frescura") or {}).get("ultimo_seguimiento") or {}).get("ejecutada")
    fuente = "consulta en vivo a SECOP II, ahora" if vivo else f"SECOP II, revisado el {fecha_hora(seg)}"
    st.markdown(f'<div class="columna obs">Resultado observado después de la firma</div>'
                f'<div class="columna-nota">{fuente}. No entra al modelo.</div>', unsafe_allow_html=True)
    titulo(_titular_ejecucion(va, c),
           "Lo que registra SECOP II después de la firma. No entra al modelo: el riesgo de la izquierda se calculó sin "
           "conocer nada de esto. " + AYUDA_VALOR_HOY)
    ini, act = va.get("valor_inicial"), va.get("valor_actual")
    plazo, dias = va.get("plazo_inicial_dias"), va.get("dias_prorroga") or 0
    k = st.columns(2)
    adiciono = va["con_adicion"] and va["comparable"] and not vacio(act) and not vacio(ini)
    if not va["comparable"]:
        val, nota = f"$ {millones(act)} M" if not vacio(act) else "No comparable", (
            "con adiciones; el proceso tuvo varios contratos y SECOP II no publica el valor inicial de este"
            if va.get("valor_inicial_fuente") == "proceso_compartido" else "con adiciones; sin valor inicial comparable")
    elif adiciono:
        base = " (precio base: sin adjudicación en SECOP)" if va.get("valor_inicial_fuente") == "precio_base" else ""
        val, nota = f"$ {millones(act)} M", f"al firmar $ {millones(ini)} M{base} · +$ {millones(act - ini)} M"
    elif not vacio(act):
        val, nota = f"$ {millones(act)} M", "valor en SECOP II, sin adiciones"
    else:
        val, nota = "Sin dato", "SECOP II no reporta valor ni precio base"
    tarjeta("Valor hoy" if adiciono else "Valor del contrato", val, nota,
            AYUDA_VALOR_HOY + " " + AYUDA_VALOR_INICIAL + " M = millones de pesos.", k[0])
    tarjeta("Plazo hoy" if dias else "Plazo", f"{num(plazo + dias)} días" if not vacio(plazo) else "Sin dato",
            (f"pactado {num(plazo)} · +{num(dias)} de prórroga" if dias else "pactado, sin prórroga")
            if not vacio(plazo) else "ni el proceso ni el contrato reportan plazo",
            "Plazo resultante = plazo pactado al firmar + días de prórroga registrados. " + AYUDA_PLAZO, k[1])
    if va["con_adicion"] or dias:
        _ejecucion(va, c, tipo)
    tope = (va.get("tope") or {}).get("estado")
    if tope in ("excede", "posible_exceso"):
        st.markdown(alerta("la adición pasa el 50 % del valor inicial en salarios mínimos"), unsafe_allow_html=True,
                    help=AYUDA_TOPE + " La determinación final exige revisar los documentos del expediente.")
    fd = c.get("fecha_desviacion")
    if fd:
        st.markdown(_bajada(f"El sistema conoció la desviación el {fecha(fd)}."), unsafe_allow_html=True)
    st.caption("SECOP II se revisa dos veces al día (6:00 y 16:00).")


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
    """Muestra de inmediato lo guardado en la base; SECOP II en vivo solo si el contrato no está o si se pide."""
    db = get_opcional(f"/contratos/{idc}")
    if vivo is None and (not db or st.session_state.get(f"_vivo_{idc}")):
        with st.spinner("Consultando SECOP II…"):
            res = _resultado_vivo(idc, idc)
        vivo = res[0] if res else None
    if not db and not vivo:
        st.warning("No se encontró el contrato en la base ni en SECOP II.", icon=":material/search_off:")
        return
    c = (db or {}).get("contrato") or {}
    fi = (vivo or {}).get("ficha") or {}
    variables = (db or {}).get("variables") or (vivo or {}).get("variables") or {}
    contrib = (db or {}).get("contribuciones") or (vivo or {}).get("contribuciones")
    efectos = (db or {}).get("efectos") or (vivo or {}).get("efectos")
    va = _valores(c, (vivo or {}).get("valores"))
    tipo = c.get("tipo_de_contrato") or variables.get("tipo_de_contrato")
    riesgo = c["riesgo"] if c else vivo["riesgo"]

    volver = st.session_state.get("volver_a", "revision")
    volver = volver if volver in ("inicio", "revision", "plan") else "revision"
    st.page_link(PAGINAS[volver], label={"inicio": "Volver al resumen", "revision": "Volver a la bandeja",
                                         "plan": "Volver a territorios y entidades"}[volver], icon=":material/arrow_back:")
    _encabezado(idc, c, fi, variables, riesgo, vivo)
    izq, der = st.columns(2, gap="large")
    with izq:
        _al_firmar(idc, c, variables, contrib, riesgo, vivo, efectos)
    with der:
        _despues(c, va, tipo, vivo)
    if variables:
        _simulador(variables, idc)


# ====================================================================== 5. EVIDENCIA: ¿SIRVE PRIORIZAR ASÍ?
COHORTES = {"Prueba 2024": ("prueba_2024", "los contratos firmados en 2024 ya terminados"),
            "Monitoreo 2025–2026": ("monitoreo_2025_2026", "los contratos firmados en 2025 y 2026 ya terminados")}
CASOS = {"acierto": "Acierto", "falsa_alarma": "Falsa alarma", "no_detectado": "Omisión costosa",
         "entidad_nueva": "Entidad sin historial"}


def evidencia():
    """La prueba de que la cola de Revisión sirve: misma capacidad, tres maneras de escoger, desenlace conocido."""
    im = get_opcional("/impacto")
    if not im:
        st.info("Aún no se ha generado la evaluación de impacto en el servidor (modelo/impacto.py).")
        return
    with st.container(horizontal=True, vertical_alignment="center", gap="small", key="barra_filtros"):
        coh = st.segmented_control("Cohorte", list(COHORTES), default="Prueba 2024", key="w_cohorte",
                                   label_visibility="collapsed") or "Prueba 2024"
        caps = im[COHORTES[coh][0]]["capacidades"]
        opciones = [c_["capacidad"] for c_ in caps]
        cap = st.segmented_control("Capacidad", opciones, default=0.1 if 0.1 in opciones else opciones[0],
                                   key="w_capacidad", format_func=lambda x: f"Revisar el {pct(x)}",
                                   label_visibility="collapsed") or 0.1
    bloque = im[COHORTES[coh][0]]
    c = next(c_ for c_ in caps if abs(c_["capacidad"] - cap) < 1e-9)
    rev, mod, reg, az = c["revisiones"], c["modelo"]["desviados"], c["regla_tipo"]["desviados"], c["azar"]["desviados"]
    tot = bloque["totales"]["desviados"]

    titulo(f"Con {num(rev)} revisiones, el modelo encontró {num(mod - reg)} desviados más que la regla por tipo "
           f"y {num(mod / az, 1)} veces los del azar", nivel_titulo=3)
    st.markdown(_bajada(f"Se ordenaron {num(bloque['n'])} contratos ({COHORTES[coh][1]}) solo con lo que se sabía al "
                        f"firmar, y se revisó el {pct(cap)} de mayor riesgo. De todos ellos, {num(tot)} terminaron con "
                        "adición o prórroga. El modelo nunca vio estos años al entrenar."), unsafe_allow_html=True)

    izq, der = st.columns([1.4, 1], gap="large")
    with izq:
        filas = [("Revisar al azar", az, GRIS_CLARO, "≈"), ("Regla: según el tipo de contrato", reg, GRIS, ""),
                 ("Señal Temprana", mod, AZUL, "")]
        fig = go.Figure(go.Bar(y=[f[0] for f in filas], x=[f[1] for f in filas], orientation="h", width=0.6,
                               marker_color=[f[2] for f in filas], text=[f"{f[3]}{num(f[1])}" for f in filas],
                               textposition="outside", cliponaxis=False,
                               hovertemplate="%{y}: %{x:,.0f} desviados entre " + num(rev) + " revisados<extra></extra>"))
        fig.update_layout(height=260, margin=dict(t=10, r=70), showlegend=False,
                          xaxis=dict(title=f"Contratos con desviación entre los {num(rev)} revisados", rangemode="tozero",
                                     range=[0, mod * 1.18]),
                          yaxis=dict(title=None, showgrid=False, autorange="reversed"))
        titulo("Mismos cupos, tres maneras de escoger",
               "Cada barra cuenta cuántos de los contratos escogidos terminaron con adición o prórroga. Al azar es el "
               "valor esperado; la regla por tipo es una política simple que una oficina podría aplicar sin modelo "
               "(ordenar por la tasa de desviación de cada tipo de contrato en 2021–2022).")
        grafico(fig)
    with der:
        k = st.columns(2)
        k[0].metric("Acierto entre revisados", pct(mod / rev, 1), border=True,
                    help=f"{num(mod)} de los {num(rev)} revisados terminaron con adición o prórroga.")
        k[1].metric("Desviados cubiertos", pct(mod / tot, 1), border=True,
                    help=f"{num(mod)} de los {num(tot)} desviados del año quedaron en la lista.")
        k = st.columns(2)
        k[0].metric("Desviados fuera de la lista", num(tot - mod), border=True,
                    help="Con esta capacidad no se alcanzan a revisar: es el costo de tener cupos limitados.")
        k[1].metric("Pesos adicionados en la lista", f"{pct(c['cobertura_modelo']['pesos'])}", border=True,
                    help=f"Parte de los pesos adicionados del año que estaban en los contratos escogidos, entre los "
                         f"{num(bloque['pesos_medibles'])} contratos con adición medible. Describe lo ocurrido; no es "
                         "un ahorro demostrado.")

    if coh == "Prueba 2024" and im.get("casos_2024"):
        st.divider()
        casos = {x["caso"]: x for x in im["casos_2024"]}
        eleg = st.segmented_control("Caso", [k_ for k_ in CASOS if k_ in casos], default="acierto", key="w_caso",
                                    format_func=CASOS.get, label_visibility="collapsed") or "acierto"
        x = casos[eleg]
        if x["y"]:
            res = "terminó con " + " y ".join(filter(None, [
                f"adición de {pct(x['pct_valor'])} del valor" if x.get("y_adicion") and not vacio(x.get("pct_valor")) else
                ("adición" if x.get("y_adicion") else None),
                f"prórroga de {num(x['dias_prorroga'])} días" if x.get("dias_prorroga") else None]))
        else:
            res = "no tuvo adición ni prórroga"
        titulo(f"{CASOS[eleg]}: riesgo {pct_riesgo(x['riesgo'])} al firmar y {res}",
               f"Regla con que se escogió: {x['regla'].lower()}. Riesgo del modelo de evaluación (entrenado con "
               "2021–2022, el mismo de las barras de arriba).")
        st.markdown(_bajada(f"{x['entidad'].title()} · {x['tipo']} por {x['modalidad'].lower()} · {x['departamento']} · "
                            f"firmado el {fecha(x['fecha_de_firma'])} · valor al firmar $ {millones(x['valor_inicial'])} M"),
                    unsafe_allow_html=True)
        a, b = st.columns(2, gap="large")
        a.markdown("**Lo que subió su riesgo**\n" + "\n".join(f"- {t}" for t in x["suben"]))
        b.markdown("**Lo que lo bajó**\n" + "\n".join(f"- {t}" for t in x["bajan"]))
        if st.button("Abrir su expediente", icon=":material/description:", key="abrir_caso",
                     help="El expediente muestra el riesgo del modelo en uso (entrenado hasta 2023), que puede diferir "
                          "un poco del de evaluación de esta página."):
            abrir_expediente(x["id_contrato"])
    st.caption(f"Modelo de {im.get('modelo', 'evaluación')} · corte {fecha(im.get('fecha_corte'))}. El detalle "
               "técnico (curvas, calibración, comparación de modelos) está en el engranaje del encabezado.")
