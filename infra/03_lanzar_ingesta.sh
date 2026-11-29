#!/usr/bin/env bash
# Paso 3 de infraestructura: lanzar la máquina EC2 efímera que llena raw/.
# Dónde corre: tu portátil (control remoto). La máquina se crea en Do the Thing (<AWS_ACCOUNT_ID>), us-east-2.
# Requisitos: 01_s3_datalake.sh y 02_ingesta_permisos.sh ya corridos, y el token guardado en SSM.
set -euo pipefail
cd "$(dirname "$0")/.."
export AWS_PROFILE=senal AWS_REGION=us-east-2
CUENTA="$(aws sts get-caller-identity --query Account --output text)"
[ "$CUENTA" = "${AWS_ACCOUNT_ID:?export AWS_ACCOUNT_ID first}" ] || { echo "Cuenta equivocada: $CUENTA" >&2; exit 1; }
BUCKET="senal-temprana-${CUENTA}"
FECHA="${FECHA_CORTE:-$(date -u +%F)}"       # fecha de corte = hoy (UTC), salvo que se indique otra

# Guarda: no lanzar si el token no está en SSM (la máquina fallaría a mitad de camino).
aws ssm get-parameter --name /senal-temprana/socrata_app_token --query Parameter.Name --output text > /dev/null

# Guarda: raw es inmutable. Si ya existe esta fecha de corte, no se sobrescribe.
if aws s3 ls "s3://${BUCKET}/raw/contratos/fecha_corte=${FECHA}/" > /dev/null 2>&1; then
  echo "Ya existe raw para fecha_corte=${FECHA}; no se sobrescribe." >&2; exit 1
fi

# 1. Subir el script a artifacts/ (de ahí lo lee la máquina).
aws s3 cp ingesta/ingesta_socrata.py "s3://${BUCKET}/artifacts/ingesta/ingesta_socrata.py"

# 2. Ingredientes del lanzamiento.
AMI="$(aws ssm get-parameter --name /aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64 \
       --query Parameter.Value --output text)"          # Amazon Linux 2023, la versión más reciente
SG="$(aws ec2 describe-security-groups --filters Name=group-name,Values=senal-ingesta-sin-entrada \
       --query 'SecurityGroups[0].GroupId' --output text)"
USER_DATA="$(sed -e "s/__BUCKET__/${BUCKET}/" -e "s/__FECHA__/${FECHA}/" ingesta/user_data.sh)"

# 3. Lanzar.
#  - t3.large: 2 CPU y 8 GB de RAM (~0,08 USD/hora). La ingesta espera más a la red que a la CPU.
#  - instance-initiated-shutdown-behavior=terminate: cuando la máquina se apaga, AWS la destruye.
#  - HttpTokens=required: obliga a IMDSv2, la forma segura de que la máquina pida sus credenciales.
#  - Disco de 20 GB gp3 que se borra con la máquina.
aws ec2 run-instances \
  --image-id "$AMI" --instance-type t3.large \
  --iam-instance-profile Name=senal-ingesta-ec2 \
  --security-group-ids "$SG" \
  --associate-public-ip-address \
  --instance-initiated-shutdown-behavior terminate \
  --metadata-options HttpTokens=required,HttpEndpoint=enabled \
  --block-device-mappings 'DeviceName=/dev/xvda,Ebs={VolumeSize=20,VolumeType=gp3,DeleteOnTermination=true}' \
  --tag-specifications "ResourceType=instance,Tags=[{Key=Name,Value=senal-ingesta-${FECHA}},{Key=proyecto,Value=senal-temprana}]" \
  --user-data "$USER_DATA" \
  --query 'Instances[0].InstanceId' --output text
