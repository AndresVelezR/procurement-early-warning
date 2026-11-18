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
  # Ficha de versión (huella SHA-256, fecha, configuración y resultado); S3 guarda las versiones anteriores.
  docker compose --profile entrenamiento run --rm entrenamiento python modelo/version.py \
    || echo "AVISO: no se pudo escribir la ficha de versión"
  # Costo-beneficio frente a la regresión logística, con el modelo recién elegido (no tumba el despliegue si falla).
  docker compose --profile entrenamiento run --rm entrenamiento python modelo/costo_beneficio.py \
    || echo "AVISO: no se pudo medir el costo-beneficio"
  # Diagnóstico: curvas de aprendizaje y de validación, errores por segmento (tampoco tumba el despliegue).
  docker compose --profile entrenamiento run --rm entrenamiento python modelo/diagnostico.py \
    || echo "AVISO: no se pudo correr el diagnóstico"
  # Impacto en pesos, días y horas frente a no tener modelo, umbrales y casos aplicados (tampoco tumba el despliegue).
  docker compose --profile entrenamiento run --rm entrenamiento python modelo/impacto.py \
    || echo "AVISO: no se pudo medir el impacto"
  # Cuánto suavizar el historial (m), decidido con el modelo completo en 2023 (EDA H10).
  docker compose --profile entrenamiento run --rm entrenamiento python modelo/experimento_suavizado.py \
    || echo "AVISO: no se pudo correr el experimento de suavizado"
fi
# Evidencia generada fuera del servidor (EDA en Spark, catálogo/Athena/orquestación) al volumen del modelo.
docker compose --profile entrenamiento run --rm entrenamiento python modelo/evidencias.py \
  || echo "AVISO: no se pudo copiar la evidencia del lago y del EDA"
docker compose up -d api tablero
# Acceso público por HTTPS con contraseña (solo si el dueño ya creó la contraseña). El hash no va al registro.
set +x; bash despliegue/proxy.sh || echo "AVISO: no se pudo activar el acceso público"; set -x

# 4. Actualización automática: temporizador de systemd, dos veces al día. datos.gov.co republica cada dataset una vez
#    al día a horas distintas (medido: Adiciones ~06:00 UTC, Contratos ~18:30 UTC). Con una sola corrida a las 11:00
#    UTC los contratos nuevos llegaban ~17 h tarde; la de las 21:00 UTC los recoge ~2,5 h después de publicados.
#    11:00 UTC = 6:00 y 21:00 UTC = 16:00 hora de Colombia.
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
Description=Senal Temprana - actualizacion dos veces al dia
[Timer]
OnCalendar=*-*-* 11:00:00 UTC
OnCalendar=*-*-* 21:00:00 UTC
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
