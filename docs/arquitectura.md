# Arquitectura de Señal Temprana

Una sola página para responder: qué arquitectura de referencia se adoptó, por qué (volumen, velocidad y latencia),
qué alternativas se descartaron y cómo fluye un dato desde SECOP II hasta el tablero. Todo lo que aparece aquí está
implementado y se puede verificar con los scripts de `infra/`.

## 1. Arquitectura de referencia: data lake por zonas + arquitectura Lambda

- **Data lake por zonas** en S3: `raw` (copia fiel e inmutable de la fuente), `trusted` (tipada, sin datos
  personales) y `refined` (una fila por contrato, lista para el modelo). Cada zona tiene un dueño, un formato y una
  regla de escritura distintos, y la fecha de corte va en la ruta, así que nada se sobrescribe entre cortes.
- **Lambda**: una **capa por lotes** reprocesa todo el historial con Spark y reentrena el modelo; una **capa de
  velocidad** trae dos veces al día lo nuevo de SECOP y lo puntúa con el mismo modelo; una **capa de servicio**
  (PostgreSQL + FastAPI) une ambas y atiende al tablero y a la consulta en vivo.

### Por qué: los requerimientos medidos

| Requerimiento | Medido | Qué implica |
|---|---|---|
| **Volumen** | 23,2 millones de filas en raw (5,7 M contratos, 8,5 M adiciones, 9,0 M procesos), 5,0 GB en CSV comprimido (estimado: ~25 GB sin comprimir) | Cruzar y limpiar esto en una sola máquina es posible pero lento y frágil; con Spark distribuido se reprocesa en minutos y escala si se suman años o fuentes. |
| **Velocidad** | datos.gov.co republica cada dataset **una vez al día** (Adiciones ~06:00 UTC, Contratos ~18:30 UTC) | No hay un flujo continuo que capturar: streaming no ganaría frescura. Dos lotes al día (6:00 y 16:00 hora Colombia) recogen Contratos unas 2,5 h después de publicado y Adiciones unas 5 h después. |
| **Latencia** | Priorizar auditorías: horas. Consultar un contrato puntual: segundos | La lista diaria puede esperar a un lote; la consulta en vivo usa un motor en línea con el mismo código de variables (~1 s por ID). |
| **Historia** | El historial de cada entidad y proveedor usa todos los años desde 2015 | La capa por lotes reconstruye el historial *point-in-time* completo; la de velocidad suma lo observado después del corte. |

### Alternativas descartadas

| Alternativa | Por qué no |
|---|---|
| **Kappa** (todo como flujo) | La fuente no emite eventos: recarga el dataset completo cada día. Convertir 23 M filas en un flujo para reprocesarlas sería un rodeo sin ganancia. |
| **Streaming** (Kinesis, Kafka, Flink) | La frescura la fija la fuente (1 publicación al día). Pagaría un clúster o un flujo encendido para nada. |
| **Lakehouse** (Delta Lake, Iceberg) | Su valor son las transacciones ACID y las actualizaciones en sitio. Aquí cada corte es una foto inmutable nueva (no hay `UPDATE`) y la ruta `fecha_corte=` ya da "viaje en el tiempo". Sería la evolución natural si se pasara a cargas incrementales. |
| **Bodega de datos** (Redshift) | Costo fijo por clúster. El consumo interactivo es por API (pocas filas por consulta) y el análisis ad hoc lo cubre Athena pagando por byte leído. |

## 2. Flujo de extremo a extremo

```mermaid
flowchart LR
  subgraph Origen
    S["datos.gov.co · API SODA<br/>Contratos · Procesos · Adiciones"]
  end
  subgraph Ingesta["Ingesta por lotes"]
    I["EC2 efímero<br/>ingesta_socrata.py<br/>paginación por :id · reintentos · conteos"]
  end
  subgraph Lago["Data lake S3 (cifrado, privado)"]
    R[("raw/<br/>CSV.gz · por mes")]
    T[("trusted/<br/>Parquet · por año")]
    F[("refined/<br/>Parquet · por conjunto")]
  end
  subgraph Orq["Step Functions · senal-pipeline-lotes"]
    V{"¿3 _SUCCESS?"} --> ST["EMR Serverless<br/>PySpark trusted"] --> SR["EMR Serverless<br/>PySpark refined"] --> G["Glue crawlers"]
  end
  C[("Glue Data Catalog<br/>senal_temprana")]
  A["Athena<br/>SQL ad hoc"]
  subgraph App["EC2 senal-app · Docker Compose"]
    E["entrenamiento<br/>LightGBM + SHAP"] --> P[("PostgreSQL")]
    U["actualizador<br/>6:00 y 16:00"] --> P
    P --> API["FastAPI"] --> D["Streamlit<br/>(Caddy HTTPS)"]
  end
  M[("S3 artifacts/modelos<br/>versionado por corte")]
  S --> I --> R --> V
  ST --> T
  SR --> F
  G --> C --> A
  F --> E --> M
  S -. "velocidad" .-> U
  S -. "consulta en vivo" .-> API
  D --> Q(["Auditor"])
```

| Etapa | Servicio | Formato / modelo | Frecuencia | Evidencia |
|---|---|---|---|---|
| Origen | datos.gov.co (Socrata SODA) | JSON/CSV por API REST | 1 publicación al día por dataset | `docs/fase0_fichas.md` |
| Ingesta | EC2 efímero (se autodestruye) | CSV.gz por mes, manifiesto con conteos | Por corte (lotes); diaria (velocidad) | `_SUCCESS` + `_manifest.json` por dataset |
| Almacenamiento | S3 por zonas + Glue Data Catalog | CSV.gz → Parquet (snappy) particionado | Inmutable por `fecha_corte` | `infra/13_catalogo_glue.sh` |
| Procesamiento | EMR Serverless (PySpark 3.5) | DataFrames, `repartition` por año | Orquestado por Step Functions | `infra/14_orquestacion.sh` |
| Consulta | Athena (grupo `senal`, tope 10 GB) | SQL sobre el catálogo | Bajo demanda | `docs/athena_2026-11-16.json` |
| Modelo | Contenedor `entrenamiento` en EC2 | joblib versionado en `artifacts/modelos/fecha_corte=` | Cada corte | `metricas.json`, `diagnostico.json` |
| Servicio | PostgreSQL + FastAPI | Tablas e índices por patrón de acceso | Siempre | `infra/probar_app.sh` (pruebas de humo) |
| Consumo | Streamlit tras Caddy (HTTPS + contraseña) | Tablero de dos vistas | Siempre | `https://<your-ip>.sslip.io` |

## 3. Fuentes

| Dataset | ID | Tipo y formato | Filas (corte 16-nov-2026) | Columnas | En raw (CSV.gz) | Publicación | Llave |
|---|---|---|---|---|---|---|---|
| Contratos electrónicos | `jbjy-vk9h` | API REST SODA · CSV | 5.717.409 | 96 | 2,15 GB | Diaria, ~18:30 UTC | `id_contrato` (única) |
| Procesos de contratación | `p6dx-8zbt` | API REST SODA · CSV | 8.983.284 | 61 | 2,15 GB | Diaria | `id_del_proceso` (+ `notice_uid` para el cruce) |
| Adiciones y modificaciones | `cb9c-h8sn` | API REST SODA · CSV | 8.516.931 | 6 | 0,71 GB | Diaria, ~06:00 UTC | `identificador` (única) |

**Modo de ingesta: lotes.** La fuente no tiene marca confiable de "qué cambió" (cada recarga deja la misma fecha de
carga en todas las filas, verificado), así que la copia por corte es completa y la actualización diaria compara IDs.
**Calidad en la ingesta:** cada mes descargado se compara con `count(*)` de la fuente y solo si las 158 particiones
(156 meses de 2014 a 2026, más «sin fecha» y «fuera de rango») cuadran se escribe `_SUCCESS`; errores de red y 429/5xx se reintentan con espera exponencial (2, 4, 8, 16, 32 s); un
perro guardián apaga la máquina a las 4 h pase lo que pase. **La orquestación no arranca sin los tres `_SUCCESS`.**

## 4. Almacenamiento: por qué cada motor

| Patrón de acceso | Motor | Por qué ese y no otro |
|---|---|---|
| Reprocesar millones de filas por columnas y años | **S3 + Parquet particionado** | Columnar: leer 1 columna en vez de 8 bajó de 1.447 MB a 22,6 MB en Athena (64 veces menos; 2 de esas 8 columnas son de texto largo: descripción y objeto del contrato). Partición por año: filtrar 2024 leyó 0,5 MB en vez de 77,8 MB (145 veces menos), con el mismo resultado. |
| Descubrir esquemas y particiones | **Glue Data Catalog** | Un solo catálogo para Athena y Spark; los rastreadores registran solo las carpetas nuevas de cada corte. 5 tablas: `trusted_contratos`, `trusted_adiciones`, `trusted_procesos`, `refined_modelo`, `refined_historial_actores`. |
| Preguntas ad hoc de analistas | **Athena** | Sin servidor y por byte leído (US$ 5/TB); el grupo `senal` corta cualquier consulta que pase de 10 GB. |
| Tablero y API: buscar por ID, ordenar por riesgo con filtros, agregar por entidad y departamento, unir contrato + SHAP + seguimiento | **PostgreSQL** (relacional) | Filtros, ordenamientos, agregaciones y uniones arbitrarias con índices (`riesgo`, `nit_entidad`, `fecha_de_firma`, `anio+tipo+departamento`). Una clave-valor como DynamoDB obligaría a diseñar una tabla por consulta; Athena tarda segundos y cobra por cada clic. |

Nota honesta: trusted en Parquet (snappy) ocupa algo más que raw en CSV.gz (gzip comprime más texto, snappy
descomprime más rápido). Lo que importa es lo que se lee por consulta (la tabla de arriba). Cambiar a zstd reduciría
el tamaño; se deja como mejora.

## 5. Procesamiento distribuido y escalabilidad

PySpark en EMR Serverless: todo con DataFrames; al driver solo llegan agregados de pocas filas (conteos, reportes).
`repartition("anio")` antes de escribir deja pocos archivos grandes por año. La aplicación se apaga sola a los 5
minutos sin trabajo y tiene un tope de 48 vCPU.

**Escalabilidad medida.** La misma orquestación completa (verificar ingesta → trusted → refined → catálogo) se corrió
dos veces sobre el corte 2026-11-16, cambiando solo el número de ejecutores de Spark (`--ejecutores`). Tiempos y
consumo leídos de EMR por el ID de cada trabajo (`infra/15_evidencia_lago.sh`, `docs/lago_2026-11-16.json`):

| Ejecutores (4 vCPU c/u) | Trusted | Refined | Orquestación completa | vCPU-hora | Costo Spark (lista) |
|---|---|---|---|---|---|
| 2 | 575 s | 143 s | 14 min 15 s | 2,28 | US$ 0,17 |
| 10 | 415 s | 137 s | 11 min 47 s | 2,28 | US$ 0,17 |

Lectura:

- **Trusted** (23 millones de filas: limpiar, tipar, seudonimizar) bajó 28 % con 5 veces más ejecutores, **al mismo
  costo**: se paga por vCPU-hora consumida, y el trabajo total fue el mismo, solo que repartido entre más máquinas.
- La mejora no es proporcional (5 veces más ejecutores no dan 5 veces menos tiempo). Con 10 ejecutores, trusted usó en
  promedio unas 15 vCPU (1,76 vCPU-h en 415 s) de las 44 disponibles: la asignación dinámica de Spark soltó
  ejecutores ociosos. *Hipótesis, no medida:* el cuello está en las etapas con pocas tareas, como la escritura final
  de `repartition("anio")`, que deja una tarea por año.
- **Refined** casi no cambia (143 s → 137 s): trabaja sobre datos ya limpios y termina en algo más de 219 mil contratos (157.502 de 2021-2024 más los terminados de 2025-2026). *Hipótesis:*
  lo dominan el arranque del trabajo y las uniones finales, no el volumen.
- Unos 2 minutos de cada corrida no son Spark: verificar los `_SUCCESS` y los dos rastreadores de Glue.
- Conclusión práctica: para este volumen, 2 ejecutores bastan; si se suman años o fuentes, el mismo código escala
  subiendo `--ejecutores` (tope de la aplicación: 48 vCPU), sin cambiar una línea.

## 6. Ambiente, reproducibilidad y costos

Todo en AWS (cuenta <AWS_ACCOUNT_ID>, us-east-2), creado con los scripts numerados de `infra/` (cada uno idempotente y
con guarda de cuenta). Credenciales: roles de IAM con mínimo privilegio por componente (ingesta, Spark, rastreador,
orquestación, servidor), sin llaves de acceso en archivos; token de datos.gov.co y sal de seudónimos en SSM Parameter
Store; contraseña del tablero solo como hash bcrypt; la base no tiene puerto público.

**Costos medidos.** Cost Explorer de AWS reporta **US$ 1,25 de uso del 1 al 17 de noviembre de 2026**, cubiertos en
su totalidad por créditos de la cuenta: EMR Serverless US$ 0,64, servidor EC2 US$ 0,45, discos y otros cargos de EC2
US$ 0,09, S3 US$ 0,04 y red US$ 0,03. AWS publica estos datos con hasta 24 h de retraso, así que las corridas del 17
de noviembre pueden no estar completas.

**Costo por corte** (uso medido × precio de lista de us-east-2):

| Componente | Uso medido | Costo |
|---|---|---|
| Orquestación Spark (trusted + refined) | 2,28 vCPU-h y 9,1 GB-h por corrida | US$ 0,17 por corte |
| EDA en Spark | 0,41 vCPU-h y 1,64 GB-h | US$ 0,03 |
| Athena (las 6 consultas de evidencia) | 1,55 GB leídos | US$ 0,008 (US$ 5 por TB) |
| Almacenamiento S3 (raw + trusted + refined de un corte) | 11,5 GB | US$ 0,26 por mes (US$ 0,023 por GB-mes) |
| Servidor t3.large (API, base, tablero, reentreno) | solo encendido | US$ 0,0832 por hora |

Los rastreadores de Glue cobran US$ 0,44 por DPU-hora con mínimo de 10 minutos por corrida; Cost Explorer aún no
muestra cargo de Glue. El servidor es el costo dominante si queda encendido: por eso se apaga cuando no se usa
(`infra/apagar_app.sh`) y la ingesta corre en una máquina efímera que se autodestruye.
