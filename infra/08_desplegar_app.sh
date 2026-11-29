#!/usr/bin/env bash
# Despliega la aplicación. Primera vez: crea el servidor senal-app. Después: lo actualiza sin recrearlo.
# Uso: ./infra/08_desplegar_app.sh [--entrenar]
# Dónde corre: tu portátil (control remoto). El servidor vive en Do the Thing (<AWS_ACCOUNT_ID>), us-east-2.
set -euo pipefail
cd "$(dirname "$0")/.."
export AWS_PROFILE=senal AWS_REGION=us-east-2
CUENTA="$(aws sts get-caller-identity --query Account --output text)"
[ "$CUENTA" = "${AWS_ACCOUNT_ID:?export AWS_ACCOUNT_ID first}" ] || { echo "Cuenta equivocada: $CUENTA" >&2; exit 1; }
BUCKET="senal-temprana-${CUENTA}"
FECHA="${FECHA_CORTE:-2026-11-16}"
ENTRENAR=0; [ "${1:-}" = "--entrenar" ] && ENTRENAR=1

# 1. Empaquetar el código (sin secretos ni cachés) y subirlo a artifacts/app/.
tar --exclude='app/.env' --exclude='__pycache__' --exclude='*.pyc' -czf /tmp/senal-app.tar.gz app
aws s3 cp /tmp/senal-app.tar.gz "s3://${BUCKET}/artifacts/app/app.tar.gz" --quiet
aws s3 cp app/despliegue/actualizar.sh "s3://${BUCKET}/artifacts/app/actualizar.sh" --quiet

ID="$(aws ec2 describe-instances --filters Name=tag:Name,Values=senal-app Name=instance-state-name,Values=pending,running,stopped \
      --query 'Reservations[0].Instances[0].InstanceId' --output text)"
if [ "$ID" = "None" ]; then
  # 2a. Primera vez: lanzar el servidor. Siempre entrena en el primer arranque.
  #  - t3.large (2 vCPU, 8 GB, ~0,08 USD/h). Disco de 30 GB gp3 (imágenes Docker + base de datos).
  #  - HttpPutResponseHopLimit=2: los contenedores (un "salto" más) pueden pedir las credenciales del rol.
  AMI="$(aws ssm get-parameter --name /aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64 \
         --query Parameter.Value --output text)"
  SG="$(aws ec2 describe-security-groups --filters Name=group-name,Values=senal-app --query 'SecurityGroups[0].GroupId' --output text)"
  ID="$(aws ec2 run-instances --image-id "$AMI" --instance-type t3.large \
    --iam-instance-profile Name=senal-app-ec2 --security-group-ids "$SG" --associate-public-ip-address \
    --metadata-options HttpTokens=required,HttpEndpoint=enabled,HttpPutResponseHopLimit=2 \
    --block-device-mappings 'DeviceName=/dev/xvda,Ebs={VolumeSize=30,VolumeType=gp3,DeleteOnTermination=true}' \
    --tag-specifications "ResourceType=instance,Tags=[{Key=Name,Value=senal-app},{Key=proyecto,Value=senal-temprana}]" \
    --user-data "$(sed -e "s/__BUCKET__/${BUCKET}/" -e "s/__FECHA__/${FECHA}/" app/despliegue/user_data.sh)" \
    --query 'Instances[0].InstanceId' --output text)"
  echo "Servidor lanzado: $ID. Progreso en s3://${BUCKET}/logs/app/primer_arranque.log"
else
  # 2b. Ya existe: enviarle la orden de actualizar (sin SSH, por SSM).
  aws ec2 start-instances --instance-ids "$ID" > /dev/null
  aws ec2 wait instance-status-ok --instance-ids "$ID"
  CMD="$(aws ssm send-command --instance-ids "$ID" --document-name AWS-RunShellScript \
    --timeout-seconds 3600 --parameters "{\"commands\": [
      \"aws s3 cp s3://${BUCKET}/artifacts/app/actualizar.sh /opt/senal/actualizar.sh\",
      \"chmod +x /opt/senal/actualizar.sh\",
      \"AWS_DEFAULT_REGION=us-east-2 ENTRENAR=${ENTRENAR} /opt/senal/actualizar.sh ${BUCKET} ${FECHA}\"],
      \"executionTimeout\": [\"7200\"]}" \
    --query Command.CommandId --output text)"
  echo "Actualización enviada (comando $CMD). Progreso en s3://${BUCKET}/logs/app/despliegue.log"
fi
aws ec2 wait instance-running --instance-ids "$ID"
IP="$(aws ec2 describe-instances --instance-ids "$ID" --query 'Reservations[0].Instances[0].PublicIpAddress' --output text)"
echo "Tablero: http://${IP}:8501   API: http://${IP}:8000/docs"
