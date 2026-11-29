#!/usr/bin/env bash
# Paso 2 de infraestructura: permisos y red para la máquina de ingesta.
# Dónde corre: tu portátil (control remoto). Crea todo en Do the Thing (<AWS_ACCOUNT_ID>), us-east-2.
# Crea:
#   1. Un ROL de IAM (el "uniforme" de la máquina) con lo mínimo: leer su script, leer el token,
#      escribir en raw/ y en logs/ingesta/. Nada más (mínimo privilegio).
#   2. Un PERFIL DE INSTANCIA: el "gancho" con el que EC2 se pone ese rol.
#   3. Un GRUPO DE SEGURIDAD sin reglas de entrada: nadie desde internet puede conectarse a la máquina.
#      La máquina sí puede salir (a datos.gov.co y a S3).
set -euo pipefail
export AWS_PROFILE=senal AWS_REGION=us-east-2
CUENTA="$(aws sts get-caller-identity --query Account --output text)"
[ "$CUENTA" = "${AWS_ACCOUNT_ID:?export AWS_ACCOUNT_ID first}" ] || { echo "Cuenta equivocada: $CUENTA" >&2; exit 1; }
BUCKET="senal-temprana-${CUENTA}"
ROL="senal-ingesta-ec2"
PARAM_TOKEN="/senal-temprana/socrata_app_token"

# 1a. Política de confianza: QUIÉN puede ponerse el uniforme. Solo el servicio EC2.
aws iam create-role --role-name "$ROL" \
  --tags Key=proyecto,Value=senal-temprana \
  --assume-role-policy-document '{
    "Version": "2012-10-17",
    "Statement": [{"Effect": "Allow", "Principal": {"Service": "ec2.amazonaws.com"}, "Action": "sts:AssumeRole"}]
  }' > /dev/null

# 1b. Política de permisos: QUÉ puede hacer quien lleva el uniforme.
aws iam put-role-policy --role-name "$ROL" --policy-name ingesta-minima --policy-document "{
  \"Version\": \"2012-10-17\",
  \"Statement\": [
    {\"Sid\": \"LeerSuScript\", \"Effect\": \"Allow\", \"Action\": \"s3:GetObject\",
     \"Resource\": \"arn:aws:s3:::${BUCKET}/artifacts/ingesta/*\"},
    {\"Sid\": \"EscribirRawYLogs\", \"Effect\": \"Allow\",
     \"Action\": [\"s3:PutObject\", \"s3:AbortMultipartUpload\"],
     \"Resource\": [\"arn:aws:s3:::${BUCKET}/raw/*\", \"arn:aws:s3:::${BUCKET}/logs/ingesta/*\"]},
    {\"Sid\": \"LeerToken\", \"Effect\": \"Allow\", \"Action\": \"ssm:GetParameter\",
     \"Resource\": \"arn:aws:ssm:${AWS_REGION}:${CUENTA}:parameter${PARAM_TOKEN}\"}
  ]
}"

# 1c. Permiso administrado por AWS para poder "asomarse" a la máquina desde la consola (Session Manager)
#     sin abrir puertos ni usar llaves SSH. Solo sirve para diagnosticar si algo falla.
aws iam attach-role-policy --role-name "$ROL" \
  --policy-arn arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore

# 2. Perfil de instancia (EC2 no recibe roles directamente, sino a través de este contenedor).
aws iam create-instance-profile --instance-profile-name "$ROL" > /dev/null
aws iam add-role-to-instance-profile --instance-profile-name "$ROL" --role-name "$ROL"

# 3. Grupo de seguridad (firewall) en la red por defecto: sin reglas de entrada.
VPC="$(aws ec2 describe-vpcs --filters Name=isDefault,Values=true --query 'Vpcs[0].VpcId' --output text)"
aws ec2 create-security-group --group-name senal-ingesta-sin-entrada --vpc-id "$VPC" \
  --description "Ingesta SECOP: sin trafico de entrada, solo salida" \
  --tag-specifications 'ResourceType=security-group,Tags=[{Key=proyecto,Value=senal-temprana}]' \
  --query GroupId --output text

echo "Listo: rol $ROL, perfil de instancia y grupo de seguridad creados."
