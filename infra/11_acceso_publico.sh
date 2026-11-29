#!/usr/bin/env bash
# Prepara el acceso público al tablero por HTTPS (para entrar desde cualquier red, p. ej. la de la universidad):
#   1. IP fija (Elastic IP) para el servidor: el nombre <ip>.sslip.io y su certificado no cambian al apagar/encender.
#   2. Firewall: abre 443 (HTTPS) y 80 (solo para obtener el certificado y redirigir) a internet. El tablero queda
#      protegido con contraseña; la API (8000) y el puerto directo del tablero (8501) siguen solo para tu IP.
#   3. Permiso para que el servidor lea el hash de la contraseña en SSM.
# La contraseña la creas tú con ./infra/12_clave_tablero.sh (sin ella, no se publica nada).
# Dónde corre: tu portátil. Idempotente: correrlo dos veces no duplica nada.
set -euo pipefail
export AWS_PROFILE=senal AWS_REGION=us-east-2
CUENTA="$(aws sts get-caller-identity --query Account --output text)"
[ "$CUENTA" = "${AWS_ACCOUNT_ID:?export AWS_ACCOUNT_ID first}" ] || { echo "Cuenta equivocada: $CUENTA" >&2; exit 1; }
ID="$(aws ec2 describe-instances --filters Name=tag:Name,Values=senal-app Name=instance-state-name,Values=pending,running,stopping,stopped \
      --query 'Reservations[0].Instances[0].InstanceId' --output text)"
[ "$ID" != "None" ] || { echo "No existe el servidor senal-app." >&2; exit 1; }

# 1. IP fija (cuesta ~0,005 USD/h, igual que cualquier IP pública; se cobra también con el servidor apagado).
ALLOC="$(aws ec2 describe-addresses --filters Name=tag:Name,Values=senal-app --query 'Addresses[0].AllocationId' --output text)"
if [ "$ALLOC" = "None" ]; then
  ALLOC="$(aws ec2 allocate-address --domain vpc \
           --tag-specifications 'ResourceType=elastic-ip,Tags=[{Key=Name,Value=senal-app},{Key=proyecto,Value=senal-temprana}]' \
           --query AllocationId --output text)"
fi
aws ec2 associate-address --instance-id "$ID" --allocation-id "$ALLOC" --allow-reassociation > /dev/null
IP="$(aws ec2 describe-addresses --allocation-ids "$ALLOC" --query 'Addresses[0].PublicIp' --output text)"

# 2. Firewall: 80 y 443 abiertos (si ya estaban, AWS responde "duplicate" y se ignora).
SG="$(aws ec2 describe-security-groups --filters Name=group-name,Values=senal-app --query 'SecurityGroups[0].GroupId' --output text)"
for P in 80 443; do
  aws ec2 authorize-security-group-ingress --group-id "$SG" --ip-permissions \
    "IpProtocol=tcp,FromPort=$P,ToPort=$P,IpRanges=[{CidrIp=0.0.0.0/0,Description=publico-https}]" > /dev/null 2>&1 || true
done

# 3. Permiso de lectura del hash de la contraseña (solo ese parámetro).
aws iam put-role-policy --role-name senal-app-ec2 --policy-name acceso-publico --policy-document "{
  \"Version\": \"2012-10-17\",
  \"Statement\": [{\"Sid\": \"LeerHashClaveTablero\", \"Effect\": \"Allow\", \"Action\": \"ssm:GetParameter\",
    \"Resource\": \"arn:aws:ssm:${AWS_REGION}:${CUENTA}:parameter/senal-temprana/clave_tablero_hash\"}]
}"
echo "Listo. IP fija: ${IP}. Dirección pública (cuando crees la contraseña): https://$(echo "$IP" | tr . -).sslip.io"
