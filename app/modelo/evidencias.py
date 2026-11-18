"""
Copia al volumen del modelo (/modelos) la evidencia que se genera FUERA del servidor, para que la API la sirva:
  eda.json   EDA orientado a hipótesis (spark/eda.py en EMR Serverless).
  lago.json  catálogo, consultas de Athena y corridas de la orquestación.
Ambos los deja infra/15_evidencia_lago.sh en artifacts/modelos/fecha_corte=<f>/evidencia/ (la única carpeta de
artefactos que el rol del servidor puede leer: no hace falta ampliar sus permisos).
Corre en el servidor en cada despliegue (con o sin reentrenamiento). Si una evidencia no existe, avisa y sigue.
"""
import json
import os
from pathlib import Path

import boto3

BUCKET, FECHA = os.environ["BUCKET"], os.environ["FECHA_CORTE"]
SALIDA = Path(os.environ.get("DIR_MODELOS", "/modelos"))
s3 = boto3.client("s3")
base = f"artifacts/modelos/fecha_corte={FECHA}/evidencia"
for nombre in ("eda.json", "lago.json"):
    try:
        texto = s3.get_object(Bucket=BUCKET, Key=f"{base}/{nombre}")["Body"].read().decode("utf-8")
    except Exception as e:  # noqa: BLE001 (falta el archivo o el permiso: se avisa y se sigue)
        print(f"AVISO: no hay {nombre} en s3://{BUCKET}/{base}/ ({type(e).__name__})", flush=True)
        continue
    json.loads(texto)                                      # valida antes de reemplazar
    (SALIDA / nombre).write_text(texto)
    print(f"{nombre}: copiado ({len(texto):,} bytes)", flush=True)
