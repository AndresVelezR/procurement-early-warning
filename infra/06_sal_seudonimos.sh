#!/usr/bin/env bash
# Paso 6 de infraestructura: la "sal" secreta para seudonimizar documentos de proveedores.
# Dónde corre: tu portátil (control remoto). Cuenta Do the Thing (<AWS_ACCOUNT_ID>), us-east-2.
# Qué es la sal: un valor aleatorio que se mezcla con cada documento antes de pasarlo por SHA-256.
# Sin sal, cualquiera podría calcular el hash de todas las cédulas posibles y "deshacer" el seudónimo.
# La sal se genera aquí al azar, se guarda cifrada en SSM y nadie necesita conocerla.
set -euo pipefail
export AWS_PROFILE=senal AWS_REGION=us-east-2
CUENTA="$(aws sts get-caller-identity --query Account --output text)"
[ "$CUENTA" = "${AWS_ACCOUNT_ID:?export AWS_ACCOUNT_ID first}" ] || { echo "Cuenta equivocada: $CUENTA" >&2; exit 1; }
PARAM="/senal-temprana/sal_seudonimos"

# Solo se crea si no existe: si cambiara, los seudónimos de una corrida no coincidirían con los de otra.
if ! aws ssm get-parameter --name "$PARAM" > /dev/null 2>&1; then
  aws ssm put-parameter --name "$PARAM" --type SecureString \
    --value "$(python3 -c 'import secrets; print(secrets.token_hex(32))')" \
    --tags Key=proyecto,Value=senal-temprana > /dev/null
fi

# El rol de Spark puede leer SOLO este parámetro.
aws iam put-role-policy --role-name senal-emr-job --policy-name leer-sal --policy-document "{
  \"Version\": \"2012-10-17\",
  \"Statement\": [{\"Effect\": \"Allow\", \"Action\": \"ssm:GetParameter\",
    \"Resource\": \"arn:aws:ssm:${AWS_REGION}:${CUENTA}:parameter${PARAM}\"}]
}"
echo "Listo: sal en $PARAM (valor oculto) y permiso para senal-emr-job."
