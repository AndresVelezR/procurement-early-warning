#!/bin/bash
# Primer arranque del servidor de la aplicación: instala Docker y despliega. Lo ejecuta AWS una sola vez.
set -euxo pipefail
exec > >(tee -a /var/log/senal-app.log) 2>&1
export AWS_DEFAULT_REGION=us-east-2
BUCKET="__BUCKET__"
trap 'aws s3 cp /var/log/senal-app.log "s3://${BUCKET}/logs/app/primer_arranque.log" --quiet || true' EXIT

dnf install -y docker
systemctl enable --now docker
# Docker Compose y Buildx desde sus versiones oficiales, verificando la suma SHA-256 publicada.
P=/usr/local/lib/docker/cli-plugins; mkdir -p "$P"; cd /tmp
C=https://github.com/docker/compose/releases/download/v2.40.3
curl -fsSLO "$C/docker-compose-linux-x86_64" && curl -fsSLO "$C/docker-compose-linux-x86_64.sha256"
sha256sum -c docker-compose-linux-x86_64.sha256 && install -m 755 docker-compose-linux-x86_64 "$P/docker-compose"
B=https://github.com/docker/buildx/releases/download/v0.19.3
curl -fsSLO "$B/buildx-v0.19.3.linux-amd64" && curl -fsSLO "$B/checksums.txt"
grep " \*\?buildx-v0.19.3.linux-amd64$" checksums.txt | sha256sum -c - && install -m 755 buildx-v0.19.3.linux-amd64 "$P/docker-buildx"

aws s3 cp "s3://${BUCKET}/artifacts/app/actualizar.sh" /opt/senal/actualizar.sh
chmod +x /opt/senal/actualizar.sh
ENTRENAR=1 /opt/senal/actualizar.sh "$BUCKET" "__FECHA__"
