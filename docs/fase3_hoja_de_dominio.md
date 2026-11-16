# Fase 3 · Hoja de dominio: modelado

## Qué hicimos (en 5 líneas)

1. **Partición temporal:** entrena con 2021–2022 (68.687 contratos), elige hiperparámetros y calibra con 2023
   (44.398), evalúa **una sola vez** con 2024 (43.748). Simula usar el pasado para predecir el futuro.
2. **Cinco competidores:** azar, regla por tipo de contrato, regla por historial de la entidad (la línea base de la
   propuesta), regresión logística y LightGBM.
3. **LightGBM** (63 hojas, mínimo 200 contratos por hoja, 238 árboles con freno temprano) fue el mejor en 2023 y es el
   desplegado: **exactamente el mismo modelo evaluado** en 2024.
4. **Calibración isotónica** con 2023: el puntaje se vuelve una probabilidad honesta.
5. **SHAP:** importancia global y los 3 motivos principales de cada contrato.

## Resultado (prueba 2024, tasa base 21,2 %)

| Modelo | PR-AUC | ROC-AUC | Precisión top 5 % | Precisión top 10 % | Lift top 10 % |
|---|---|---|---|---|---|
| Azar | 0,215 | 0,508 | 20,7 % | 21,0 % | 1,0× |
| Regla: tipo de contrato | 0,302 | 0,621 | 47,6 % | 40,7 % | 1,9× |
| Regla: historial de la entidad | 0,331 | 0,640 | 42,2 % | 40,5 % | 1,9× |
| Regresión logística | 0,435 | 0,726 | 61,5 % | 53,5 % | 2,5× |
| **LightGBM (desplegado)** | **0,467** | **0,753** | **64,2 %** | **57,9 %** | **2,7×** |

**La frase para la sustentación:** si un ente de control audita solo el 10 % de los contratos de 2024, escogiéndolos
con el modelo encuentra **58 desviados de cada 100 revisados**; al azar encontraría 21, y con la mejor regla simple, 41.
Ese 10 % concentra el **27 %** de todas las desviaciones del año.

**No solo aprende el tipo de contrato.** Dentro de cada tipo, el top 10 % supera de lejos la tasa del tipo:

| Tipo | Contratos 2024 | Tasa del tipo | Precisión top 10 % del tipo |
|---|---|---|---|
| Suministros | 20.078 | 18,6 % | 42,9 % |
| Compraventa | 14.428 | 14,8 % | 44,8 % |
| Obra | 6.447 | 34,7 % | 64,8 % |
| Consultoría | 1.438 | 28,9 % | 54,9 % |
| Interventoría | 1.357 | 56,0 % | 71,3 % |

**Calibración (2024).** Brier 0,1427. Cuando el modelo dice 0,50–0,70 se desvía el 62 %; 0,70–0,90 → 77 %;
el escalón máximo (1,00) → 21 de 22 (95 %). La isotónica casi no cambió el Brier (0,1429 → 0,1427): LightGBM ya venía
bien calibrado.

**Qué pesa más (SHAP medio):** tasa histórica de la entidad, precio base, duración pactada, tipo de contrato,
segmento UNSPSC (qué se compra), departamento, sector, descuento frente al precio base, historial del proveedor.

## Por qué así (y qué se descartó)

| Decisión | Alternativa descartada | Por qué |
|---|---|---|
| Partición temporal | Partición aleatoria / validación cruzada | Aleatoria mezcla futuro y pasado: infla las métricas. En la vida real el modelo predice contratos futuros. |
| Evaluar 2024 una sola vez | Ajustar mirando 2024 | Si se elige el modelo mirando la prueba, la prueba deja de ser independiente. Todo se eligió con 2023. |
| PR-AUC y precisión top-k | Exactitud (accuracy) | Con 21 % de positivos, decir "nadie se desvía" da 79 % de exactitud y no sirve. La decisión real es "a cuáles audito primero": eso mide top-k. |
| Comparar contra reglas simples | Mostrar solo el modelo | Un modelo solo vale si supera lo que un auditor haría sin él. LightGBM supera la mejor regla en 17 puntos de precisión. |
| LightGBM | Redes neuronales | En datos tabulares de este tamaño los árboles potenciados son el estado del arte, entrenan en minutos y se explican con SHAP exacto. |
| Tasas históricas con suavizado bayesiano | Tasa cruda | Una entidad con 1 contrato desviado de 1 no tiene "100 %": con pocos datos la tasa se acerca a la general. |
| Calibración isotónica con 2023 | Sin calibrar / calibrar con entrenamiento | Calibrar con datos que el modelo ya vio da probabilidades optimistas. |
| Modelo desplegado = el evaluado (solo 2021–2022) | Reentrenar con 2021–2023 | Lo que se despliega es exactamente lo que se midió. Reentrenar con más años es la mejora natural (declarada). |
| SHAP de LightGBM (`pred_contrib`) | Importancia por ganancia | La ganancia no dice la dirección ni explica un contrato puntual; SHAP sí, y suma exactamente la predicción. |

## Limitaciones (para declararlas antes de que pregunten)

- Es una **alerta de priorización**, no una prueba de irregularidad: muchas adiciones y prórrogas son legítimas.
- La etiqueta mide desviaciones **registradas** en SECOP II; si una entidad no registra, parece "sana".
- Las tasas históricas favorecen a entidades con historia; una entidad nueva recibe la tasa general.
- Hay 527 contratos censurados en 2023–2024 con más desviación de lo normal (contratos largos con prórroga temprana).

## 3 preguntas que te haría el jurado

1. **"¿Su modelo no estará aprendiendo solo que las obras se desvían más?"** → No: dentro de cada tipo, el top 10 %
   duplica o triplica la tasa del tipo (suministros: 18,6 % → 42,9 %). Además, la regla por tipo queda 17 puntos debajo.
2. **"¿Por qué confiar en que funcionará el próximo año?"** → Porque así se evaluó: entrenado con 2021–2022 y probado
   en 2024, un año que el modelo nunca vio. Además las probabilidades se cumplen (calibración en 2024).
3. **"¿Qué significa un riesgo de 0,7?"** → Que de 100 contratos con ese puntaje, unos 70 terminan con adición o
   prórroga (en 2024 fue 77 % para el rango 0,7–0,9).
