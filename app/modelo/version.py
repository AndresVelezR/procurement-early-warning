"""
Ficha de versión del modelo: qué archivo es (huella SHA-256), cuándo se entrenó, con qué configuración y con qué
resultado. Junto con el versionado de S3 (infra/16_versionado_modelos.sh) permite saber qué modelo está puntuando y
recuperar uno anterior. Corre en el servidor, en el contenedor "entrenamiento", después de entrenar.py.
Salida: /modelos/version_modelo.json y la misma ruta en S3 (artifacts/modelos/fecha_corte=<f>/).
Uso: docker compose --profile entrenamiento run --rm entrenamiento python modelo/version.py
"""
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path

import boto3

BUCKET, FECHA = os.environ["BUCKET"], os.environ["FECHA_CORTE"]
SALIDA = Path(os.environ.get("DIR_MODELOS", "/modelos"))


def huella(ruta):
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        for bloque in iter(lambda: f.read(1 << 20), b""):
            h.update(bloque)
    return h.hexdigest()


m = json.loads((SALIDA / "metricas.json").read_text())
lgbm = next(r for r in m["prueba_2024"] if r["modelo"] == "LightGBM")
ficha = {
    "fecha_corte": FECHA,
    "modelos_escritos_utc": datetime.fromtimestamp((SALIDA / "modelo.joblib").stat().st_mtime, timezone.utc).isoformat(),
    "archivos": {f: {"sha256": huella(SALIDA / f), "bytes": (SALIDA / f).stat().st_size}
                 for f in ("modelo.joblib", "modelo_evaluacion.joblib")},
    "modelo.joblib": "operativo: entrena 2021-2023, calibra " + str(m["operativo"].get("calibracion_usada")),
    "modelo_evaluacion.joblib": "evaluación: entrena 2021-2022, elige con 2023, prueba única 2024",
    "lightgbm_params": m["lightgbm_params"],
    "prueba_2024": {"pr_auc": lgbm["pr_auc"], "precision_top10": lgbm["precision_top10"]},
}
(SALIDA / "version_modelo.json").write_text(json.dumps(ficha, ensure_ascii=False, indent=1))
if os.environ.get("SUBIR_S3", "1") == "1":
    boto3.client("s3").upload_file(str(SALIDA / "version_modelo.json"), BUCKET,
                                   f"artifacts/modelos/fecha_corte={FECHA}/version_modelo.json")
print(json.dumps(ficha["archivos"], indent=1))
print("VERSIÓN LISTA")
