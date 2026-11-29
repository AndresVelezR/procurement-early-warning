#!/usr/bin/env bash
# Paso 1 de infraestructura: el data lake (la "bodega") en S3.
# Dónde corre: tu portátil, como control remoto. Crea el bucket en la cuenta Do the Thing (<AWS_ACCOUNT_ID>), región us-east-2.
# Requisito: haber hecho `aws login --profile senal --region us-east-2`.
set -euo pipefail                      # si un comando falla, el script se detiene (no sigue a ciegas)

PERFIL="senal"
REGION="us-east-2"
CUENTA="$(aws sts get-caller-identity --profile "$PERFIL" --query Account --output text)"
BUCKET="senal-temprana-${CUENTA}"      # los nombres de bucket son únicos en TODO AWS; el número de cuenta lo garantiza

# Guarda de seguridad: solo seguimos si estamos en Do the Thing.
if [ "$CUENTA" != "${AWS_ACCOUNT_ID:?export AWS_ACCOUNT_ID first}" ]; then
  echo "Cuenta equivocada: $CUENTA. Debe ser ${AWS_ACCOUNT_ID} (Do the Thing)." >&2
  exit 1
fi

# 1. Crear el bucket en Ohio. Fuera de us-east-1, AWS exige decir la región dos veces (es una rareza histórica de la API).
aws s3api create-bucket --profile "$PERFIL" --region "$REGION" \
  --bucket "$BUCKET" \
  --create-bucket-configuration LocationConstraint="$REGION"

# 2. Etiquetas: permiten ver en la factura cuánto cuesta este proyecto.
aws s3api put-bucket-tagging --profile "$PERFIL" --bucket "$BUCKET" \
  --tagging 'TagSet=[{Key=proyecto,Value=senal-temprana}]'

# 3. Las "carpetas" (en S3 son prefijos del nombre del archivo; se crean para que se vean en la consola).
for prefijo in raw/ trusted/ refined/ artifacts/ logs/; do
  aws s3api put-object --profile "$PERFIL" --bucket "$BUCKET" --key "$prefijo" > /dev/null
done

# 4. Comprobaciones: bloqueo de acceso público y cifrado (AWS los activa por defecto; aquí lo verificamos, no lo suponemos).
aws s3api get-public-access-block --profile "$PERFIL" --bucket "$BUCKET"
aws s3api get-bucket-encryption   --profile "$PERFIL" --bucket "$BUCKET" \
  --query 'ServerSideEncryptionConfiguration.Rules[0].ApplyServerSideEncryptionByDefault'
aws s3 ls --profile "$PERFIL" "s3://$BUCKET/"
echo "Listo: s3://$BUCKET"
