# Señal Temprana

Sistema que estima, **con lo que se sabe el día de la firma**, la probabilidad de que un contrato público colombiano
(SECOP II) termine con **adición en valor** o **prórroga**, y vigila cada día cuáles ya se desviaron, para priorizar
auditorías. Alcance: obra, interventoría, consultoría, suministros y compraventa firmados desde 2021 (250.913 contratos
al corte del 16-nov-2026, más los que llegan cada día).

Proyecto Integrador · Ciencia de Datos · Universidad EAFIT.

## Para el equipo: cómo ver el sistema

- **Usarlo:** abre `https://<your-ip>.sslip.io`, usuario `auditor`. La contraseña la da el dueño de la cuenta de
  AWS por un canal privado; nunca va en este repositorio. El servidor está apagado para ahorrar créditos, así que
  pídele que lo encienda (`./infra/abrir_app.sh`) antes de entrar.
- **Leer el código:** este repositorio es solo el código; el sistema corre en AWS, no aquí. Se lee en este orden:
  `docs/formulacion.md` → `docs/arquitectura.md` → `spark/` (preparación de datos) → `app/modelo/` (entrenamiento) →
  `app/tablero/app.py` (tablero). Cada fase explica sus decisiones en `docs/faseN_hoja_de_dominio.md`.
- **No hace falta acceso a AWS** para usar el tablero ni para leer el código. Los scripts de `infra/` solo funcionan
  con las credenciales del dueño de la cuenta.

## Arquitectura

Data lake por zonas + arquitectura Lambda. Diagrama, justificación por volumen, velocidad y latencia, alternativas
descartadas y evidencia de escalabilidad: **[docs/arquitectura.md](docs/arquitectura.md)**.

```
datos.gov.co (SODA API)
   │  EC2 efímero (ingesta/ingesta_socrata.py) · conteos por mes → _SUCCESS
   ▼
S3  raw/       CSV comprimido, copia fiel e inmutable por fecha de corte (23 millones de filas)
   │  ┌──────────── Step Functions «senal-pipeline-lotes» (infra/14) ────────────┐
   │  │ ¿3 _SUCCESS? → EMR Serverless trusted → EMR Serverless refined → Glue   │
   ▼  └──────────────────────────────────────────────────────────────────────────┘
S3  trusted/   Parquet tipado por año, sin datos personales, proveedores seudonimizados
S3  refined/   1 fila por contrato: etiqueta, variables conocidas al firmar, historial point-in-time
   │                         └─► Glue Data Catalog (senal_temprana) ─► Athena (SQL ad hoc)
   │  EC2 senal-app · Docker Compose
   ▼
[entrenamiento] ─► PostgreSQL ─► FastAPI ─► Streamlit (HTTPS)
```

Todo corre en AWS (cuenta Do the Thing, us-east-2). Los datos reales nunca se descargan al portátil.

**Operación en vivo:** dos veces al día (6:00 y 16:00, hora de Colombia) un temporizador (1) trae de datos.gov.co los contratos del
alcance que aún no están en la base, comparando por ID en una ventana de 120 días (así entran también los publicados
tarde), y los puntúa; y (2) reconcilia qué contratos ya tuvieron adición o prórroga, cuándo y de qué tamaño. Cualquier
contrato se consulta en vivo por su ID o enlace de SECOP, con el mismo código de variables del entrenamiento (paridad
verificada en 31 de 35 variables; las 4 de historial se calculan distinto a propósito, ver fase 5).

**Dos modelos, un método:** el de evaluación (entrena 2021–2022, prueba única en 2024) es la evidencia; el operativo
(entrena 2021–2023, calibra con 2024, valida con 2025–2026) es el que puntúa.

## Uso diario (un comando cada uno)

```bash
./infra/abrir_app.sh      # enciende, autoriza tu IP y abre tablero y API
./infra/probar_app.sh     # 25 pruebas de humo (26 si el acceso HTTPS está activo)
./infra/apagar_app.sh     # apaga para no gastar créditos
```

**Acceso desde cualquier red:** `https://<your-ip>.sslip.io` (usuario `auditor`). HTTPS con certificado automático
(Let's Encrypt) y contraseña; la IP es fija (Elastic IP). La API y el puerto directo del tablero siguen solo para tu IP.

**Dos vistas en el tablero:** la del auditor, que entra por **Resumen** y sigue con tres pestañas en el orden en que
decide. El logo lleva al Resumen.
- **Resumen:** responde en una pantalla la pregunta de negocio principal y sus preguntas P1, P2, P4 y P5
  ([docs/formulacion.md](docs/formulacion.md#preguntas-de-negocio-que-responde-el-tablero)). Arriba, cupos y filtros;
  luego tres KPIs del mismo periodo (últimos 7 días) con su comparación (▲▼) y su tendencia; debajo, una cuadrícula de
  cuatro gráficos cuyo título es la respuesta: P1 barras ordenadas de los k primeros con el umbral de probabilidad alta
  (un clic abre el expediente, P3), P2 barras divergentes de departamentos frente al país, P4 condiciones al firmar
  (con y sin cada una) y P5 desviados encontrados por el modelo, una regla y el azar con las mismas revisiones de 2024.
- **Bandeja de entrada:** cupos y filtros arriba; los mismos tres KPIs del Resumen. Debajo, la tabla (7 filas con
  desplazamiento, ID del contrato, fila elegida resaltada) y, a su lado, la distribución de todos los elegibles por
  nivel (barra 100 % apilada, con porcentajes que suman 100) se dividen 65/35 con un separador arrastrable; se puede
  ocultar el gráfico, ampliar la tabla y ver todas las columnas. La ficha del contrato elegido (probabilidad, fecha de cálculo, motivo principal,
  resultado observado y «Abrir expediente») va debajo, a todo el ancho. Cupos, filtros, interruptores y fila elegida
  se conservan al volver.
- **Expediente:** separa la predicción al firmar (en turquesa: probabilidad, por qué y el historial de la entidad y del
  contratista) del resultado observado después (en tinta: valor y plazo en SECOP II). Desde ahí se abre el historial
  del contratista.
- **Territorios y entidades:** desviación observada por departamento (con el hallazgo anotado en el mapa) y entidades
  frente a lo esperable para sus tipos de contrato. La ficha de cada entidad compara su tasa con lo esperable, el país
  y la predicción para sus contratos en ejecución (puntos), muestra el estado de sus contratos (barra 100 % apilada) y su
  evolución por año (líneas, solo con historial suficiente), y lleva a cada expediente.

La vista técnica (nueve páginas: resultados en 2024 y 2025 frente a una regla y al azar, evidencia del problema,
territorio y entidades, entrenamiento y prueba, modelo en uso, impacto, casos, costo-beneficio, datos y arquitectura)
está oculta y se abre con el engranaje o con `?vista=tecnica`.
La validación con usuarios sigue el protocolo de [docs/prueba_usabilidad.md](docs/prueba_usabilidad.md).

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
| `infra/orquestacion/` | Definición de la máquina de estados (Amazon States Language). |
| `docs/` | Formulación, arquitectura, EDA, fichas de perfilamiento, reportes de cada zona y una hoja de dominio por fase. |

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
./infra/08_desplegar_app.sh [--entrenar]      # crea/actualiza el servidor; --entrenar: búsqueda de 3 familias,
                                              # costo-beneficio, diagnóstico, impacto, casos y experimento de suavizado
./infra/11_acceso_publico.sh                  # IP fija, puertos 80/443 y permiso para leer el hash de la clave
./infra/12_clave_tablero.sh                   # la escribe el dueño: guarda solo el hash y activa HTTPS
./infra/13_catalogo_glue.sh                   # catálogo de Glue (5 tablas) y grupo de trabajo de Athena
./infra/13b_consultas_athena.sh               # consultas de ejemplo + bytes leídos (partición y columnar)
./infra/14_orquestacion.sh                    # máquina de estados: raw verificado → trusted → refined → catálogo → [reentrenar]
./infra/14_orquestacion.sh --correr 2026-11-16 [--reentrenar] [--ejecutores N]
./infra/05_correr_spark.sh spark/eda.py senal-temprana-<AWS_ACCOUNT_ID> 2026-11-16   # EDA (solo 2021-2022)
./infra/15_evidencia_lago.sh                  # junta evidencia del lago y del EDA para docs/ y el tablero
./infra/16_versionado_modelos.sh              # versionado del bucket: guarda los modelos anteriores 90 días
```

La ingesta, al terminar con todos los conteos cuadrados, dispara la máquina de estados (configurado en
`ingesta/user_data.sh`; la máquina de estados se probó completa a mano, pero el disparo desde una ingesta real aún no).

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
probabilidades calibradas. Un valor adjudicado de 0 en SECOP II significa «proceso sin adjudicación formal» (toda la
contratación directa y la de régimen especial), no un contrato de $0: el valor al firmar usa entonces el precio base.
Si el proceso terminó en varios contratos (lotes), su total no es el del contrato: sin adiciones se usa el valor del
contrato; y si el proceso no reporta plazo, se muestra el que registra el contrato (`docs/fase2_eda.md`, calidad de datos).
