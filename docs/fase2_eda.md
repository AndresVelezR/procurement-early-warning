# EDA orientado a hipótesis (zona refined, solo entrenamiento 2021-2022)

**Qué datos:** los 68.687 contratos de entrenamiento (firmados 2021-2022, no censurados), tasa de desviación 19,98 %.
**Dónde corre:** PySpark en EMR Serverless (`spark/eda.py`); al driver solo llegan tablas resumen. Resultado completo
en `docs/eda_2026-11-16.json` (también en la API, `/eda`, y en el tablero, "Datos y arquitectura").
**Por qué solo 2021-2022:** si las decisiones de variables se tomaran mirando las etiquetas de 2023 (validación) o
2024 (prueba), la evaluación quedaría contaminada por el analista.

Cada hipótesis termina en una decisión de preprocesamiento o de modelado. Tres hipótesis de la propuesta **no** se
cumplieron y se dice.

## H1. ¿Qué variables traen nulos y el nulo dice algo?

| Variable | % nulos | Desviación si es nulo | Desviación si hay dato |
|---|---|---|---|
| Tasa histórica del proveedor (proveedor sin historia) | 19,7 % | 23,6 % | 19,1 % |
| Días de publicación a adjudicación | 13,1 % | 18,7 % | 20,2 % |
| Duración pactada | 8,8 % | 21,6 % | 19,8 % |
| Tasa histórica de la entidad (entidad sin historia) | 1,5 % | 16,1 % | 20,0 % |
| Precio base y descuento | 0,4 % | 29,6 % | 19,9 % |

**Decisión:** el nulo se conserva como información. LightGBM lo trata como un valor más; en la regresión logística y
en Random Forest se imputa la mediana **y** se agrega un indicador de "faltaba" (`add_indicator=True`). Borrar filas
con nulos habría sacado al menos 1 de cada 5 contratos, justo los de proveedores nuevos, que se desvían más.

## H2. ¿El precio base es muy asimétrico?

Mediana: 50,6 millones; percentil 99: 15.378 millones; máximo: billones (errores de digitación incluidos).
Asimetría **236** y curtosis **59.302** en pesos; con logaritmo, asimetría **0,44** y curtosis **1,43**.

**Decisión:** el modelo usa `log_precio_base`. Para los árboles da igual (solo importa el orden), pero en la
logística un valor extremo dominaría el coeficiente.

## H3-H9. ¿La tasa de desviación cambia con cada variable?

**Tamaño y plazo (las relaciones más claras):**

| Decil | Precio base | Tasa | Duración pactada | Tasa |
|---|---|---|---|---|
| Más bajo | hasta 6,4 M | 11,3 % | 1-13 días | 6,5 % |
| Medio | 50,6-85 M | 19,6 % | 90-119 días | 20,4 % |
| Más alto | más de 951 M | 37,7 % | 270 días o más | 34,3 % |

**Historial del proveedor: forma de U.** Proveedor nuevo (0 contratos previos): 23,6 %; con 23-91 previos: 15,7-16,2 %;
con 92 o más: 25,1 %. Una relación así no la captura un coeficiente lineal; los árboles sí. Es una de las razones
por las que LightGBM supera a la logística.

**Tipo de contrato:** interventoría 42,3 % (casi todo prórroga: 37,2 %), obra 34,2 %, consultoría 22,7 %,
suministros 17,4 % (aquí pesa más la adición en valor, 11,8 %, que la prórroga, 6,2 %), compraventa 13,5 %.

**Condiciones de la propuesta (con y sin):**

| Condición | Sin | Con | Contratos con la condición | ¿Se cumplió la hipótesis? |
|---|---|---|---|---|
| Consorcio o unión temporal | 18,3 % | **38,8 %** | 5.628 | Sí: duplica la tasa |
| Pago adelantado | 19,9 % | 30,3 % | 333 | Sí, con pocos casos |
| Recursos de regalías | 19,8 % | 29,3 % | 1.331 | Sí |
| Ley de Garantías | 19,4 % | 21,5 % | 19.433 | Débil |
| Régimen especial | 20,9 % | **9,8 %** | 5.700 | Al revés: baja |
| Firmado en noviembre-diciembre (cierre de vigencia) | 20,6 % | 18,6 % | 21.768 | **No** |
| Un solo oferente | 20,5 % | 18,3 % | 16.560 | **No** |
| Mipyme | 23,9 % | 18,7 % | 51.335 | Al revés: baja |

**Mes de firma:** febrero tiene la tasa más alta (26,4 %) y diciembre la más baja (18,3 %).

**Decisión:** todas entran al modelo, incluidas las que no cumplieron la hipótesis. Su efecto puede aparecer en
combinación con otras, y el modelo, no el analista, decide cuánto pesan. Que "cierre de vigencia" y "oferente único"
no suban el riesgo es un hallazgo en sí: contradice la intuición de la propuesta.

## H10. ¿La tasa histórica de una entidad con pocos contratos es ruidosa?

| Contratos previos de la entidad | Contratos | Dispersión de la tasa cruda | Correlación de la tasa cruda con la desviación |
|---|---|---|---|
| 1-4 | 2.643 | 0,157 | 0,08 |
| 5-19 | 5.799 | 0,111 | 0,08 |
| 20-99 | 19.818 | 0,122 | 0,19 |
| 100 o más | 39.421 | 0,096 | 0,17 |

Con pocos contratos, la tasa cruda varía más y dice menos (correlación 0,08 contra 0,17-0,19). Esto respalda el
**suavizado bayesiano** `(desviaciones + m × tasa general) / (contratos + m)`.

Pero la prueba de la tasa como variable **sola** no favorece suavizar: PR-AUC 0,257 con m = 0 (cruda), 0,250 con
m = 5, 0,243 con m = 20, 0,234 con m = 100. Como las dos pruebas tiran en sentidos opuestos, se decidió con el
modelo completo, igual que los hiperparámetros (`modelo/experimento_suavizado.py`, medido en 2023):

| m | PR-AUC 2023 | Precisión top 10 % 2023 | Árboles (freno temprano) |
|---|---|---|---|
| 0 (tasa cruda) | 0,4581 | 55,7 % | 111 |
| 5 | 0,4586 | 55,8 % | 109 |
| **20 (en uso)** | **0,4625** | 55,8 % | 133 |
| 50 | 0,4557 | 56,1 % | 111 |
| 100 | 0,4555 | 55,0 % | 169 |

**Decisión: se mantiene m = 20.** Dentro del modelo da la mejor PR-AUC en 2023; con m = 20 el experimento reproduce
exactamente la cifra del entrenamiento (0,4625), lo que confirma que usa los mismos datos y la misma configuración.
Dos cautelas: las diferencias son pequeñas (a lo sumo 0,007, y en precisión top 10 % los cinco valores quedan dentro
de 1 punto), y los hiperparámetros de LightGBM se buscaron con m = 20, así que ese valor juega de local. Lectura: el
modelo, que también ve cuántos contratos previos tiene cada actor, aprovecha el suavizado aunque la tasa sola ordene
un poco mejor cruda. Resultado en `docs/experimento_suavizado_2026-11-16.json` y en `GET /suavizado`.

## H11. ¿Cuántas categorías raras hay?

Pocas: `departamento` tiene 34 categorías y 1 con menos de 30 contratos (29 filas); `segmento_unspsc`, 57 y 1 rara
(23 filas); `justificacion_modalidad_de`, 17 y 4 raras (7 filas).

**Decisión:** en la logística, `OneHotEncoder(min_frequency=30)` agrupa las raras en "infrecuente". Una categoría
que aparezca después del entrenamiento va a "desconocida" en todos los modelos, sin error.

## H12. ¿Qué variables dicen casi lo mismo? (Spearman, 62.385 filas completas)

`respuestas_al_procedimiento` y `proveedores_unicos_con` tienen correlación **0,996**: son prácticamente la misma
variable. Las siguientes ya están lejos: días de publicación a firma con respuestas (0,47) y precio con duración (0,41).

**Decisión (declarada):** en esta versión se mantienen las dos. No se midió el efecto de quitar una. Lo esperable:
los árboles toleran variables redundantes (en cada corte usan una u otra), la importancia SHAP se reparte entre las
dos, y en la logística la regularización L2 amortigua la colinealidad. Mejora pendiente: dejar solo una y medirlo.

## H13. ¿Cuánto separa cada variable sola? (precisión promedio; el azar sería 0,20)

| Variable | PR-AUC sola |
|---|---|
| Contratos previos del proveedor | 0,337 |
| Oferentes (proveedores únicos con oferta) | 0,290 |
| Respuestas al procedimiento | 0,286 |
| Duración pactada | 0,280 |
| Tasa histórica cruda de la entidad | 0,259 |
| Tasa histórica cruda del proveedor | 0,255 |
| Precio base | 0,252 |
| Días de publicación a adjudicación | 0,247 |
| Días de publicación a firma | 0,243 |
| Contratos previos de la entidad | 0,236 |

Ninguna variable sola pasa de 0,34; el modelo, combinándolas, llega a 0,47 en 2024. Las binarias quedan cerca del
azar (0,20-0,23) porque marcan a muchos contratos con una diferencia de tasa pequeña.

**Corrección de método (importante):** la primera versión de este EDA calculó la PR-AUC con
`BinaryClassificationEvaluator` de Spark. Ese evaluador une los puntos de la curva con líneas rectas y, cuando muchos
contratos comparten el mismo valor (variables discretas), infla el área: "un solo oferente" salía con 0,32 cuando sus
tasas son 18,3 % y 20,5 % (con la cuenta a mano, la recta desde 4 contratos nulos con tasa 50 % explica exactamente
el 0,32). Se reemplazó por la precisión promedio por escalones con empates agrupados, la misma definición de
`sklearn.average_precision_score` que mide el modelo (verificada contra sklearn con y sin empates). El orden de las
variables cambió por completo; lo de arriba es lo corregido.

## Calidad de datos que encontró el EDA

- **Descuento de adjudicación:** al menos 8.925 contratos (13 %) con descuento de 100 %, es decir, valor adjudicado
  en 0 (el último decil contiene solo ese valor), y 281 con descuento negativo (adjudicado mayor que el precio base,
  algunos con errores de magnitud). El modelo los usa tal cual (los árboles solo miran el orden). El cálculo del
  impacto en pesos excluye los de 100 % (valor inicial 0) y solo cuenta adiciones de entre 0 y 500 % del valor
  inicial; los negativos no se excluyen y quedan dentro de esa regla.
  - **El descuento de 100 % no es un error de la fuente, es una convención.** En SECOP II un proceso que no pasa
    por la etapa formal de adjudicación queda con `adjudicado = "No"` y `valor_total_adjudicacion = 0`. Se verificó en
    datos.gov.co con los procesos publicados en 2025-S1: el 100 % de los marcados "No" tiene valor adjudicado 0, entre
    ellos toda la contratación directa (449.499) y la de régimen especial (446.940). En esas modalidades la entidad
    escoge al contratista directamente y el contrato se firma por la cuantía del proceso (su precio base), así que el
    0 significa «sin adjudicación registrada», no «contrato de $0».
  - Para mostrar el valor al firmar y medir adiciones, en esos casos se usa el precio base
    (`v_contratos.valor_inicial_fuente = 'precio_base'`, 44.028 contratos). En el modelo el descuento queda en 1,0 y
    funciona como marca de «sin adjudicación».
  - El «valor hoy» del tablero es `valor_del_contrato` de SECOP II tal cual (tabla `valores_contrato`, se refresca
    dos veces al día) y está para casi todos los contratos: en la fuente, solo ~0,3 % de los contratos tiene valor 0
    (se muestra vacío: es «sin dato», no un contrato de $0).
  - **Un proceso puede terminar en varios contratos** (lotes o varios adjudicatarios): su valor adjudicado y su precio
    base son del proceso completo, no de cada contrato. Tomarlos como «valor al firmar» dejaba a 12.485 contratos
    (5 %) con un valor al firmar mayor que el de hoy, casi todos sin ninguna adición (p. ej. CO1.PCCNTR.10131668: proceso
    de $1.667 M con 18 contratos; el contrato es de $15 M). Regla: si el proceso tiene varios contratos del alcance, o el
    valor del contrato queda por debajo del proceso sin adiciones, el contrato no tiene adiciones en valor → su valor
    en SECOP II es el de la firma (`valor_inicial_fuente = 'contrato'`, 24.569); con adiciones → el valor inicial no
    se puede reconstruir y queda vacío (`'proceso_compartido'`, 1.511; la adición queda «sin medir»). El modelo no
    cambia: sus variables son las del proceso, conocidas el día de la firma.
- **Plazo pactado:** sale de la `duracion` del proceso; SECOP publica 0 cuando no se reportó (~11 %, 27.650
  contratos) y refined.py lo deja nulo. El contrato sí registra su plazo pactado (`duraci_n_del_contrato`, «56
  Dia(s)», «2 Mes(es)»; las prórrogas van aparte en `dias_adicionados`). El tablero muestra el del proceso y, si falta,
  el del contrato (`v_contratos.plazo_dias`, `plazo_fuente`): quedan 59 sin plazo. El modelo sigue con el del proceso.
- **Precio base:** máximos de billones de pesos, errores de digitación evidentes; con logaritmo no distorsionan.
- **4 contratos** sin datos del proceso (nulos en todas las variables de competencia): se dejan, son 0,006 %.
