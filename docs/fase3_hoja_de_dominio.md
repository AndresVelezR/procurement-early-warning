# Fase 3 · Hoja de dominio: modelado

## Qué hicimos (en 5 líneas)

1. **Partición temporal:** entrena con 2021–2022 (68.687 contratos), elige hiperparámetros y calibra con 2023
   (44.398), evalúa **una sola vez** con 2024 (43.748). Simula usar el pasado para predecir el futuro.
2. **Seis competidores:** azar, regla por tipo de contrato, regla por historial de la entidad (la línea base de la
   propuesta), regresión logística, Random Forest y LightGBM.
3. **Búsqueda de hiperparámetros con 2023** (53 configuraciones: 8 de logística, 4 de Random Forest, 41 de LightGBM;
   13 minutos en el servidor). **LightGBM** (103 hojas, mínimo 61 contratos por hoja, tasa de aprendizaje 0,053,
   regularización L2 15, 133 árboles con freno temprano) fue el mejor en 2023 (PR-AUC 0,4625 contra 0,4512 de Random
   Forest y 0,4267 de la logística) y se evaluó **una sola vez** en 2024 (modelo de evaluación). En la fase 5, con la misma configuración, se reentrenó
   un **modelo operativo** con 2021–2023 (calibra con 2024, valida con 2025–2026): es el que hoy puntúa.
4. **Calibración isotónica** con 2023: el puntaje se vuelve una probabilidad honesta.
5. **SHAP:** importancia global y los 3 motivos principales de cada contrato.

## Resultado (prueba 2024, tasa base 21,2 %)

| Modelo | PR-AUC | ROC-AUC | Precisión top 5 % | Precisión top 10 % | Lift top 10 % |
|---|---|---|---|---|---|
| Azar | 0,210 | 0,498 | 19,6 % | 20,3 % | 1,0× |
| Regla: tipo de contrato | 0,302 | 0,621 | 47,2 % | 41,4 % | 1,9× |
| Regla: historial de la entidad | 0,331 | 0,640 | 42,2 % | 40,5 % | 1,9× |
| Regresión logística | 0,438 | 0,728 | 62,8 % | 54,2 % | 2,6× |
| Random Forest | 0,471 | 0,750 | 65,1 % | 57,3 % | 2,7× |
| **LightGBM (evaluación)** | **0,467** | **0,752** | **64,4 %** | **57,1 %** | **2,7×** |

**Lo que hay que decir sin rodeos:** en 2024, Random Forest quedó apenas por encima de LightGBM (0,2 puntos de
precisión, 0,004 de PR-AUC), y en el monitoreo 2025–2026 la diferencia a su favor es mayor (66,5 contra 63,5 de cada
100). La regla fijada antes de mirar la prueba fue "se elige con 2023", y en 2023 ganó LightGBM. Cambiar de modelo
ahora sería elegir mirando la prueba, que es justo lo que la partición temporal evita. Lo que sí queda abierto, como
mejora con método: decidir entre las dos familias con una validación más larga (por ejemplo 2023 y 2025-S1) o
combinarlas, y comprobarlo en datos nuevos. Los dos son ensambles de árboles y quedan a la par; ambos superan a la
logística y a las reglas con margen.

**La frase para la sustentación:** si un ente de control audita solo el 10 % de los contratos de 2024, escogiéndolos
con el modelo encuentra **57 desviados de cada 100 revisados**; al azar encontraría 21 (la tasa base), y con la mejor regla simple, 41.
Ese 10 % concentra el **27 %** de todas las desviaciones del año.

**No solo aprende el tipo de contrato.** Dentro de cada tipo, el top 10 % supera de lejos la tasa del tipo:

| Tipo | Contratos 2024 | Tasa del tipo | Precisión top 10 % del tipo |
|---|---|---|---|
| Suministros | 20.078 | 18,6 % | 42,6 % |
| Compraventa | 14.428 | 14,8 % | 45,3 % |
| Obra | 6.447 | 34,7 % | 65,1 % |
| Consultoría | 1.438 | 28,9 % | 50,7 % |
| Interventoría | 1.357 | 56,0 % | 75,0 % |

**Calibración (2024).** Brier 0,1430; la isotónica casi no lo cambió (0,1433 → 0,1430): LightGBM ya venía bien
calibrado (figura `calibracion.png`). En el modelo en uso se comprobó por franjas con contratos firmados desde julio de
2025 que no vio nadie: cuando dice 0,5–0,7 (en promedio 0,59) se desvió el 66 %; cuando dice 0,7–1,0 (en promedio
0,80), el 83 % (fase 5).

**Qué pesa más (SHAP medio):** tasa histórica de la entidad, precio base, duración pactada, tipo de contrato,
segmento UNSPSC (qué se compra), departamento, sector, descuento frente al precio base, historial del proveedor.

## Impacto para el auditor (en pesos, días y horas) y casos aplicados

Medido en el servidor con `app/modelo/impacto.py` usando el **modelo de evaluación** (entrena 2021–2022, nunca vio
2024 ni 2025–2026). Resultado en `docs/impacto_2026-11-16.json`, en `GET /impacto` y en el tablero. Pesos adicionados
= valor hoy en SECOP − (precio base × (1 − descuento)), solo con un % plausible (0 a 500 %): se pueden medir 2.978 de
los 3.685 contratos de 2024 con adición en valor. "Azar" = lo esperado al escoger los mismos contratos sin modelo.

**Auditando 1 de cada 10 contratos de 2024 (4.375 revisiones):**

| | Al azar | Regla por tipo | **Modelo** |
|---|---|---|---|
| Contratos desviados encontrados | 928 | 1.810 | **2.499** |
| Pesos adicionados en esos contratos | $ 42.100 millones | $ 141.300 millones | **$ 224.700 millones** (53 % del total del año) |
| Días de prórroga en esos contratos | 44.882 | — | **188.994** (42 % del total) |
| Revisiones por cada desviado encontrado | 4,7 | 2,4 | **1,75** |

Para encontrar los mismos 2.499 al azar habría que revisar unos 11.778 contratos: 7.403 revisiones más. Con un
**supuesto** de 8 horas por revisión (no medido; es un parámetro del archivo), son unas 59.000 horas. En 2025–2026 se
repite: 3.959 desviados contra 1.889 al azar y $ 183.000 millones contra $ 37.400 millones.

**Umbrales (2024):** riesgo ≥ 0,5 marca el 5,9 % de los contratos y acierta 62,7 %; 0,3–0,5 marca el 10,6 % y acierta
42,9 %. Con 0,4 se marca casi exactamente el 10 % (4.357) y acierta 57,2 %. El tablero usa las franjas Alta (≥ 0,5),
Media (0,3–0,5) y Baja; esta tabla dice cuánto acierta cada una. La decisión práctica es "cuántos puedo revisar",
y de ahí sale el umbral, no al revés.

**Cuatro casos aplicados (2024, elegidos con reglas fijas, no a mano):**

| Caso | Regla | Qué fue | Qué enseña |
|---|---|---|---|
| Acierto | El de mayor riesgo que sí se desvió | Compraventa de $ 1,5 millones de un establecimiento penitenciario; su entidad se desvió en 98 de 139 contratos previos (71 %) | El historial de la entidad es la señal más fuerte |
| Falsa alarma | El de mayor riesgo que NO se desvió | Compraventa de $ 48 millones de otro establecimiento penitenciario (60 % de historial) | El modelo hereda el patrón de la entidad aunque el contrato no se desvíe: es priorización, no acusación |
| No detectado | El desviado con más pesos adicionados en la mitad de menor riesgo | Obra de $ 2.381 millones por licitación en Bolívar, riesgo 0,15, adicionó $ 1.266 millones (53 %) | Un contrato grande y sin señales de historial se escapa: por eso el tablero también ordena por tamaño y tope legal |
| Entidad nueva | El de mayor riesgo de una entidad sin contratos previos | Obra de mínima cuantía, riesgo 0,72; no se desvió | Sin historial, el modelo se apoya en tipo y objeto; es el segmento menos preciso |

## Costo-beneficio: LightGBM frente a regresión logística

Medido en el servidor del proyecto (t3.large, 2 vCPU) con `app/modelo/costo_beneficio.py`: misma partición (entrena
2021–2022, elige y calibra con 2023) y la misma configuración ya elegida. Resultado en `docs/costo_beneficio_2026-11-16.json`
y en la página técnica «Costo-beneficio del modelo» del tablero.

| | Regresión logística | LightGBM |
|---|---|---|
| Desviados encontrados auditando el 10 % de 2024 (4.375 contratos) | 2.370 | **2.499 (+129)** |
| Desviados encontrados auditando el 10 % de 2025–2026 (6.233) | 3.852 | **3.959 (+107)** |
| PR-AUC 2024 | 0,438 | **0,467** |
| Brier 2024 (calibradas con 2023) | 0,1471 | **0,1430** |
| Configuraciones probadas / tiempo de la búsqueda | 8 / 22 s | 41 / 613 s |
| Entrenar el modelo final | 2,3 s | 2,8 s |
| Costo en servidor (buscar + entrenar) | US$ 0,0006 | US$ 0,0142 |
| Puntuar un contrato (mediana de 300) | 6,5 ms | 5,5 ms |
| Explicar los 43.748 contratos de 2024 | 0,3 s (coeficiente × valor) | 241 s (SHAP, ≈ 5,5 ms c/u) |
| Tamaño del modelo | 0,02 MB (200 coeficientes) | 1,50 MB (133 árboles) |

**¿Es suerte?** Bootstrap pareado de 1.000 remuestreos de 2024 (los dos modelos sobre la misma muestra): LightGBM gana
en el 100 % de los remuestreos; ventaja en precisión top 10 % = +3,0 puntos, IC 95 % [+1,7; +4,3]. En PR-AUC, +0,029
[+0,023; +0,036].

**Conclusión.** Se queda LightGBM: 129 desviados más por año con el mismo esfuerzo de auditoría (para igualarlo, la
logística tendría que revisar 347 contratos más), y la ventaja se repite en 2025–2026. El costo en dinero es
despreciable; el costo real es de complejidad y de explicación: la logística se explica sola, LightGBM necesita SHAP,
que es el paso más pesado (minutos al reentrenar, milisegundos por consulta). La logística se conserva como
comparación en cada reentrenamiento y como respaldo. Lo que no se midió: el costo de una auditoría (si cuesta C, igualar
a LightGBM con la logística cuesta 347 × C más al año).

## Diagnóstico: ¿le falta aprender o memoriza? ¿dónde se equivoca más?

Corrido en el servidor con `app/modelo/diagnostico.py` (misma partición y misma configuración ya elegida). Resultado en
`docs/diagnostico_2026-11-16.json`, en `GET /diagnostico` y en la página técnica «Modelo: entrenamiento y prueba».

**Curva de aprendizaje** (PR-AUC; al azar sería la tasa base):

| Datos de 2021–2022 usados | Contratos | Entrenamiento | 2023 (no vistos) | Brecha |
|---|---|---|---|---|
| 10 % | 6.869 | 0,804 | 0,413 | 0,39 |
| 25 % | 17.172 | 0,791 | 0,429 | 0,36 |
| 50 % | 34.344 | 0,726 | 0,442 | 0,28 |
| 75 % | 51.515 | 0,686 | 0,448 | 0,24 |
| 100 % | 68.687 | 0,660 | 0,463 | 0,20 |

Lectura: con más datos el modelo memoriza menos (la de entrenamiento baja) y generaliza mejor (la de 2023 sube); la
brecha se cierra pero no desaparece, y 2023 todavía sube al final (+0,014 del 75 % al 100 %). Queda algo de **varianza**
que más historia reduce. Eso justifica que el modelo en uso se reentrene con 2021–2023: en 2025–2026 acierta 65,6 de
cada 100 revisados frente a 63,3 del modelo de evaluación (fase 5).

**Curva de validación** (número de árboles, hasta 800): la PR-AUC de 2023 es máxima con **133 árboles**, exactamente los
que eligió el freno temprano. Con 800 árboles el entrenamiento llega a 0,934 y 2023 baja a 0,446: agregar árboles
después de ese punto solo memoriza (sobreajuste).

**Errores por segmento** (prueba 2024; dentro de cada grupo se revisa 1 de cada 10 de mayor riesgo):

| Segmento | Contratos | Tasa del grupo | Acierto revisando 1 de 10 | Veces el azar |
|---|---|---|---|---|
| Entidad sin contratos previos | 328 | 17,4 % | 45,5 % | 2,6 |
| Entidad con 1 a 19 previos | 5.113 | 17,2 % | 40,1 % | 2,3 |
| Entidad con 20 o más previos | 38.307 | 21,8 % | 58,5 % | 2,7 |
| Menos de $ 20 millones | 10.315 | 11,4 % | 40,6 % | 3,5 |
| $ 20 a 100 millones | 17.896 | 17,4 % | 42,8 % | 2,5 |
| $ 100 a 500 millones | 9.446 | 27,2 % | 57,2 % | 2,1 |
| Más de $ 500 millones | 5.959 | 39,6 % | 76,2 % | 1,9 |
| Régimen especial (sin Ley 80) | 6.554 | 17,3 % | 41,2 % | 2,4 |
| Estatuto general (Ley 80) | 37.194 | 21,9 % | 59,1 % | 2,7 |
| Interventoría | 1.357 | 56,0 % | 75,0 % | 1,3 |

Lectura: el modelo acierta menos donde le falta su señal más fuerte, el historial de la entidad (entidades con pocos
contratos; las 328 sin ninguno son tan pocas que su 45 % es poco estable), y en contratos pequeños y de régimen especial. Aun así supera al azar del propio grupo en todos. El
menor margen es interventoría, porque ya se desvía más de la mitad: ahí hay poco que ordenar.

## Por qué así (y qué se descartó)

| Decisión | Alternativa descartada | Por qué |
|---|---|---|
| Partición temporal | Partición aleatoria / validación cruzada | Aleatoria mezcla futuro y pasado: infla las métricas. En la vida real el modelo predice contratos futuros. |
| Evaluar 2024 una sola vez | Ajustar mirando 2024 | Si se elige el modelo mirando la prueba, la prueba deja de ser independiente. Todo se eligió con 2023. |
| PR-AUC y precisión top-k | Exactitud (accuracy) | Con 21 % de positivos, decir "nadie se desvía" da 79 % de exactitud y no sirve. La decisión real es "a cuáles audito primero": eso mide top-k. |
| Comparar contra reglas simples | Mostrar solo el modelo | Un modelo solo vale si supera lo que un auditor haría sin él. LightGBM supera la mejor regla en 16 puntos de precisión. |
| Búsqueda al azar (40 + la anterior) | Cuadrícula completa | Con el mismo presupuesto cubre mejor las perillas que importan (Bergstra y Bengio, 2012). |
| LightGBM sobre Random Forest | Random Forest | Ganó en 2023, la regla fijada de antemano. En 2024 y 2025–2026 Random Forest quedó a la par o algo arriba: declarado arriba, no se cambia mirando la prueba. |
| LightGBM | Redes neuronales | En datos tabulares de este tamaño los árboles potenciados son el estado del arte, entrenan en minutos y se explican con SHAP exacto. |
| Tasas históricas con suavizado bayesiano | Tasa cruda | Una entidad con 1 contrato desviado de 1 no tiene "100 %": con pocos datos la tasa se acerca a la general. |
| Calibración isotónica con 2023 | Sin calibrar / calibrar con entrenamiento | Calibrar con datos que el modelo ya vio da probabilidades optimistas. |
| Evidencia = modelo de evaluación (2021–2022, prueba única 2024) | Elegir y medir con el mismo año | La prueba de 2024 queda intocada. Después (fase 5) se reentrena con 2021–2023 la misma configuración y se valida en 2025–2026 antes de desplegarla, como se hace en producción. |
| SHAP de LightGBM (`pred_contrib`) | Importancia por ganancia | La ganancia no dice la dirección ni explica un contrato puntual; SHAP sí, y suma exactamente la predicción. |

## Limitaciones (para declararlas antes de que pregunten)

- Es una **alerta de priorización**, no una prueba de irregularidad: muchas adiciones y prórrogas son legítimas.
- La etiqueta mide desviaciones **registradas** en SECOP II; si una entidad no registra, parece "sana".
- Las tasas históricas favorecen a entidades con historia; una entidad nueva recibe la tasa general. Medido: con
  entidades de 1 a 19 contratos previos acierta 40 de cada 100 revisados, frente a 59 con entidades de 20 o más previos.
- Random Forest quedó a la par en 2024 y algo arriba en 2025–2026: la elección de familia con un solo año de
  validación (2023) es la decisión más frágil del proyecto.
- Hay 527 contratos censurados en 2023–2024 con más desviación de lo normal (contratos largos con prórroga temprana).

## Preguntas que te haría el jurado

1. **"¿Su modelo no estará aprendiendo solo que las obras se desvían más?"** → No: dentro de cada tipo, el top 10 %
   duplica o triplica la tasa del tipo (suministros: 18,6 % → 43,7 %). Además, la regla por tipo queda 16 puntos debajo.
2. **"¿Por qué confiar en que funcionará el próximo año?"** → Porque así se evaluó: entrenado con 2021–2022 y probado
   en 2024, un año que el modelo nunca vio. Además las probabilidades se cumplen (calibración en 2024).
3. **"¿Por qué LightGBM y no la regresión logística, que es más simple?"** → Porque con el mismo esfuerzo encuentra
   129 desviados más en 2024 (+3,0 puntos, IC 95 % [+1,7; +4,3]) y 107 más en 2025–2026, por centavo y medio de
   dólar más por búsqueda y entrenamiento. El precio es la explicación: se paga con SHAP exacto.
4. **"¿Hay sobreajuste?"** → Algo, y está medido: la brecha entrenamiento–2023 baja de 0,39 a 0,20 al usar todos los
   datos, y el número de árboles (133) es justo donde 2023 deja de mejorar. Más árboles solo memorizan.
5. **"¿Qué significa un riesgo de 0,7?"** → Que de 100 contratos con ese puntaje, unos 70 terminan con adición o
   prórroga (comprobado en contratos de 2025-S2: lo que el modelo puntuó 0,5–0,7 se desvió 66 %; 0,7–1,0, 83 %).
6. **"¿Y si Random Forest es mejor?"** → En 2024 quedan a la par y en 2025–2026 Random Forest va 3 puntos arriba. La
   elección se hizo con 2023 por regla fija; cambiarla ahora sería ajustar mirando la prueba. Es la primera mejora:
   decidir con una validación más larga o combinar los dos, y probarlo en datos nuevos.
