"""
Impacto para quien decide y casos aplicados. Corre en el servidor, en el contenedor "entrenamiento", DESPUÉS de
entrenar.py y cargar_db.py (usa el MODELO DE EVALUACIÓN, entrenado con 2021-2022, que nunca vio 2024 ni 2025-2026).

1. IMPACTO (prueba 2024 y monitoreo 2025-2026 ya terminados): con capacidad para revisar k contratos, ¿cuánto se
   encuentra con el modelo frente a la situación SIN modelo (azar) y frente a la mejor regla simple (tipo de contrato)?
     desviados encontrados · pesos adicionados capturados · días de prórroga capturados · revisiones por hallazgo ·
     horas de auditoría para encontrar lo mismo (SUPUESTO explícito, no medido: HORAS_POR_REVISION).
   Pesos adicionados = valor del contrato hoy en SECOP - valor inicial (precio base × (1 - descuento)), solo en
   contratos con adición en valor y un % plausible (0 a 500 %), la misma regla de la vista v_contratos.
2. UMBRAL: qué implica cada corte de probabilidad (cuántos contratos marca, precisión, cobertura) y dónde quedan los
   niveles Alto (≥ 50 %) y Medio (30-50 %) del tablero.
3. CASOS: cuatro contratos reales de 2024 elegidos con reglas fijas (no a mano): el acierto de mayor riesgo, la falsa
   alarma de mayor riesgo, el desviado con más pesos adicionados que el modelo dejó abajo, y el de mayor riesgo de una
   entidad sin contratos previos. Con su riesgo, lo que pasó y qué variables subieron o bajaron el riesgo (SHAP).
Salida: /modelos/impacto.json y s3://<bucket>/artifacts/modelos/fecha_corte=<f>/impacto.json
Uso (en el servidor): docker compose --profile entrenamiento run --rm entrenamiento python modelo/impacto.py
"""
import json
import os
import sys
from pathlib import Path

import boto3
import joblib
import numpy as np
import pandas as pd
from sqlalchemy import create_engine, text

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from comun.caracteristicas import NOMBRES_LEGIBLES, VARIABLES, a_matriz, agregar_tasas_historicas  # noqa: E402
from comun.explicaciones import motivos  # noqa: E402

BUCKET, FECHA = os.environ["BUCKET"], os.environ["FECHA_CORTE"]
SALIDA = Path(os.environ.get("DIR_MODELOS", "/modelos"))
HORAS_POR_REVISION = 8          # SUPUESTO: un día-auditor por revisión preventiva documental (se declara, no se mide)
CAPACIDADES = (0.01, 0.02, 0.05, 0.10, 0.20, 0.30)
UMBRALES = (0.2, 0.3, 0.4, 0.5, 0.6, 0.7)


def log(*a):
    print(*a, flush=True)


ev = joblib.load(SALIDA / "modelo_evaluacion.joblib")
modelo, calibrador, categorias, p0 = ev["modelo"], ev["calibrador"], ev["categorias"], ev["p0"]
df = pd.read_parquet(os.environ.get("RUTA_REFINED", f"s3://{BUCKET}/refined/modelo/fecha_corte={FECHA}/"))
df["conjunto"] = df["conjunto"].astype(str)
df = df.sort_values("id_contrato", kind="stable").reset_index(drop=True)
df = df[df["censurado"] == 0].reset_index(drop=True)
ent = df[df.conjunto == "entrenamiento"]
tasa_tipo = ent.groupby("tipo_de_contrato")["y"].mean()     # la mejor regla simple, aprendida solo con 2021-2022

eng = create_engine(os.environ["DATABASE_URL"])
with eng.connect() as cx:
    obs = pd.read_sql(text("SELECT id_contrato, n_adiciones_valor, valor_actual, dias_adicionados "
                           "FROM desviaciones_observadas"), cx)


def preparar(d):
    d = agregar_tasas_historicas(d.reset_index(drop=True), p0)
    X = a_matriz(d, categorias)
    d["s"] = modelo.predict_proba(X)[:, 1]
    d["riesgo"] = calibrador.predict(d["s"])
    d["regla"] = d["tipo_de_contrato"].map(tasa_tipo).fillna(p0)
    d = d.merge(obs, on="id_contrato", how="left")
    vi = np.expm1(d["log_precio_base"]) * (1 - d["descuento_adjudicacion"].fillna(0))
    pct = d["valor_actual"] / vi.where(vi > 0) - 1
    medible = (d["n_adiciones_valor"].fillna(0) > 0) & pct.between(0, 5)
    d["valor_inicial"] = vi.where(vi > 0)
    d["pesos_adicionados"] = np.where(medible, d["valor_actual"] - vi, 0.0)
    d["pct_valor"] = np.where(medible, pct, np.nan)
    d["dias_prorroga"] = d["dias_adicionados"].fillna(0).clip(lower=0)
    return d, X


def capturado(d, orden, k):
    top = d.iloc[orden[:k]]
    return {"desviados": int(top["y"].sum()), "pesos": float(top["pesos_adicionados"].sum()),
            "dias": float(top["dias_prorroga"].sum())}


def impacto(d, nombre):
    n, tot = len(d), {"desviados": int(d["y"].sum()), "pesos": float(d["pesos_adicionados"].sum()),
                      "dias": float(d["dias_prorroga"].sum())}
    o_mod = np.argsort(-d["s"].values, kind="stable")
    o_reg = np.argsort(-d["regla"].values, kind="stable")
    filas = []
    for f in CAPACIDADES:
        k = max(1, int(round(f * n)))
        m, r = capturado(d, o_mod, k), capturado(d, o_reg, k)
        azar = {x: tot[x] * k / n for x in tot}                 # valor esperado de escoger k al azar
        # Revisiones al azar para encontrar lo mismo que el modelo: desviados / tasa base.
        rev_azar_equiv = m["desviados"] / (tot["desviados"] / n)
        filas.append({
            "capacidad": f, "revisiones": k,
            "modelo": m, "regla_tipo": r, "azar": azar,
            "cobertura_modelo": {x: (m[x] / tot[x] if tot[x] else None) for x in tot},
            "revisiones_por_hallazgo": {"modelo": k / max(m["desviados"], 1), "azar": n / tot["desviados"],
                                        "regla_tipo": k / max(r["desviados"], 1)},
            "revisiones_azar_para_igualar": rev_azar_equiv,
            "horas_ahorradas": (rev_azar_equiv - k) * HORAS_POR_REVISION,
        })
    log(f"{nombre}: n={n} desviados={tot['desviados']} pesos adicionados={tot['pesos']/1e9:,.0f} mil millones")
    for x in filas:
        log(f"  revisa {x['capacidad']:.0%} ({x['revisiones']}): modelo {x['modelo']['desviados']} desviados "
            f"({x['cobertura_modelo']['desviados']:.0%}), {x['cobertura_modelo']['pesos']:.0%} de los pesos, "
            f"{x['cobertura_modelo']['dias']:.0%} de los días | azar {x['azar']['desviados']:.0f} | "
            f"regla {x['regla_tipo']['desviados']}")
    return {"n": n, "totales": tot, "pesos_medibles": int((d["pesos_adicionados"] > 0).sum()),
            "con_adicion": int((d["n_adiciones_valor"].fillna(0) > 0).sum()), "capacidades": filas}


def umbrales(d):
    filas = []
    for t in UMBRALES:
        m = d["riesgo"] >= t
        filas.append({"umbral": t, "marcados": int(m.sum()), "pct_marcados": float(m.mean()),
                      "precision": float(d.loc[m, "y"].mean()) if m.any() else None,
                      "cobertura": float(d.loc[m, "y"].sum() / d["y"].sum())})
    niveles = []
    for nombre, a, b in (("Alto", 0.5, 1.01), ("Medio", 0.3, 0.5), ("Bajo", -1, 0.3)):
        m = (d["riesgo"] >= a) & (d["riesgo"] < b)
        niveles.append({"nivel": nombre, "contratos": int(m.sum()), "pct": float(m.mean()),
                        "tasa_observada": float(d.loc[m, "y"].mean()) if m.any() else None,
                        "pct_desviados": float(d.loc[m, "y"].sum() / d["y"].sum())})
    return {"cortes": filas, "niveles": niveles}


pru, Xp = preparar(df[df.conjunto == "prueba"])
mon, _ = preparar(df[df.conjunto == "monitoreo"])
resultado = {"fecha_corte": FECHA, "modelo": "evaluación (entrena 2021-2022, nunca vio 2024 ni 2025-2026)",
             "supuestos": {"horas_por_revision": HORAS_POR_REVISION,
                           "pesos_adicionados": "valor hoy en SECOP - (precio base × (1 - descuento)); solo adiciones "
                                                "con % plausible (0 a 500 %)",
                           "azar": "valor esperado de escoger los mismos k contratos al azar (situación sin modelo)",
                           "regla": "ordenar por la tasa de desviación del tipo de contrato en 2021-2022"},
             "prueba_2024": impacto(pru, "PRUEBA 2024"), "monitoreo_2025_2026": impacto(mon, "MONITOREO 2025-2026"),
             "umbrales_2024": umbrales(pru)}
for x in resultado["umbrales_2024"]["niveles"]:
    log(f"  nivel {x['nivel']}: {x['contratos']} ({x['pct']:.1%}) tasa {x['tasa_observada']:.1%} "
        f"concentra {x['pct_desviados']:.0%} de los desviados")

# ------------------------------------------------------------------ casos aplicados (reglas fijas, 2024)
sv = modelo.predict(Xp, pred_contrib=True)        # SHAP exacto de árboles; última columna = valor esperado
pru["percentil"] = pru["s"].rank(pct=True)
pru["ent_prev"] = pru["ent_contratos_previos"].fillna(0)
reglas = {
    "acierto": ("El de mayor riesgo que sí se desvió", pru[pru.y == 1].sort_values("s", ascending=False)),
    "falsa_alarma": ("El de mayor riesgo que NO se desvió", pru[pru.y == 0].sort_values("s", ascending=False)),
    "no_detectado": ("El desviado con más pesos adicionados que quedó en la mitad de menor riesgo",
                     pru[(pru.y == 1) & (pru.percentil < 0.5)].sort_values("pesos_adicionados", ascending=False)),
    "entidad_nueva": ("El de mayor riesgo de una entidad sin contratos previos", pru[pru.ent_prev == 0].sort_values("s", ascending=False)),
}
casos = []
for clave, (regla, cand) in reglas.items():
    if cand.empty:
        continue
    i = cand.index[0]
    fila = pru.loc[i]
    vals = pru.loc[i, VARIABLES + ["prov_contratos_previos", "prov_desviaciones_previas",
                                    "ent_contratos_previos", "ent_desviaciones_previas"]].astype(object)
    vals = vals.where(vals.notna(), None).to_dict()
    contrib = sv[i, :-1]
    orden = np.argsort(-np.abs(contrib))[:8]
    casos.append({
        "caso": clave, "regla": regla, "id_contrato": fila["id_contrato"], "entidad": fila["nombre_entidad"],
        "tipo": fila["tipo_de_contrato"], "modalidad": fila["modalidad_de_contratacion"],
        "departamento": fila["departamento"], "fecha_de_firma": str(fila["fecha_de_firma"])[:10],
        "valor_inicial": None if pd.isna(fila["valor_inicial"]) else float(fila["valor_inicial"]),
        "duracion_pactada_dias": None if pd.isna(fila["duracion_pactada_dias"]) else float(fila["duracion_pactada_dias"]),
        "riesgo": float(fila["riesgo"]), "percentil": float(fila["percentil"]), "y": int(fila["y"]),
        "y_adicion": int(fila["y_adicion"]), "y_prorroga": int(fila["y_prorroga"]),
        "pct_valor": None if pd.isna(fila["pct_valor"]) else float(fila["pct_valor"]),
        "pesos_adicionados": float(fila["pesos_adicionados"]), "dias_prorroga": float(fila["dias_prorroga"]),
        "ent_contratos_previos": float(fila["ent_prev"]),
        "suben": motivos(contrib, VARIABLES, vals, p0, 3, 1), "bajan": motivos(contrib, VARIABLES, vals, p0, 3, -1),
        "shap": [{"variable": NOMBRES_LEGIBLES.get(VARIABLES[j], VARIABLES[j]), "aporte": float(contrib[j])} for j in orden],
    })
    log(f"CASO {clave}: {fila['id_contrato']} riesgo={fila['riesgo']:.2f} y={fila['y']} "
        f"suben={casos[-1]['suben']} bajan={casos[-1]['bajan']}")
resultado["casos_2024"] = casos

(SALIDA / "impacto.json").write_text(json.dumps(resultado, ensure_ascii=False, indent=1, default=float))
if os.environ.get("SUBIR_S3", "1") == "1":
    boto3.client("s3").upload_file(str(SALIDA / "impacto.json"), BUCKET,
                                   f"artifacts/modelos/fecha_corte={FECHA}/impacto.json")
log("IMPACTO LISTO")
