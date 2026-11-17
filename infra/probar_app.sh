#!/usr/bin/env bash
# UN CLIC: pruebas de humo contra la app desplegada (las pruebas están en infra/probar_app.py).
set -euo pipefail
export AWS_PROFILE=senal AWS_REGION=us-east-2
aws sts get-caller-identity > /dev/null 2>&1 || aws login --profile senal
IP="$(aws ec2 describe-instances --filters Name=tag:Name,Values=senal-app Name=instance-state-name,Values=running \
      --query 'Reservations[0].Instances[0].PublicIpAddress' --output text)"
[ "$IP" = "None" ] && { echo "Servidor apagado: corre ./infra/abrir_app.sh"; exit 1; }
# Si ya se creó la contraseña del tablero público, también se prueba el acceso HTTPS.
EXTRA=""; aws ssm get-parameter --name /senal-temprana/clave_tablero_hash > /dev/null 2>&1 && EXTRA="publico"
python3 "$(dirname "$0")/probar_app.py" "$IP" $EXTRA
