# Señal Temprana

Sistema que estima, **con lo que se sabe el día de la firma**, la probabilidad de que un contrato público colombiano
(SECOP II) termine con **adición en valor** o **prórroga**, y vigila cada día cuáles ya se desviaron, para priorizar
auditorías. Alcance: obra, interventoría, consultoría, suministros y compraventa firmados desde 2021 (250.913 contratos
al corte del 16-nov-2026, más los que llegan cada día).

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

**Operación en vivo:** cada madrugada (6:00, hora de Colombia) un temporizador (1) trae de datos.gov.co los contratos del
alcance que aún no están en la base, comparando por ID en una ventana de 120 días (así entran también los publicados
tarde), y los puntúa; y (2) reconcilia qué contratos ya tuvieron adición o prórroga, cuándo y de qué tamaño. Cualquier
contrato se consulta en vivo por su ID o enlace de SECOP, con el mismo código de variables del entrenamiento (paridad
verificada en 31 de 35 variables; las 4 de historial se calculan distinto a propósito, ver fase 5).

**Dos modelos, un método:** el de evaluación (entrena 2021–2022, prueba única en 2024) es la evidencia; el operativo
(entrena 2021–2023, calibra con 2024, valida con 2025–2026) es el que puntúa.

## Uso diario (un comando cada uno)

```bash
./infra/abrir_app.sh      # enciende, autoriza tu IP y abre tablero y API
./infra/probar_app.sh     # 19 pruebas de humo (20 si el acceso HTTPS está activo)
./infra/apagar_app.sh     # apaga para no gastar créditos
```

**Acceso desde cualquier red:** `https://<your-ip>.sslip.io` (usuario `auditor`). HTTPS con certificado automático
(Let's Encrypt) y contraseña; la IP es fija (Elastic IP). La API y el puerto directo del tablero siguen solo para tu IP.

**Dos vistas en el tablero:** la del auditor (Contratos nuevos, Consultar un contrato, Priorizar auditorías; cada
fila abre la misma ficha con valor inicial, valor hoy, prórroga, tope legal en salarios mínimos y por qué del riesgo)
y una técnica oculta (entrenamiento y prueba, modelo en uso, costo-beneficio, variables y fuentes) que se abre con el
interruptor «Equipo técnico» o con `?vista=tecnica`. Las definiciones están en la ayuda de cada cifra y en «Cómo se
calcula».

## Estructura

| Carpeta | Qué hay |
|---|---|
| `infra/` | Scripts numerados en el orden en que se corren: data lake, permisos, ingesta, EMR, servidor de la app. |
| `ingesta/` | Descarga particionada por mes con paginación por `:id` y verificación de conteos. |
| `spark/` | Perfilamiento, zona trusted y zona refined. |
| `app/comun/` | Definición única de variables (la comparten entrenamiento y API). |
| `app/modelo/` | Entrenamiento, evaluación, calibración, SHAP y carga a PostgreSQL. |
| `app/api/`, `app/tablero/` | FastAPI y Streamlit. |
| `app/pruebas/` | Datos sintéticos para probar sin datos reales y prueba de paridad en línea vs Spark. |
| `app/actualizador/` | Actualización diaria desde datos.gov.co. |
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
./infra/10_app_en_linea.sh                    # permisos para la operación en vivo
./infra/08_desplegar_app.sh                   # crea el servidor, entrena y levanta API y tablero
./infra/11_acceso_publico.sh                  # IP fija, puertos 80/443 y permiso para leer el hash de la clave
./infra/12_clave_tablero.sh                   # la escribe el dueño: guarda solo el hash y activa HTTPS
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
