#!/bin/bash
# Despliega (o actualiza) la aplicación en el servidor. Lo usan el primer arranque y cada actualización.
# Uso: [ENTRENAR=1] actualizar.sh <bucket> <fecha_corte>
set -euxo pipefail
exec > >(tee -a /var/log/senal-app.log) 2>&1
BUCKET="$1"; FECHA="$2"
trap 'aws s3 cp /var/log/senal-app.log "s3://${BUCKET}/logs/app/despliegue.log" --quiet || true' EXIT

# 1. Código nuevo, limpio (se borra la versión anterior para no dejar archivos huérfanos).
rm -rf /opt/senal/app && mkdir -p /opt/senal
aws s3 cp "s3://${BUCKET}/artifacts/app/app.tar.gz" /tmp/app.tar.gz
tar -xzf /tmp/app.tar.gz -C /opt/senal
cd /opt/senal/app

# 2. Secretos: la contraseña de la base se genera AQUÍ la primera vez y no sale de la máquina.
if [ ! -f /opt/senal/.env ]; then
  umask 077
  printf 'POSTGRES_PASSWORD=%s\n' "$(openssl rand -hex 24)" > /opt/senal/.env
fi
{ cat /opt/senal/.env; echo "BUCKET=${BUCKET}"; echo "FECHA_CORTE=${FECHA}"; } > .env

# 3. Construir, levantar la base, entrenar (si se pide) y levantar API y tablero.
docker compose --profile entrenamiento --profile actualizador build
docker compose up -d db
if [ "${ENTRENAR:-0}" = "1" ]; then
  docker compose --profile entrenamiento run --rm entrenamiento
  # Costo-beneficio frente a la regresión logística, con el modelo recién elegido (no tumba el despliegue si falla).
  docker compose --profile entrenamiento run --rm entrenamiento python modelo/costo_beneficio.py \
    || echo "AVISO: no se pudo medir el costo-beneficio"
fi
docker compose up -d api tablero
# Acceso público por HTTPS con contraseña (solo si el dueño ya creó la contraseña). El hash no va al registro.
set +x; bash despliegue/proxy.sh || echo "AVISO: no se pudo activar el acceso público"; set -x

# 4. Actualización diaria automática: temporizador de systemd, 11:00 UTC = 6:00 hora de Colombia.
cat > /etc/systemd/system/senal-actualizador.service <<'UNIT'
[Unit]
Description=Senal Temprana - puntua contratos nuevos de SECOP II y sigue sus desviaciones
After=docker.service
[Service]
Type=oneshot
WorkingDirectory=/opt/senal/app
ExecStart=/usr/bin/docker compose --profile actualizador run --rm actualizador
UNIT
cat > /etc/systemd/system/senal-actualizador.timer <<'UNIT'
[Unit]
Description=Senal Temprana - actualizacion diaria
[Timer]
OnCalendar=*-*-* 11:00:00 UTC
Persistent=true
[Install]
WantedBy=timers.target
UNIT
systemctl daemon-reload
systemctl enable --now senal-actualizador.timer
# Correr una vez ahora para que la bandeja quede al día (si falla, no tumba el despliegue).
docker compose --profile actualizador run --rm actualizador || echo "AVISO: la actualización inicial falló"
docker compose ps
echo "DESPLIEGUE LISTO"
