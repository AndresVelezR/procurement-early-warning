"""
Experimento: ¿cuánto suavizar la tasa histórica de entidades y proveedores? Corre en el servidor, en el contenedor
"entrenamiento", DESPUÉS de entrenar.py (usa la configuración de LightGBM que ganó la búsqueda en metricas.json).

Por qué existe: el EDA (spark/eda.py, H10) mostró dos cosas que tiran en sentidos opuestos:
  - la tasa cruda de una entidad con pocos contratos es mucho más ruidosa (argumento para suavizar), pero
  - como variable SOLA, la tasa cruda (m = 0) ordena un poco mejor que la suavizada con m = 20.
La pregunta que importa es otra: dentro del MODELO (que además ve cuántos contratos previos tiene cada actor),
¿qué m da mejor PR-AUC? Se responde igual que el resto de decisiones: entrena con 2021-2022 y mide en 2023
(validación). 2024 NO se usa: sigue reservado como prueba.

m = 0 es la tasa cruda (sin historia queda vacía: LightGBM la trata como "sin dato").
Salida: /modelos/experimento_suavizado.json y s3://<bucket>/artifacts/modelos/fecha_corte=<f>/experimento_suavizado.json
Uso (en el servidor): docker compose --profile entrenamiento run --rm entrenamiento python modelo/experimento_suavizado.py
"""
import json
import os
import sys
import time
from pathlib import Path

import boto3
import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from comun.caracteristicas import CATEGORICAS, a_matriz, agregar_tasas_historicas  # noqa: E402

BUCKET, FECHA = os.environ["BUCKET"], os.environ["FECHA_CORTE"]
SALIDA = Path(os.environ.get("DIR_MODELOS", "/modelos"))
VALORES_M = (0, 5, 20, 50, 100)


def log(*a):
    print(*a, flush=True)


# ------------------------------------------------------------------ datos (idéntico a entrenar.py)
previas = json.loads((SALIDA / "metricas.json").read_text())
df = pd.read_parquet(os.environ.get("RUTA_REFINED", f"s3://{BUCKET}/refined/modelo/fecha_corte={FECHA}/"))
df["conjunto"] = df["conjunto"].astype(str)
df = df.sort_values("id_contrato", kind="stable").reset_index(drop=True)
df = df[df["censurado"] == 0].reset_index(drop=True)
ent = df[df.conjunto == "entrenamiento"].reset_index(drop=True)
val = df[df.conjunto == "validacion"].reset_index(drop=True)
p0 = float(ent["y"].mean())
categorias = {c: sorted(ent[c].dropna().astype(str).unique().tolist()) for c in CATEGORICAS}
ye, yv = ent["y"].values, val["y"].values
params = dict(previas["lightgbm_params"])
params["n_estimators"] = 5000                      # el freno temprano decide los árboles para cada m


def con_m(d, m):
    if m == 0:                                     # tasa cruda: sin historia -> vacío (0/0)
        d = d.copy()
        for pre in ("prov", "ent"):
            n = d[f"{pre}_contratos_previos"].fillna(0)
            d[f"{pre}_tasa_hist"] = (d[f"{pre}_desviaciones_previas"].fillna(0) / n.where(n > 0)).astype("float64")
        return d
    return agregar_tasas_historicas(d, p0, m)


filas = []
for m in VALORES_M:
    t = time.perf_counter()
    Xe, Xv = a_matriz(con_m(ent, m), categorias), a_matriz(con_m(val, m), categorias)
    mod = lgb.LGBMClassifier(**params).fit(Xe, ye, eval_set=[(Xv, yv)],
                                           callbacks=[lgb.early_stopping(150, verbose=False)])
    s = mod.predict_proba(Xv)[:, 1]
    k = int(round(0.10 * len(s)))
    top = np.argsort(-s)[:k]
    filas.append({"m": m, "pr_auc_2023": float(average_precision_score(yv, s)),
                  "precision_top10_2023": float(yv[top].mean()), "arboles": int(mod.best_iteration_),
                  "segundos": time.perf_counter() - t})
    log(f"m={m:>3}: PR-AUC 2023={filas[-1]['pr_auc_2023']:.4f} P@10%={filas[-1]['precision_top10_2023']:.3f} "
        f"árboles={mod.best_iteration_}")

mejor = max(filas, key=lambda x: x["pr_auc_2023"])
actual = next(x for x in filas if x["m"] == 20)
resultado = {"fecha_corte": FECHA, "conjunto_medida": "validación 2023 (2024 no se usa)",
             "configuracion_lightgbm": "la ganadora de la búsqueda (metricas.json), con freno temprano por m",
             "m_en_uso": 20, "filas": filas, "mejor_m": mejor["m"],
             "diferencia_mejor_vs_en_uso": mejor["pr_auc_2023"] - actual["pr_auc_2023"]}
(SALIDA / "experimento_suavizado.json").write_text(json.dumps(resultado, ensure_ascii=False, indent=1))
if os.environ.get("SUBIR_S3", "1") == "1":
    boto3.client("s3").upload_file(str(SALIDA / "experimento_suavizado.json"), BUCKET,
                                   f"artifacts/modelos/fecha_corte={FECHA}/experimento_suavizado.json")
log(f"EXPERIMENTO LISTO: mejor m={mejor['m']} (diferencia con m=20: {resultado['diferencia_mejor_vs_en_uso']:+.4f})")
