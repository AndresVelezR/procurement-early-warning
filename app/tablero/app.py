"""Tablero de Señal Temprana. Solo habla con la API (nunca con la base): separa presentación de datos."""
import math
import os

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import requests
import streamlit as st

API = os.environ.get("API_URL", "http://api:8000")
st.set_page_config(page_title="Señal Temprana", page_icon="🚦", layout="wide")


@st.cache_data(ttl=300)
def get(ruta, **params):
    r = requests.get(f"{API}{ruta}", params={k: v for k, v in params.items() if v not in (None, "", "Todos")}, timeout=90)
    r.raise_for_status()
    return r.json()


def post(ruta, cuerpo):
    r = requests.post(f"{API}{ruta}", json=cuerpo, timeout=90)
    r.raise_for_status()
    return r.json()


def pct(x):
    return "—" if x is None else f"{100 * x:.0f} %"


def nivel(r):
    if r is None:
        return "—"
    return "🔴 Alto" if r >= 0.5 else "🟠 Medio" if r >= 0.3 else "🟢 Bajo"


def millones(x):
    return "—" if x is None or (isinstance(x, float) and math.isnan(x)) else f"$ {x / 1e6:,.0f} M"


NOMBRES_MODELO = {"Azar": "Azar (auditar sin criterio)", "LightGBM": "Modelo Señal Temprana (LightGBM)"}
COLS_TABLA = {"riesgo": st.column_config.ProgressColumn("Riesgo", format="%.2f", min_value=0, max_value=1),
              "precio_base": st.column_config.NumberColumn("Precio base", format="$ %,.0f"),
              "fecha_de_firma": st.column_config.DatetimeColumn("Firma", format="YYYY-MM-DD"),
              "motivo_1": st.column_config.TextColumn("Motivo principal", width="large"),
              "nombre_entidad": "Entidad", "tipo_de_contrato": "Tipo", "departamento": "Departamento",
              "id_contrato": "ID contrato"}

st.sidebar.title("🚦 Señal Temprana")
st.sidebar.caption("Riesgo de adición en valor o prórroga, estimado **el día de la firma** · SECOP II")
pagina = st.sidebar.radio("Sección", ["Bandeja de hoy", "Consultar un contrato", "Desempeño del modelo",
                                      "Ranking histórico", "Ficha de contrato", "Territorio", "Entidades", "Metodología"])
fr = get("/frescura")
ua = fr.get("ultima_actualizacion") or {}
st.sidebar.divider()
st.sidebar.markdown(f"**Datos al día:** última firma cargada **{str(fr.get('ultima_firma'))[:10]}**  \n"
                    f"Actualizado: {str(ua.get('ejecutada', ''))[:16].replace('T', ' ')} ({ua.get('tipo', '—')})  \n"
                    f"Contratos vigentes vigilados: **{fr.get('contratos_vigentes', 0):,}**  \n"
                    f"Modelo: corte {fr.get('fecha_corte_modelo')}")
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
    a[3].metric("Precio base", millones(f.get("precio_base")))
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
        real = d["adiciones_en_valor"] > 0 or (d.get("dias_adicionados") or 0) > 0
        st.info(f"**Lo que pasó después (SECOP hoy):** {d['adiciones_en_valor']} adición(es) en valor, "
                f"{int(d.get('dias_adicionados') or 0)} días de prórroga · estado: {d.get('estado_contrato')}. "
                + ("➡️ **Sí se desvió.**" if real else "➡️ No registra desviación."))
    with st.expander("🎛️ Simular: ¿qué pasaría si…?", expanded=False):
        v = r["variables"]
        s1, s2, s3 = st.columns(3)
        dur = s1.number_input("Plazo pactado (días)", 1, 7300, int(v.get("duracion_pactada_dias") or 180), key=f"d{clave}")
        ofe = s2.number_input("Número de oferentes", 1, 50, int(v.get("proveedores_unicos_con") or 1), key=f"o{clave}")
        pb = s3.number_input("Precio base (millones)", 1.0, 1e7,
                             float(math.expm1(v["log_precio_base"]) / 1e6) if v.get("log_precio_base") else 100.0, key=f"p{clave}")
        if st.button("Recalcular", key=f"b{clave}"):
            sim = post("/simular", {"variables": v, "cambios": {"duracion_pactada_dias": dur, "proveedores_unicos_con": ofe,
                                                                 "log_precio_base": math.log1p(pb * 1e6)}})
            st.metric("Riesgo simulado", pct(sim["riesgo_simulado"]), delta=f"{100 * sim['cambio']:+.0f} puntos",
                      delta_color="inverse")
            st.caption(sim["advertencia"])


# ====================================================================== páginas
if pagina == "Bandeja de hoy":
    st.title("Bandeja de hoy: contratos recién firmados")
    st.caption("Se actualiza sola cada madrugada con lo que publica SECOP II. Ordenada de mayor a menor riesgo: "
               "empiece a revisar por arriba.")
    c = st.columns([1, 1, 1, 2])
    dias = c[0].selectbox("Firmados en los últimos", [1, 3, 7, 15, 30], index=2, format_func=lambda d: f"{d} días")
    f = get("/filtros")
    tipo = c[1].selectbox("Tipo", ["Todos"] + f["tipo_de_contrato"])
    dep = c[2].selectbox("Departamento", ["Todos"] + f["departamento"])
    b = get("/bandeja", dias=dias, tipo=tipo, departamento=dep, limite=1000)
    rs = b["resumen"]
    k = st.columns(3)
    k[0].metric("Contratos firmados", f"{rs['firmados']:,}")
    k[1].metric("Riesgo alto (≥ 50 %)", f"{rs['riesgo_alto']:,}")
    k[2].metric("Tasa normal de desviación", pct(gbm["tasa_base"]))
    st.caption(f"Ventana: firmados del {str(rs['desde'])[:10]} al {str(rs['hasta'])[:10]}.")
    df = pd.DataFrame(b["contratos"])
    if df.empty:
        st.info("No hay contratos en esa ventana con esos filtros.")
    else:
        df["Nivel"] = df["riesgo"].map(nivel)
        vista = df[["id_contrato", "Nivel", "riesgo", "nombre_entidad", "tipo_de_contrato", "departamento",
                    "fecha_de_firma", "precio_base", "motivo_1"]]
        st.dataframe(vista, use_container_width=True, hide_index=True, column_config=COLS_TABLA, height=520)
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
                               f"{pct(eb['riesgo'])} calculado con el historial exacto a su fecha de firma.")

elif pagina == "Desempeño del modelo":
    st.title("¿Qué tan bien anticipa el modelo las desviaciones?")
    st.caption("Evaluado una sola vez sobre contratos firmados en **2024**, que el modelo nunca vio al entrenar (2021-2022).")
    c = st.columns(4)
    c[0].metric("Tasa base 2024", pct(gbm["tasa_base"]), help="Lo que acierta el azar.")
    c[1].metric("Precisión en el 10 % más riesgoso", pct(gbm["precision_top10"]), delta=f"{gbm['lift_top10']:.1f}× el azar")
    c[2].metric("Precisión en el 5 % más riesgoso", pct(gbm["precision_top5"]), delta=f"{gbm['lift_top5']:.1f}× el azar")
    c[3].metric("Desviaciones capturadas auditando el 10 %", pct(gbm["recall_top10"]))
    st.markdown(f"**En palabras simples:** si un equipo de control solo puede revisar 1 de cada 10 contratos, "
                f"escogiéndolos con el modelo encuentra **{100*gbm['precision_top10']:.0f} desviados de cada 100 revisados**, "
                f"frente a **{100*azar['precision_top10']:.0f}** escogiéndolos al azar.")
    mon = m.get("monitoreo")
    if mon:
        mg = {r["modelo"]: r for r in mon["tabla"]}
        g, a_ = mg["LightGBM"], mg["Azar"]
        st.subheader(f"Monitoreo: contratos de {'-'.join(map(str, mon['anios']))} que ya terminaron")
        st.caption("Contratos más nuevos que 2024, que el modelo tampoco vio. Así se verifica que sigue sirviendo.")
        k = st.columns(4)
        k[0].metric("Contratos ya terminados", f"{mon['n']:,}")
        k[1].metric("Tasa base", pct(g["tasa_base"]), delta=f"{100 * (g['tasa_base'] - gbm['tasa_base']):+.0f} pts vs 2024",
                    delta_color="off")
        k[2].metric("Precisión top 10 %", pct(g["precision_top10"]), delta=f"{g['lift_top10']:.1f}× el azar")
        k[3].metric("PR-AUC", f"{g['pr_auc']:.3f}", delta=f"azar {a_['pr_auc']:.3f}", delta_color="off")
        st.dataframe(pd.DataFrame(mon["tabla"]).set_index("modelo")[["pr_auc", "roc_auc", "precision_top10", "lift_top10"]]
                     .style.format("{:.3f}"), use_container_width=True)
    ck = m["curva_k"]
    fig = go.Figure()
    for n in ck:
        if n != "fracciones":
            fig.add_scatter(x=[100 * f for f in ck["fracciones"]], y=[100 * v for v in ck[n]], name=NOMBRES_MODELO.get(n, n),
                            line=dict(width=4 if n == "LightGBM" else 2, dash="dot" if n == "Azar" else None))
    fig.update_layout(title="Precisión según el % de contratos que se audita (2024)", xaxis_title="% auditado (los de mayor riesgo)",
                      yaxis_title="% que efectivamente se desvió", height=420, legend=dict(orientation="h", y=-0.25))
    st.plotly_chart(fig, use_container_width=True)
    t = pd.DataFrame(m["prueba_2024"]).set_index("modelo").rename(index=NOMBRES_MODELO)
    t = t[["pr_auc", "roc_auc", "precision_top5", "precision_top10", "recall_top10", "lift_top10"]]
    t.columns = ["PR-AUC", "ROC-AUC", "Precisión top 5 %", "Precisión top 10 %", "Recall top 10 %", "Lift top 10 %"]
    st.subheader("Comparación contra líneas base (prueba 2024)")
    st.dataframe(t.style.format("{:.3f}"), use_container_width=True)
    col1, col2 = st.columns(2)
    imp = pd.DataFrame(get("/importancia")).head(12)
    col1.plotly_chart(px.bar(imp[::-1], x="importancia_shap", y="nombre", orientation="h",
                             title="Qué pesa más en el riesgo (SHAP medio)", labels={"importancia_shap": "", "nombre": ""}),
                      use_container_width=True)
    pt = pd.DataFrame(m["por_tipo_lightgbm"])
    col2.plotly_chart(px.bar(pt, x="tipo", y=["tasa_base", "precision_top10"], barmode="group",
                             title="Por tipo: tasa base vs precisión top 10 %", labels={"value": "", "tipo": ""}),
                      use_container_width=True)

elif pagina == "Ranking histórico":
    st.title("Ranking de contratos para priorizar auditoría")
    f = get("/filtros")
    c = st.columns(4)
    anio = c[0].selectbox("Año de firma", ["Todos"] + f["anio_firma"], index=len(f["anio_firma"]))
    tipo = c[1].selectbox("Tipo", ["Todos"] + f["tipo_de_contrato"])
    dep = c[2].selectbox("Departamento", ["Todos"] + f["departamento"])
    n = c[3].number_input("Cuántos", 10, 5000, 200, step=50)
    vig = st.checkbox("Solo contratos vigentes (aún sin desenlace conocido)")
    df = pd.DataFrame(get("/ranking", anio=anio, tipo=tipo, departamento=dep, limite=n, solo_vigentes=vig))
    if df.empty:
        st.info("Sin contratos con esos filtros.")
    else:
        df["Resultado real"] = df.apply(lambda r: "Vigente" if r.censurado else ("Se desvió" if r.y else "No se desvió"), axis=1)
        vista = df[["id_contrato", "nombre_entidad", "tipo_de_contrato", "departamento", "anio_firma", "precio_base",
                    "riesgo", "motivo_1", "Resultado real"]]
        st.dataframe(vista, use_container_width=True, hide_index=True, column_config=COLS_TABLA)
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
    a[2].metric("Precio base", millones(c["precio_base"]))
    a[3].metric("Resultado real", "Vigente" if c["censurado"] else ("Desvió" if c["y"] else "No desvió"))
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
    st.title("Riesgo por departamento")
    d = pd.DataFrame(get("/departamentos"))
    d = d[d.contratos >= 100]
    fig = px.scatter(d, x="riesgo_medio", y="tasa_observada", size="contratos", hover_name="departamento",
                     labels={"riesgo_medio": "Riesgo medio estimado", "tasa_observada": "Tasa observada de desviación"},
                     title="Cada burbuja es un departamento (tamaño = número de contratos)")
    fig.add_shape(type="line", x0=0, y0=0, x1=1, y1=1, line=dict(dash="dot", color="grey"))
    fig.update_xaxes(range=[0, d.riesgo_medio.max() * 1.1]); fig.update_yaxes(range=[0, d.tasa_observada.max() * 1.1])
    st.plotly_chart(fig, use_container_width=True)
    st.caption("Sobre la diagonal punteada: lo estimado coincide con lo observado (señal de buena calibración).")
    st.dataframe(d, use_container_width=True, hide_index=True)

elif pagina == "Entidades":
    st.title("Entidades con mayor riesgo medio")
    mc = st.slider("Mínimo de contratos de la entidad", 5, 200, 30)
    e = pd.DataFrame(get("/entidades", min_contratos=mc, limite=100))
    st.dataframe(e, use_container_width=True, hide_index=True, column_config={
        "riesgo_medio": st.column_config.ProgressColumn("Riesgo medio", format="%.2f", min_value=0, max_value=1),
        "tasa_observada": st.column_config.NumberColumn("Tasa observada", format="%.2f")})
    if not e.empty:
        nit = st.selectbox("Ver detalle", e.nit_entidad, format_func=lambda n: e.set_index("nit_entidad").nombre_entidad[n])
        st.dataframe(pd.DataFrame(get(f"/entidades/{nit}")["top_contratos"]), use_container_width=True, hide_index=True)

else:
    st.title("Metodología")
    st.markdown(f"""
**Pregunta.** Al firmar un contrato de obra, interventoría, consultoría, suministros o compraventa, ¿qué tan probable es
que termine con **adición en valor** o **prórroga**?

**Operación diaria.** Cada madrugada el sistema trae de datos.gov.co los contratos firmados el día anterior, calcula sus
variables con el mismo código del entrenamiento y los puntúa (Bandeja de hoy). Cualquier contrato puede consultarse en vivo.

**Datos.** SECOP II: Contratos, Procesos y Adiciones, descargados completos a un data lake en S3 (raw → trusted →
refined) y procesados con PySpark en EMR Serverless. Corte del modelo: {m['fecha_corte']}.

**Sin fuga de información.** Solo variables conocidas al firmar (precio base del proceso, no el valor del contrato que se
actualiza con las adiciones); historial de entidad y proveedor con eventos estrictamente anteriores a la firma.

**Partición temporal.** Entrena 2021-2022 ({m['filas']['entrenamiento']:,} contratos), ajusta con 2023
({m['filas']['validacion']:,}), evalúa una vez en 2024 ({m['filas']['prueba']:,}) y se monitorea con 2025-2026.

**Modelo.** LightGBM comparado con azar, dos reglas y regresión logística; probabilidades calibradas con regresión
isotónica; explicaciones con SHAP traducidas a lenguaje claro.

**Limitaciones.** Es una alerta de priorización, no una acusación. La etiqueta mide desviaciones *registradas* en SECOP II.
El simulador muestra lo que el modelo aprendió de los datos (asociación), no una relación causal.
""")
