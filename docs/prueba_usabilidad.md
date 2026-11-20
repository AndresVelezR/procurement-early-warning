# Prueba de usabilidad del tablero (validación con usuarios)

Compromiso de la propuesta: "pruebas de usabilidad basadas en tareas con 3 a 5 usuarios (tasa de éxito, tiempo por
tarea y cuestionario SUS) e iteración del diseño según los hallazgos". Este documento es el protocolo, la hoja de
registro y el cuestionario. Toma unos **20 minutos por participante**.

## Antes de la sesión

1. **Participantes (3 a 5):**
   - procura al menos uno con perfil de control: contador, abogado, funcionario o alguien que haya trabajado con
     contratación pública;
   - y al menos un "ciudadano": alguien sin formación técnica.
   - No uses integrantes del equipo.
2. **Tablero encendido:** con datos reales, en `https://<your-ip>.sslip.io`. Ábrelo tú antes, para que el
   participante no espere la primera carga.
3. **Respuestas correctas:** llena la columna «Respuesta correcta» de la tabla de tareas el mismo día y con el
   tablero en el mismo estado. Los datos cambian cada día, así que no la llenes antes.
4. **Roles:** un moderador lee las tareas y un observador anota. No ayuden salvo que la persona lo pida o lleve
   2 minutos atascada; si ayudan, la tarea queda "con ayuda".

## Guion del moderador (leer tal cual)

> "Gracias por ayudarnos. Vamos a probar el tablero, no a usted: si algo no se entiende, es culpa del tablero. Le voy
> a pedir cuatro tareas. Piense en voz alta: diga qué busca y qué espera ver. Avíseme cuando crea que terminó."

Contexto que se lee una sola vez:

> "Usted trabaja en un organismo de control. Su equipo puede revisar pocos contratos cada semana y quiere escoger los
> que más probablemente terminen con adiciones de dinero o prórrogas."

## Tareas

| # | Tarea (se lee al participante) | Respuesta correcta | Éxito si… |
|---|---|---|---|
| T1 | "Su equipo puede revisar 5 contratos esta semana en la región Caribe. ¿Cuáles son? Dígame la entidad del primero." | _(entidad del puesto 1 con 5 cupos y región Caribe)_ | Elige 5 cupos y la región, y nombra la entidad correcta. |
| T2 | "¿Qué departamento se desvía más que el país? ¿Y cuál es la entidad de ese departamento con más desviaciones de las esperables?" | _(departamento del titular del mapa y la primera entidad al elegirlo)_ | Nombra los dos. |
| T3 | "Abra el primer contrato de su lista. ¿Por qué el sistema lo considera riesgoso? ¿Eso lo sabía el día de la firma o es algo que pasó después?" | _(factor principal del titular de la ficha; "al firmar")_ | Nombra el factor principal y distingue "al firmar" de "después". |
| T4 | "¿Cuántos contratos tenía el contratista de ese contrato antes de firmarlo, y cuántos de esos ya se habían desviado?" | _(cifras de la tarjeta «Al firmar este contrato» del diálogo del contratista)_ | Abre el historial del contratista y da las dos cifras. |

## Hoja de registro (una fila por participante y tarea)

| Participante | Perfil | Tarea | Inicio | Fin | Segundos | Resultado (éxito / con ayuda / fallo) | Error u obstáculo observado | Cambio propuesto |
|---|---|---|---|---|---|---|---|---|
| P1 | | T1 | | | | | | |
| P1 | | T2 | | | | | | |
| P1 | | T3 | | | | | | |
| P1 | | T4 | | | | | | |

## Cuestionario SUS (al terminar las cuatro tareas)

Escala de 1 a 5: 1 = muy en desacuerdo, 5 = muy de acuerdo. Se usa la versión estándar de 10 ítems (Brooke, 1996).

| # | Afirmación | 1 | 2 | 3 | 4 | 5 |
|---|---|---|---|---|---|---|
| 1 | Creo que me gustaría usar este tablero con frecuencia. | | | | | |
| 2 | Encontré el tablero innecesariamente complejo. | | | | | |
| 3 | Pensé que el tablero era fácil de usar. | | | | | |
| 4 | Creo que necesitaría el apoyo de una persona técnica para poder usarlo. | | | | | |
| 5 | Encontré que las distintas funciones del tablero estaban bien integradas. | | | | | |
| 6 | Pensé que había demasiada inconsistencia en el tablero. | | | | | |
| 7 | Imagino que la mayoría de las personas aprendería a usarlo muy rápido. | | | | | |
| 8 | Encontré el tablero muy engorroso de usar. | | | | | |
| 9 | Me sentí muy seguro usando el tablero. | | | | | |
| 10 | Necesité aprender muchas cosas antes de poder usarlo. | | | | | |

**Cálculo del puntaje (0 a 100):**

1. Ítems impares (1, 3, 5, 7, 9): respuesta − 1.
2. Ítems pares (2, 4, 6, 8, 10): 5 − respuesta.
3. Suma los 10 resultados y multiplica por 2,5.

Como referencia, 68 es el promedio de muchos estudios publicados: por encima es mejor que el promedio.

## Cómo reportarlo (para la entrega y la sustentación)

Con tan pocos participantes no se calculan promedios con decimales ni pruebas estadísticas. Se reporta así:

- **Por tarea:** cuántos la lograron sin ayuda, con ayuda y cuántos fallaron (por ejemplo, "T4: 2 de 4 sin
  ayuda"), y el tiempo de cada uno con su mediana.
- **SUS:** el puntaje de cada participante y la mediana.
- **Iteración:** al menos un cambio hecho por algo observado, con el antes y el después (por ejemplo, "3 de 4 no
  encontraron el historial del contratista → se movió el botón"). Si alcanza el tiempo, repite la tarea que falló
  con una persona, usando la versión corregida.
