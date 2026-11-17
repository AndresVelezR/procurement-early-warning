"""Tablero de Señal Temprana. Solo habla con la API (nunca con la base): separa presentación de datos."""
import json
import math
import os
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import plotly.io as pio
import requests
import streamlit as st

API = os.environ.get("API_URL", "http://api:8000")
st.set_page_config(page_title="Señal Temprana", page_icon="🚦", layout="wide")
# Todos los gráficos con formato colombiano: coma decimal y punto de miles.
pio.templates["colombia"] = go.layout.Template(layout={"separators": ",."})
pio.templates.default = "plotly+colombia"


@st.cache_data(ttl=300)
def get(ruta, **params):
    r = requests.get(f"{API}{ruta}", params={k: v for k, v in params.items() if v not in (None, "", "Todos")}, timeout=90)
    r.raise_for_status()
    return r.json()


def post(ruta, cuerpo):
    r = requests.post(f"{API}{ruta}", json=cuerpo, timeout=90)
    r.raise_for_status()
    return r.json()


def vacio(x):
    return x is None or (isinstance(x, float) and math.isnan(x))


def pct(x):
    return "—" if x is None else f"{100 * x:.0f} %"


def nivel(r):
    if r is None:
        return "—"
    return "🔴 Alto" if r >= 0.5 else "🟠 Medio" if r >= 0.3 else "🟢 Bajo"


def num(x, dec=0):
    """Formato colombiano: punto de miles y coma decimal (1.234.567,8). Evita leer 1,234 como "uno coma dos"."""
    if vacio(x):
        return "—"
    return f"{x:,.{dec}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def pesos(x):
    """$ 1.234.567.890 (pesos completos)."""
    return "—" if vacio(x) else f"$ {num(x)}"


def millones(x):
    """Cifra corta para tarjetas: $ 1.234 millones; debajo de un millón, en pesos."""
    if vacio(x):
        return "—"
    if abs(x) < 1e6:
        return pesos(x)
    return f"$ {num(x / 1e6, 1 if abs(x) < 1e8 else 0)} millones"


PORCENTUALES = {"riesgo", "riesgo_medio", "tasa_observada", "vigentes_ya_desviados"}


def barra(titulo):
    """Barra de 0 a 100 % (las columnas de PORCENTUALES se multiplican por 100 en tabla())."""
    return st.column_config.ProgressColumn(titulo, format="%.0f %%", min_value=0, max_value=100)


def en_millones(x):
    """Para tarjetas cortas: «$ 4.192» con la etiqueta «(millones de pesos)»; la cifra completa va en la ayuda."""
    if vacio(x):
        return "—"
    return f"$ {num(x / 1e6, 1 if abs(x) < 1e8 else 0)}"


def tabla(df, column_config=None, height=None, **kw):
    """Tabla que se recorre completa: desplazamiento vertical y horizontal dentro del recuadro. Si tiene pocas filas,
    se muestra entera sin barra. Precios en pesos con formato colombiano; tasas en %; conteos sin separador de
    miles (Streamlit usaría la coma de EE. UU., que en Colombia se lee como decimal)."""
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
    column_config = config
    alto = height or min(38 + 35 * max(len(df), 1), 560)
    st.dataframe(df, use_container_width=True, hide_index=kw.pop("hide_index", True), column_config=column_config,
                 height=alto, **kw)


# Tamaño de la desviación: mismas reglas que la vista v_contratos (comun/seguimiento.py).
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


NOMBRES_MODELO = {"Azar": "Azar (auditar sin criterio)", "LightGBM": "Modelo Señal Temprana (LightGBM)"}
COLS_TABLA = {"riesgo": st.column_config.ProgressColumn("Riesgo", format="%.0f %%", min_value=0, max_value=100),
              "precio_base": st.column_config.TextColumn("Precio base (pesos)", width="medium"),
              "fecha_de_firma": st.column_config.DatetimeColumn("Firma", format="YYYY-MM-DD"),
              "motivo_1": st.column_config.TextColumn("Motivo principal", width="large"),
              "nombre_entidad": "Entidad", "tipo_de_contrato": "Tipo", "departamento": "Departamento",
              "id_contrato": "ID contrato", "Estado hoy": st.column_config.TextColumn("Estado hoy", width="large")}

st.sidebar.title("🚦 Señal Temprana")
st.sidebar.caption("Riesgo de adición en valor o prórroga, estimado **el día de la firma** · SECOP II")
pagina = st.sidebar.radio("Sección", ["Bandeja de hoy", "Consultar un contrato", "Desempeño del modelo",
                                      "Ranking histórico", "Ficha de contrato", "Territorio", "Entidades", "Metodología"])
fr = get("/frescura")
ua = fr.get("ultima_actualizacion") or {}
us = fr.get("ultimo_seguimiento") or {}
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
m = get("/metricas")
modelos = {r["modelo"]: r for r in m["prueba_2024"]}
gbm, azar = modelos["LightGBM"], modelos["Azar"]


def mostrar_resultado(r, clave):
    """Tarjeta de un contrato puntuado (consulta en vivo o ficha)."""
    f = r["ficha"]
    a = st.columns([1.2, 1, 1, 1])
    a[0].metric("Riesgo de adición o prórroga", pct(r["riesgo"]), help="Probabilidad calibrada: de 100 contratos con "
                "este puntaje, aproximadamente este número terminó con adición en valor o prórroga.")
    a[1].metric("Nivel", nivel(r["riesgo"]))
    a[2].metric("Tasa normal", pct(gbm["tasa_base"]), help="Tasa de desviación de los contratos de 2024.")
    a[3].metric("Precio base (millones de pesos)", en_millones(f.get("precio_base")),
                help=f"Presupuesto oficial del proceso: {pesos(f.get('precio_base'))}")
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
            st.metric("Riesgo simulado", pct(sim["riesgo_simulado"]), delta=f"{100 * sim['cambio']:+.0f} puntos",
                      delta_color="inverse")
            st.caption(sim["advertencia"])


REGIONES = ["Andina", "Caribe", "Pacífica", "Orinoquía", "Amazonía", "Insular"]
METRICAS_MAPA = {
    "Riesgo medio estimado al firmar": ("riesgo_medio", True, "Promedio del riesgo que el modelo asignó al firmar."),
    "Se desviaron de verdad (contratos terminados)": ("tasa_observada", True,
                                                      "De los contratos que ya terminaron, qué parte tuvo adición o prórroga."),
    "Alertas abiertas (en ejecución, riesgo alto, aún sin desviación)": ("alertas_vigentes", False,
                                                                        "Dónde todavía se está a tiempo de hacer seguimiento."),
    "Vigentes que ya se desviaron": ("vigentes_ya_desviados", True,
                                     "De los contratos aún en ejecución, qué parte ya tuvo adición o prórroga."),
    "Número de contratos": ("contratos", False, "Cuántos contratos del alcance hay en cada departamento."),
}


@st.cache_data
def geojson_departamentos():
    """Límites departamentales (DANE). Fuente y tratamiento en el propio archivo (campo "fuente")."""
    return json.loads((Path(__file__).parent / "datos" / "colombia_departamentos.geojson").read_text(encoding="utf-8"))


def encuadre(features, ancho_px=680, alto_px=640):
    """Centro y nivel de zoom del mapa base que encuadran los departamentos (proyección web de Mercator: en el zoom z
    el mundo mide 256·2^z píxeles de ancho)."""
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


# ====================================================================== páginas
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
    st.caption(f"Ventana: llegaron del {str(rs['desde'])[:10]} al {str(rs['hasta'])[:10]} · tasa normal de desviación "
               f"{pct(gbm['tasa_base'])}.")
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
        st.caption("Para ver el detalle y simular, copie el ID en «Consultar un contrato».")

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

elif pagina == "Desempeño del modelo":
    st.title("¿Qué tan bien anticipa el modelo las desviaciones?")
    st.markdown("Hay **dos modelos con el mismo método**. El de **evaluación** (entrenado con 2021-2022) es la prueba "
                "de que el método funciona: se midió una sola vez en 2024. El **operativo** (el que puntúa hoy) se "
                "reentrenó con 2021-2023, se calibró con 2024 y se valida con contratos de 2025-2026 que ya terminaron.")
    st.subheader("1 · Evidencia: prueba 2024 (año que el modelo nunca vio)")
    c = st.columns(4)
    c[0].metric("Tasa base 2024", pct(gbm["tasa_base"]), help="Lo que acierta el azar.")
    c[1].metric("Precisión en el 10 % más riesgoso", pct(gbm["precision_top10"]), delta=f"{num(gbm['lift_top10'], 1)}× el azar")
    c[2].metric("Precisión en el 5 % más riesgoso", pct(gbm["precision_top5"]), delta=f"{num(gbm['lift_top5'], 1)}× el azar")
    c[3].metric("Desviaciones capturadas auditando el 10 %", pct(gbm["recall_top10"]))
    st.markdown(f"**En palabras simples:** si un equipo de control solo puede revisar 1 de cada 10 contratos, "
                f"escogiéndolos con el modelo encuentra **{100*gbm['precision_top10']:.0f} desviados de cada 100 revisados**, "
                f"frente a **{100*azar['precision_top10']:.0f}** escogiéndolos al azar.")
    t = pd.DataFrame(m["prueba_2024"]).set_index("modelo").rename(index=NOMBRES_MODELO)
    t = t[["pr_auc", "roc_auc", "precision_top5", "precision_top10", "recall_top10", "lift_top10"]]
    t.columns = ["PR-AUC", "ROC-AUC", "Precisión top 5 %", "Precisión top 10 %", "Recall top 10 %", "Lift top 10 %"]
    st.dataframe(t.style.format(precision=3, decimal=",", thousands="."), use_container_width=True)
    ck = m["curva_k"]
    fig = go.Figure()
    for n in ck:
        if n != "fracciones":
            fig.add_scatter(x=[100 * f for f in ck["fracciones"]], y=[100 * v for v in ck[n]], name=NOMBRES_MODELO.get(n, n),
                            line=dict(width=4 if n == "LightGBM" else 2, dash="dot" if n == "Azar" else None))
    fig.update_layout(title="Precisión según el % de contratos que se audita (2024)", xaxis_title="% auditado (los de mayor riesgo)",
                      yaxis_title="% que efectivamente se desvió", height=400, legend=dict(orientation="h", y=-0.25))
    st.plotly_chart(fig, use_container_width=True)

    op = m.get("operativo") or {}
    vo = op.get("validacion")
    if vo:
        st.subheader(f"2 · Modelo operativo validado en {'-'.join(map(str, vo['anios']))} (contratos ya terminados)")
        mg = {r["modelo"]: r for r in vo["tabla"]}
        g = mg["LightGBM operativo (2021-2023)"]
        k = st.columns(4)
        k[0].metric("Contratos validados", f"{num(vo['n'])}")
        k[1].metric("Tasa base", pct(g["tasa_base"]))
        k[2].metric("Precisión top 10 %", pct(g["precision_top10"]), delta=f"{num(g['lift_top10'], 1)}× el azar")
        k[3].metric("Brier (calibración)", num(vo['brier_operativo'], 3),
                    delta=f"{'+' if vo['brier_operativo'] >= vo['brier_evaluacion'] else '-'}{num(abs(vo['brier_operativo'] - vo['brier_evaluacion']), 3)} vs evaluación", delta_color="inverse")
        tv = pd.DataFrame(vo["tabla"]).set_index("modelo")[["pr_auc", "precision_top10", "lift_top10"]]
        tv.columns = ["PR-AUC", "Precisión top 10 %", "Lift top 10 %"]
        st.dataframe(tv.style.format(precision=3, decimal=",", thousands="."), use_container_width=True)
        cal = pd.DataFrame(vo["calibracion"])
        if not cal.empty:
            st.caption("Calibración del operativo: cuando dice X, ¿cuántos se desvían?")
            st.dataframe(cal.rename(columns={"franja": "Riesgo estimado", "n": "Contratos", "predicho": "Promedio estimado",
                                             "observado": "Se desviaron"}).style.format(
                precision=2, decimal=",", thousands="."), use_container_width=True, hide_index=True)
        rc = vo.get("recalibracion")
        if rc:
            usada = vo.get("calibracion_usada", "2024")
            st.caption(f"Recalibración reciente: se calibra con {rc['calibra_con']} y se comprueba con "
                       f"{rc['comprueba_con']}. Brier en la comprobación: {num(rc['brier_calibrado_2024'], 4)} (calibrado "
                       f"con 2024) vs {num(rc['brier_recalibrado'], 4)} (recalibrado). En uso: **{usada}**. "
                       "No cambia el orden del ranking, solo lo que significa cada probabilidad.")
            tr = pd.DataFrame(rc["tabla"]).pivot_table(index="franja", columns="calibracion",
                                                       values=["predicho", "observado"], sort=False)
            tr.columns = [f"{a} · {b}" for a, b in tr.columns]
            st.dataframe(tr.style.format(precision=2, decimal=",", thousands="."), use_container_width=True)

    mc = m.get("monitoreo_comparable")
    if mc:
        st.subheader("3 · ¿Subió de verdad la desviación en 2025?")
        st.caption("Los contratos de 2025 que ya terminaron son sobre todo los cortos. Para comparar justo, 2024 se mide "
                   "con la misma regla un año antes. Si las tasas por tramo de duración se parecen, la diferencia "
                   "global se debe a la mezcla de contratos y no a un cambio de comportamiento.")
        filas = []
        for gr in mc:
            fila = {"Grupo": gr["grupo"], "Contratos": gr["n"], "Tasa": gr["tasa"], "Adición": gr["tasa_adicion"],
                    "Prórroga": gr["tasa_prorroga"], "Duración mediana (días)": gr["duracion_mediana"]}
            fila.update({f"Tasa {x['tramo']}": x["tasa"] for x in gr["por_tramo"]})
            filas.append(fila)
        st.dataframe(pd.DataFrame(filas).set_index("Grupo").style.format(precision=3, decimal=",", thousands="."), use_container_width=True)

    s = get("/seguimiento")
    st.subheader("4 · Aciertos en vivo (crece cada día)")
    st.caption("Contratos que estaban en ejecución cuando el modelo los puntuó: nadie sabía su desenlace. "
               "El seguimiento diario cuenta cuántos ya se desviaron, por franja de riesgo.")
    fr_ = pd.DataFrame(s["por_franja"])
    k = st.columns(3)
    k[0].metric("Vigilados", f"{num(s['vigentes_y_nuevos']['n'])}")
    k[1].metric("Ya se desviaron (todos)", pct(s["vigentes_y_nuevos"]["tasa"]))
    k[2].metric("Ya se desviaron (10 % más riesgoso)", pct(s["top10_por_riesgo"]["tasa"]))
    if not fr_.empty:
        st.plotly_chart(px.bar(fr_, x="franja", y="tasa", text=fr_["tasa"].map(pct),
                               labels={"franja": "Riesgo estimado al firmar", "tasa": "% que ya se desvió"},
                               title="Entre más alto el riesgo, más contratos ya se desviaron")
                        .update_layout(yaxis_tickformat=".0%"), use_container_width=True)
    bt = pd.DataFrame(s.get("por_tamano") or [])
    if not bt.empty:
        st.plotly_chart(px.bar(bt, x="tamano", y="contratos", text=bt["contratos"].map(num),
                               labels={"tamano": "Tamaño de la desviación", "contratos": "Contratos"},
                               title="No es lo mismo una desviación pequeña que una grande", height=360)
                        .update_layout(separators=",."), use_container_width=True)
        st.caption(EXPLICA_TAMANO)
    tam = s.get("tamano_desviaciones") or {}
    if tam.get("con_valor"):
        st.caption(f"Tamaño: adición mediana ≈ {pct(tam['mediana_valor'])} del valor adjudicado; "
                   f"{num(tam['cerca_tope_legal'])} contratos cerca o por encima del tope legal del 50 % (Ley 80, art. 40); "
                   f"prórroga mediana ≈ {pct(tam['mediana_plazo'])} del plazo.")

    col1, col2 = st.columns(2)
    imp = pd.DataFrame(get("/importancia")).head(12)
    col1.plotly_chart(px.bar(imp[::-1], x="importancia_shap", y="nombre", orientation="h",
                             title="Qué pesa más en el riesgo (SHAP medio, modelo operativo)", labels={"importancia_shap": "", "nombre": ""}),
                      use_container_width=True)
    pt = pd.DataFrame(m["por_tipo_lightgbm"])
    col2.plotly_chart(px.bar(pt, x="tipo", y=["tasa_base", "precision_top10"], barmode="group",
                             title="Por tipo (2024): tasa base vs precisión top 10 %", labels={"value": "", "tipo": ""}),
                      use_container_width=True)

elif pagina == "Ranking histórico":
    st.title("Ranking de contratos para priorizar auditoría")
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
        df["Estado hoy"] = df.apply(lambda r: estado_hoy(r.to_dict()), axis=1)
        vista = df[["id_contrato", "nombre_entidad", "tipo_de_contrato", "departamento", "anio_firma", "precio_base",
                    "riesgo", "Estado hoy", "motivo_1"]]
        tabla(vista, COLS_TABLA)
        hist = df[df.censurado == 0]
        if len(hist):
            st.caption(f"De estos {len(hist)} con desenlace conocido, {pct(hist.y.mean())} se desvió "
                       f"(tasa base 2024: {pct(gbm['tasa_base'])}).")
        st.download_button("Descargar CSV", vista.to_csv(index=False).encode("utf-8"), "ranking_senal_temprana.csv")

elif pagina == "Ficha de contrato":
    st.title("Ficha de un contrato de la base")
    sugerido = get("/ranking", limite=1)[0]["id_contrato"]
    idc = st.text_input("ID del contrato", sugerido)
    try:
        r = get(f"/contratos/{idc}")
    except requests.HTTPError:
        st.error("No está en la base. Búsquelo en «Consultar un contrato» (lo trae en vivo de SECOP).")
        st.stop()
    c = r["contrato"]
    a = st.columns(4)
    a[0].metric("Riesgo estimado", pct(c["riesgo"]))
    a[1].metric("Percentil en su año", "—" if c["percentil_en_anio"] is None else f"{100 * c['percentil_en_anio']:.0f}")
    a[2].metric("Precio base (millones de pesos)", en_millones(c["precio_base"]),
                help=f"Presupuesto oficial del proceso: {pesos(c['precio_base'])}")
    a[3].metric("Estado hoy", "Ya se desvió" if c.get("ya_desviado") else ("Vigente, sin desviación" if c["censurado"] else "Terminó sin desviación"))
    if c.get("ya_desviado"):
        st.caption(estado_hoy(c) + f" · conocida desde {str(c.get('fecha_desviacion'))[:10]}")
    st.write(f"**{c['nombre_entidad']}** · {c['tipo_de_contrato']} · {c['modalidad_de_contratacion']} · "
             f"{c['departamento']} · firmado {str(c['fecha_de_firma'])[:10]}")
    for t in (c["motivo_1"], c["motivo_2"], c["motivo_3"]):
        if t:
            st.markdown(f"- 🔺 {t}")
    imp = {x["variable"]: x["nombre"] for x in get("/importancia")}
    s = pd.Series(r["contribuciones"]).rename(index=imp).sort_values(key=abs, ascending=False).head(10)[::-1]
    fig = go.Figure(go.Bar(x=s.values, y=s.index, orientation="h",
                           marker_color=["#c0392b" if v > 0 else "#2e86c1" for v in s.values]))
    fig.update_layout(title="Por qué: rojo sube el riesgo, azul lo baja (SHAP, log-odds)", height=420)
    st.plotly_chart(fig, use_container_width=True)
    st.caption("Esto explica la estimación del modelo, no prueba irregularidad: es una alerta para revisar.")

elif pagina == "Territorio":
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
    st.caption(ayuda)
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

    # KPIs de la selección (promedios ponderados por el número de contratos de cada departamento)
    def pond(v, w):
        w = d_sel[w].fillna(0)
        return (d_sel[v].fillna(0) * w).sum() / w.sum() if w.sum() else None
    k = st.columns(5)
    k[0].metric("Contratos", num(d_sel["contratos"].sum()))
    k[1].metric("Riesgo medio al firmar", pct(pond("riesgo_medio", "contratos")))
    k[2].metric("Se desviaron (terminados)", pct(pond("tasa_observada", "terminados")))
    k[3].metric("Alertas abiertas", num(d_sel["alertas_vigentes"].sum()),
                help="Contratos en ejecución con riesgo alto (≥ 50 %) que aún no tienen adición ni prórroga.")
    k[4].metric("Vigentes que ya se desviaron", pct(pond("vigentes_ya_desviados", "vigentes")))

    fig = go.Figure()
    # Fondo gris: los demás departamentos de las regiones elegidas (contexto sin perder el acercamiento).
    fondo = [x for x in candidatos if x not in set(d_sel["departamento"])]
    if fondo:
        fig.add_trace(go.Choroplethmapbox(geojson=gj, locations=fondo, z=[0] * len(fondo), showscale=False,
                                          colorscale=[[0, "#c9ced3"], [1, "#c9ced3"]], marker_opacity=0.5,
                                          marker_line_color="white", marker_line_width=0.6, hoverinfo="skip"))
    hover = ("<b>%{location}</b> · %{customdata[0]}<br>Contratos: %{customdata[1]:,.0f}<br>"
             "Riesgo medio al firmar: %{customdata[2]:.0%}<br>Se desviaron (terminados): %{customdata[3]:.0%}<br>"
             "Alertas abiertas: %{customdata[4]:,.0f}<br>Vigentes ya desviados: %{customdata[5]:.0%}<extra></extra>")
    fig.add_trace(go.Choroplethmapbox(
        geojson=gj, locations=d_sel["departamento"], z=d_sel[col], colorscale="OrRd", marker_opacity=0.8,
        marker_line_color="white", marker_line_width=0.8,
        colorbar=dict(title=met.split(" (")[0], tickformat=".1%" if es_tasa else ",.0f", len=0.75),
        customdata=d_sel[["region", "contratos", "riesgo_medio", "tasa_observada", "alertas_vigentes",
                          "vigentes_ya_desviados"]].fillna(0).values,
        hovertemplate=hover))
    centro, zoom = encuadre([ft for ft in gj["features"] if ft["id"] in set(sel) | set(fondo)])
    fig.update_layout(height=640, margin=dict(l=0, r=0, t=0, b=0), separators=",.", mapbox_style="white-bg",
                      mapbox_center=centro, mapbox_zoom=zoom, paper_bgcolor="rgba(0,0,0,0)")
    # Sin zoom con la rueda del ratón: si no, al bajar por la página el mapa se aleja (zoom con los botones).
    st.plotly_chart(fig, use_container_width=True, config={"scrollZoom": False})
    if len(sin_mapa):
        st.caption(f"{num(sin_mapa['contratos'].sum())} contratos con departamento «No Definido» en SECOP no aparecen "
                   "en el mapa.")

    st.subheader("Comparación de la selección")
    reg = (d_sel.assign(rt=d_sel.riesgo_medio * d_sel.contratos, ot=d_sel.tasa_observada.fillna(0) * d_sel.terminados)
           .groupby("region", as_index=False)[["contratos", "rt", "terminados", "ot", "alertas_vigentes"]].sum())
    reg["Riesgo medio"] = reg.rt / reg.contratos
    reg["Se desviaron"] = reg.ot / reg.terminados.where(reg.terminados > 0)
    if len(reg) > 1:
        fr = reg.melt(id_vars="region", value_vars=["Riesgo medio", "Se desviaron"], var_name="Medida", value_name="tasa")
        st.plotly_chart(px.bar(fr, x="region", y="tasa", color="Medida", barmode="group", height=340,
                               text=fr["tasa"].map(pct), labels={"region": "", "tasa": ""},
                               title="Por región: riesgo estimado al firmar vs lo que de verdad pasó")
                        .update_layout(separators=",.", yaxis_tickformat=".0%"), use_container_width=True)
    vista = d_sel.sort_values(col, ascending=False)[
        ["departamento", "region", "contratos", "riesgo_medio", "tasa_observada", "alertas_vigentes",
         "vigentes_ya_desviados", "desviaciones_muy_altas", "precio_base_total"]]
    tabla(vista, {"departamento": "Departamento", "region": "Región", "contratos": "Contratos",
                  "riesgo_medio": barra("Riesgo medio al firmar"), "tasa_observada": barra("Se desviaron (terminados)"),
                  "alertas_vigentes": "Alertas abiertas", "vigentes_ya_desviados": barra("Vigentes ya desviados"),
                  "desviaciones_muy_altas": "Desviaciones muy altas",
                  "precio_base_total": st.column_config.TextColumn("Precio base total (pesos)", width="medium")})
    st.download_button("Descargar (CSV)", vista.to_csv(index=False).encode("utf-8"), "territorio_senal_temprana.csv")
    with st.expander("¿El modelo acierta igual en todos los departamentos?"):
        dd = d_sel[d_sel.terminados >= 100]
        fig2 = px.scatter(dd, x="riesgo_medio", y="tasa_observada", size="contratos", hover_name="departamento",
                          color="region", labels={"riesgo_medio": "Riesgo medio estimado",
                                                  "tasa_observada": "Se desviaron de verdad", "region": "Región"})
        tope = max(dd.riesgo_medio.max(), dd.tasa_observada.max()) * 1.1 if len(dd) else 1
        fig2.add_shape(type="line", x0=0, y0=0, x1=tope, y1=tope, line=dict(dash="dot", color="grey"))
        fig2.update_layout(separators=",.", xaxis_tickformat=".0%", yaxis_tickformat=".0%", height=440)
        st.plotly_chart(fig2, use_container_width=True)
        st.caption("Cada burbuja es un departamento con al menos 100 contratos terminados. Cerca de la diagonal "
                   "punteada, lo estimado coincide con lo observado.")

elif pagina == "Entidades":
    st.title("Entidades con mayor riesgo medio")
    mc = st.slider("Mínimo de contratos de la entidad", 5, 200, 30)
    e = pd.DataFrame(get("/entidades", min_contratos=mc, limite=100))
    tabla(e, {"nombre_entidad": st.column_config.TextColumn("Entidad", width="large"), "nit_entidad": "NIT",
              "departamento": "Departamento", "contratos": "Contratos",
              "riesgo_medio": barra("Riesgo medio"), "tasa_observada": barra("Se desvió (terminados)"),
              "contratos_top10": "En el 10 % más riesgoso de su año"})
    if not e.empty:
        nit = st.selectbox("Ver detalle", e.nit_entidad, format_func=lambda n: e.set_index("nit_entidad").nombre_entidad[n])
        tabla(pd.DataFrame(get(f"/entidades/{nit}")["top_contratos"]), COLS_TABLA)

else:
    st.title("Metodología")
    st.markdown(f"""
**Pregunta.** Al firmar un contrato de obra, interventoría, consultoría, suministros o compraventa, ¿qué tan probable es
que termine con **adición en valor** o **prórroga**?

**Operación diaria.** Cada madrugada el sistema (1) trae de datos.gov.co los contratos que aún no tiene, firmados en
los últimos 120 días (así entran también los que se publican tarde), calcula sus variables con el mismo código del
entrenamiento y los puntúa; y (2) revisa qué contratos ya tuvieron adición en valor o prórroga, cuándo y de qué tamaño.
Cada contrato tiene entonces dos datos distintos: su **riesgo al firmar** (no cambia) y su **estado hoy**.

**Datos.** SECOP II: Contratos, Procesos y Adiciones, descargados completos a un data lake en S3 (raw → trusted →
refined) y procesados con PySpark en EMR Serverless. Corte del modelo: {m['fecha_corte']}.

**Sin fuga de información.** Solo variables conocidas al firmar (precio base del proceso, no el valor del contrato que se
actualiza con las adiciones); historial de entidad y proveedor con eventos estrictamente anteriores a la firma.

**Partición temporal.** Modelo de evaluación: entrena 2021-2022 ({num(m['filas']['entrenamiento'])} contratos),
ajusta con 2023 ({num(m['filas']['validacion'])}) y se evalúa una vez en 2024 ({num(m['filas']['prueba'])}). Modelo operativo
(el que puntúa): misma configuración, reentrenado con 2021-2023, calibrado con 2024 y validado con 2025-2026.

**Modelo.** LightGBM comparado con azar, dos reglas y regresión logística; probabilidades calibradas con regresión
isotónica; explicaciones con SHAP traducidas a lenguaje claro.

**Limitaciones y sesgos.** Es una alerta de priorización, no una acusación: muchas adiciones son legítimas. La etiqueta
mide desviaciones *registradas* en SECOP II: una entidad que registra con juicio parece más riesgosa que una que no
registra (sesgo de transparencia). La etiqueta no distingue tamaño (1 día de prórroga cuenta igual que una adición del
50 %); el tamaño se muestra aparte en el estado hoy. La exploración "¿qué pesa?" muestra asociaciones del modelo, no causas.
""")
