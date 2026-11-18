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

## Supuestos (y cómo se vigilan)

1. **Lo registrado es lo ocurrido.** La etiqueta mide desviaciones registradas en SECOP II. Una entidad que no
   registra parece sana (sesgo de registro). Se declara como limitación; no hay otra fuente que lo corrija.
2. **El patrón es estable en el tiempo.** Lo que se aprende de 2021-2022 debe servir para contratos futuros. Se
   comprueba con la prueba temporal (2024) y con el monitoreo de 2025-2026, donde la tasa subió de 20 % a 30 % (por
   prórrogas) y el modelo siguió ordenando bien (63,6 de cada 100 en el 10 % de mayor riesgo).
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
