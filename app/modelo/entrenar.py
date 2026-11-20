"""
Fase 3 - Modelado. Corre dentro del contenedor "entrenamiento" en el EC2 de la aplicación.

Lee refined (S3), entrena y compara:
  1. Azar                 -> la referencia mínima (precisión = tasa base).
  2. Regla: tipo          -> ordenar por la tasa histórica del tipo de contrato.
  3. Regla: entidad       -> ordenar por la tasa histórica de la entidad (línea base de la propuesta).
  4. Regresión logística  -> modelo lineal e interpretable (familia lineal).
  5. Random Forest        -> ensamble por bagging de árboles independientes (familia de árboles promediados).
  6. LightGBM             -> ensamble por boosting: árboles que corrigen los errores de los anteriores.
Búsqueda de hiperparámetros SISTEMÁTICA y con el espacio justificado (todo se elige con 2023; 2024 no se mira):
  logística  C en 8 valores de 0,001 a 3 (cuatro órdenes de magnitud de regularización);
  RF         hoja mínima {25, 100} x variables por corte {raíz, 1/3}: las dos perillas que controlan la varianza;
  LightGBM   búsqueda aleatoria de 40 configuraciones (Bergstra y Bengio, 2012: con el mismo presupuesto cubre mejor
             las perillas que importan que una cuadrícula) + la configuración anterior (63 hojas, 200 por hoja), así
             la búsqueda solo puede igualarla o mejorarla en 2023. Número de árboles por freno temprano en 2023.
Partición temporal: entrena 2021-2022, elige hiperparámetros con 2023, evalúa UNA vez en 2024 (MODELO DE EVALUACIÓN:
la evidencia de que el método funciona).

MODELO OPERATIVO (el que se despliega): misma configuración elegida arriba, reentrenada con 2021-2023; 2024 decide
cuántos árboles y calibra; 2025-2026 (contratos ya terminados) lo valida fuera de tiempo. Es la práctica estándar:
primero se demuestra el método con una prueba intocada y luego se reentrena con los datos más recientes.

Salidas: /modelos/ (volumen compartido con la API) y s3://<bucket>/artifacts/modelos/fecha_corte=<f>/
"""
import json
import os
import sys
import time
from pathlib import Path

import boto3
import joblib
import lightgbm as lgb
import matplotlib
import numpy as np
import pandas as pd
import shap  # solo para la figura resumen; los valores los calcula LightGBM
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.isotonic import IsotonicRegression
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, precision_recall_curve, roc_auc_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, OrdinalEncoder, StandardScaler

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from comun.caracteristicas import (CATEGORICAS, NUMERICAS, VARIABLES, NOMBRES_LEGIBLES,  # noqa: E402
                                   a_matriz, agregar_tasas_historicas)
from comun.explicaciones import motivos as explicar  # noqa: E402

BUCKET, FECHA = os.environ["BUCKET"], os.environ["FECHA_CORTE"]
SALIDA = Path(os.environ.get("DIR_MODELOS", "/modelos"))
(SALIDA / "figuras").mkdir(parents=True, exist_ok=True)
SEMILLA = 42
KS = [0.05, 0.10]


def log(*a):
    print(*a, flush=True)


# ------------------------------------------------------------------ datos
# RUTA_REFINED solo se usa en la prueba local con datos SINTÉTICOS; en AWS se lee refined desde S3.
df = pd.read_parquet(os.environ.get("RUTA_REFINED", f"s3://{BUCKET}/refined/modelo/fecha_corte={FECHA}/"))
df["conjunto"] = df["conjunto"].astype(str)
# Orden fijo: Spark no garantiza el orden de las filas y LightGBM muestrea filas (bagging). Sin ordenar, dos
# corridas con los mismos datos dan modelos levemente distintos. Con esto el resultado es reproducible.
df = df.sort_values("id_contrato", kind="stable").reset_index(drop=True)
todo = df.copy()                                  # incluye censurados: también se puntúan (son los "vigentes")
df = df[df["censurado"] == 0].reset_index(drop=True)
ent, val, pru, mon = (df[df.conjunto == c].reset_index(drop=True)
                      for c in ("entrenamiento", "validacion", "prueba", "monitoreo"))
p0 = float(ent["y"].mean())
log(f"filas: entrenamiento={len(ent)} validacion={len(val)} prueba={len(pru)} monitoreo={len(mon)}  "
    f"tasa base entrenamiento={p0:.4f}")

ent, val, pru, mon, todo = (agregar_tasas_historicas(x, p0) for x in (ent, val, pru, mon, todo))
categorias = {c: sorted(ent[c].dropna().astype(str).unique().tolist()) for c in CATEGORICAS}
Xe, Xv, Xp = (a_matriz(x, categorias) for x in (ent, val, pru))
ye, yv, yp = ent["y"].values, val["y"].values, pru["y"].values


# ------------------------------------------------------------------ métricas
def precision_en_k(y, s, frac):
    k = max(1, int(round(frac * len(y))))
    idx = np.argsort(-s, kind="stable")[:k]
    return float(y[idx].mean()), float(y[idx].sum() / max(y.sum(), 1))


def metricas(y, s, nombre):
    r = {"modelo": nombre, "pr_auc": float(average_precision_score(y, s)),
         "roc_auc": float(roc_auc_score(y, s)), "tasa_base": float(y.mean())}
    for f in KS:
        p, rec = precision_en_k(y, s, f)
        r[f"precision_top{int(f*100)}"] = p
        r[f"recall_top{int(f*100)}"] = rec
        r[f"lift_top{int(f*100)}"] = p / y.mean()
    return r


rng = np.random.default_rng(SEMILLA)
tasa_tipo = ent.groupby("tipo_de_contrato")["y"].mean()

def reglas(d):
    return {"Azar": rng.random(len(d)),
            "Regla: tipo de contrato": d["tipo_de_contrato"].map(tasa_tipo).fillna(p0).values,
            "Regla: historial de la entidad": d["ent_tasa_hist"].values}


# ------------------------------------------------------------------ regresión logística
pre = ColumnTransformer([
    ("cat", Pipeline([("imp", SimpleImputer(strategy="constant", fill_value="NA")),
                      ("oh", OneHotEncoder(handle_unknown="infrequent_if_exist", min_frequency=30))]), CATEGORICAS),
    ("num", Pipeline([("imp", SimpleImputer(strategy="median", add_indicator=True)),
                      ("esc", StandardScaler())]), NUMERICAS),
])
def a_obj(X):
    X = X.copy()
    for c in CATEGORICAS:
        X[c] = X[c].astype("object")
    return X

busqueda = {"logistica": [], "random_forest": [], "lightgbm": []}
segundos_busqueda = {}                                # costo real de elegir (lo usa costo_beneficio.py)
t0 = time.perf_counter()
mejor_lr, mejor_ap = None, -1
for C in (0.001, 0.003, 0.01, 0.03, 0.1, 0.3, 1.0, 3.0):
    lr = Pipeline([("pre", pre), ("lr", LogisticRegression(C=C, max_iter=3000))]).fit(a_obj(Xe), ye)
    ap = average_precision_score(yv, lr.predict_proba(a_obj(Xv))[:, 1])
    busqueda["logistica"].append({"C": C, "pr_auc_2023": float(ap)})
    log(f"logística C={C}: PR-AUC validación={ap:.4f}")
    if ap > mejor_ap:
        mejor_lr, mejor_ap, mejor_C = lr, ap, C
segundos_busqueda["logistica"] = time.perf_counter() - t0


# ------------------------------------------------------------------ Random Forest (bagging)
# Categorías como códigos enteros (los árboles no necesitan one-hot; una categoría nueva -> -1) y nulos numéricos con
# la mediana más un indicador de "faltaba" (el nulo es información, ver EDA H1).
pre_rf = ColumnTransformer([
    ("cat", OrdinalEncoder(handle_unknown="use_encoded_value", unknown_value=-1, encoded_missing_value=-1), CATEGORICAS),
    ("num", SimpleImputer(strategy="median", add_indicator=True), NUMERICAS),
])
t0 = time.perf_counter()
mejor_rf, mejor_ap_rf = None, -1
for hoja in (25, 100):
    for mf in ("sqrt", 0.33):
        rf = Pipeline([("pre", pre_rf), ("rf", RandomForestClassifier(
            n_estimators=300, min_samples_leaf=hoja, max_features=mf, n_jobs=-1, random_state=SEMILLA))]).fit(a_obj(Xe), ye)
        ap = average_precision_score(yv, rf.predict_proba(a_obj(Xv))[:, 1])
        busqueda["random_forest"].append({"min_samples_leaf": hoja, "max_features": str(mf), "pr_auc_2023": float(ap)})
        log(f"Random Forest hoja={hoja} variables={mf}: PR-AUC validación={ap:.4f}")
        if ap > mejor_ap_rf:
            mejor_rf, mejor_ap_rf, mejor_rf_params = rf, ap, {"min_samples_leaf": hoja, "max_features": str(mf)}
segundos_busqueda["random_forest"] = time.perf_counter() - t0


# ------------------------------------------------------------------ LightGBM
# Espacio de búsqueda (y por qué cada rango):
#   num_leaves 15-255 (log)        complejidad de cada árbol; el diagnóstico mostró varianza, así que incluye árboles chicos.
#   min_child_samples 20-1000 (log) contratos mínimos por hoja: regulariza grupos raros (entidades o UNSPSC poco vistos).
#   learning_rate 0,01-0,1 (log)   pasos más cortos generalizan mejor pero piden más árboles (los da el freno temprano).
#   subsample y colsample 0,5-1    muestrear filas y columnas por árbol baja la varianza.
#   reg_lambda 0,001-30 (log)      penalización L2 de los valores de las hojas.
N_CONFIG = int(os.environ.get("N_CONFIG_LGBM", "40"))
r_busq = np.random.default_rng(SEMILLA + 1)          # generador propio: no altera el "Azar" de las reglas
def log_unif(a, b):
    return float(np.exp(r_busq.uniform(np.log(a), np.log(b))))
candidatos = [dict(num_leaves=63, min_child_samples=200, learning_rate=0.03, subsample=0.8, colsample_bytree=0.8,
                   reg_lambda=1.0)]                  # la configuración anterior entra como un candidato más
for _ in range(N_CONFIG):
    candidatos.append(dict(num_leaves=int(round(log_unif(15, 255))), min_child_samples=int(round(log_unif(20, 1000))),
                           learning_rate=round(log_unif(0.01, 0.1), 4), subsample=round(float(r_busq.uniform(0.5, 1)), 2),
                           colsample_bytree=round(float(r_busq.uniform(0.5, 1)), 2), reg_lambda=round(log_unif(1e-3, 30), 4)))
t0 = time.perf_counter()
mejor_gbm, mejor_ap, mejores_params = None, -1, None
for i, cand in enumerate(candidatos):
    params = dict(n_estimators=5000, subsample_freq=1, metric="average_precision", random_state=SEMILLA, verbose=-1, **cand)
    m = lgb.LGBMClassifier(**params)
    # Freno temprano: deja de agregar árboles cuando la PR-AUC de 2023 no mejora en 150 rondas.
    m.fit(Xe, ye, eval_set=[(Xv, yv)], callbacks=[lgb.early_stopping(150, verbose=False)])
    ap = average_precision_score(yv, m.predict_proba(Xv)[:, 1])
    busqueda["lightgbm"].append({**cand, "arboles": int(m.best_iteration_), "pr_auc_2023": float(ap), "anterior": i == 0})
    log(f"LightGBM {i:>2} {cand} árboles={m.best_iteration_}: PR-AUC validación={ap:.4f}")
    if ap > mejor_ap:
        mejor_gbm, mejor_ap, mejores_params = m, ap, {**params, "n_estimators": m.best_iteration_}
segundos_busqueda["lightgbm"] = time.perf_counter() - t0
log(f"LightGBM elegido: {mejores_params} PR-AUC 2023={mejor_ap:.4f}")

# Calibración: convierte el puntaje en una probabilidad "honesta" (si dice 30 %, ~30 de 100 se desvían).
# Se ajusta con 2023, que el modelo no usó para aprender.
calibrador = IsotonicRegression(out_of_bounds="clip").fit(mejor_gbm.predict_proba(Xv)[:, 1], yv)


# ------------------------------------------------------------------ evaluación en PRUEBA (2024), una vez
s_gbm_crudo = mejor_gbm.predict_proba(Xp)[:, 1]
s_gbm = calibrador.predict(s_gbm_crudo)
puntajes_prueba = {**reglas(pru), "Regresión logística": mejor_lr.predict_proba(a_obj(Xp))[:, 1],
                   "Random Forest": mejor_rf.predict_proba(a_obj(Xp))[:, 1], "LightGBM": s_gbm_crudo}
tabla = [metricas(yp, s, n) for n, s in puntajes_prueba.items()]
brier = {"sin_calibrar": float(brier_score_loss(yp, s_gbm_crudo)), "calibrado": float(brier_score_loss(yp, s_gbm))}
por_tipo = []
for t, g in pru.assign(s=s_gbm_crudo).groupby("tipo_de_contrato"):
    if g["y"].nunique() == 2:
        p10, _ = precision_en_k(g["y"].values, g["s"].values, 0.10)
        por_tipo.append({"tipo": t, "n": len(g), "tasa_base": float(g["y"].mean()),
                         "pr_auc": float(average_precision_score(g["y"], g["s"])), "precision_top10": p10})
for r in tabla:
    log(f"{r['modelo']:<32} PR-AUC={r['pr_auc']:.3f} ROC-AUC={r['roc_auc']:.3f} "
        f"P@5%={r['precision_top5']:.3f} P@10%={r['precision_top10']:.3f} lift@10%={r['lift_top10']:.2f}")

# Monitoreo: contratos de 2025-2026 que YA terminaron (no censurados). Ni el modelo ni sus hiperparámetros ni la
# calibración los vieron: es una segunda prueba fuera de tiempo, más reciente que 2024.
monitoreo = None
if len(mon) > 500 and mon["y"].nunique() == 2:
    Xm, ym = a_matriz(mon, categorias), mon["y"].values
    s_mon = {**reglas(mon), "Regresión logística": mejor_lr.predict_proba(a_obj(Xm))[:, 1],
             "Random Forest": mejor_rf.predict_proba(a_obj(Xm))[:, 1], "LightGBM": mejor_gbm.predict_proba(Xm)[:, 1]}
    monitoreo = {"n": int(len(mon)), "anios": sorted(mon["anio_firma"].unique().tolist()),
                 "tabla": [metricas(ym, s, n) for n, s in s_mon.items()],
                 "brier_calibrado": float(brier_score_loss(ym, calibrador.predict(s_mon["LightGBM"])))}
    g = [r for r in monitoreo["tabla"] if r["modelo"] == "LightGBM"][0]
    log(f"MONITOREO {monitoreo['anios']} n={len(mon)}: PR-AUC={g['pr_auc']:.3f} P@10%={g['precision_top10']:.3f} "
        f"tasa base={g['tasa_base']:.3f}")

# Monitoreo comparable: los "terminados" de 2025 son sobre todo contratos cortos (los largos aún no terminan).
# Para saber si la tasa de desviación subió de verdad, se compara contra 2024 con la MISMA regla un año antes:
# firmados en 2024 y con fin pactado antes del 18-ago-2025 (en vez del 18-ago-2026).
def tramo_duracion(d):
    return pd.cut(d, [0, 90, 180, 365, 1e9], labels=["≤ 3 meses", "3–6 meses", "6–12 meses", "> 12 meses"])

limite = pd.Timestamp(FECHA) - pd.Timedelta(days=90)          # el mismo límite de censura de refined.py
fin = pd.to_datetime(df["fin_pactado"])
anio = df["anio_firma"]
comparable = {
    "2024 · misma regla un año antes": df[(anio == 2024) & (fin < limite - pd.DateOffset(years=1))],
    "2025 · terminados": df[(anio == 2025) & (fin < limite)],
}
monitoreo_comparable = []
for nombre, g in comparable.items():
    fila = {"grupo": nombre, "n": int(len(g)), "tasa": float(g["y"].mean()) if len(g) else None,
            "tasa_adicion": float(g["y_adicion"].mean()) if len(g) else None,
            "tasa_prorroga": float(g["y_prorroga"].mean()) if len(g) else None,
            "duracion_mediana": float(g["duracion_pactada_dias"].median()) if len(g) else None, "por_tramo": []}
    for tr, h in g.groupby(tramo_duracion(g["duracion_pactada_dias"]), observed=True):
        fila["por_tramo"].append({"tramo": str(tr), "n": int(len(h)), "tasa": float(h["y"].mean())})
    monitoreo_comparable.append(fila)
    log(f"COMPARABLE {nombre}: n={fila['n']} tasa={fila['tasa']:.3f} (adición {fila['tasa_adicion']:.3f}, "
        f"prórroga {fila['tasa_prorroga']:.3f}) duración mediana={fila['duracion_mediana']:.0f} días "
        + " | ".join(f"{x['tramo']}: {x['tasa']:.3f} (n={x['n']})" for x in fila["por_tramo"]))

# Curva de precisión según cuántos contratos se auditan (la decisión de negocio).
fracs = np.linspace(0.01, 0.5, 50)
curva_k = {n: [precision_en_k(yp, puntajes_prueba[n], f)[0] for f in fracs]
           for n in ("Azar", "Regla: historial de la entidad", "Regresión logística", "Random Forest", "LightGBM")}

# ------------------------------------------------------------------ SHAP
def contribuciones(X, modelo=None):
    # Valores SHAP exactos de árboles (TreeSHAP) calculados por LightGBM con los árboles del modelo.
    # Última columna = valor esperado (se descarta). Unidades: log-odds.
    return (modelo or mejor_gbm).predict(X, pred_contrib=True)[:, :-1]


sv_prueba = contribuciones(Xp)
importancia = (pd.DataFrame({"variable": VARIABLES, "importancia_shap": np.abs(sv_prueba).mean(axis=0)})
               .assign(nombre=lambda d: d.variable.map(NOMBRES_LEGIBLES))
               .sort_values("importancia_shap", ascending=False))

# ------------------------------------------------------------------ figuras
plt.figure(figsize=(7, 5))
for n, s in puntajes_prueba.items():
    pr, rc, _ = precision_recall_curve(yp, s)
    plt.plot(rc, pr, label=f"{n} (AP={average_precision_score(yp, s):.3f})")
plt.xlabel("Exhaustividad (recall)"); plt.ylabel("Precisión"); plt.title("Curva precisión-exhaustividad · prueba 2024")
plt.legend(fontsize=8); plt.tight_layout(); plt.savefig(SALIDA / "figuras/curva_pr.png", dpi=130); plt.close()

plt.figure(figsize=(7, 5))
for n, ps in curva_k.items():
    plt.plot(fracs * 100, ps, label=n)
plt.xlabel("% de contratos auditados (top-k)"); plt.ylabel("Precisión (fracción que sí se desvió)")
plt.title("¿Cuántos aciertos según cuánto se audita? · 2024"); plt.legend(fontsize=8); plt.tight_layout()
plt.savefig(SALIDA / "figuras/precision_vs_k.png", dpi=130); plt.close()

plt.figure()
shap.summary_plot(sv_prueba, Xp.rename(columns=NOMBRES_LEGIBLES), show=False, max_display=15)
plt.tight_layout(); plt.savefig(SALIDA / "figuras/shap_resumen.png", dpi=130, bbox_inches="tight"); plt.close()

bins = pd.qcut(s_gbm, 10, duplicates="drop")
cal = pd.DataFrame({"pred": s_gbm, "y": yp, "bin": bins}).groupby("bin", observed=True).mean()
plt.figure(figsize=(5, 5)); plt.plot([0, 1], [0, 1], "--", color="grey")
plt.plot(cal["pred"], cal["y"], "o-"); plt.xlabel("Probabilidad predicha"); plt.ylabel("Frecuencia observada")
plt.title("Calibración · prueba 2024"); plt.tight_layout(); plt.savefig(SALIDA / "figuras/calibracion.png", dpi=130); plt.close()

# ------------------------------------------------------------------ MODELO OPERATIVO (el desplegado)
base_ev = {**{k: v for k, v in mejores_params.items() if k != "n_estimators"}, "n_estimators": 3000}
ent_op = df[df.conjunto.isin(["entrenamiento", "validacion"])].reset_index(drop=True)
cal_op = df[df.conjunto == "prueba"].reset_index(drop=True)
val_op = df[df.conjunto == "monitoreo"].reset_index(drop=True)
p0_op = float(ent_op["y"].mean())
ent_op, cal_op, val_op = (agregar_tasas_historicas(x, p0_op) for x in (ent_op, cal_op, val_op))
categorias_op = {c: sorted(ent_op[c].dropna().astype(str).unique().tolist()) for c in CATEGORICAS}
Xeo, Xco = a_matriz(ent_op, categorias_op), a_matriz(cal_op, categorias_op)
gbm_op = lgb.LGBMClassifier(**base_ev).fit(Xeo, ent_op["y"].values, eval_set=[(Xco, cal_op["y"].values)],
                                           callbacks=[lgb.early_stopping(150, verbose=False)])
calibrador_op = IsotonicRegression(out_of_bounds="clip").fit(gbm_op.predict_proba(Xco)[:, 1], cal_op["y"].values)
log(f"OPERATIVO: entrena 2021-2023 (n={len(ent_op)}), {gbm_op.best_iteration_} árboles (freno y calibración con 2024)")
operativo = {"entrena": "2021-2023", "n_entrenamiento": int(len(ent_op)), "calibra": "2024",
             "arboles": int(gbm_op.best_iteration_), "tasa_base_entrenamiento": p0_op}
if len(val_op) > 500 and val_op["y"].nunique() == 2:
    Xvo, yvo = a_matriz(val_op, categorias_op), val_op["y"].values
    tasa_tipo_op = ent_op.groupby("tipo_de_contrato")["y"].mean()
    s_op = calibrador_op.predict(gbm_op.predict_proba(Xvo)[:, 1])
    s_ev = calibrador.predict(mejor_gbm.predict_proba(a_matriz(mon, categorias))[:, 1])
    operativo["validacion"] = {
        "n": int(len(val_op)), "anios": sorted(val_op["anio_firma"].unique().tolist()),
        "tabla": [metricas(yvo, rng.random(len(yvo)), "Azar"),
                  metricas(yvo, val_op["tipo_de_contrato"].map(tasa_tipo_op).fillna(p0_op).values, "Regla: tipo de contrato"),
                  metricas(yvo, val_op["ent_tasa_hist"].values, "Regla: historial de la entidad"),
                  metricas(yvo, gbm_op.predict_proba(Xvo)[:, 1], "LightGBM operativo (2021-2023)"),
                  metricas(mon["y"].values, s_ev, "LightGBM de evaluación (2021-2022)")],
        "brier_operativo": float(brier_score_loss(yvo, s_op)), "brier_evaluacion": float(brier_score_loss(mon["y"].values, s_ev)),
        "calibracion": [{"franja": str(b), "n": int(len(g)), "predicho": float(g["p"].mean()), "observado": float(g["y"].mean())}
                        for b, g in pd.DataFrame({"p": s_op, "y": yvo}).groupby(
                            pd.cut(s_op, [0, 0.1, 0.2, 0.3, 0.5, 0.7, 1.0], include_lowest=True), observed=True)]}
    g = operativo["validacion"]["tabla"][3]
    log(f"OPERATIVO validación {operativo['validacion']['anios']} n={len(val_op)}: PR-AUC={g['pr_auc']:.3f} "
        f"P@10%={g['precision_top10']:.3f} (evaluación: {operativo['validacion']['tabla'][4]['precision_top10']:.3f}) "
        f"Brier={operativo['validacion']['brier_operativo']:.4f}")
# Recalibración reciente: la tasa de desviación subió de verdad en 2025 (ver monitoreo comparable), así que las
# probabilidades calibradas con 2024 quedan bajas. Se recalibra con los contratos firmados en el 1.er semestre de 2025
# que ya terminaron y se COMPRUEBA con los firmados desde julio de 2025 (que no se usaron para recalibrar).
# El orden del ranking no cambia (la calibración isotónica es monótona); solo cambia lo que significa cada número.
firma_v = pd.to_datetime(val_op["fecha_de_firma"])
rc, rp = val_op[firma_v < "2025-07-01"], val_op[firma_v >= "2025-07-01"]
calibrador_final, operativo["calibracion_usada"] = calibrador_op, "2024"
if len(rc) > 2000 and len(rp) > 2000:
    s_rc = gbm_op.predict_proba(a_matriz(rc, categorias_op))[:, 1]
    s_rp = gbm_op.predict_proba(a_matriz(rp, categorias_op))[:, 1]
    cal_reciente = IsotonicRegression(out_of_bounds="clip").fit(s_rc, rc["y"].values)
    b24, brec = (float(brier_score_loss(rp["y"].values, c.predict(s_rp))) for c in (calibrador_op, cal_reciente))
    tabla_cal = []
    for nombre, c in (("calibrado con 2024", calibrador_op), ("recalibrado con 2025-S1", cal_reciente)):
        sp = c.predict(s_rp)
        for b, g in pd.DataFrame({"p": sp, "y": rp["y"].values}).groupby(
                pd.cut(sp, [0, 0.1, 0.2, 0.3, 0.5, 0.7, 1.0], include_lowest=True), observed=True):
            tabla_cal.append({"calibracion": nombre, "franja": str(b), "n": int(len(g)),
                              "predicho": float(g["p"].mean()), "observado": float(g["y"].mean())})
    operativo["recalibracion"] = {"calibra_con": f"firmados 2025-S1 ya terminados (n={len(rc)})",
                                  "comprueba_con": f"firmados desde 2025-07 ya terminados (n={len(rp)})",
                                  "brier_calibrado_2024": b24, "brier_recalibrado": brec, "tabla": tabla_cal,
                                  "tasa_comprobacion": float(rp["y"].mean())}
    log(f"RECALIBRACIÓN: Brier en comprobación {b24:.4f} (2024) -> {brec:.4f} (2025-S1)")
    if brec < b24:
        calibrador_final, operativo["calibracion_usada"] = cal_reciente, "2025-S1"
importancia = (pd.DataFrame({"variable": VARIABLES,
                             "importancia_shap": np.abs(contribuciones(Xco, gbm_op)).mean(axis=0)})
               .assign(nombre=lambda d: d.variable.map(NOMBRES_LEGIBLES))
               .sort_values("importancia_shap", ascending=False))

# ------------------------------------------------------------------ puntuar todos los contratos con el OPERATIVO
todo = agregar_tasas_historicas(todo, p0_op)
Xt = a_matriz(todo, categorias_op)
crudo = gbm_op.predict_proba(Xt)[:, 1]
sv_todo = contribuciones(Xt, gbm_op)
punt = todo[["id_contrato", "proceso_de_compra", "nombre_entidad", "nit_entidad", "documento_proveedor",
             "tipo_de_contrato", "modalidad_de_contratacion", "departamento", "orden", "sector",
             "fecha_de_firma", "fin_pactado", "anio_firma", "conjunto", "censurado", "y", "y_adicion", "y_prorroga",
             "log_precio_base", "descuento_adjudicacion", "duracion_pactada_dias", "proveedores_unicos_con",
             "oferente_unico", "ent_tasa_hist", "prov_tasa_hist", "prov_contratos_previos",
             "ent_contratos_previos"]].copy()
punt["precio_base"] = np.expm1(punt.pop("log_precio_base"))
punt["riesgo"] = calibrador_final.predict(crudo)
punt["puntaje_crudo"] = crudo
punt["percentil_en_anio"] = punt.groupby("anio_firma")["puntaje_crudo"].rank(pct=True)
# Motivos en lenguaje claro, con el valor real de cada contrato (comun/explicaciones.py, el mismo de la API).
filas_txt = todo.reindex(columns=list(dict.fromkeys(VARIABLES + ["prov_contratos_previos", "prov_desviaciones_previas",
                                             "ent_contratos_previos", "ent_desviaciones_previas"]))).astype(object)
filas_txt = filas_txt.where(filas_txt.notna(), None).to_dict("records")
# «Lo habitual» en los textos = tasa de la validación del modelo en uso (2025-2026), la misma que muestra el tablero.
habitual_txt = next((r["tasa_base"] for r in (operativo.get("validacion") or {}).get("tabla", [])
                     if r["modelo"] == "LightGBM operativo (2021-2023)"), None)
motivos = [explicar(sv_todo[i], VARIABLES, filas_txt[i], p0_op, 3, habitual=habitual_txt) for i in range(len(punt))]
for j in range(3):
    punt[f"motivo_{j+1}"] = [m[j] if len(m) > j else None for m in motivos]
variables_df = todo[["id_contrato"] + VARIABLES + ["prov_desviaciones_previas", "ent_desviaciones_previas"]].copy()
contrib = pd.DataFrame(sv_todo, columns=VARIABLES)
contrib.insert(0, "id_contrato", punt["id_contrato"].values)

# ------------------------------------------------------------------ guardar
resultado = {
    "fecha_corte": FECHA, "filas": {"entrenamiento": len(ent), "validacion": len(val), "prueba": len(pru)},
    "tasa_base_entrenamiento": p0, "logistica_C": mejor_C, "lightgbm_params": mejores_params,
    "random_forest_params": mejor_rf_params, "busqueda": busqueda, "segundos_busqueda": segundos_busqueda,
    "prueba_2024": tabla, "brier_lightgbm": brier, "por_tipo_lightgbm": por_tipo, "monitoreo": monitoreo,
    "monitoreo_comparable": monitoreo_comparable, "operativo": operativo,
    "curva_k": {"fracciones": fracs.tolist(), **curva_k},
}
(SALIDA / "metricas.json").write_text(json.dumps(resultado, ensure_ascii=False, indent=1))
importancia.to_csv(SALIDA / "importancia_shap.csv", index=False)
punt.to_parquet(SALIDA / "puntajes.parquet", index=False)
contrib.to_parquet(SALIDA / "contribuciones_shap.parquet", index=False)
variables_df.to_parquet(SALIDA / "variables.parquet", index=False)
joblib.dump({"modelo": gbm_op, "calibrador": calibrador_final, "categorias": categorias_op, "p0": p0_op,
             "variables": VARIABLES, "fecha_corte": FECHA, "tipo": "operativo 2021-2023"}, SALIDA / "modelo.joblib")
joblib.dump({"modelo": mejor_gbm, "calibrador": calibrador, "categorias": categorias, "p0": p0,
             "variables": VARIABLES, "fecha_corte": FECHA, "tipo": "evaluación 2021-2022"}, SALIDA / "modelo_evaluacion.joblib")

if os.environ.get("SUBIR_S3", "1") == "1":
    s3 = boto3.client("s3")
    for f in SALIDA.rglob("*"):
        if f.is_file():
            s3.upload_file(str(f), BUCKET, f"artifacts/modelos/fecha_corte={FECHA}/{f.relative_to(SALIDA)}")
log("ENTRENAMIENTO LISTO")
