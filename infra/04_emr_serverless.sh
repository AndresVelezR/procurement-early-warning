#!/usr/bin/env bash
# Paso 4 de infraestructura: el motor de Spark (Amazon EMR Serverless).
# Dónde corre: tu portátil (control remoto). Crea todo en Do the Thing (<AWS_ACCOUNT_ID>), us-east-2.
#
# Por qué EMR Serverless y no un clúster EMR clásico:
#   - Con un clúster clásico tú alquilas máquinas y pagas mientras estén prendidas, trabajen o no.
#     El riesgo de costo número uno en la nube es el clúster olvidado.
#   - Serverless: AWS presta las máquinas solo mientras corre un trabajo (job) y las devuelve.
#     Pagas por vCPU-hora y GB-hora usados. Es el mismo Spark de EMR, sin administrar servidores.
# Crea:
#   1. Rol de ejecución "senal-emr-job": el uniforme que se pone Spark. Lee raw/ y artifacts/,
#      escribe solo en trusted/, refined/, artifacts/perfiles/ y logs/emr/.
#   2. La "aplicación" senal-spark: la configuración del motor, con dos seguros de costo:
#      se apaga sola tras 5 min sin trabajo y tiene un tope máximo de capacidad.
set -euo pipefail
export AWS_PROFILE=senal AWS_REGION=us-east-2
CUENTA="$(aws sts get-caller-identity --query Account --output text)"
[ "$CUENTA" = "${AWS_ACCOUNT_ID:?export AWS_ACCOUNT_ID first}" ] || { echo "Cuenta equivocada: $CUENTA" >&2; exit 1; }
BUCKET="senal-temprana-${CUENTA}"
ROL="senal-emr-job"

aws iam create-role --role-name "$ROL" --tags Key=proyecto,Value=senal-temprana \
  --assume-role-policy-document '{
    "Version": "2012-10-17",
    "Statement": [{"Effect": "Allow", "Principal": {"Service": "emr-serverless.amazonaws.com"}, "Action": "sts:AssumeRole"}]
  }' > /dev/null

aws iam put-role-policy --role-name "$ROL" --policy-name spark-datalake --policy-document "{
  \"Version\": \"2012-10-17\",
  \"Statement\": [
    {\"Sid\": \"ListarBucket\", \"Effect\": \"Allow\", \"Action\": \"s3:ListBucket\",
     \"Resource\": \"arn:aws:s3:::${BUCKET}\"},
    {\"Sid\": \"LeerRawYCodigo\", \"Effect\": \"Allow\", \"Action\": \"s3:GetObject\",
     \"Resource\": \"arn:aws:s3:::${BUCKET}/*\"},
    {\"Sid\": \"EscribirZonasProcesadas\", \"Effect\": \"Allow\",
     \"Action\": [\"s3:PutObject\", \"s3:DeleteObject\", \"s3:AbortMultipartUpload\"],
     \"Resource\": [\"arn:aws:s3:::${BUCKET}/trusted/*\", \"arn:aws:s3:::${BUCKET}/refined/*\",
                    \"arn:aws:s3:::${BUCKET}/artifacts/perfiles/*\", \"arn:aws:s3:::${BUCKET}/logs/emr/*\"]}
  ]
}"

# Aplicación Spark. emr-7.14.0 = versión más reciente de EMR disponible (Spark 3.5).
aws emr-serverless create-application --name senal-spark --type SPARK --release-label emr-7.14.0 \
  --auto-stop-configuration enabled=true,idleTimeoutMinutes=5 \
  --maximum-capacity cpu=48vCPU,memory=192GB,disk=1000GB \
  --tags proyecto=senal-temprana \
  --query applicationId --output text
