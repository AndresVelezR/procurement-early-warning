#!/usr/bin/env bash
# Crea (o cambia) la contraseña del tablero público. La escribes tú; no se muestra ni se guarda en texto plano:
# se convierte aquí en un hash bcrypt (con la imagen oficial de Caddy) y solo el hash se guarda en SSM (cifrado).
# Luego activa el acceso HTTPS en el servidor. Usuario para entrar: auditor
# Requisito: haber corrido una vez ./infra/11_acceso_publico.sh. Dónde corre: tu portátil (necesita Docker).
set -euo pipefail
cd "$(dirname "$0")/.."
export AWS_PROFILE=senal AWS_REGION=us-east-2
aws sts get-caller-identity > /dev/null 2>&1 || aws login --profile senal
read -rsp "Contraseña nueva para el tablero (mínimo 12 caracteres): " C1; echo
read -rsp "Repítela: " C2; echo
[ "$C1" = "$C2" ] || { echo "No coinciden." >&2; exit 1; }
[ "${#C1}" -ge 12 ] || { echo "Muy corta: usa al menos 12 caracteres." >&2; exit 1; }
HASH="$(printf '%s\n' "$C1" | docker run --rm -i caddy:2.8.4 caddy hash-password | tail -1)"
unset C1 C2
[[ "$HASH" == \$2a\$* ]] || { echo "No se pudo generar el hash." >&2; exit 1; }
aws ssm put-parameter --name /senal-temprana/clave_tablero_hash --type SecureString --value "$HASH" --overwrite > /dev/null
unset HASH
echo "Contraseña guardada (solo su hash, cifrado en SSM). Activando el acceso en el servidor..."
ID="$(aws ec2 describe-instances --filters Name=tag:Name,Values=senal-app Name=instance-state-name,Values=running \
      --query 'Reservations[0].Instances[0].InstanceId' --output text)"
if [ "$ID" = "None" ]; then
  echo "El servidor está apagado: el acceso se activa solo la próxima vez que despliegues (./infra/08_desplegar_app.sh)."
  exit 0
fi
CMD="$(aws ssm send-command --instance-ids "$ID" --document-name AWS-RunShellScript \
       --parameters '{"commands": ["bash /opt/senal/app/despliegue/proxy.sh"]}' --query Command.CommandId --output text)"
aws ssm wait command-executed --command-id "$CMD" --instance-id "$ID" 2>/dev/null || true
aws ssm get-command-invocation --command-id "$CMD" --instance-id "$ID" --query StandardOutputContent --output text | tail -1
echo "La primera vez el certificado HTTPS tarda hasta un minuto en emitirse."
