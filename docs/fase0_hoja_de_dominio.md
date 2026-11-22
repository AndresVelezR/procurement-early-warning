# Fase 0 y 1 · Hoja de dominio: ingesta y perfilamiento

## Qué hicimos (en 5 líneas)

1. **Chequeo previo** contra la API: filas, columnas y salud de la fuente. Detectó que Procesos estuvo roto un día (1.000 filas) y que cambió de forma al recargarse.
2. **Data lake en S3** (`senal-temprana-<AWS_ACCOUNT_ID>`) con zonas `raw/`, `trusted/` y `refined/`, privado y cifrado.
3. **Ingesta** con un EC2 efímero que bajó los 3 datasets **completos** a `raw/` (fecha de corte 2026-11-16) y se autodestruyó.
4. **Guarda de conteo:** las filas de cada una de las 158 particiones (156 meses de 2014 a 2026, más «sin fecha» y «fuera de rango») cuadraron con la fuente → `_SUCCESS` en los tres datasets.
5. **Perfilamiento con Spark** en EMR Serverless sobre el 100 % de las filas → `docs/fase0_fichas.md`.

## Por qué así (y qué se descartó)

| Decisión | Alternativa descartada | Por qué |
|---|---|---|
| Bajar todo, sin filtrar, a raw | Filtrar en la descarga (solo el alcance) | raw es una copia fiel; un cambio de alcance (por ejemplo, el historial 2018–2020) no obliga a re-descargar. Filtrar va en trusted o refined. |
| Fecha de corte en la ruta, sin sobrescribir | Una sola carpeta que se actualiza | La fuente cambia a diario; sin congelar, el modelo no es reproducible. |
| Particiones por mes + paginación por `:id` | Una página tras otra con `$offset` | 6 meses en paralelo tardan lo mismo que 1. `$offset` duplica o pierde filas si la fuente cambia durante la descarga. |
| EC2 efímero | Lambda / CloudShell / EMR | Lambda se corta a los 15 min; CloudShell se cierra si queda inactiva; EMR pagaría un clúster esperando a la red. |
| EMR Serverless | Clúster EMR clásico | Se paga solo mientras corre el trabajo; no hay clúster olvidado. Mismo Spark. |
| Perfilar en AWS sobre raw | Perfilar remoto por la API | Cubre el 100 % de las filas, sin límites de la API, y lo hace el mismo motor que transformará los datos. |

## Hechos verificados (con el 100 % de las filas)

- **Contratos:** 5.717.409 filas; `id_contrato` es **único** → es la llave primaria (PK).
- **Adiciones:** 8.516.931 filas; `identificador` es **único** (PK). 259.406 son "Adicion en el valor".
- **Procesos:** 8.983.284 filas y 8.983.198 `id_del_proceso` distintos. Solo 86 procesos tienen 2 filas. **La duplicación por lotes (81 filas) ya no existe** en la versión actual.
- **Cruce contrato → proceso:** `proceso_de_compra` → `id_del_portafolio` encuentra pareja en el **99,93 %** de los contratos (100 % en el alcance). La columna nueva `Procesos.id_contrato` solo cruza el 9 %: no sirve como llave.
- **Alcance:** 157.502 contratos (5 tipos, firmados 2021–2024).
- **Costo:** ingesta ≈ centavos; perfilamiento = 4,1 vCPU-h + 16,4 GB-h ≈ 0,31 USD.

## 3 preguntas que te haría el jurado

1. **"¿Por qué Spark si al final son 157 mil contratos?"** → Porque para llegar a esos 157 mil hay que limpiar y cruzar 23 millones de filas (~25 GB sin comprimir), y el historial de cada entidad y proveedor usa todos los años desde que existe SECOP II (2015; la ingesta arranca en 2014 por margen), no solo 2021–2024. Dicho con honestidad: este volumen también cabría en una sola máquina grande (por ejemplo con DuckDB); Spark en EMR Serverless se eligió porque escala sin cambiar el código si se suman más años o fuentes, se paga solo por minutos de uso y es la herramienta del curso de grandes datos.
2. **"¿Cómo saben que la descarga está completa?"** → Cada partición mensual se compara con `count(*)` de la fuente, y solo si todo cuadra se escribe `_SUCCESS`. El manifiesto guarda la evidencia.
3. **"¿Qué pasa si la fuente cambia mañana?"** → Nada: raw está congelado con fecha de corte. Una nueva descarga crea otra carpeta, no reemplaza la anterior.
