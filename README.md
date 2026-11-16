# Señal Temprana

Modelo que estima, **el día de la firma**, la probabilidad de que un contrato público colombiano (SECOP II) termine con
**adición en valor** o **prórroga**, para priorizar auditorías. Alcance: obra, interventoría, consultoría, suministros
y compraventa firmados entre 2021 y 2024 (157.502 contratos).

Proyecto Integrador · Ciencia de Datos · Universidad EAFIT.

## Arquitectura

```
datos.gov.co (SODA API)
   │  EC2 efímero (ingesta/ingesta_socrata.py)
   ▼
S3  raw/       CSV comprimido, copia fiel e inmutable por fecha de corte (23 millones de filas)
   │  EMR Serverless · PySpark (spark/trusted.py)
   ▼
S3  trusted/   Parquet tipado, sin datos personales, proveedores seudonimizados
   │  EMR Serverless · PySpark (spark/refined.py)
   ▼
S3  refined/   1 fila por contrato: etiqueta, variables conocidas al firmar, historial point-in-time
   │  EC2 senal-app · Docker Compose
   ▼
[entrenamiento] ─► PostgreSQL ─► FastAPI ─► Streamlit
```

Todo corre en AWS (cuenta Do the Thing, us-east-2). Los datos reales nunca se descargan al portátil.

## Estructura

| Carpeta | Qué hay |
|---|---|
| `infra/` | Scripts numerados en el orden en que se corren: data lake, permisos, ingesta, EMR, servidor de la app. |
| `ingesta/` | Descarga particionada por mes con paginación por `:id` y verificación de conteos. |
| `spark/` | Perfilamiento, zona trusted y zona refined. |
| `app/comun/` | Definición única de variables (la comparten entrenamiento y API). |
| `app/modelo/` | Entrenamiento, evaluación, calibración, SHAP y carga a PostgreSQL. |
| `app/api/`, `app/tablero/` | FastAPI y Streamlit. |
| `app/pruebas/` | Generador de datos sintéticos para probar el flujo sin datos reales. |
| `docs/` | Fichas de perfilamiento, reportes de cada zona y una hoja de dominio por fase. |

## Reproducir

```bash
./infra/01_s3_datalake.sh                     # data lake
./infra/02_ingesta_permisos.sh                # rol y firewall de la ingesta
FECHA_CORTE=2026-11-16 ./infra/03_lanzar_ingesta.sh
./infra/04_emr_serverless.sh                  # Spark sin servidor
./infra/06_sal_seudonimos.sh                  # sal secreta para seudónimos
./infra/05_correr_spark.sh spark/trusted.py senal-temprana-<AWS_ACCOUNT_ID> 2026-11-16
./infra/05_correr_spark.sh spark/refined.py senal-temprana-<AWS_ACCOUNT_ID> 2026-11-16
./infra/07_app_permisos.sh                    # rol y firewall del servidor de la app
./infra/08_desplegar_app.sh                   # crea el servidor, entrena y levanta API y tablero
```

Prueba local con datos sintéticos (sin AWS):

```bash
cd app && cp .env.example .env
docker compose --profile entrenamiento run --rm -v "$PWD/pruebas:/app/pruebas:ro" -e SUBIR_S3=0 \
  -e RUTA_REFINED=/tmp/sint entrenamiento \
  sh -c "python pruebas/generar_sinteticos.py /tmp/sint && python modelo/entrenar.py && python modelo/cargar_db.py"
docker compose up -d api tablero              # http://localhost:8501
```

## Decisiones clave

Cada fase tiene su hoja de dominio en `docs/` con las decisiones, las alternativas descartadas y la evidencia.
Las principales: partición temporal (2021-2022 / 2023 / 2024), solo variables conocidas al firmar (sin fuga),
censura por fecha de fin pactada, cruce contrato-proceso por `noticeUID`, comparación contra líneas base y
probabilidades calibradas.
