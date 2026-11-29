#!/usr/bin/env bash
# Consultas SQL sobre el data lake con Amazon Athena (sin servidor: se paga por byte leído).
# Dónde corre: tu portátil (control remoto); la consulta corre en Athena, en Do the Thing (<AWS_ACCOUNT_ID>), us-east-2.
# Requisito: ./infra/13_catalogo_glue.sh (catálogo y grupo de trabajo "senal").
#
# Además de dar respuestas, mide por qué el lago está en Parquet y particionado: Athena informa cuántos bytes leyó.
#   A vs B  misma pregunta con y sin filtro de partición (anio): la partición evita leer los otros años.
#   C vs D  misma tabla leyendo 1 columna o 8: el formato columnar solo lee las columnas pedidas.
# Salida: la tabla de cada consulta y docs/athena_<fecha>.json con bytes leídos y tiempos.
set -euo pipefail
cd "$(dirname "$0")/.."
export AWS_PROFILE=senal AWS_REGION=us-east-2
CUENTA="$(aws sts get-caller-identity --query Account --output text)"
[ "$CUENTA" = "${AWS_ACCOUNT_ID:?export AWS_ACCOUNT_ID first}" ] || { echo "Cuenta equivocada: $CUENTA" >&2; exit 1; }
FECHA="${FECHA_CORTE:-2026-11-16}"
SALIDA="docs/athena_${FECHA}.json"

declare -A SQL
SQL[1_tasa_por_conjunto_y_tipo]="SELECT conjunto, tipo_de_contrato, count(*) AS contratos, round(avg(y), 3) AS tasa_desviacion
  FROM refined_modelo WHERE fecha_corte = '${FECHA}' AND censurado = 0 GROUP BY 1, 2 ORDER BY 1, 2"
SQL[2A_adiciones_2024_con_particion]="SELECT tipo, count(*) AS n FROM trusted_adiciones
  WHERE fecha_corte = '${FECHA}' AND anio = '2024' GROUP BY 1 ORDER BY 2 DESC LIMIT 5"
SQL[2B_adiciones_2024_sin_particion]="SELECT tipo, count(*) AS n FROM trusted_adiciones
  WHERE fecha_corte = '${FECHA}' AND year(fecharegistro) = 2024 GROUP BY 1 ORDER BY 2 DESC LIMIT 5"
SQL[3C_contratos_una_columna]="SELECT approx_percentile(valor_del_contrato, 0.5) AS valor_mediano
  FROM trusted_contratos WHERE fecha_corte = '${FECHA}'"
SQL[3D_contratos_ocho_columnas]="SELECT approx_percentile(valor_del_contrato, 0.5) AS valor_mediano,
  count(DISTINCT nit_entidad) AS entidades, count(DISTINCT departamento) AS deptos, count(DISTINCT tipo_de_contrato) AS tipos,
  count(DISTINCT modalidad_de_contratacion) AS modalidades, max(fecha_de_firma) AS ultima_firma,
  max(length(descripcion_del_proceso)) AS desc_max, max(length(objeto_del_contrato)) AS objeto_max
  FROM trusted_contratos WHERE fecha_corte = '${FECHA}'"
SQL[4_entidades_mas_desviadas_2024]="SELECT nombre_entidad, count(*) AS contratos, sum(y) AS desviados, round(avg(y), 3) AS tasa
  FROM refined_modelo WHERE fecha_corte = '${FECHA}' AND conjunto = 'prueba' AND censurado = 0
  GROUP BY 1 HAVING count(*) >= 100 ORDER BY tasa DESC LIMIT 5"

echo "{" > "$SALIDA.tmp"; primera=1
for nombre in $(printf '%s\n' "${!SQL[@]}" | sort); do
  ID="$(aws athena start-query-execution --work-group senal --query-execution-context Database=senal_temprana \
        --query-string "${SQL[$nombre]}" --query QueryExecutionId --output text)"
  while :; do
    E="$(aws athena get-query-execution --query-execution-id "$ID" --query QueryExecution.Status.State --output text)"
    case "$E" in SUCCEEDED|FAILED|CANCELLED) break;; esac; sleep 2
  done
  read -r BYTES MS <<<"$(aws athena get-query-execution --query-execution-id "$ID" \
        --query 'QueryExecution.Statistics.[DataScannedInBytes,EngineExecutionTimeInMillis]' --output text)"
  echo; echo "== $nombre · $E · $(python3 -c "print(f'{$BYTES/1e6:,.1f} MB leídos'.replace(',', '_').replace('.', ',').replace('_', '.'))") · ${MS} ms"
  [ "$E" = "SUCCEEDED" ] || { aws athena get-query-execution --query-execution-id "$ID" --query QueryExecution.Status.StateChangeReason; continue; }
  FILAS="$(aws athena get-query-results --query-execution-id "$ID" --query 'ResultSet.Rows[].Data[].VarCharValue' --output json)"
  aws athena get-query-results --query-execution-id "$ID" --output text --query 'ResultSet.Rows[].Data[].VarCharValue' | head -20
  [ $primera = 1 ] || echo "," >> "$SALIDA.tmp"; primera=0
  python3 - "$nombre" "$BYTES" "$MS" "$FILAS" "${SQL[$nombre]}" >> "$SALIDA.tmp" <<'PY'
import json, sys
n, b, ms, filas, sql = sys.argv[1:]
print(json.dumps(n) + ": " + json.dumps({"bytes_leidos": int(b), "ms": int(ms), "sql": " ".join(sql.split()),
                                         "valores": json.loads(filas)}, ensure_ascii=False))
PY
done
echo "}" >> "$SALIDA.tmp"; python3 -m json.tool --no-ensure-ascii "$SALIDA.tmp" > "$SALIDA"; rm "$SALIDA.tmp"
echo; echo "Evidencia guardada en $SALIDA (solo agregados, sin datos personales)."
