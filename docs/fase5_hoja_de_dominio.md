# Fase 5 · Hoja de dominio: operación en vivo

## Qué hicimos (en 5 líneas)

1. **Contratos vigentes puntuados:** el alcance se amplió a 2025–2026 (93.411 contratos más; 31.081 siguen en
   ejecución). No se usan para entrenar: se puntúan y sirven para monitorear.
2. **Monitoreo fuera de tiempo:** los 62.330 contratos de 2025–2026 que ya terminaron son una segunda prueba,
   más reciente que 2024, que el modelo nunca vio.
3. **Consulta en vivo:** cualquier contrato de SECOP II por su ID o enlace. Se consulta datos.gov.co en ese
   momento, se calculan las variables con el mismo código y se puntúa (~1 s con el ID).
4. **Bandeja diaria:** un temporizador del servidor (6:00, hora de Colombia) trae los contratos del alcance que aún
   no están en la base, comparando por ID todo lo firmado en los últimos 120 días. Así entran también los que se
   publican tarde (en SECOP es común registrar días o semanas después de firmar).
5. **Seguimiento diario de desviaciones:** la misma corrida revisa qué contratos ya tuvieron adición en valor o
   prórroga, desde cuándo y de qué tamaño. Cada contrato tiene dos datos separados: su **riesgo al firmar** (no
   cambia) y su **estado hoy**. La bandeja separa "🔔 alerta, aún a tiempo" de "✔ ya ocurrió", y el historial de
   entidades y proveedores suma las desviaciones nuevas.
6. **Dos modelos, un método:** el de **evaluación** (entrena 2021–2022, prueba única 2024) es la evidencia; el
   **operativo** (misma configuración, entrena 2021–2023, calibra con 2024, valida con 2025–2026) es el que puntúa.
7. **Explicaciones en lenguaje claro y exploración "¿qué pesa en esta alerta?":** cambia plazo, oferentes o precio y
   recalcula. Útil para entender la alerta y revisar procesos parecidos antes de firmar; no es un efecto causal.
8. **Mapa por departamento:** riesgo medio, tasa observada o alertas vigentes por departamento, con filtro por
   región o por departamentos sueltos. Sirve para repartir auditorías en el territorio.
9. **Tamaño de la desviación en bandas** (solo para leer; la etiqueta del modelo sigue siendo sí/no): Leve, Moderada,
   Alta y Muy alta, según el % de valor y de plazo agregados. Se toma la más grave de las dos.
10. **Acceso desde cualquier red:** HTTPS en el puerto 443 con contraseña (`https://<your-ip>.sslip.io`, usuario
   `auditor`). Precios y cifras en formato colombiano (punto de miles, coma decimal).
11. **Dos vistas en el tablero:** la del auditor y una técnica oculta (interruptor «Equipo técnico» o `?vista=tecnica`)
   con la evidencia, la operación, el costo-beneficio frente a la logística, SHAP y la metodología. Cada cifra lleva
   «De dónde sale»: qué contratos entran, qué se cuenta y de qué tabla viene.

## Resultados

| | Tasa base | Precisión top 10 % | Lift | PR-AUC |
|---|---|---|---|---|
| Prueba 2024 | 21,2 % | 57,8 % | 2,7× | 0,469 |
| **Monitoreo 2025–2026 (ya terminados)** | **30,3 %** | **63,6 %** | **2,1×** | **0,527** |

**Hallazgo: la subida es real, no un artefacto.** Riesgo de la comparación: en 2025 solo han terminado los
contratos cortos, así que la tasa podría subir solo por la mezcla. Se compara con la misma regla un año antes:

| Grupo | n | Tasa | Adición | Prórroga | Duración mediana | ≤ 3 m | 3–6 m | 6–12 m |
|---|---|---|---|---|---|---|---|---|
| 2024 · misma regla un año antes | 42.570 | 20,2 % | 8,5 % | 12,5 % | 60 días | 17,2 % | 28,5 % | 27,2 % |
| 2025 · terminados | 52.058 | 29,0 % | 7,3 % | 23,3 % | 60 días | 25,6 % | 39,9 % | 33,2 % |

Misma duración mediana y **todos los tramos suben**: el cambio es de comportamiento y lo explican las **prórrogas**
(12,5 % → 23,3 %); las adiciones en valor no suben. Hipótesis (no comprobada): la Ley de Garantías de 2026
(8-nov-2025 a 21-jun-2026) restringe la contratación directa nueva y las entidades prorrogan lo existente.

**En 2025–2026 también le gana a las reglas:** mejor regla 49,9 % de precisión top 10 %, regresión logística 61,5 %,
LightGBM 63,6 %.

**Modelo operativo (el desplegado):** misma configuración, entrena 2021–2023 (113.085 contratos, 227 árboles),
freno y calibración con 2024, validado con los 62.330 de 2025–2026 ya terminados:

| En 2025–2026 | Precisión top 10 % | PR-AUC | Brier |
|---|---|---|---|
| Modelo de evaluación (2021–2022) | 63,1 % | 0,516 | 0,197 |
| **Modelo operativo (2021–2023)** | **66,1 %** | **0,546** | **0,190** |
| Mejor regla (por tipo) | 49,9 % | — | — |

Ordena mejor que el de evaluación, pero **subestima ~10 puntos** (dice 0,38 → se desvía 49,6 %), coherente con la
subida real de la tasa. **Recalibración reciente:** se recalibró con los firmados en
2025-S1 ya terminados (18.032) y se comprobó con los firmados desde julio de 2025 (44.298, no usados para
recalibrar): Brier 0,1986 → 0,1920, así que quedó en uso (la regla la decide el código, no una persona). Mejora,
pero aún subestima (dice 0,39 → se desvía 52 %) porque la tasa siguió subiendo (31,9 % en la comprobación). Lectura
honesta: el riesgo sirve para **ordenar**; como probabilidad absoluta es un piso. El orden no cambia al recalibrar.

**Seguimiento en vivo (17-nov):** 57.151 contratos con desviación registrada. De los 31.750 vigentes o nuevos, ya
se desvió el 30,7 % de la franja Alta, 24,0 % de la Media y 13,9 % de la Baja (y siguen terminando).

**Tamaño y tope legal:** de 16.435 contratos con adición en valor medible, la mediana agrega 35,7 % del valor
inicial y **5.627 quedan entre 45 % y 55 %**: se amontonan justo en el tope del 50 % de la Ley 80 (art. 40).
1.996 lo superan (excepciones legales o imprecisión del valor inicial estimado = precio base − descuento).

**Paridad (1.000 contratos de 2024 recalculados en vivo × 31 variables): 100 % de coincidencia, 0 diferencias.**
La consulta en vivo calcula exactamente lo mismo que Spark.

**Pruebas de humo: 14/14** (`./infra/probar_app.sh`), incluida la consulta en vivo y que la base no sea accesible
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
| Buscar contratos nuevos comparando IDs (ventana 120 días) | Pedir "los firmados ayer" | SECOP registra tarde con frecuencia y datos.gov.co recarga el dataset completo cada día (todos los registros quedan con la misma fecha de carga, verificado), así que no hay marca de "nuevo". Comparar IDs no pierde nada. |
| Reconciliar cada día el estado de TODOS los contratos | Leer solo los cambios | Por la misma recarga diaria no hay forma confiable de saber qué cambió; la reconciliación completa es idempotente (dos corridas dan lo mismo) y cuesta ~1 minuto. |
| Reentrenar el modelo operativo con 2021–2023 | Desplegar el mismo de la prueba (2021–2022) | Primero se demuestra el método con una prueba intocada; luego se reentrena con datos más recientes, como se hace en producción. Se valida con 2025–2026 antes de usarlo. |
| Actualización diaria | Streaming (Kafka, Kinesis) | SECOP publica una vez al día: "tiempo real" aquí es datos de menos de 24 h y consulta en segundos. Streaming sería costo y complejidad sin beneficio. |
| Motor en línea propio + prueba de paridad | Recalcular con Spark para cada consulta | Spark tarda minutos en arrancar; la consulta debe tardar segundos. La paridad demuestra que ambos caminos dan lo mismo. |
| Historial en línea = foto al corte + contratos nuevos | Recalcular todo el historial en cada consulta | Recalcular exigiría cruzar millones de filas por consulta. La foto se renueva en cada reentrenamiento. |
| Temporizador systemd en el servidor | Lambda + EventBridge | La lógica ya vive en el contenedor de la API con el modelo cargado; un temporizador es lo más simple y auditable. En producción: EventBridge Scheduler + ECS. |
| Carga idempotente (INSERT ... ON CONFLICT con traslape de 3 días) | Insertar solo lo nuevo | Si un día falla, el siguiente lo recupera sin duplicar. |
| Ordenar por ID antes de entrenar | Confiar en el orden de Spark | LightGBM muestrea filas; sin orden fijo, dos corridas dan modelos levemente distintos. |
| Bandas de tamaño: valor <10 %, 10–30 %, 30–45 %, ≥45 %; plazo <10 %, 10–30 %, 30–100 %, ≥100 % | Cambiar la etiqueta a "desviación grande" | El corte 45 % del valor marca la cercanía al tope legal del 50 % (Ley 80, art. 40), donde se amontonan los contratos (5.627 de 16.435 entre 45 % y 55 %); en plazo, ≥100 % es que se duplicó. Cambiar la etiqueta obligaría a reentrenar y reevaluar todo: las bandas informan sin tocar la evidencia. |
| Acceso por HTTPS (Caddy + Let's Encrypt) con contraseña, dominio `<ip>.sslip.io` e IP fija | Abrir 8501 a internet / pedir a cada red que permita la IP | El 443 casi nunca está bloqueado (la red de la universidad bloqueaba 8501). La contraseña se guarda solo como hash bcrypt cifrado en SSM; la API sigue cerrada. sslip.io evita comprar un dominio para el piloto. |
| «Estimado vs observado» con los mismos contratos (terminados) y desde 2025 | Riesgo de todos vs tasa de los terminados, todos los años | Comparar grupos distintos no mide nada, y con 2021–2023 el modelo ya conocía el desenlace. Se agregó `riesgo_medio_terminados` a `/territorio` y el gráfico avisa si se eligen años vistos. |
| Vista técnica oculta en el mismo tablero | Dos aplicaciones | Mismo acceso y mismo despliegue; el auditor no ve métricas que no necesita. Es separación de uso, no de seguridad (todo está tras la contraseña). |
| Mapa con fondo blanco (sin teselas) | Mapa base de Carto/Mapbox | El mapa base pedía llave de API; para colorear departamentos no hace falta. Límites DANE simplificados (33 departamentos, nombres iguales a SECOP). |
| Exploración "¿qué pesa en esta alerta?" rotulada como asociación | Presentarla como "si cambia X, baja el riesgo" | Después de la firma esas condiciones ya no se cambian, y el modelo aprende correlaciones: afirmar causalidad sería un error metodológico. Su uso honesto es explicar y revisar procesos parecidos antes de firmar. |

## Limitaciones

- **Paridad:** la prueba compara 31 de las 35 variables. Las 4 de historial se calculan distinto a propósito: Spark
  las reconstruye con todos los eventos; en vivo salen de la foto al corte + lo observado después.
- Una prórroga en vivo cuenta para el historial desde el día en que se detecta; en el entrenamiento (sin fecha de
  registro) contaba desde el fin del contrato. El sistema en vivo usa información más fresca que la del entrenamiento.
- Un contrato firmado hace más de 120 días y publicado después no entra por la ventana diaria (se puede ampliar con
  `--desde`).
- **Sesgo de transparencia:** una entidad que registra sus adiciones con juicio parece más riesgosa que una que no
  registra. La etiqueta no mide tamaño: el tamaño se muestra aparte (% de valor y de plazo agregados).
- Piloto: un solo servidor y un solo usuario compartido (contraseña básica sobre HTTPS). Para entregarlo a una
  entidad haría falta inicio de sesión con el directorio de la entidad (SSO), un dominio propio, bitácora de
  consultas y una base administrada.
- **Mapa:** los departamentos con pocos contratos tienen cifras inestables (la tabla muestra cuántos hay); los
  contratos con departamento "No Definido" se cuentan pero no se pintan.
- Buscar por enlace del proceso tarda ~13 s (la búsqueda por URL de datos.gov.co es lenta); por ID, ~1 s.

## 3 preguntas que te haría el jurado

1. **"¿Esto sirve hoy o solo para el pasado?"** → Hoy: cada madrugada puntúa lo firmado el día anterior y cualquier
   contrato se consulta en vivo. Y está comprobado en 2025–2026, contratos que el modelo nunca vio: 64 de cada 100
   del top 10 % se desviaron.
2. **"¿Cómo garantizan que la consulta en vivo calcula lo mismo que el entrenamiento?"** → Mismo módulo de variables
   y una prueba de paridad que recalcula en vivo 1.000 contratos y los compara variable por variable con Spark.
3. **"¿Por qué no usaron streaming?"** → Porque la fuente se actualiza una vez al día; la arquitectura se ajusta a la
   frecuencia real del dato.
