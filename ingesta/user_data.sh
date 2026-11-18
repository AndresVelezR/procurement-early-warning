#!/bin/bash
# "User data": lo que la máquina EC2 ejecuta sola apenas prende, como root.
# La máquina nace, hace la ingesta, sube su bitácora (log) a S3 y se apaga. Al apagarse, AWS la
# DESTRUYE (así se configura al lanzarla), así que no queda nada cobrando.
# __BUCKET__ y __FECHA__ los reemplaza infra/03_lanzar_ingesta.sh antes de lanzar.
set -uxo pipefail
BUCKET="__BUCKET__"
FECHA="__FECHA__"
LOG=/var/log/ingesta.log
export AWS_DEFAULT_REGION=us-east-2   # boto3 no adivina la región dentro de EC2: hay que decírsela
exec > >(tee -a "$LOG") 2>&1          # todo lo que se imprima queda también en el archivo de log

# Pase lo que pase (éxito o error), al salir: subir el log y apagar la máquina.
terminar() {
  aws s3 cp "$LOG" "s3://${BUCKET}/logs/ingesta/fecha_corte=${FECHA}/ingesta.log" || true
  shutdown -h now
}
trap terminar EXIT

# Perro guardián: si algo se cuelga, la máquina se apaga sola a las 4 horas igual.
shutdown -h +240

# Entorno virtual de Python: aísla las librerías del proyecto de las del sistema operativo.
# Python 3.11 (el 3.9 que trae el sistema ya no tiene soporte de boto3).
dnf install -y python3.11
python3.11 -m venv /opt/venv
/opt/venv/bin/pip install --quiet requests boto3
aws s3 cp "s3://${BUCKET}/artifacts/ingesta/ingesta_socrata.py" /opt/ingesta_socrata.py

/opt/venv/bin/python /opt/ingesta_socrata.py \
  --bucket "$BUCKET" --fecha-corte "$FECHA" \
  --token-ssm /senal-temprana/socrata_app_token \
  --hilos 18
CODIGO=$?
echo "CODIGO_SALIDA=$CODIGO"

# Si la descarga terminó con todos los conteos cuadrados (_SUCCESS en los tres datasets), dispara la capa por lotes:
# trusted → refined → catálogo → reentrenar (infra/14_orquestacion.sh). Si falla el disparo, la ingesta igual quedó bien.
if [ "$CODIGO" = "0" ]; then
  aws stepfunctions start-execution \
    --state-machine-arn "arn:aws:states:us-east-2:${BUCKET##*-}:stateMachine:senal-pipeline-lotes" \
    --name "corte-${FECHA}" --input "{\"fecha_corte\": \"${FECHA}\", \"reentrenar\": true, \"max_ejecutores\": 10}" || true
fi
