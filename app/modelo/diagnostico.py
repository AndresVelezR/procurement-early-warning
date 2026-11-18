"""
Diagnóstico del modelo de evaluación: ¿le falta aprender (sesgo) o memoriza (varianza)? ¿dónde se equivoca más?
Corre en el servidor, en el contenedor "entrenamiento", DESPUÉS de entrenar.py (lee la configuración elegida de
/modelos/metricas.json). Misma partición: entrena 2021-2022, compara con 2023, prueba 2024.

  CURVA DE APRENDIZAJE  el mismo LightGBM entrenado con el 10, 25, 50, 75 y 100 % de 2021-2022. Si la PR-AUC de
                        2023 sigue subiendo al agregar datos, más historia ayudaría (sesgo); si la brecha con la de
                        entrenamiento es grande y no se cierra, memoriza (varianza).
  CURVA DE VALIDACIÓN   PR-AUC en entrenamiento y en 2023 según el número de árboles: muestra por qué se paró en
                        el número elegido (seguir agregando árboles mejora el entrenamiento pero no 2023).
  ERRORES POR SEGMENTO  en 2024 (prueba): tasa base, PR-AUC y precisión al revisar 1 de cada 10 DENTRO de cada
                        segmento (tamaño del contrato, historial de la entidad, régimen de contratación, tipo).
Salida: /modelos/diagnostico.json y s3://<bucket>/artifacts/modelos/fecha_corte=<f>/diagnostico.json
Uso (en el servidor): docker compose --profile entrenamiento run --rm entrenamiento python modelo/diagnostico.py
"""
import json
import os
import sys
from pathlib import Path

import boto3
import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from comun.caracteristicas import a_matriz, agregar_tasas_historicas, CATEGORICAS  # noqa: E402

BUCKET, FECHA = os.environ["BUCKET"], os.environ["FECHA_CORTE"]
SALIDA = Path(os.environ.get("DIR_MODELOS", "/modelos"))
SEMILLA = 42
FRACCIONES = (0.10, 0.25, 0.50, 0.75, 1.00)


def log(*a):
    print(*a, flush=True)


# ------------------------------------------------------------------ datos (idéntico a entrenar.py)
previas = json.loads((SALIDA / "metricas.json").read_text())
params = dict(previas["lightgbm_params"])
df = pd.read_parquet(os.environ.get("RUTA_REFINED", f"s3://{BUCKET}/refined/modelo/fecha_corte={FECHA}/"))
df["conjunto"] = df["conjunto"].astype(str)
df = df.sort_values("id_contrato", kind="stable").reset_index(drop=True)
df = df[df["censurado"] == 0].reset_index(drop=True)
ent, val, pru = (df[df.conjunto == c].reset_index(drop=True) for c in ("entrenamiento", "validacion", "prueba"))
p0 = float(ent["y"].mean())
ent, val, pru = (agregar_tasas_historicas(x, p0) for x in (ent, val, pru))
categorias = {c: sorted(ent[c].dropna().astype(str).unique().tolist()) for c in CATEGORICAS}
Xe, Xv, Xp = (a_matriz(x, categorias) for x in (ent, val, pru))
ye, yv, yp = (x["y"].values for x in (ent, val, pru))


def top10(y, s):
    k = max(1, int(round(0.10 * len(y))))
    return float(y[np.argsort(-s, kind="stable")[:k]].mean())


# ------------------------------------------------------------------ curva de aprendizaje
rng = np.random.default_rng(SEMILLA)
orden = rng.permutation(len(Xe))
aprendizaje = []
for f in FRACCIONES:
    idx = np.sort(orden[: int(round(f * len(Xe)))])
    m = lgb.LGBMClassifier(**params).fit(Xe.iloc[idx], ye[idx])
    fila = {"fraccion": f, "n": int(len(idx)),
            "pr_auc_entrenamiento": float(average_precision_score(ye[idx], m.predict_proba(Xe.iloc[idx])[:, 1])),
            "pr_auc_2023": float(average_precision_score(yv, m.predict_proba(Xv)[:, 1]))}
    aprendizaje.append(fila)
    log(f"aprendizaje {f:.0%}: n={fila['n']} entrenamiento={fila['pr_auc_entrenamiento']:.3f} 2023={fila['pr_auc_2023']:.3f}")

# ------------------------------------------------------------------ curva de validación (número de árboles)
TOPE = max(800, 2 * int(params["n_estimators"]))
m = lgb.LGBMClassifier(**{**params, "n_estimators": TOPE}).fit(
    Xe, ye, eval_set=[(Xe, ye), (Xv, yv)], eval_names=["entrenamiento", "2023"], eval_metric="average_precision")
ev = m.evals_result_
pasos = list(range(9, TOPE, 10))
validacion = {"arboles": [i + 1 for i in pasos],
              "pr_auc_entrenamiento": [float(ev["entrenamiento"]["average_precision"][i]) for i in pasos],
              "pr_auc_2023": [float(ev["2023"]["average_precision"][i]) for i in pasos],
              "arboles_elegidos": int(params["n_estimators"])}
mejor = int(np.argmax(ev["2023"]["average_precision"])) + 1
validacion["mejor_2023"] = mejor
log(f"validación: mejor PR-AUC 2023 con {mejor} árboles (elegidos {params['n_estimators']})")

# ------------------------------------------------------------------ errores por segmento (prueba 2024)
final = lgb.LGBMClassifier(**params).fit(Xe, ye)
s = final.predict_proba(Xp)[:, 1]
seg = pd.DataFrame({"y": yp, "s": s})
precio = np.expm1(pru["log_precio_base"]) if "log_precio_base" in pru else pd.Series(np.nan, index=pru.index)
seg["Tamaño del contrato"] = pd.cut(precio, [-np.inf, 20e6, 100e6, 500e6, np.inf],
                                    labels=["Menos de $ 20 millones", "$ 20 a 100 millones", "$ 100 a 500 millones",
                                            "Más de $ 500 millones"]).astype(str).replace("nan", "Sin precio base")
prev = pru["ent_contratos_previos"].fillna(0)
seg["Historial de la entidad"] = np.select([prev == 0, prev < 20], ["Sin contratos previos", "1 a 19 previos"],
                                           "20 o más previos")
seg["Régimen de contratación"] = np.where(
    pru["modalidad_de_contratacion"].astype(str).str.contains("régimen especial", case=False),
    "Régimen especial (sin Ley 80)", "Estatuto general (Ley 80)")
seg["Tipo de contrato"] = pru["tipo_de_contrato"].astype(str)
segmentos = []
for dim in ("Tamaño del contrato", "Historial de la entidad", "Régimen de contratación", "Tipo de contrato"):
    for valor, g in seg.groupby(dim):
        if len(g) < 200 or g.y.nunique() < 2:
            continue
        segmentos.append({"dimension": dim, "segmento": valor, "n": int(len(g)), "tasa_base": float(g.y.mean()),
                          "pr_auc": float(average_precision_score(g.y, g.s)), "precision_top10": top10(g.y.values, g.s.values)})
resultado = {"fecha_corte": FECHA, "particion": "entrena 2021-2022 · compara 2023 · prueba 2024",
             "aprendizaje": aprendizaje, "validacion": validacion, "segmentos_2024": segmentos}
(SALIDA / "diagnostico.json").write_text(json.dumps(resultado, ensure_ascii=False, indent=1))
if os.environ.get("SUBIR_S3", "1") == "1":
    boto3.client("s3").upload_file(str(SALIDA / "diagnostico.json"), BUCKET,
                                   f"artifacts/modelos/fecha_corte={FECHA}/diagnostico.json")
log("DIAGNÓSTICO LISTO")
