# Fase 5 · Hoja de dominio: operación en vivo

## Qué hicimos (en 5 líneas)

1. **Contratos vigentes puntuados:** el alcance se amplió a 2025–2026 (93.411 contratos más; 31.081 siguen en
   ejecución). No se usan para entrenar: se puntúan y sirven para monitorear.
2. **Monitoreo fuera de tiempo:** los 62.330 contratos de 2025–2026 que ya terminaron son una segunda prueba,
   más reciente que 2024, que el modelo nunca vio.
3. **Consulta en vivo:** cualquier contrato de SECOP II por su ID o enlace. Se consulta datos.gov.co en ese
   momento, se calculan las variables con el mismo código y se puntúa (~1 s con el ID).
4. **Bandeja diaria:** un temporizador del servidor trae cada madrugada (6:00, hora de Colombia) los contratos
   firmados el día anterior, los puntúa y los deja ordenados por riesgo.
5. **Explicaciones en lenguaje claro y simulador:** cada motivo es una frase con el valor real del contrato, y
   el auditor puede preguntar "¿qué pasaría si…?" (plazo, oferentes, precio).

## Resultados

| | Tasa base | Precisión top 10 % | Lift | PR-AUC |
|---|---|---|---|---|
| Prueba 2024 | 21,2 % | 57,8 % | 2,7× | 0,469 |
| **Monitoreo 2025–2026 (ya terminados)** | **30,3 %** | **63,6 %** | **2,1×** | **0,527** |

**Hallazgo:** la tasa de desviación sube de ~20 % a 30 % en 2025–2026, casi todo por prórrogas (12 % → 25 %).
Hipótesis: la Ley de Garantías de 2026 (8-nov-2025 a 21-jun-2026) restringe la contratación directa nueva y las
entidades prorrogan los contratos existentes. El modelo **sigue ordenando bien** (lift 2,1×), pero sus
probabilidades quedan bajas para ese periodo: es exactamente la deriva que el monitoreo debe detectar, y la razón
para recalibrar/reentrenar con datos recientes.

**En 2025–2026 también le gana a las reglas:** mejor regla 49,9 % de precisión top 10 %, regresión logística 61,5 %,
LightGBM 63,6 %. Calibración: riesgo 0,7–0,95 → 86 % se desvió (el modelo subestima, coherente con la subida de la tasa).

**Paridad (1.000 contratos de 2024 recalculados en vivo × 31 variables): 100 % de coincidencia, 0 diferencias.**
La consulta en vivo calcula exactamente lo mismo que Spark.

**Pruebas de humo: 12/12** (`./infra/probar_app.sh`), incluida la consulta en vivo y que la base no sea accesible
desde internet.

## Arquitectura

```
LOTE (al corte):    SECOP ─► S3 raw ─► Spark trusted/refined ─► entrenamiento ─► PostgreSQL
VELOCIDAD (diario): SECOP API ─► actualizador (6:00) ─► motor en línea ─► mismo modelo ─► PostgreSQL
BAJO DEMANDA:       auditor ─► /consultar ─► SECOP API ─► motor en línea ─► mismo modelo ─► respuesta
```

Es una **arquitectura Lambda**: capa por lotes para reentrenar con todo el historial, capa de velocidad para lo nuevo.

## Por qué así (y qué se descartó)

| Decisión | Alternativa descartada | Por qué |
|---|---|---|
| Actualización diaria | Streaming (Kafka, Kinesis) | SECOP publica una vez al día: "tiempo real" aquí es datos de menos de 24 h y consulta en segundos. Streaming sería costo y complejidad sin beneficio. |
| Motor en línea propio + prueba de paridad | Recalcular con Spark para cada consulta | Spark tarda minutos en arrancar; la consulta debe tardar segundos. La paridad demuestra que ambos caminos dan lo mismo. |
| Historial en línea = foto al corte + contratos nuevos | Recalcular todo el historial en cada consulta | Recalcular exigiría cruzar millones de filas por consulta. La foto se renueva en cada reentrenamiento. |
| Temporizador systemd en el servidor | Lambda + EventBridge | La lógica ya vive en el contenedor de la API con el modelo cargado; un temporizador es lo más simple y auditable. En producción: EventBridge Scheduler + ECS. |
| Carga idempotente (INSERT ... ON CONFLICT con traslape de 3 días) | Insertar solo lo nuevo | Si un día falla, el siguiente lo recupera sin duplicar. |
| Ordenar por ID antes de entrenar | Confiar en el orden de Spark | LightGBM muestrea filas; sin orden fijo, dos corridas dan modelos levemente distintos. |
| Simulador rotulado "asociación, no causalidad" | Presentarlo como efecto causal | El modelo aprende correlaciones; afirmar causalidad sería un error metodológico. |

## Limitaciones

- El historial en línea no incluye desviaciones registradas después del corte (se actualiza al reentrenar).
- Un contrato nuevo aparece como "vigente": su desenlace se conocerá cuando termine.
- Buscar por enlace del proceso tarda ~13 s (la búsqueda por URL de datos.gov.co es lenta); por ID, ~1 s.

## 3 preguntas que te haría el jurado

1. **"¿Esto sirve hoy o solo para el pasado?"** → Hoy: cada madrugada puntúa lo firmado el día anterior y cualquier
   contrato se consulta en vivo. Y está comprobado en 2025–2026, contratos que el modelo nunca vio: 64 de cada 100
   del top 10 % se desviaron.
2. **"¿Cómo garantizan que la consulta en vivo calcula lo mismo que el entrenamiento?"** → Mismo módulo de variables
   y una prueba de paridad que recalcula en vivo 1.000 contratos y los compara variable por variable con Spark.
3. **"¿Por qué no usaron streaming?"** → Porque la fuente se actualiza una vez al día; la arquitectura se ajusta a la
   frecuencia real del dato.
