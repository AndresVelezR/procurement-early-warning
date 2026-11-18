"""
Costo-beneficio: LightGBM frente a regresión logística. Corre en el servidor (t3.large), en el contenedor
"entrenamiento", DESPUÉS de entrenar.py (lee de /modelos/metricas.json la configuración que ya se eligió con 2023).

Misma partición del modelo de evaluación: entrena 2021-2022, elige y calibra con 2023, mide en 2024 (prueba) y en
2025-2026 (terminados, monitoreo). Mide:
  COSTO     tiempo de elegir y de entrenar cada modelo, de puntuar y de explicar, tamaño del archivo, costo en USD.
  BENEFICIO desviaciones encontradas con el MISMO esfuerzo de auditoría (top 5 % y top 10 %), cuántos contratos
            más tendría que revisar la logística para encontrar lo mismo, y si la diferencia es real (bootstrap
            pareado: 1.000 remuestreos de los contratos de 2024 con los dos modelos a la vez).
Salida: /modelos/costo_beneficio.json y s3://<bucket>/artifacts/modelos/fecha_corte=<f>/costo_beneficio.json
Uso (en el servidor): docker compose --profile entrenamiento run --rm entrenamiento python modelo/costo_beneficio.py
"""
import io
import json
import os
import sys
import time
from pathlib import Path

import boto3
import joblib
import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from comun.caracteristicas import CATEGORICAS, NUMERICAS, a_matriz, agregar_tasas_historicas  # noqa: E402

BUCKET, FECHA = os.environ["BUCKET"], os.environ["FECHA_CORTE"]
SALIDA = Path(os.environ.get("DIR_MODELOS", "/modelos"))
USD_HORA = 0.0832            # t3.large bajo demanda en us-east-2 (precio de lista de AWS)
SEMILLA, REMUESTREOS = 42, 1000


def log(*a):
    print(*a, flush=True)


def cronometro(f):
    t = time.perf_counter()
    r = f()
    return r, time.perf_counter() - t


# ------------------------------------------------------------------ datos (idéntico a entrenar.py)
previas = json.loads((SALIDA / "metricas.json").read_text())
df = pd.read_parquet(os.environ.get("RUTA_REFINED", f"s3://{BUCKET}/refined/modelo/fecha_corte={FECHA}/"))
df["conjunto"] = df["conjunto"].astype(str)
df = df.sort_values("id_contrato", kind="stable").reset_index(drop=True)
df = df[df["censurado"] == 0].reset_index(drop=True)
ent, val, pru, mon = (df[df.conjunto == c].reset_index(drop=True)
                      for c in ("entrenamiento", "validacion", "prueba", "monitoreo"))
p0 = float(ent["y"].mean())
ent, val, pru, mon = (agregar_tasas_historicas(x, p0) for x in (ent, val, pru, mon))
categorias = {c: sorted(ent[c].dropna().astype(str).unique().tolist()) for c in CATEGORICAS}
Xe, Xv, Xp, Xm = (a_matriz(x, categorias) for x in (ent, val, pru, mon))
ye, yv, yp, ym = (x["y"].values for x in (ent, val, pru, mon))


def a_obj(X):
    X = X.copy()
    for c in CATEGORICAS:
        X[c] = X[c].astype("object")
    return X


def logistica(C):
    pre = ColumnTransformer([
        ("cat", Pipeline([("imp", SimpleImputer(strategy="constant", fill_value="NA")),
                          ("oh", OneHotEncoder(handle_unknown="infrequent_if_exist", min_frequency=30))]), CATEGORICAS),
        ("num", Pipeline([("imp", SimpleImputer(strategy="median", add_indicator=True)),
                          ("esc", StandardScaler())]), NUMERICAS)])
    return Pipeline([("pre", pre), ("lr", LogisticRegression(C=C, max_iter=3000))])


# ------------------------------------------------------------------ COSTO 1: elegir y entrenar
Xe_o, Xv_o, Xp_o, Xm_o = (a_obj(x) for x in (Xe, Xv, Xp, Xm))
# Costo de ELEGIR: el tiempo real de la búsqueda de entrenar.py (misma máquina). Si no está (modelo antiguo), se
# repite la cuadrícula corta de antes.
seg_busq, busq = previas.get("segundos_busqueda") or {}, previas.get("busqueda") or {}
if "logistica" in seg_busq:
    t_sel_lr, probados_lr = seg_busq["logistica"], len(busq["logistica"])
else:
    _, t_sel_lr = cronometro(lambda: [logistica(C).fit(Xe_o, ye) for C in (0.05, 0.3, 1.0)])
    probados_lr = 3
lr, t_fit_lr = cronometro(lambda: logistica(previas["logistica_C"]).fit(Xe_o, ye))


def seleccion_gbm():
    for hojas in (31, 63):
        for min_hijos in (50, 200):
            lgb.LGBMClassifier(n_estimators=3000, learning_rate=0.03, num_leaves=hojas, min_child_samples=min_hijos,
                               subsample=0.8, subsample_freq=1, colsample_bytree=0.8, reg_lambda=1.0,
                               metric="average_precision", random_state=SEMILLA, verbose=-1).fit(
                Xe, ye, eval_set=[(Xv, yv)], callbacks=[lgb.early_stopping(150, verbose=False)])


if "lightgbm" in seg_busq:
    t_sel_gbm, probados_gbm = seg_busq["lightgbm"], len(busq["lightgbm"])
else:
    _, t_sel_gbm = cronometro(seleccion_gbm)
    probados_gbm = 4
gbm, t_fit_gbm = cronometro(lambda: lgb.LGBMClassifier(**previas["lightgbm_params"]).fit(Xe, ye))
log(f"entrenar: logística {t_fit_lr:.1f} s (elegir {t_sel_lr:.1f} s) · LightGBM {t_fit_gbm:.1f} s (elegir {t_sel_gbm:.1f} s)")

# Calibración isotónica con 2023 para los dos (comparación justa de probabilidades).
cal_lr = IsotonicRegression(out_of_bounds="clip").fit(lr.predict_proba(Xv_o)[:, 1], yv)
cal_gbm = IsotonicRegression(out_of_bounds="clip").fit(gbm.predict_proba(Xv)[:, 1], yv)

# ------------------------------------------------------------------ COSTO 2: puntuar, explicar, tamaño
s_lr, t_pun_lr = cronometro(lambda: lr.predict_proba(Xp_o)[:, 1])
s_gbm, t_pun_gbm = cronometro(lambda: gbm.predict_proba(Xp)[:, 1])
filas = np.random.default_rng(SEMILLA).choice(len(Xp), 300, replace=False)
uno_lr = [cronometro(lambda i=i: lr.predict_proba(Xp_o.iloc[[i]]))[1] for i in filas]
uno_gbm = [cronometro(lambda i=i: gbm.predict_proba(Xp.iloc[[i]]))[1] for i in filas]


def explicar_lr():
    # Contribución exacta de un modelo lineal: valor transformado × coeficiente (sin aproximaciones).
    z, coef = lr.named_steps["pre"].transform(Xp_o), lr.named_steps["lr"].coef_[0]
    return z.multiply(coef) if hasattr(z, "multiply") else z * coef


_, t_exp_lr = cronometro(explicar_lr)
_, t_exp_gbm = cronometro(lambda: gbm.predict(Xp, pred_contrib=True))


def tamano(obj):
    b = io.BytesIO()
    joblib.dump(obj, b)
    return b.tell()


n_coef = int(lr.named_steps["lr"].coef_.size)
n_hojas = int(sum(t["num_leaves"] for t in gbm.booster_.dump_model()["tree_info"]))


# ------------------------------------------------------------------ BENEFICIO
def top(y, s, frac):
    k = max(1, int(round(frac * len(y))))
    idx = np.argsort(-s, kind="stable")[:k]
    return k, int(y[idx].sum())


def revisar_para_igualar(y, s, objetivo):
    """Cuántos contratos hay que revisar, en el orden del modelo, para encontrar `objetivo` desviados."""
    acum = np.cumsum(y[np.argsort(-s, kind="stable")])
    return int(np.searchsorted(acum, objetivo) + 1) if acum[-1] >= objetivo else None


def comparar(y, s1, s2, cal1, cal2):
    r = {"n": int(len(y)), "tasa_base": float(y.mean())}
    for nombre, s, c in (("logistica", s1, cal1), ("lightgbm", s2, cal2)):
        r[nombre] = {"pr_auc": float(average_precision_score(y, s)), "roc_auc": float(roc_auc_score(y, s)),
                     "brier_calibrado": float(brier_score_loss(y, c.predict(s)))}
        for f in (0.05, 0.10):
            k, enc = top(y, s, f)
            r[nombre][f"top{int(f * 100)}"] = {"revisados": k, "encontrados": enc, "precision": enc / k}
    k10, enc_gbm = top(y, s2, 0.10)
    r["extra_encontrados_top10"] = enc_gbm - r["logistica"]["top10"]["encontrados"]
    r["extra_encontrados_top5"] = r["lightgbm"]["top5"]["encontrados"] - r["logistica"]["top5"]["encontrados"]
    n_lr = revisar_para_igualar(y, s1, enc_gbm)
    r["logistica_revisa_para_igualar_top10"] = n_lr
    r["revisiones_extra_logistica"] = None if n_lr is None else n_lr - k10
    return r


res_2024 = comparar(yp, s_lr, s_gbm, cal_lr, cal_gbm)
res_mon = comparar(ym, lr.predict_proba(Xm_o)[:, 1], gbm.predict_proba(Xm)[:, 1], cal_lr, cal_gbm)

# Bootstrap pareado en 2024: ¿la ventaja se sostiene si la muestra de contratos hubiera sido otra?
rng = np.random.default_rng(SEMILLA)
dif_p10, dif_ap = [], []
for _ in range(REMUESTREOS):
    i = rng.integers(0, len(yp), len(yp))
    y_, a_, b_ = yp[i], s_lr[i], s_gbm[i]
    k = int(round(0.10 * len(y_)))
    dif_p10.append(y_[np.argsort(-b_, kind="stable")[:k]].mean() - y_[np.argsort(-a_, kind="stable")[:k]].mean())
    dif_ap.append(average_precision_score(y_, b_) - average_precision_score(y_, a_))
bootstrap = {"remuestreos": REMUESTREOS,
             "dif_precision_top10": {"media": float(np.mean(dif_p10)), "ic95": [float(np.percentile(dif_p10, 2.5)),
                                                                               float(np.percentile(dif_p10, 97.5))],
                                     "veces_lightgbm_gana": float(np.mean(np.array(dif_p10) > 0))},
             "dif_pr_auc": {"media": float(np.mean(dif_ap)), "ic95": [float(np.percentile(dif_ap, 2.5)),
                                                                     float(np.percentile(dif_ap, 97.5))],
                            "veces_lightgbm_gana": float(np.mean(np.array(dif_ap) > 0))}}

costo = {
    "servidor": "t3.large (2 vCPU, 8 GB)", "usd_hora": USD_HORA,
    "logistica": {"segundos_elegir": t_sel_lr, "segundos_entrenar": t_fit_lr, "segundos_puntuar_2024": t_pun_lr,
                  "ms_puntuar_un_contrato": 1000 * float(np.median(uno_lr)), "segundos_explicar_2024": t_exp_lr,
                  "bytes_modelo": tamano(lr), "parametros": n_coef, "hiperparametros_probados": probados_lr,
                  "como_explica": "coeficiente × valor (exacto, lineal)"},
    "lightgbm": {"segundos_elegir": t_sel_gbm, "segundos_entrenar": t_fit_gbm, "segundos_puntuar_2024": t_pun_gbm,
                 "ms_puntuar_un_contrato": 1000 * float(np.median(uno_gbm)), "segundos_explicar_2024": t_exp_gbm,
                 "bytes_modelo": tamano(gbm), "parametros": n_hojas, "arboles": int(gbm.n_estimators),
                 "hiperparametros_probados": probados_gbm, "como_explica": "SHAP exacto de árboles (pred_contrib)"},
}
for m_ in ("logistica", "lightgbm"):
    c = costo[m_]
    c["usd_elegir_y_entrenar"] = (c["segundos_elegir"] + c["segundos_entrenar"]) / 3600 * USD_HORA

resultado = {"fecha_corte": FECHA, "particion": "entrena 2021-2022 · elige y calibra 2023 · prueba 2024 · monitoreo 2025-2026",
             "configuracion": {"logistica_C": previas["logistica_C"], "lightgbm": previas["lightgbm_params"]},
             "costo": costo, "prueba_2024": res_2024, "monitoreo_2025_2026": res_mon, "bootstrap_2024": bootstrap}
(SALIDA / "costo_beneficio.json").write_text(json.dumps(resultado, ensure_ascii=False, indent=1))
if os.environ.get("SUBIR_S3", "1") == "1":
    boto3.client("s3").upload_file(str(SALIDA / "costo_beneficio.json"), BUCKET,
                                   f"artifacts/modelos/fecha_corte={FECHA}/costo_beneficio.json")
for nombre, r in (("2024", res_2024), ("2025-2026", res_mon)):
    log(f"{nombre}: top10 logística {r['logistica']['top10']['encontrados']} vs LightGBM {r['lightgbm']['top10']['encontrados']} "
        f"(+{r['extra_encontrados_top10']}); la logística revisaría {r['revisiones_extra_logistica']} más para igualar")
log(f"bootstrap P@10: +{100 * bootstrap['dif_precision_top10']['media']:.1f} pts, IC95 "
    f"[{100 * bootstrap['dif_precision_top10']['ic95'][0]:.1f}, {100 * bootstrap['dif_precision_top10']['ic95'][1]:.1f}]")
log("COSTO-BENEFICIO LISTO")
