#!/usr/bin/env bash
# UN CLIC: enciende el servidor (si está apagado), deja entrar tu IP actual, espera a que la app
# responda y abre el tablero y la API en tu navegador.
# Dónde corre: tu portátil. El servidor vive en Do the Thing (<AWS_ACCOUNT_ID>), us-east-2.
set -euo pipefail
cd "$(dirname "$0")/.."
export AWS_PROFILE=senal AWS_REGION=us-east-2
aws sts get-caller-identity > /dev/null 2>&1 || { echo "Sesión de AWS vencida: abriendo el inicio de sesión..."; aws login --profile senal; }
ID="$(aws ec2 describe-instances --filters Name=tag:Name,Values=senal-app Name=instance-state-name,Values=pending,running,stopping,stopped \
      --query 'Reservations[0].Instances[0].InstanceId' --output text)"
[ "$ID" != "None" ] || { echo "No existe el servidor senal-app. Créalo con ./infra/08_desplegar_app.sh"; exit 1; }
ESTADO="$(aws ec2 describe-instances --instance-ids "$ID" --query 'Reservations[0].Instances[0].State.Name' --output text)"
if [ "$ESTADO" != "running" ]; then
  echo "1/4 Encendiendo el servidor (estaba: $ESTADO)..."
  [ "$ESTADO" = "stopping" ] && aws ec2 wait instance-stopped --instance-ids "$ID"
  aws ec2 start-instances --instance-ids "$ID" > /dev/null
  aws ec2 wait instance-running --instance-ids "$ID"
else
  echo "1/4 El servidor ya estaba encendido."
fi
echo "2/4 Dejando entrar solo tu IP actual..."
./infra/09_permitir_mi_ip.sh | sed -E 's/[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+/<tu IP>/'
IP="$(aws ec2 describe-instances --instance-ids "$ID" --query 'Reservations[0].Instances[0].PublicIpAddress' --output text)"
echo "3/4 Esperando a que la app responda (los contenedores arrancan solos, ~1-2 min)..."
for i in $(seq 1 60); do
  curl -fs --max-time 5 "http://${IP}:8000/salud" > /dev/null && curl -fs --max-time 5 "http://${IP}:8501/_stcore/health" > /dev/null && break
  sleep 5
done
curl -fs --max-time 5 "http://${IP}:8000/salud" || { echo "La app no respondió. Revisa s3://senal-temprana-${AWS_ACCOUNT_ID}/logs/app/"; exit 1; }
echo
echo "4/4 Listo."
echo "   Tablero:           http://${IP}:8501"
echo "   API (documentada): http://${IP}:8000/docs"
if aws ssm get-parameter --name /senal-temprana/clave_tablero_hash > /dev/null 2>&1; then
  echo "   Desde cualquier red (con contraseña, usuario auditor): https://$(echo "$IP" | tr . -).sslip.io"
fi
if [ "${NO_ABRIR:-0}" != 1 ] && command -v xdg-open > /dev/null; then
  xdg-open "http://${IP}:8501" > /dev/null 2>&1 &
  xdg-open "http://${IP}:8000/docs" > /dev/null 2>&1 &
fi
