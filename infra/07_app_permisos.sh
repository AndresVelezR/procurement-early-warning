#!/usr/bin/env bash
# Paso 7 de infraestructura: permisos y firewall del servidor de la aplicación (modelo + API + tablero).
# Dónde corre: tu portátil (control remoto). Crea todo en Do the Thing (<AWS_ACCOUNT_ID>), us-east-2.
# Crea:
#   1. Rol senal-app-ec2 con lo mínimo: leer refined/modelo y el paquete de código; escribir los
#      artefactos del modelo y su log. No puede tocar raw/ ni trusted/.
#   2. Grupo de seguridad senal-app: entrada SOLO desde tu IP actual a 8501 (tablero) y 8000 (API).
#      La base de datos no expone ningún puerto.
set -euo pipefail
export AWS_PROFILE=senal AWS_REGION=us-east-2
CUENTA="$(aws sts get-caller-identity --query Account --output text)"
[ "$CUENTA" = "${AWS_ACCOUNT_ID:?export AWS_ACCOUNT_ID first}" ] || { echo "Cuenta equivocada: $CUENTA" >&2; exit 1; }
BUCKET="senal-temprana-${CUENTA}"
ROL="senal-app-ec2"

aws iam create-role --role-name "$ROL" --tags Key=proyecto,Value=senal-temprana \
  --assume-role-policy-document '{"Version": "2012-10-17", "Statement": [{"Effect": "Allow",
    "Principal": {"Service": "ec2.amazonaws.com"}, "Action": "sts:AssumeRole"}]}' > /dev/null

aws iam put-role-policy --role-name "$ROL" --policy-name app-minima --policy-document "{
  \"Version\": \"2012-10-17\",
  \"Statement\": [
    {\"Sid\": \"ListarRefined\", \"Effect\": \"Allow\", \"Action\": \"s3:ListBucket\",
     \"Resource\": \"arn:aws:s3:::${BUCKET}\",
     \"Condition\": {\"StringLike\": {\"s3:prefix\": [\"refined/modelo/*\", \"artifacts/modelos/*\"]}}},
    {\"Sid\": \"LeerRefinedYCodigo\", \"Effect\": \"Allow\", \"Action\": \"s3:GetObject\",
     \"Resource\": [\"arn:aws:s3:::${BUCKET}/refined/modelo/*\", \"arn:aws:s3:::${BUCKET}/artifacts/app/*\",
                    \"arn:aws:s3:::${BUCKET}/artifacts/modelos/*\"]},
    {\"Sid\": \"EscribirModeloYLog\", \"Effect\": \"Allow\", \"Action\": [\"s3:PutObject\", \"s3:AbortMultipartUpload\"],
     \"Resource\": [\"arn:aws:s3:::${BUCKET}/artifacts/modelos/*\", \"arn:aws:s3:::${BUCKET}/logs/app/*\"]}
  ]
}"
# Para poder enviarle órdenes de actualización (ssm send-command) sin abrir SSH.
aws iam attach-role-policy --role-name "$ROL" --policy-arn arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore
aws iam create-instance-profile --instance-profile-name "$ROL" > /dev/null
aws iam add-role-to-instance-profile --instance-profile-name "$ROL" --role-name "$ROL"

VPC="$(aws ec2 describe-vpcs --filters Name=isDefault,Values=true --query 'Vpcs[0].VpcId' --output text)"
aws ec2 create-security-group --group-name senal-app --vpc-id "$VPC" \
  --description "Senal Temprana: tablero y API solo desde IPs autorizadas" \
  --tag-specifications 'ResourceType=security-group,Tags=[{Key=proyecto,Value=senal-temprana}]' \
  --query GroupId --output text
"$(dirname "$0")/09_permitir_mi_ip.sh"
echo "Listo: rol $ROL y grupo de seguridad senal-app."
