#!/usr/bin/env bash
# Paso 10: permisos extra del servidor de la app para la operación EN VIVO (consulta y actualización diaria).
#   - Leer la foto del historial de entidades y proveedores (refined/historial_actores).
#   - Leer la sal de seudónimos: un proveedor consultado en vivo debe recibir el MISMO código que en el
#     entrenamiento, o su historial no cruzaría.
#   - Leer el token de datos.gov.co: consultas con token tienen más cupo y prioridad.
set -euo pipefail
export AWS_PROFILE=senal AWS_REGION=us-east-2
CUENTA="$(aws sts get-caller-identity --query Account --output text)"
[ "$CUENTA" = "${AWS_ACCOUNT_ID:?export AWS_ACCOUNT_ID first}" ] || { echo "Cuenta equivocada: $CUENTA" >&2; exit 1; }
BUCKET="senal-temprana-${CUENTA}"
aws iam put-role-policy --role-name senal-app-ec2 --policy-name app-en-linea --policy-document "{
  \"Version\": \"2012-10-17\",
  \"Statement\": [
    {\"Sid\": \"ListarHistorial\", \"Effect\": \"Allow\", \"Action\": \"s3:ListBucket\", \"Resource\": \"arn:aws:s3:::${BUCKET}\",
     \"Condition\": {\"StringLike\": {\"s3:prefix\": [\"refined/historial_actores/*\"]}}},
    {\"Sid\": \"LeerHistorial\", \"Effect\": \"Allow\", \"Action\": \"s3:GetObject\",
     \"Resource\": \"arn:aws:s3:::${BUCKET}/refined/historial_actores/*\"},
    {\"Sid\": \"LeerSalYToken\", \"Effect\": \"Allow\", \"Action\": \"ssm:GetParameter\",
     \"Resource\": [\"arn:aws:ssm:${AWS_REGION}:${CUENTA}:parameter/senal-temprana/sal_seudonimos\",
                    \"arn:aws:ssm:${AWS_REGION}:${CUENTA}:parameter/senal-temprana/socrata_app_token\"]}
  ]
}"
echo "Listo: política app-en-linea en senal-app-ec2."
