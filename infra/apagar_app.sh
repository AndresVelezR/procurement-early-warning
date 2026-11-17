#!/usr/bin/env bash
# UN CLIC: apaga el servidor para no gastar créditos (~2 USD/día encendido). Los datos y el modelo se
# conservan (disco y S3). Se vuelve a encender con ./infra/abrir_app.sh (con la IP fija de 11_acceso_publico.sh,
# la dirección no cambia).
set -euo pipefail
export AWS_PROFILE=senal AWS_REGION=us-east-2
aws sts get-caller-identity > /dev/null 2>&1 || aws login --profile senal
ID="$(aws ec2 describe-instances --filters Name=tag:Name,Values=senal-app Name=instance-state-name,Values=running,pending \
      --query 'Reservations[0].Instances[0].InstanceId' --output text)"
[ "$ID" = "None" ] && { echo "El servidor ya está apagado."; exit 0; }
aws ec2 stop-instances --instance-ids "$ID" > /dev/null
aws ec2 wait instance-stopped --instance-ids "$ID"
echo "Servidor apagado. Encenderlo: ./infra/abrir_app.sh"
