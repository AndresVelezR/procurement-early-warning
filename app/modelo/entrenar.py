"""
Fase 3 - Modelado. Corre dentro del contenedor "entrenamiento" en el EC2 de la aplicación.

Lee refined (S3), entrena y compara:
  1. Azar                 -> la referencia mínima (precisión = tasa base).
  2. Regla: tipo          -> ordenar por la tasa histórica del tipo de contrato.
  3. Regla: entidad       -> ordenar por la tasa histórica de la entidad (línea base de la propuesta).
  4. Regresión logística  -> modelo lineal e interpretable.
  5. LightGBM             -> árboles potenciados por gradiente (el estado del arte en datos tabulares).
Partición temporal: entrena 2021-2022, elige hiperparámetros con 2023, evalúa UNA vez en 2024.
El modelo desplegado es exactamente el evaluado (entrenado con 2021-2022), calibrado con 2023.

Salidas: /modelos/ (volumen compartido con la API) y s3://<bucket>/artifacts/modelos/fecha_corte=<f>/
"""
import json
import os
import sys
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
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, precision_recall_curve, roc_auc_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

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

mejor_lr, mejor_ap = None, -1
for C in (0.05, 0.3, 1.0):
    lr = Pipeline([("pre", pre), ("lr", LogisticRegression(C=C, max_iter=3000))]).fit(a_obj(Xe), ye)
    ap = average_precision_score(yv, lr.predict_proba(a_obj(Xv))[:, 1])
    log(f"logística C={C}: PR-AUC validación={ap:.4f}")
    if ap > mejor_ap:
        mejor_lr, mejor_ap, mejor_C = lr, ap, C


# ------------------------------------------------------------------ LightGBM
mejor_gbm, mejor_ap, mejores_params = None, -1, None
for hojas in (31, 63):
    for min_hijos in (50, 200):
        params = dict(n_estimators=3000, learning_rate=0.03, num_leaves=hojas, min_child_samples=min_hijos,
                      subsample=0.8, subsample_freq=1, colsample_bytree=0.8, reg_lambda=1.0,
                      metric="average_precision", random_state=SEMILLA, verbose=-1)
        m = lgb.LGBMClassifier(**params)
        # Freno temprano: deja de agregar árboles cuando la PR-AUC de 2023 no mejora en 150 rondas.
        m.fit(Xe, ye, eval_set=[(Xv, yv)], callbacks=[lgb.early_stopping(150, verbose=False)])
        ap = average_precision_score(yv, m.predict_proba(Xv)[:, 1])
        log(f"LightGBM hojas={hojas} min_hijos={min_hijos} árboles={m.best_iteration_}: PR-AUC validación={ap:.4f}")
        if ap > mejor_ap:
            mejor_gbm, mejor_ap, mejores_params = m, ap, {**params, "n_estimators": m.best_iteration_}

# Calibración: convierte el puntaje en una probabilidad "honesta" (si dice 30 %, ~30 de 100 se desvían).
# Se ajusta con 2023, que el modelo no usó para aprender.
calibrador = IsotonicRegression(out_of_bounds="clip").fit(mejor_gbm.predict_proba(Xv)[:, 1], yv)


# ------------------------------------------------------------------ evaluación en PRUEBA (2024), una vez
s_gbm_crudo = mejor_gbm.predict_proba(Xp)[:, 1]
s_gbm = calibrador.predict(s_gbm_crudo)
puntajes_prueba = {**reglas(pru), "Regresión logística": mejor_lr.predict_proba(a_obj(Xp))[:, 1],
                   "LightGBM": s_gbm_crudo}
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
             "LightGBM": mejor_gbm.predict_proba(Xm)[:, 1]}
    monitoreo = {"n": int(len(mon)), "anios": sorted(mon["anio_firma"].unique().tolist()),
                 "tabla": [metricas(ym, s, n) for n, s in s_mon.items()],
                 "brier_calibrado": float(brier_score_loss(ym, calibrador.predict(s_mon["LightGBM"])))}
    g = [r for r in monitoreo["tabla"] if r["modelo"] == "LightGBM"][0]
    log(f"MONITOREO {monitoreo['anios']} n={len(mon)}: PR-AUC={g['pr_auc']:.3f} P@10%={g['precision_top10']:.3f} "
        f"tasa base={g['tasa_base']:.3f}")

# Curva de precisión según cuántos contratos se auditan (la decisión de negocio).
fracs = np.linspace(0.01, 0.5, 50)
curva_k = {n: [precision_en_k(yp, puntajes_prueba[n], f)[0] for f in fracs]
           for n in ("Azar", "Regla: historial de la entidad", "Regresión logística", "LightGBM")}

# ------------------------------------------------------------------ SHAP
def contribuciones(X):
    # Valores SHAP exactos de árboles (TreeSHAP) calculados por LightGBM con los árboles del modelo elegido.
    # Última columna = valor esperado (se descarta). Unidades: log-odds.
    return mejor_gbm.predict(X, pred_contrib=True)[:, :-1]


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

# ------------------------------------------------------------------ puntuar todos los contratos del alcance
Xt = a_matriz(todo, categorias)
crudo = mejor_gbm.predict_proba(Xt)[:, 1]
sv_todo = contribuciones(Xt)
punt = todo[["id_contrato", "proceso_de_compra", "nombre_entidad", "nit_entidad", "documento_proveedor",
             "tipo_de_contrato", "modalidad_de_contratacion", "departamento", "orden", "sector",
             "fecha_de_firma", "fin_pactado", "anio_firma", "conjunto", "censurado", "y", "y_adicion", "y_prorroga",
             "log_precio_base", "descuento_adjudicacion", "duracion_pactada_dias", "proveedores_unicos_con",
             "oferente_unico", "ent_tasa_hist", "prov_tasa_hist", "prov_contratos_previos",
             "ent_contratos_previos"]].copy()
punt["precio_base"] = np.expm1(punt.pop("log_precio_base"))
punt["riesgo"] = calibrador.predict(crudo)
punt["puntaje_crudo"] = crudo
punt["percentil_en_anio"] = punt.groupby("anio_firma")["puntaje_crudo"].rank(pct=True)
# Motivos en lenguaje claro, con el valor real de cada contrato (comun/explicaciones.py, el mismo de la API).
filas_txt = todo.reindex(columns=VARIABLES + ["prov_contratos_previos", "prov_desviaciones_previas",
                                             "ent_contratos_previos", "ent_desviaciones_previas"]).astype(object)
filas_txt = filas_txt.where(filas_txt.notna(), None).to_dict("records")
motivos = [explicar(sv_todo[i], VARIABLES, filas_txt[i], p0, 3) for i in range(len(punt))]
for j in range(3):
    punt[f"motivo_{j+1}"] = [m[j] if len(m) > j else None for m in motivos]
variables_df = todo[["id_contrato"] + VARIABLES + ["prov_desviaciones_previas", "ent_desviaciones_previas"]].copy()
contrib = pd.DataFrame(sv_todo, columns=VARIABLES)
contrib.insert(0, "id_contrato", punt["id_contrato"].values)

# ------------------------------------------------------------------ guardar
resultado = {
    "fecha_corte": FECHA, "filas": {"entrenamiento": len(ent), "validacion": len(val), "prueba": len(pru)},
    "tasa_base_entrenamiento": p0, "logistica_C": mejor_C, "lightgbm_params": mejores_params,
    "prueba_2024": tabla, "brier_lightgbm": brier, "por_tipo_lightgbm": por_tipo, "monitoreo": monitoreo,
    "curva_k": {"fracciones": fracs.tolist(), **curva_k},
}
(SALIDA / "metricas.json").write_text(json.dumps(resultado, ensure_ascii=False, indent=1))
importancia.to_csv(SALIDA / "importancia_shap.csv", index=False)
punt.to_parquet(SALIDA / "puntajes.parquet", index=False)
contrib.to_parquet(SALIDA / "contribuciones_shap.parquet", index=False)
variables_df.to_parquet(SALIDA / "variables.parquet", index=False)
joblib.dump({"modelo": mejor_gbm, "calibrador": calibrador, "categorias": categorias, "p0": p0,
             "variables": VARIABLES, "fecha_corte": FECHA}, SALIDA / "modelo.joblib")

if os.environ.get("SUBIR_S3", "1") == "1":
    s3 = boto3.client("s3")
    for f in SALIDA.rglob("*"):
        if f.is_file():
            s3.upload_file(str(f), BUCKET, f"artifacts/modelos/fecha_corte={FECHA}/{f.relative_to(SALIDA)}")
log("ENTRENAMIENTO LISTO")
