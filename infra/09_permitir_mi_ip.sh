#!/usr/bin/env bash
# Deja entrar al tablero (8501) y a la API (8000) SOLO desde la IP pública desde la que corres esto.
# Úsalo cuando cambies de red (p. ej. el día de la sustentación en la universidad). Quita las IPs anteriores.
# Solo toca los puertos 8000 y 8501: el acceso público por HTTPS (80/443, ver 11_acceso_publico.sh) no se modifica.
set -euo pipefail
export AWS_PROFILE=senal AWS_REGION=us-east-2
SG="$(aws ec2 describe-security-groups --filters Name=group-name,Values=senal-app --query 'SecurityGroups[0].GroupId' --output text)"
IP="$(curl -fsS https://checkip.amazonaws.com | tr -d '[:space:]')"
REGLAS="$(aws ec2 describe-security-group-rules --filters Name=group-id,Values="$SG" \
          --query 'SecurityGroupRules[?!IsEgress && (FromPort==`8000` || FromPort==`8501`)].SecurityGroupRuleId' --output text)"
[ -n "$REGLAS" ] && aws ec2 revoke-security-group-ingress --group-id "$SG" --security-group-rule-ids $REGLAS > /dev/null
aws ec2 authorize-security-group-ingress --group-id "$SG" --ip-permissions \
  "IpProtocol=tcp,FromPort=8501,ToPort=8501,IpRanges=[{CidrIp=${IP}/32,Description=tablero}]" \
  "IpProtocol=tcp,FromPort=8000,ToPort=8000,IpRanges=[{CidrIp=${IP}/32,Description=api}]" > /dev/null
echo "Entrada permitida solo desde ${IP} (puertos 8501 y 8000)."
