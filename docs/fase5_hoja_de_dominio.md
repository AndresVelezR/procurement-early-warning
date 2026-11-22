# Fase 5 · Hoja de dominio: operación en vivo

## Qué hicimos (en 5 líneas)

1. **Contratos vigentes puntuados:** el alcance se amplió a 2025–2026 (93.411 contratos más; 31.081 siguen en
   ejecución). No se usan para entrenar: se puntúan y sirven para monitorear.
2. **Monitoreo fuera de tiempo:** los 62.330 contratos de 2025–2026 que ya terminaron son una segunda prueba,
   más reciente que 2024, que el modelo nunca vio.
3. **Consulta en vivo:** cualquier contrato de SECOP II por su ID o enlace. Se consulta datos.gov.co en ese
   momento, se calculan las variables con el mismo código y se puntúa (~1 s con el ID).
4. **Contratos nuevos, dos veces al día:** un temporizador del servidor (6:00 y 16:00, hora de Colombia) trae los
   contratos del alcance que aún no están en la base, comparando por ID todo lo firmado en los últimos 120 días. Así
   entran también los que se publican tarde. **Un contrato firmado hoy no aparece hoy:** datos.gov.co republica el
   dataset de Contratos una vez al día (medido: ~18:30 UTC) y la firma más reciente suele ser de uno o dos días
   antes (el 17-nov-2026 la última publicación era del 16-nov y la firma más reciente del 14-nov; el 16-nov fue
   festivo). El tablero muestra las tres fechas: cuándo publicó SECOP, la firma más reciente y la última revisión.
5. **Seguimiento diario de desviaciones:** la misma corrida revisa qué contratos ya tuvieron adición en valor o
   prórroga, desde cuándo y de qué tamaño. Cada contrato tiene dos datos separados: su **riesgo al firmar** (no
   cambia) y su **estado hoy** ("Sin adición ni prórroga", "Adición +X %", "Prórroga +X %", "Supera el tope legal").
   El historial de entidades y proveedores suma las desviaciones nuevas.
6. **Dos modelos, un método:** el de **evaluación** (entrena 2021–2022, prueba única 2024) es la evidencia; el
   **operativo** (misma configuración, entrena 2021–2023, calibra con 2024, valida con 2025–2026) es el que puntúa.
7. **Explicaciones en lenguaje claro y exploración "¿qué pesa en esta alerta?":** cambia plazo, oferentes o precio y
   recalcula. Útil para entender la alerta y revisar procesos parecidos antes de firmar; no es un efecto causal.
8. **Mapa por departamento** (página «Territorios y entidades»): tasa de desviación observada de los contratos ya
   terminados frente al país. Junto al mapa, la tabla de entidades frente a lo esperable por sus tipos de contrato;
   las alertas abiertas y los posibles excesos del tope legal se ven por entidad. Sirve para repartir auditorías en el
   territorio.
9. **Tope legal medido como dice la ley** (`comun/normas.py`): la adición se compara con el 50 % del valor inicial
   **en salarios mínimos** (Ley 80, art. 40), no en pesos, con las excepciones de interventoría (Ley 1474, art. 85),
   mayores cantidades de obra a precios unitarios (concepto C-017 de 2025) y régimen especial (no se rige por la
   Ley 80). Las prórrogas no tienen tope legal en porcentaje. Reemplaza a las bandas Leve–Muy alta en el tablero: el
   % real y el tope legal dicen más que una banda con cortes elegidos a mano (la columna `tamano` sigue en la API).
10. **Acceso desde cualquier red:** HTTPS en el puerto 443 con contraseña (`https://<your-ip>.sslip.io`, usuario
   `auditor`). Precios y cifras en formato colombiano (punto de miles, coma decimal).
11. **Tablero rediseñado como herramienta del auditor:** cinco páginas en el orden en que decide, todas con filtros e
   interacción (sin página estática de resumen): Priorización (cupos 1–200 y días 1–90 abiertos; cuatro KPIs con
   comparación justa frente al periodo anterior medido a su cierre; curva de cupos, k primeros, histograma y
   departamentos), Territorios y entidades (barras divergentes o mapa, entidades por encima de lo esperable y ficha de
   cada entidad), Expediente (por qué quedó en la lista y qué pasó después, con simulador), Condiciones al firmar (con
   y sin cada condición) y Confiabilidad de la lista (capacidad 1–50 %: modelo frente a una regla y al azar). Ver
   `docs/formulacion.md`. Vista técnica oculta (interruptor «Evaluación del modelo» en el engranaje o
   `?vista=tecnica`), nueve páginas: resultados en 2024 y 2025, evidencia del problema, territorio y entidades,
   entrenamiento y prueba, modelo en uso, impacto, casos, costo-beneficio y datos y arquitectura. Definiciones en la
   ayuda de cada cifra; títulos descriptivos (métrica, segmento y periodo) y ninguna respuesta escrita: la
   interpretación sale del gráfico y va en la sustentación; sin emojis.

## Resultados

| | Tasa base | Precisión top 10 % | Lift | PR-AUC |
|---|---|---|---|---|
| Prueba 2024 | 21,2 % | 57,1 % | 2,7× | 0,467 |
| **Monitoreo 2025–2026 (ya terminados)** | **30,3 %** | **63,5 %** | **2,1×** | **0,527** |

**Hallazgo: la subida es real, no un artefacto.** Riesgo de la comparación: en 2025 solo han terminado los
contratos cortos, así que la tasa podría subir solo por la mezcla. Se compara con la misma regla un año antes:

| Grupo | n | Tasa | Adición | Prórroga | Duración mediana | ≤ 3 m | 3–6 m | 6–12 m |
|---|---|---|---|---|---|---|---|---|
| 2024 · misma regla un año antes | 42.570 | 20,2 % | 8,5 % | 12,5 % | 60 días | 17,2 % | 28,5 % | 27,2 % |
| 2025 · terminados | 52.058 | 29,0 % | 7,3 % | 23,3 % | 60 días | 25,6 % | 39,9 % | 33,2 % |

Misma duración mediana y **todos los tramos suben**: el cambio es de comportamiento y lo explican las **prórrogas**
(12,5 % → 23,3 %); las adiciones en valor no suben. Hipótesis (no comprobada): la Ley de Garantías de 2026
(8-nov-2025 a 21-jun-2026) restringe la contratación directa nueva y las entidades prorrogan lo existente.

**En 2025–2026 también le gana a las reglas:** mejor regla 49,9 % de precisión top 10 %, regresión logística 61,8 %,
LightGBM 63,5 %. **Random Forest llega a 66,5 % (PR-AUC 0,548):** en estos años queda arriba del LightGBM de
evaluación. LightGBM se eligió con 2023, la regla fijada de antemano; este monitoreo no se usa para elegir (ver fase 3,
«Lo que hay que decir sin rodeos»).

**Modelo operativo (el desplegado):** misma configuración, entrena 2021–2023 (113.085 contratos, 117 árboles),
freno y calibración con 2024, validado con los 62.330 de 2025–2026 ya terminados:

| En 2025–2026 | Precisión top 10 % | PR-AUC | Brier |
|---|---|---|---|
| Modelo de evaluación (2021–2022) | 63,3 % | 0,519 | 0,198 |
| **Modelo operativo (2021–2023)** | **65,6 %** | **0,543** | **0,190** |
| Mejor regla (por tipo) | 49,9 % | — | — |

Ordena mejor que el de evaluación, pero **subestima ~10 puntos** (dice 0,37 → se desvía 49,6 %), coherente con la
subida real de la tasa. **Recalibración reciente:** se recalibró con los firmados en
2025-S1 ya terminados (18.032) y se comprobó con los firmados desde julio de 2025 (44.298, no usados para
recalibrar): Brier 0,1990 → 0,1925, así que quedó en uso (la regla la decide el código, no una persona). Mejora,
pero aún subestima (dice 0,39 → se desvía 53 %) porque la tasa siguió subiendo (31,9 % en la comprobación). Lectura
honesta: el riesgo sirve para **ordenar**; como probabilidad absoluta es un piso. El orden no cambia al recalibrar.

**Seguimiento en vivo (17-nov):** 57.151 contratos con desviación registrada. De los 31.750 vigentes o nuevos, ya
se desvió el 30,7 % de la franja Alta, 24,0 % de la Media y 13,9 % de la Baja (y siguen terminando).

**Tamaño y tope legal:** de 16.435 contratos con adición en valor medible, la mediana agrega 35,7 % del valor
inicial y **5.627 quedan entre 45 % y 55 %**: se amontonan justo en el tope del 50 % de la Ley 80 (art. 40).
1.996 lo superan (excepciones legales o imprecisión del valor inicial estimado = precio base − descuento).

**Paridad (1.000 contratos de 2024 recalculados en vivo × 31 variables): 100 % de coincidencia, 0 diferencias.**
La consulta en vivo calcula exactamente lo mismo que Spark.

**Pruebas de humo: 23/23 el 18-nov** (`./infra/probar_app.sh`; entonces eran 22 más la de HTTPS; hoy el script
tiene 25 más la de HTTPS, tras agregar las de definición única de alerta, niveles de la bandeja y perfil del contratista), incluidas la consulta en vivo,
la búsqueda de hiperparámetros, el impacto, la evidencia del lago y que la base no sea accesible desde internet.

## Arquitectura

```
LOTE (al corte):    SECOP ─► S3 raw ─► Spark trusted/refined ─► entrenamiento ─► PostgreSQL
VELOCIDAD (2×/día): SECOP API ─► actualizador (6:00 y 16:00) ─► motor en línea ─► mismo modelo ─► PostgreSQL
BAJO DEMANDA:       auditor ─► /consultar ─► SECOP API ─► motor en línea ─► mismo modelo ─► respuesta
```

Es una **arquitectura Lambda**: capa por lotes para reentrenar con todo el historial, capa de velocidad para lo nuevo.

## Por qué así (y qué se descartó)

| Decisión | Alternativa descartada | Por qué |
|---|---|---|
| Buscar contratos nuevos comparando IDs (ventana 120 días) | Pedir "los firmados ayer" | SECOP registra tarde con frecuencia y datos.gov.co recarga el dataset completo cada día (todos los registros quedan con la misma fecha de carga, verificado), así que no hay marca de "nuevo". Comparar IDs no pierde nada. |
| Reconciliar cada día el estado de TODOS los contratos | Leer solo los cambios | Por la misma recarga diaria no hay forma confiable de saber qué cambió; la reconciliación completa es idempotente (dos corridas dan lo mismo) y cuesta ~1 minuto. |
| Reentrenar el modelo operativo con 2021–2023 | Desplegar el mismo de la prueba (2021–2022) | Primero se demuestra el método con una prueba intocada; luego se reentrena con datos más recientes, como se hace en producción. Se valida con 2025–2026 antes de usarlo. |
| Actualización dos veces al día (6:00 y 16:00 COT) | Una vez al día / streaming (Kafka, Kinesis) | datos.gov.co republica cada dataset una vez al día a horas distintas (medido: Adiciones ~06:00 UTC, Contratos ~18:30 UTC). Con una sola corrida a las 6:00 COT los contratos nuevos llegaban ~17 h tarde; la de las 16:00 los recoge ~2,5 h después. Streaming sería costo y complejidad sin beneficio. |
| Motor en línea propio + prueba de paridad | Recalcular con Spark para cada consulta | Spark tarda minutos en arrancar; la consulta debe tardar segundos. La paridad demuestra que ambos caminos dan lo mismo. |
| Historial en línea = foto al corte + contratos nuevos | Recalcular todo el historial en cada consulta | Recalcular exigiría cruzar millones de filas por consulta. La foto se renueva en cada reentrenamiento. |
| Temporizador systemd en el servidor | Lambda + EventBridge | La lógica ya vive en el contenedor de la API con el modelo cargado; un temporizador es lo más simple y auditable. En producción: EventBridge Scheduler + ECS. |
| Carga idempotente (INSERT ... ON CONFLICT sobre los IDs que faltan en la ventana de 120 días) | Insertar solo lo nuevo | Si un día falla, el siguiente lo recupera sin duplicar. |
| Ordenar por ID antes de entrenar | Confiar en el orden de Spark | LightGBM muestrea filas; sin orden fijo, dos corridas dan modelos levemente distintos. |
| Tope legal en salarios mínimos, con excepciones por tipo y régimen | Bandas de tamaño en pesos (Leve–Muy alta) | La ley mide el 50 % en SMMLV: un contrato de 2025 adicionado en 2026 (SMMLV +23 %) puede sumar ≈ 61,5 % en pesos sin pasar el tope; medir en pesos marcaba excesos que no lo son. El 13 % de los contratos es de régimen especial (sin Ley 80) y la interventoría tiene excepción propia. Las bandas tenían cortes elegidos a mano; el % real y el tope legal no. |
| Tres páginas del auditor (Bandeja, Expediente, Territorios y entidades) y un expediente único | Seis páginas (bandeja, consulta, priorizar, mapa, entidades, guía) | Las seis repetían la misma lista. Cada página responde ahora a una decisión distinta y toda fila abre la misma ficha (profundización), como pide el criterio de interactividad. |
| Ayuda bajo demanda (encabezados, cifras, «Cómo se calcula») | Texto «De dónde sale» bajo cada cifra | El texto permanente competía con los datos. La trazabilidad sigue ahí, a un clic, y la guía de sustentación la documenta completa. |
| Títulos descriptivos y ninguna respuesta escrita en el tablero del auditor | Títulos declarativos con el hallazgo; preguntas como títulos | El tablero simula la herramienta real del auditor: él llega a la respuesta con el gráfico correcto, sus ejes, leyenda, color y filtros, y la cifra cambia con cada filtro (un título fijo con la respuesta dejaría de ser cierto al filtrar). Los hallazgos explícitos van en las diapositivas, como en el ejemplo del manual. La vista técnica conserva sus títulos calculados. |
| Forma del gráfico según la pregunta | Barras para todo | Cuadrícula de 100 para «de cada 100 revisados», puntos para comparar métodos, pesas para antes/después, líneas para curvas, barra con meta para el tope legal, mapa para territorio, barra 100 % apilada para una parte de un todo (el manual del curso desaconseja tortas y donas: el ángulo se compara peor que la longitud), barras divergentes para desviación frente al país, pesas (con y sin) para condiciones al firmar, histograma para la distribución de la probabilidad, línea acumulada (modelo frente al azar) para elegir los cupos y líneas de acierto según la capacidad para la confiabilidad. |
| Color por función: gris de contexto, turquesa para lo que estima el modelo, tinta para lo observado y rojo solo para el estado «alerta» | Un color por categoría; ámbar para alertas; rojo para la probabilidad alta | Manual: los colores de estado se reservan para estado y siempre van con ícono y texto. Rojo (con ⚠ o ▲) en alertas abiertas, posible exceso del tope, KPI que empeora, probabilidad alta que no cabe en los cupos, departamentos 2 o más puntos por encima del país (barras y mapa, con el mismo corte que el KPI) y entidades con exceso claro (prueba al 99,8 %). La probabilidad sigue en turquesa (es una estimación, no un estado) y un contrato desviado en tinta (desviación no es irregularidad). |
| Diagnóstico de sesgo y varianza (`modelo/diagnostico.py`) | Solo métricas de prueba | La rúbrica de aprendizaje automático pide curvas de aprendizaje o validación y errores por segmento; se calculan en el servidor con la misma partición y quedan en `/diagnostico`. |
| Riesgo en pantalla entre 1 % y 99 % | Mostrar «100 %» | Una probabilidad de 0,996 redondeada a 100 % se lee como certeza. Solo cambia lo que se ve; el orden y los cálculos usan el valor exacto. |
| Una sola cifra para «al azar» (la tasa del año) | Mostrar además el sorteo simulado | El sorteo daba 20,3 % y la tasa 21,2 %: dos números para lo mismo confundían. |
| Filtros de arriba = toda la página; estado junto a cada lista | Estado arriba con los demás | Con el estado arriba, las cifras de la página no cambiaban con él. |
| Títulos largos partidos en líneas | Títulos cortados | Plotly corta lo que no cabe; se parten a 70 caracteres (38 en columnas). |
| Costo-beneficio en barras de «desviados de más» | Puntos de cada modelo de 0 a 4.000 | El mensaje es la diferencia; a esa escala no se veía. |
| Acceso por HTTPS (Caddy + Let's Encrypt) con contraseña, dominio `<ip>.sslip.io` e IP fija | Abrir 8501 a internet / pedir a cada red que permita la IP | El 443 casi nunca está bloqueado (la red de la universidad bloqueaba 8501). La contraseña se guarda solo como hash bcrypt cifrado en SSM; la API sigue cerrada. sslip.io evita comprar un dominio para el piloto. |
| «Estimado vs observado» con los mismos contratos (terminados) y desde 2025 | Riesgo de todos vs tasa de los terminados, todos los años | Comparar grupos distintos no mide nada, y con 2021–2023 el modelo ya conocía el desenlace. Se agregó `riesgo_medio_terminados` a `/territorio` y el gráfico avisa si se eligen años vistos. |
| Vista técnica oculta en el mismo tablero | Dos aplicaciones | Mismo acceso y mismo despliegue; el auditor no ve métricas que no necesita. Es separación de uso, no de seguridad (todo está tras la contraseña). |
| Mapa de Colombia con fondo de referencia, clases de color y tooltip | Fondo blanco sin referencias (Carto pedía llave de API) | El auditor necesita ubicarse: fondo gris claro de Esri (sin llave) con países vecinos y ciudades; 5 clases de color validadas para daltonismo (conteos por quintiles; tasas frente al promedio nacional); tooltip con las cifras; botones + y − para acercar (la rueda sigue bajando la página). Streamlit 1.40 no entrega el clic sobre mapas (verificado), así que la profundización sigue en la tabla. Límites DANE simplificados (33 departamentos, nombres iguales a SECOP). |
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
- El valor al firmar se reconstruye (precio base × (1 − descuento)): SECOP II no lo publica aparte porque el campo
  «valor del contrato» se actualiza con cada adición. Si el proceso no tuvo adjudicación formal (contratación directa,
  régimen especial), SECOP publica el valor adjudicado como 0 y se usa el precio base. Si el proceso terminó en varios
  contratos (lotes), sin adiciones se usa el valor del contrato y, con adiciones, el valor inicial queda vacío (ver
  `docs/fase2_eda.md`). El % en salarios mínimos usa el año de la primera adición: si
  hubo adiciones en años posteriores, el % real es igual o menor (aproximación conservadora).
- Buscar por enlace del proceso tarda ~13 s (la búsqueda por URL de datos.gov.co es lenta); por ID, ~1 s.

## 3 preguntas que te haría el jurado

1. **"¿Esto sirve hoy o solo para el pasado?"** → Hoy: dos veces al día puntúa lo que SECOP acaba de publicar y cualquier
   contrato se consulta en vivo. Y está comprobado en 2025–2026, contratos que el modelo nunca vio: 64 de cada 100
   del top 10 % se desviaron.
2. **"¿Cómo garantizan que la consulta en vivo calcula lo mismo que el entrenamiento?"** → Mismo módulo de variables
   y una prueba de paridad que recalcula en vivo 1.000 contratos y los compara variable por variable con Spark.
3. **"¿Por qué no usaron streaming?"** → Porque la fuente se actualiza una vez al día; la arquitectura se ajusta a la
   frecuencia real del dato.
