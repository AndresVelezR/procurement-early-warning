# Formulación del problema

## La decisión que apoya el modelo

**Quién decide:** un equipo de control (Contraloría, personería, oficina de control interno o veeduría) con una
capacidad fija de revisión: puede hacer seguimiento preventivo a **k contratos por periodo**, no a todos.

**Qué decide:** a cuáles de los contratos recién firmados les hace seguimiento primero (revisar la planeación, pedir
informes de supervisión, visitar la obra) **antes** de que la adición o la prórroga ocurra.

**Hoy, sin modelo:** se escoge por denuncias, por tamaño o por tipo de contrato, o al azar. La línea base medida:
al azar se encuentra la tasa del año (21 de cada 100 en 2024); por tipo de contrato, 41 de cada 100.

**Cómo usa el resultado:** ordena los contratos nuevos por riesgo y revisa los primeros k; la ficha de cada uno dice
qué variables subieron su riesgo para orientar la revisión. Es una **alerta de priorización, no una prueba de
irregularidad**: muchas adiciones y prórrogas son legales.

## Preguntas de negocio que responde el tablero

Salen de la propuesta (decisión, tareas del usuario e hipótesis) y se redactan con la fórmula **métrica + segmento +
periodo + referencia + acción**. Esta sección es la fuente de verdad: el tablero y la sustentación las citan tal cual.

**Definiciones (iguales en todas las preguntas):**

- **Desviación:** al menos una adición en valor o una prórroga registrada en SECOP II. No implica irregularidad.
- **Probabilidad de desviación:** la estima el modelo en uso con lo que se sabía el día de la firma; no cambia después.
- **Alcance:** contratos de obra, interventoría, consultoría, suministros y compraventa.
- **Últimos N días:** los N días anteriores a la llegada más reciente a la base (N lo elige el auditor, de 1 a 90; por
  defecto 7, porque la decisión es semanal). Se cuenta desde la última llegada, no desde hoy, porque SECOP II publica
  con uno o dos días de retraso.
- **Elegibles (por revisar):** contratos del alcance que llegaron en los últimos N días y aún no tienen adición ni
  prórroga.
- **k (cupos):** cuántos contratos puede revisar el equipo; lo escribe el auditor, de 1 a 200 (por defecto, 10). El
  tope de 200 es el máximo razonable para un equipo en una semana y mantiene la lista legible; los días tienen tope de
  90 porque después la «alerta temprana» ya no es temprana.
- **Niveles:** alta, 50 % o más; media, de 30 % a 50 %; baja, menos de 30 %.
- **Tasa observada:** de los contratos ya terminados, la parte que se desvió.

**Usuario:** analista o jefe de auditoría de un organismo de control. **Frecuencia:** los datos se actualizan dos veces
al día; la decisión es semanal.

**Pregunta principal.** ¿Cuáles son los k contratos (k = cupos de revisión del equipo, 10 por defecto) con mayor
probabilidad de desviación entre los que llegaron a SECOP II en los últimos N días (7 por defecto) y aún no tienen adición ni
prórroga, y cuántas desviaciones más se esperan en ellos frente a escoger k al azar entre esos mismos contratos, para
decidir a cuáles les hace seguimiento preventivo el equipo de control la próxima semana?

**Preguntas secundarias** (de lo general a lo específico):

| | Tipo | Pregunta |
|---|---|---|
| P1 | Descriptiva | ¿Cuántos de los elegibles de los últimos N días tienen probabilidad alta, frente a los N días anteriores, y cuáles son los k primeros, para saber si los cupos alcanzan? |
| P2 | Descriptiva | ¿Qué departamentos tienen una tasa observada mayor que la del país, y qué entidades tienen más desviaciones de las esperables por sus tipos de contrato, para repartir las auditorías en el territorio? |
| P3 | Diagnóstica | En un contrato priorizado, ¿qué datos conocidos al firmar suben o bajan su probabilidad, y qué tasa de desviación tenían su entidad y su contratista antes de la firma, para decidir qué revisar primero en el expediente? |
| P4 | Diagnóstica | ¿Qué condiciones conocidas al firmar se asocian a una tasa de desviación mayor o menor, frente a los contratos sin esa condición, para orientar la revisión y recomendar mejoras a quienes estructuran los procesos? |
| P5 | Evaluativa | Con el mismo número de revisiones (el 10 % de mayor probabilidad por defecto; de 1 % a 50 %), ¿cuántos contratos desviados encuentra la lista del modelo frente a escoger al azar o con una regla simple, para decidir si se puede confiar en la lista? |

| | Métrica | Segmento | Periodo | Referencia | Acción |
|---|---|---|---|---|---|
| P1 | Número y % de elegibles con probabilidad alta; probabilidad alta fuera de los cupos | Elegibles (filtros de región, departamento, tipo y modalidad) | Últimos N días | Los N días anteriores (medidos a su cierre); umbral del 50 % | Ver si los k cupos cubren a los de probabilidad alta |
| P2 | Tasa observada; desviaciones de más = observadas − esperables por tipo | Departamentos con 30 o más terminados; entidades con 10 o más contratos | Firmados 2021–2026 ya terminados | El país con los mismos filtros; lo esperable por tipo de contrato | Qué territorio o entidad auditar |
| P3 | Aporte de cada dato a la probabilidad, en puntos (SHAP); tasa previa de la entidad y del contratista | Un contrato | Día de su firma | Un contrato típico; lo habitual (tasa de 2025–2026 terminados) | Qué documento revisar primero |
| P4 | Tasa de desviación con y sin la condición; % de contratos con la condición | 7 condiciones: consorcio o unión temporal, pago adelantado, recursos de regalías, Ley de Garantías, firma en noviembre–diciembre, un solo oferente y régimen especial (filtros de años, región, tipo y modalidad) | Firmados en los años elegidos ya terminados (por defecto 2021–2026; el hallazgo de abajo se mide en 2021–2022) | Los contratos sin la condición; todos los terminados | Qué mirar y qué recomendar al estructurar procesos |
| P5 | Desviados encontrados entre los revisados (acierto) y desviados cubiertos | El x % de mayor probabilidad (1 % a 50 %, por defecto 10 %) | Prueba única con 2024 (43.748 terminados); segunda prueba con 2025–2026 | Al azar; regla del historial de la entidad (2024) o del tipo de contrato (2025–2026) | Usar la lista o no |

**KPIs de la página Priorización** (todos del mismo periodo, los últimos N días; el manual pide no mezclar periodos
en la fila de KPIs). Cada uno trae su comparación (▲▼ con color) y su tendencia de 8 periodos:

| KPI | Fórmula | Referencia | Mejor si |
|---|---|---|---|
| Por revisar | Número de elegibles | Los N días anteriores, medidos al cierre de ese periodo (contratos que entonces seguían sin adición ni prórroga) | No aplica: mide la carga |
| Probabilidad alta (≥ 50 %) | Elegibles con probabilidad de 50 % o más (número y %) | Los N días anteriores, igual medidos | Baja |
| Desviaciones esperadas · k cupos | Suma de las probabilidades de los k primeros | Al azar = k × probabilidad media de los elegibles (razón en «veces») | Sube |
| Probabilidad alta fuera de los cupos | Elegibles con probabilidad alta que no caben en los k cupos | El total con probabilidad alta | Baja (0 = los cupos alcanzan) |

**Dónde se responde cada una.** El tablero no escribe las respuestas: cada pregunta se responde mirando un gráfico
elegido según el manual (título descriptivo, ejes, leyenda y color) y moviendo sus filtros. Las respuestas explícitas
van en las diapositivas.

| Pregunta | Página | Qué mira el auditor |
|---|---|---|
| Principal | **Priorización** | KPI de desviaciones esperadas frente al azar y curva «desviaciones esperadas según los cupos» (modelo frente al azar, con la marca en k). Cupos y días se escriben, o un clic en la curva fija los cupos en ese punto. |
| P1 | **Priorización** | KPIs por revisar y probabilidad alta (▲▼ frente a los N días anteriores), barras de los k primeros con el umbral del 50 %, histograma de la probabilidad y barras por departamento (un clic filtra). |
| P2 | **Territorios y entidades** | Barras divergentes de cada departamento frente al país (o mapa) y barras de entidades con más desviaciones que las esperables; un clic abre la ficha de la entidad. |
| P3 | **Expediente** | Un clic en un contrato de P1: aporte de cada dato en puntos, historial de la entidad y del contratista, y simulador «probar otro escenario». |
| P4 | **Condiciones al firmar** | Gráfico de pesas (tasa con y sin cada condición, línea de todos) y frecuencia de cada condición, con filtros de años, región, tipo y modalidad. |
| P5 | **Confiabilidad de la lista** | Deslizador de capacidad (1 % a 50 %): acierto del modelo, una regla y el azar en 2024, desviados encontrados con esas revisiones, la segunda prueba (2025–2026) y los desviados cubiertos. Detalle técnico en la vista técnica (**Resultados en 2024 y 2025**, **Impacto**). |

**Hallazgo que hay que decir (P4):** la propuesta daba como ejemplos de riesgo «un solo oferente» y «firmas al cierre
de la vigencia». En los datos de entrenamiento ambas van con *menos* desviación (18,3 % frente a 20,5 % y 18,6 % frente
a 20,6 %); la que más la sube es consorcio o unión temporal (38,8 % frente a 18,3 %). `docs/eda_2026-11-16.json`.

**Fuera de alcance:** cuánto dinero o cuántos días se agregarán (la magnitud era una extensión opcional y no se hizo),
si la desviación será adición o prórroga, y si un contrato es irregular.

## Traducción a una tarea de aprendizaje automático

| Elemento | Definición |
|---|---|
| Tipo de tarea | Clasificación binaria supervisada, usada como **ordenamiento** (ranking) con probabilidad calibrada |
| Unidad de observación | Un contrato electrónico de SECOP II de obra, interventoría, consultoría, suministros o compraventa, firmado desde 2021 |
| Variable objetivo `y` | 1 si el contrato registra al menos una **adición en valor** o **días adicionados** al plazo; 0 si no |
| Momento de la predicción | El día de la firma: solo variables conocidas en ese instante |
| Horizonte | Hasta el fin **pactado** del contrato + 90 días; antes de eso el contrato es "censurado" (aún no se sabe) |
| Salida | Probabilidad de desviación (calibrada), percentil dentro de su año y los 3 motivos principales (SHAP) |
| Esquema de evaluación | Temporal: entrena 2021-2022, elige con 2023, prueba una sola vez en 2024; segunda prueba en 2025-2026 |

## Por qué el alcance empieza en 2021 y la prueba termina en 2024

La propuesta fijó 2021–2024 sin escribir la razón. Esta sección la deja registrada con la evidencia disponible.

| Año de firma | Contratos en SECOP II (todos los tipos) |
|---|---|
| 2018 | 142.586 |
| 2019 | 142.090 |
| 2020 | 356.623 |
| **2021** | **560.441** |
| 2022 | 707.734 |
| 2023 | 835.394 |
| 2024 | 881.921 |

*Conteo de la exploración inicial (13-nov-2026) sobre el dataset de Contratos (`jbjy-vk9h`).*

1. **Desde 2021 SECOP II es la fuente de casi todas las entidades.** El uso de SECOP II se volvió obligatorio por
   etapas: la Circular Externa 1 de 2019 de Colombia Compra Eficiente lo exigió desde el 1-ene-2020 a las entidades
   de su anexo, esa obligación de 2020 se modificó después, y la Circular Externa 1 de 2021 la renovó para 2021
   (con la suspensión de procesos nuevos en SECOP I para esas entidades). Antes, muchas entidades publicaban en
   SECOP I, que es otra fuente. El salto de 142 mil a 560 mil contratos entre 2019 y 2021 es esa transición.
   Entrenar con los años previos mezclaría un universo de entidades distinto al que el modelo puntúa hoy.
2. **2020 es un año de transición y atípico.** Combina la entrada parcial a SECOP II con la contratación de urgencia
   de la pandemia. *Hipótesis:* su efecto en la etiqueta no se midió.
3. **La prueba termina en 2024 porque la etiqueta necesita tiempo.** Un contrato solo se puede evaluar cuando pasó
   su fin pactado más 90 días. Los firmados en 2025–2026 se usan como monitoreo a medida que maduran.

Los años anteriores a 2021 no se descartan: el historial de entidades y proveedores usa todos los contratos desde
2015 (la ingesta arranca en 2014 por margen). Solo dejan de ser filas de entrenamiento.

## Supuestos (y cómo se vigilan)

1. **Lo registrado es lo ocurrido.** La etiqueta mide desviaciones registradas en SECOP II. Una entidad que no
   registra parece sana (sesgo de registro). Se declara como limitación; no hay otra fuente que lo corrija.
2. **El patrón es estable en el tiempo.** Lo que se aprende de 2021-2022 debe servir para contratos futuros. Se
   comprueba con la prueba temporal (2024) y con el monitoreo de 2025-2026, donde la tasa subió de 20 % a 30 % (por
   prórrogas) y el modelo siguió ordenando bien (63,5 de cada 100 en el 10 % de mayor riesgo; `metricas_modelo_2026-11-16.json`, `monitoreo`).
3. **La capacidad de revisión es fija y escasa.** Por eso la pregunta es "cuáles primero", no "cuáles sí o no".
4. **Revisar un contrato cuesta lo mismo que revisar otro.** Es una simplificación: revisar una obra cuesta más que
   una compraventa. Se usa solo para traducir revisiones a horas (supuesto explícito: 8 horas por revisión).

## Restricciones

- **Sin fuga de información:** no se usa `valor_del_contrato` (SECOP lo actualiza con cada adición); el historial de
  entidades y proveedores solo cuenta eventos anteriores a cada firma; la partición es temporal.
- **Datos abiertos y sin datos personales:** se excluyen 20 columnas personales y los documentos de proveedores se
  seudonimizan con sal secreta.
- **Explicable:** quien audita debe poder decir por qué revisa un contrato (SHAP por contrato, en lenguaje claro).
- **Barato y reproducible:** todo en AWS con scripts; costo por corte de centavos a pocos dólares.

## Costo de cada error y por qué esa métrica

| Error | Qué significa | Costo |
|---|---|---|
| **Falsa alarma** (FP) | Se revisa un contrato que no se iba a desviar | Una revisión gastada (horas de auditor). Además se "molesta" a una entidad sin motivo. |
| **Desviado no detectado** (FN) | No se revisa un contrato que sí se desvía | La desviación ocurre sin seguimiento: la adición mediana es del 35,7 % del valor inicial (16.435 contratos con adición medible). |

Un FN cuesta mucho más que un FP. Aun así, el número de revisiones lo fija la **capacidad**, no un umbral: con k
fijo, cada FP desplaza a un posible acierto. Por eso:

- **Métrica de negocio: precisión en el top-k** (de cada 100 revisados, cuántos se desvían) y su par, la
  **cobertura en el top-k** (qué parte de todas las desviaciones del año se encuentra).
- **Métrica de selección de modelos: PR-AUC.** Resume la calidad del ordenamiento para *cualquier* k (cada equipo
  tiene una capacidad distinta) y, a diferencia de la ROC-AUC, no se infla con el 79 % de negativos.
- **Descartada: exactitud (accuracy).** Decir "nadie se desvía" acierta el 79 % y no sirve para nada.
- **Brier y calibración:** solo importan si alguien usa la probabilidad como umbral (los niveles Alto/Medio/Bajo
  del tablero); se reportan aparte.
