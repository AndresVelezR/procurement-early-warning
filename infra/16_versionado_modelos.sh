#!/bin/bash
# Versionado del bucket: cada vez que se reentrena, el modelo nuevo se escribe en la misma ruta
# (artifacts/modelos/fecha_corte=.../modelo.joblib). Con el versionado de S3 la versión anterior no se pierde:
# queda como "versión no vigente" y se puede recuperar. Para que el costo no crezca sin control, las versiones
# no vigentes se borran a los 90 días.
# Dónde corre: tu portátil (solo configura el bucket). Uso: ./infra/16_versionado_modelos.sh
set -euo pipefail
export AWS_PROFILE=senal AWS_REGION=us-east-2
CUENTA="$(aws sts get-caller-identity --query Account --output text)"
[ "$CUENTA" = "${AWS_ACCOUNT_ID:?export AWS_ACCOUNT_ID first}" ] || { echo "Cuenta equivocada: $CUENTA" >&2; exit 1; }
BUCKET="senal-temprana-${CUENTA}"

aws s3api put-bucket-versioning --bucket "$BUCKET" --versioning-configuration Status=Enabled
aws s3api put-bucket-lifecycle-configuration --bucket "$BUCKET" --lifecycle-configuration '{
  "Rules": [{"ID": "borrar-versiones-viejas-90-dias", "Status": "Enabled", "Filter": {},
             "NoncurrentVersionExpiration": {"NoncurrentDays": 90}}]}'

echo "Versionado: $(aws s3api get-bucket-versioning --bucket "$BUCKET" --query Status --output text)"
echo "Ver las versiones del modelo:"
echo "  aws s3api list-object-versions --bucket $BUCKET --prefix artifacts/modelos/fecha_corte=2026-11-16/modelo.joblib \\"
echo "    --query 'Versions[].[VersionId,LastModified,IsLatest]' --output table"
