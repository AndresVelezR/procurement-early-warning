#!/bin/bash
# Acceso público al tablero: HTTPS (puerto 443) con contraseña, delante de Streamlit. Corre en el servidor.
# Solo se activa si existe la contraseña en SSM (/senal-temprana/clave_tablero_hash, la crea el dueño con
# infra/12_clave_tablero.sh). Sin contraseña no se publica nada: el tablero sigue solo para la IP permitida.
#
# Dominio: <ip-con-guiones>.sslip.io, un DNS público gratuito que responde la IP escrita en el nombre. Con la IP fija
# (Elastic IP) el nombre no cambia. Caddy obtiene y renueva solo el certificado HTTPS (Let's Encrypt).
# Uso: proxy.sh   (desde /opt/senal/app)
set -euo pipefail
cd /opt/senal/app
HASH="$(aws ssm get-parameter --name /senal-temprana/clave_tablero_hash --with-decryption \
        --query Parameter.Value --output text 2>/dev/null || true)"
if [ -z "$HASH" ] || [ "$HASH" = "None" ]; then
  echo "Acceso público: sin contraseña en SSM, no se activa."
  exit 0
fi
TOKEN="$(curl -fsS -X PUT http://169.254.169.254/latest/api/token -H 'X-aws-ec2-metadata-token-ttl-seconds: 60')"
IP="$(curl -fsS -H "X-aws-ec2-metadata-token: $TOKEN" http://169.254.169.254/latest/meta-data/public-ipv4)"
DOMINIO="$(echo "$IP" | tr . -).sslip.io"
umask 077
# El hash (bcrypt) no es la contraseña, pero igual no se imprime en el registro.
cat > /opt/senal/Caddyfile <<EOF
${DOMINIO} {
	basic_auth {
		auditor ${HASH}
	}
	reverse_proxy tablero:8501
	header Strict-Transport-Security "max-age=31536000"
}
EOF
docker compose --profile publico up -d --force-recreate proxy
echo "Acceso público activo: https://${DOMINIO} (usuario: auditor)"
