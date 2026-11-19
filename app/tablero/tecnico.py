"""Páginas de evaluación del modelo (vista técnica, oculta para el auditor: se abre con el engranaje).
Sustentan el trabajo ante quien evalúa el modelo; el auditor no las necesita para decidir."""
import math

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from base import *  # noqa: F401,F403
from base import get, get_opcional, metricas


def _contexto():
    """Variables que usaban las páginas técnicas cuando vivían en un solo archivo."""
    global m, modelos, gbm, azar, vo, im, f_
    m = metricas()
    modelos = {r["modelo"]: r for r in m["prueba_2024"]}
    gbm, azar = modelos["LightGBM"], modelos["Azar"]
    vo = (m.get("operativo") or {}).get("validacion") or {}
    im = get_opcional("/impacto")
    f_ = get("/filtros")


def entrenamiento():
    _contexto()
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
        st.dataframe(t.style.format(precision=3, decimal=",", thousands="."), width="stretch")
        st.caption("PR-AUC: precisión promedio en todos los cortes (al azar = tasa base). ROC-AUC: probabilidad de que un "
                   "desviado quede por encima de uno no desviado (al azar = 0,5).")


def en_uso():
    _contexto()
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


def impacto():
    _contexto()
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
    st.dataframe(tb, hide_index=True, width="stretch",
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


def casos():
    _contexto()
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


def costo_beneficio():
    _contexto()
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
    st.dataframe(pd.DataFrame(filas, columns=["", "Regresión logística", "LightGBM"]), width="stretch",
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


def datos_arquitectura():
    _contexto()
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
    }""", width="stretch")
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
            st.dataframe(co_v, hide_index=True, width="stretch")
            como_se_calcula("Cada fila es una corrida de la máquina de estados (verificar ingesta → trusted → refined → "
                            "catálogo) sobre los mismos 23,2 millones de filas, cambiando solo el número de ejecutores de "
                            "Spark. Costo con el precio de lista de EMR Serverless en us-east-2 (vCPU-hora y GB-hora).")
        cat_ = pd.DataFrame(lg_.get("catalogo") or [])
        if not cat_.empty:
            with st.expander("Tablas del catálogo (Glue Data Catalog)"):
                st.dataframe(cat_, hide_index=True, width="stretch")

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
    ], columns=["Fuente", "Identificador", "Qué aporta", "Actualización"]), width="stretch", hide_index=True)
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
    ], columns=["Tipo", "Tope", "Norma", "Nota"]), width="stretch", hide_index=True)
    st.subheader("Limitaciones")
    st.markdown("""
    - Es una alerta para priorizar, no una acusación: muchas adiciones y prórrogas son legítimas.
    - Solo se ve lo que las entidades registran en SECOP II: una entidad que no registra parece sana (sesgo de transparencia).
    - El valor inicial se reconstruye (precio base menos descuento): SECOP II no lo publica aparte.
    - El tope en salarios mínimos usa el año de la primera adición: si hubo adiciones en años posteriores, el % real es igual o menor.
    - «Probar otro escenario» y el por qué del riesgo muestran asociaciones del modelo, no causas.
    """)


def evidencia():
    """El problema con datos: cuántos contratos terminan con adición o prórroga y cuánto cuesta (para la sustentación;
    la comparación modelo frente a azar está en «Entrenamiento y prueba»)."""
    _contexto()
    st.title("Evidencia del problema")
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
                                f"en {int(ult['anio'])}, {pct(ult['tasa'])}", height=340, showlegend=False,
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
        b.metric("Pesos adicionados (contratos de 2024)", f"$ {num(t24['pesos'] / 1e9)} mil M", border=True,
                 help="Suma de lo que creció el valor de los contratos de 2024 con adición en valor medible (valor hoy en "
                      "SECOP II menos el valor inicial). M = millones de pesos.")
        b.metric("Días de prórroga (contratos de 2024)", num(t24["dias"]), border=True,
                 help="Suma de los días agregados al plazo por prórrogas en los contratos de 2024 ya terminados.")
        b.metric("Contratos desviados (2024)", num(t24["desviados"]), border=True,
                 help="Contratos de 2024 ya terminados con al menos una adición en valor o una prórroga.")
    como_se_calcula("Contratos de obra, interventoría, consultoría, suministros y compraventa de SECOP II ya terminados "
                    "(fin pactado al menos 90 días antes del corte). La subida de 2025 no es un efecto de mezcla: con "
                    "la misma regla un año antes, todos los plazos suben, sobre todo por prórrogas (página «El modelo "
                    "en uso»).")


def territorio():
    """Análisis que sustenta el plan de auditoría (salen de la vista del auditor para que no se sature): cuándo
    aparecen las desviaciones, qué combinaciones de tipo y modalidad se desvían más y qué entidades se salen de lo
    esperable para su tamaño. Todo a nivel nacional."""
    from auditor import _embudo, _patrones, _senal, _ventana
    st.title("Territorio y entidades")
    terr = pd.DataFrame(get("/territorio"))
    p0 = float((terr["tasa_observada"].fillna(0) * terr["terminados"].fillna(0)).sum() / terr["terminados"].fillna(0).sum())
    _ventana({})
    a, b = st.columns([1, 1.1], gap="large")
    with a:
        _patrones({"desde": None, "hasta": None}, None, None, p0)
    with b:
        e = pd.DataFrame(get("/entidades", limite=1000, min_contratos=10))
        e = e[e["terminados"] >= 5].copy()
        e["senal"] = [_senal(r, n, p0) for r, n in zip(e["tasa_observada"], e["terminados"])]
        _embudo(e, p0, None)
