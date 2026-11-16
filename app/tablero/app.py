"""Tablero de Señal Temprana. Solo habla con la API (nunca con la base): separa presentación de datos."""
import os

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import requests
import streamlit as st

API = os.environ.get("API_URL", "http://api:8000")
st.set_page_config(page_title="Señal Temprana", page_icon="🚦", layout="wide")


@st.cache_data(ttl=600)
def get(ruta, **params):
    r = requests.get(f"{API}{ruta}", params={k: v for k, v in params.items() if v not in (None, "", "Todos")}, timeout=60)
    r.raise_for_status()
    return r.json()


def pct(x):
    return f"{100 * x:.1f} %"


NOMBRES_MODELO = {"Azar": "Azar (auditar sin criterio)", "Regla: historial de la entidad": "Regla: historial de la entidad",
                  "Regla: tipo de contrato": "Regla: tipo de contrato", "Regresión logística": "Regresión logística",
                  "LightGBM": "Modelo Señal Temprana (LightGBM)"}

st.sidebar.title("🚦 Señal Temprana")
st.sidebar.caption("Riesgo de adición en valor o prórroga, estimado **el día de la firma** · SECOP II")
pagina = st.sidebar.radio("Sección", ["Resumen", "Ranking de auditoría", "Territorio", "Ficha de contrato",
                                      "Entidades", "Metodología"])
m = get("/metricas")
modelos = {r["modelo"]: r for r in m["prueba_2024"]}
gbm, azar = modelos["LightGBM"], modelos["Azar"]

if pagina == "Resumen":
    st.title("¿Qué tan bien anticipa el modelo las desviaciones?")
    st.caption("Evaluado una sola vez sobre contratos firmados en **2024**, que el modelo nunca vio al entrenar (2021-2022).")
    c = st.columns(4)
    c[0].metric("Tasa base 2024", pct(gbm["tasa_base"]), help="Fracción de contratos que se desvió: lo que acierta el azar.")
    c[1].metric("Precisión en el 10 % más riesgoso", pct(gbm["precision_top10"]),
                delta=f"{gbm['lift_top10']:.1f}× el azar")
    c[2].metric("Precisión en el 5 % más riesgoso", pct(gbm["precision_top5"]), delta=f"{gbm['lift_top5']:.1f}× el azar")
    c[3].metric("Desviaciones capturadas auditando el 10 %", pct(gbm["recall_top10"]))
    st.markdown(f"**En palabras simples:** si un equipo de control solo puede revisar 1 de cada 10 contratos, "
                f"escogiéndolos con el modelo encuentra **{100*gbm['precision_top10']:.0f} desviados de cada 100 revisados**, "
                f"frente a **{100*azar['precision_top10']:.0f}** escogiéndolos al azar.")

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
                             title="Por tipo de contrato: tasa base vs precisión top 10 %", labels={"value": "", "tipo": ""}),
                      use_container_width=True)

elif pagina == "Ranking de auditoría":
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
                    "riesgo", "motivo_1", "motivo_2", "Resultado real"]]
        st.dataframe(vista, use_container_width=True, hide_index=True, column_config={
            "riesgo": st.column_config.ProgressColumn("Riesgo", format="%.2f", min_value=0, max_value=1),
            "precio_base": st.column_config.NumberColumn("Precio base", format="$ %,.0f")})
        hist = df[df.censurado == 0]
        if len(hist):
            st.caption(f"De estos {len(hist)} con desenlace conocido, {pct(hist.y.mean())} se desvió "
                       f"(tasa base del periodo: {pct(gbm['tasa_base'])}).")
        st.download_button("Descargar CSV", vista.to_csv(index=False).encode("utf-8"), "ranking_senal_temprana.csv")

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

elif pagina == "Ficha de contrato":
    st.title("Ficha de un contrato")
    sugerido = get("/ranking", limite=1)[0]["id_contrato"]
    idc = st.text_input("ID del contrato (SECOP II)", sugerido)
    try:
        r = get(f"/contratos/{idc}")
    except requests.HTTPError:
        st.error("No está en el alcance (obra, interventoría, consultoría, suministros o compraventa, firmado 2021-2024).")
        st.stop()
    c = r["contrato"]
    a = st.columns(4)
    a[0].metric("Riesgo estimado", pct(c["riesgo"]))
    a[1].metric("Percentil en su año", f"{100 * c['percentil_en_anio']:.0f}")
    a[2].metric("Precio base", f"$ {c['precio_base'] / 1e6:,.0f} M" if c["precio_base"] else "—")
    a[3].metric("Resultado real", "Vigente" if c["censurado"] else ("Desvió" if c["y"] else "No desvió"))
    st.write(f"**{c['nombre_entidad']}** · {c['tipo_de_contrato']} · {c['modalidad_de_contratacion']} · "
             f"{c['departamento']} · firmado {str(c['fecha_de_firma'])[:10]}")
    imp = {x["variable"]: x["nombre"] for x in get("/importancia")}
    s = pd.Series(r["contribuciones"]).rename(index=imp).sort_values(key=abs, ascending=False).head(10)[::-1]
    fig = go.Figure(go.Bar(x=s.values, y=s.index, orientation="h",
                           marker_color=["#c0392b" if v > 0 else "#2e86c1" for v in s.values]))
    fig.update_layout(title="Por qué: rojo sube el riesgo, azul lo baja (SHAP, log-odds)", height=420)
    st.plotly_chart(fig, use_container_width=True)
    st.caption("Esto explica la estimación del modelo, no prueba irregularidad: es una alerta para revisar.")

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

**Datos.** SECOP II (datos.gov.co): Contratos, Procesos y Adiciones, descargados completos a un data lake en S3
(raw → trusted → refined) y procesados con PySpark en EMR Serverless. Corte: {m['fecha_corte']}.

**Sin fuga de información.** Solo variables conocidas al firmar (precio base del proceso, no el valor del contrato
que se actualiza con las adiciones); historial de entidad y proveedor con eventos estrictamente anteriores a la firma.

**Partición temporal.** Entrena 2021-2022 ({m['filas']['entrenamiento']:,} contratos), ajusta con 2023
({m['filas']['validacion']:,}), evalúa una vez en 2024 ({m['filas']['prueba']:,}). Así se simula usar el pasado para
predecir el futuro.

**Censura.** Contratos cuyo fin pactado es posterior a corte − 90 días no tienen desenlace conocido: no se usan para
entrenar ni evaluar, pero sí se puntúan (aparecen como "vigentes").

**Modelo.** LightGBM comparado con azar, dos reglas y regresión logística; probabilidades calibradas con regresión
isotónica (Brier {m['brier_lightgbm']['sin_calibrar']:.4f} → {m['brier_lightgbm']['calibrado']:.4f}); explicaciones con SHAP.

**Limitaciones.** Es una alerta de priorización, no una acusación. La etiqueta mide desviaciones *registradas* en SECOP II.
""")
