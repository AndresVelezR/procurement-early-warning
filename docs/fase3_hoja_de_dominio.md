# Fase 3 · Hoja de dominio: modelado

## Qué hicimos (en 5 líneas)

1. **Partición temporal:** entrena con 2021–2022 (68.687 contratos), elige hiperparámetros y calibra con 2023
   (44.398), evalúa **una sola vez** con 2024 (43.748). Simula usar el pasado para predecir el futuro.
2. **Cinco competidores:** azar, regla por tipo de contrato, regla por historial de la entidad (la línea base de la
   propuesta), regresión logística y LightGBM.
3. **LightGBM** (63 hojas, mínimo 200 contratos por hoja, 292 árboles con freno temprano) fue el mejor en 2023 y se
   evaluó **una sola vez** en 2024 (modelo de evaluación). En la fase 5, con la misma configuración, se reentrenó
   un **modelo operativo** con 2021–2023 (calibra con 2024, valida con 2025–2026): es el que hoy puntúa.
4. **Calibración isotónica** con 2023: el puntaje se vuelve una probabilidad honesta.
5. **SHAP:** importancia global y los 3 motivos principales de cada contrato.

## Resultado (prueba 2024, tasa base 21,2 %)

| Modelo | PR-AUC | ROC-AUC | Precisión top 5 % | Precisión top 10 % | Lift top 10 % |
|---|---|---|---|---|---|
| Azar | 0,210 | 0,498 | 19,6 % | 20,3 % | 1,0× |
| Regla: tipo de contrato | 0,302 | 0,621 | 47,2 % | 41,4 % | 1,9× |
| Regla: historial de la entidad | 0,331 | 0,640 | 42,2 % | 40,5 % | 1,9× |
| Regresión logística | 0,435 | 0,726 | 61,5 % | 53,5 % | 2,5× |
| **LightGBM (evaluación)** | **0,469** | **0,754** | **64,0 %** | **57,8 %** | **2,7×** |

**La frase para la sustentación:** si un ente de control audita solo el 10 % de los contratos de 2024, escogiéndolos
con el modelo encuentra **58 desviados de cada 100 revisados**; al azar encontraría 21 (la tasa base), y con la mejor regla simple, 41.
Ese 10 % concentra el **27 %** de todas las desviaciones del año.

**No solo aprende el tipo de contrato.** Dentro de cada tipo, el top 10 % supera de lejos la tasa del tipo:

| Tipo | Contratos 2024 | Tasa del tipo | Precisión top 10 % del tipo |
|---|---|---|---|
| Suministros | 20.078 | 18,6 % | 43,7 % |
| Compraventa | 14.428 | 14,8 % | 44,1 % |
| Obra | 6.447 | 34,7 % | 65,4 % |
| Consultoría | 1.438 | 28,9 % | 54,9 % |
| Interventoría | 1.357 | 56,0 % | 75,7 % |

**Calibración (2024).** Brier 0,1424. Cuando el modelo dice 0,50–0,70 se desvía el 61 %; 0,70–0,95 → 74 %;
0,95 o más → 8 de 8. La isotónica casi no cambió el Brier (0,1427 → 0,1424): LightGBM ya venía bien calibrado.

**Qué pesa más (SHAP medio):** tasa histórica de la entidad, precio base, duración pactada, tipo de contrato,
segmento UNSPSC (qué se compra), departamento, sector, descuento frente al precio base, historial del proveedor.

## Costo-beneficio: LightGBM frente a regresión logística

Medido en el servidor del proyecto (t3.large, 2 vCPU) con `app/modelo/costo_beneficio.py`: misma partición (entrena
2021–2022, elige y calibra con 2023) y la misma configuración ya elegida. Resultado en `docs/costo_beneficio_2026-11-16.json`
y en la página técnica «Costo-beneficio del modelo» del tablero.

| | Regresión logística | LightGBM |
|---|---|---|
| Desviados encontrados auditando el 10 % de 2024 (4.375 contratos) | 2.341 | **2.529 (+188)** |
| Desviados encontrados auditando el 10 % de 2025–2026 (6.233) | 3.832 | **3.964 (+132)** |
| PR-AUC 2024 | 0,435 | **0,469** |
| Brier 2024 (calibradas con 2023) | 0,1475 | **0,1424** |
| Elegir configuración / entrenar el final | 9,9 s / 2,9 s | 44,9 s / 5,6 s |
| Costo en servidor (elegir + entrenar) | US$ 0,0003 | US$ 0,0012 |
| Puntuar un contrato (mediana de 300) | 8,7 ms | 7,0 ms |
| Explicar los 43.748 contratos de 2024 | 0,3 s (coeficiente × valor) | 355 s (SHAP, ≈ 8 ms c/u) |
| Tamaño del modelo | 0,02 MB (200 coeficientes) | 2,03 MB (292 árboles) |

**¿Es suerte?** Bootstrap pareado de 1.000 remuestreos de 2024 (los dos modelos sobre la misma muestra): LightGBM gana
en el 100 % de los remuestreos; ventaja en precisión top 10 % = +4,3 puntos, IC 95 % [+2,9; +5,6]. En PR-AUC, +0,033
[+0,027; +0,040].

**Conclusión.** Se queda LightGBM: 188 desviados más por año con el mismo esfuerzo de auditoría (para igualarlo, la
logística tendría que revisar 457 contratos más), y la ventaja se repite en 2025–2026. El costo en dinero es
despreciable; el costo real es de complejidad y de explicación: la logística se explica sola, LightGBM necesita SHAP,
que es el paso más pesado (minutos al reentrenar, milisegundos por consulta). La logística se conserva como
comparación en cada reentrenamiento y como respaldo. Lo que no se midió: el costo de una auditoría (si cuesta C, igualar
a LightGBM con la logística cuesta 457 × C más al año).

## Diagnóstico: ¿le falta aprender o memoriza? ¿dónde se equivoca más?

Corrido en el servidor con `app/modelo/diagnostico.py` (misma partición y misma configuración ya elegida). Resultado en
`docs/diagnostico_2026-11-16.json`, en `GET /diagnostico` y en la página técnica «Modelo: entrenamiento y prueba».

**Curva de aprendizaje** (PR-AUC; al azar sería la tasa base):

| Datos de 2021–2022 usados | Contratos | Entrenamiento | 2023 (no vistos) | Brecha |
|---|---|---|---|---|
| 10 % | 6.869 | 0,750 | 0,401 | 0,35 |
| 25 % | 17.172 | 0,766 | 0,424 | 0,34 |
| 50 % | 34.344 | 0,719 | 0,441 | 0,28 |
| 75 % | 51.515 | 0,674 | 0,447 | 0,23 |
| 100 % | 68.687 | 0,647 | 0,459 | 0,19 |

Lectura: con más datos el modelo memoriza menos (la de entrenamiento baja) y generaliza mejor (la de 2023 sube); la
brecha se cierra pero no desaparece, y 2023 todavía sube al final (+0,012 del 75 % al 100 %). Queda algo de **varianza**
que más historia reduce. Eso justifica que el modelo en uso se reentrene con 2021–2023: en 2025–2026 acierta 66,1 de
cada 100 revisados frente a 63,1 del modelo de evaluación (fase 5).

**Curva de validación** (número de árboles, hasta 800): la PR-AUC de 2023 es máxima con **292 árboles**, exactamente los
que eligió el freno temprano. Con 800 árboles el entrenamiento llega a 0,792 y 2023 baja a 0,454: agregar árboles
después de ese punto solo memoriza (sobreajuste).

**Errores por segmento** (prueba 2024; dentro de cada grupo se revisa 1 de cada 10 de mayor riesgo):

| Segmento | Contratos | Tasa del grupo | Acierto revisando 1 de 10 | Veces el azar |
|---|---|---|---|---|
| Entidad sin contratos previos | 328 | 17,4 % | 39,4 % | 2,3 |
| Entidad con 1 a 19 previos | 5.113 | 17,2 % | 41,5 % | 2,4 |
| Entidad con 20 o más previos | 38.307 | 21,8 % | 59,2 % | 2,7 |
| Menos de $ 20 millones | 10.315 | 11,4 % | 41,7 % | 3,6 |
| $ 20 a 100 millones | 17.896 | 17,4 % | 43,6 % | 2,5 |
| $ 100 a 500 millones | 9.446 | 27,2 % | 58,4 % | 2,2 |
| Más de $ 500 millones | 5.959 | 39,6 % | 74,0 % | 1,9 |
| Régimen especial (sin Ley 80) | 6.554 | 17,3 % | 41,7 % | 2,4 |
| Estatuto general (Ley 80) | 37.194 | 21,9 % | 59,8 % | 2,7 |
| Interventoría | 1.357 | 56,0 % | 75,7 % | 1,4 |

Lectura: el modelo acierta menos donde le falta su señal más fuerte, el historial de la entidad (entidades nuevas o con
pocos contratos), y en contratos pequeños y de régimen especial. Aun así supera al azar del propio grupo en todos. El
menor margen es interventoría, porque ya se desvía más de la mitad: ahí hay poco que ordenar.

## Por qué así (y qué se descartó)

| Decisión | Alternativa descartada | Por qué |
|---|---|---|
| Partición temporal | Partición aleatoria / validación cruzada | Aleatoria mezcla futuro y pasado: infla las métricas. En la vida real el modelo predice contratos futuros. |
| Evaluar 2024 una sola vez | Ajustar mirando 2024 | Si se elige el modelo mirando la prueba, la prueba deja de ser independiente. Todo se eligió con 2023. |
| PR-AUC y precisión top-k | Exactitud (accuracy) | Con 21 % de positivos, decir "nadie se desvía" da 79 % de exactitud y no sirve. La decisión real es "a cuáles audito primero": eso mide top-k. |
| Comparar contra reglas simples | Mostrar solo el modelo | Un modelo solo vale si supera lo que un auditor haría sin él. LightGBM supera la mejor regla en 16 puntos de precisión. |
| LightGBM | Redes neuronales | En datos tabulares de este tamaño los árboles potenciados son el estado del arte, entrenan en minutos y se explican con SHAP exacto. |
| Tasas históricas con suavizado bayesiano | Tasa cruda | Una entidad con 1 contrato desviado de 1 no tiene "100 %": con pocos datos la tasa se acerca a la general. |
| Calibración isotónica con 2023 | Sin calibrar / calibrar con entrenamiento | Calibrar con datos que el modelo ya vio da probabilidades optimistas. |
| Evidencia = modelo de evaluación (2021–2022, prueba única 2024) | Elegir y medir con el mismo año | La prueba de 2024 queda intocada. Después (fase 5) se reentrena con 2021–2023 la misma configuración y se valida en 2025–2026 antes de desplegarla, como se hace en producción. |
| SHAP de LightGBM (`pred_contrib`) | Importancia por ganancia | La ganancia no dice la dirección ni explica un contrato puntual; SHAP sí, y suma exactamente la predicción. |

## Limitaciones (para declararlas antes de que pregunten)

- Es una **alerta de priorización**, no una prueba de irregularidad: muchas adiciones y prórrogas son legítimas.
- La etiqueta mide desviaciones **registradas** en SECOP II; si una entidad no registra, parece "sana".
- Las tasas históricas favorecen a entidades con historia; una entidad nueva recibe la tasa general. Medido: con
  entidades sin contratos previos acierta 39 de cada 100 revisados, frente a 59 con entidades de 20 o más previos.
- Hay 527 contratos censurados en 2023–2024 con más desviación de lo normal (contratos largos con prórroga temprana).

## Preguntas que te haría el jurado

1. **"¿Su modelo no estará aprendiendo solo que las obras se desvían más?"** → No: dentro de cada tipo, el top 10 %
   duplica o triplica la tasa del tipo (suministros: 18,6 % → 43,7 %). Además, la regla por tipo queda 16 puntos debajo.
2. **"¿Por qué confiar en que funcionará el próximo año?"** → Porque así se evaluó: entrenado con 2021–2022 y probado
   en 2024, un año que el modelo nunca vio. Además las probabilidades se cumplen (calibración en 2024).
3. **"¿Por qué LightGBM y no la regresión logística, que es más simple?"** → Porque con el mismo esfuerzo encuentra
   188 desviados más en 2024 (+4,3 puntos, IC 95 % [+2,9; +5,6]) y 132 más en 2025–2026, por una décima de centavo de
   dólar más por entrenamiento. El precio es la explicación: se paga con SHAP exacto.
4. **"¿Hay sobreajuste?"** → Algo, y está medido: la brecha entrenamiento–2023 baja de 0,35 a 0,19 al usar todos los
   datos, y el número de árboles (292) es justo donde 2023 deja de mejorar. Más árboles solo memorizan.
5. **"¿Qué significa un riesgo de 0,7?"** → Que de 100 contratos con ese puntaje, unos 70 terminan con adición o
   prórroga (en 2024 fue 74 % para el rango 0,7–0,95).
