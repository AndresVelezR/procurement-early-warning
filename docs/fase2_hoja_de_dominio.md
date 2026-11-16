# Fase 2 · Hoja de dominio: trusted y refined

## Qué hicimos

1. **Trusted** (`trusted/<dataset>/fecha_corte=2026-11-16/anio=…/`, Parquet): mismos datos de raw con tipos,
   sin 20 columnas personales, documentos de proveedores seudonimizados (SHA-256 + sal en SSM),
   fechas imposibles → nulo (113 de millones), Procesos con 1 fila por proceso (−86 duplicados).
2. **Llave del cruce contrato → proceso:** `notice_uid` (extraído de `urlproceso`). Es 1 a 1 en el 99,98 %
   de los contratos del alcance; por portafolio, el 30 % encontraba 2 o más procesos (1 a muchos → duplicaría filas).
3. **Refined** (`refined/modelo/fecha_corte=2026-11-16/conjunto=…/`): una fila por contrato del alcance,
   etiqueta `y`, 36 variables conocidas al firmar, historial point-in-time y el conjunto temporal.

## Resultado

| Conjunto | Años | Contratos (sin censura) | Tasa de desviación `y` | Adición en valor | Prórroga |
|---|---|---|---|---|---|
| Entrenamiento | 2021–2022 | 68.687 | 20,0 % | 9,3 % | 11,7 % |
| Validación | 2023 | 44.398 | 20,3 % | 8,7 % | 12,6 % |
| Prueba | 2024 | 43.748 | 21,2 % | 8,4 % | 13,7 % |
| **Total** | | **156.833** | | | |

Censurados (excluidos del modelo, pero sí se puntúan en el tablero como "vigentes"): 669 (0,4 %).
Por tipo: Interventoría 47,6 %, Obra 32,9 %, Consultoría 25,3 %, Suministros 17,7 %, Compraventa 14,0 %.

**Línea base:** un auditor que escoge al azar acierta ~20 de cada 100. El modelo debe superar eso en el top-k.

## Por qué así (y qué se descartó)

| Decisión | Alternativa descartada | Por qué |
|---|---|---|
| Parquet en trusted | Seguir con CSV | Columnar, comprimido y con tipos: Spark lee solo columnas y años necesarios. |
| IDs como texto | Convertirlos a número | No se operan aritméticamente y perderían ceros a la izquierda. |
| Seudónimo con sal | Hash sin sal / dejar la cédula | Sin sal, las cédulas se pueden adivinar probando todas; con el seudónimo el historial sigue funcionando. |
| Cruce por `notice_uid` | Por portafolio / por `Procesos.id_contrato` | Portafolio: 1 a muchos (duplica). `id_contrato` de Procesos: solo 9 % de cruce. |
| Valor ex ante = `precio_base` del proceso | `valor_del_contrato` | `valor_del_contrato` se actualiza con las adiciones: sería fuga (el modelo vería la respuesta). |
| Historial: solo eventos estrictamente anteriores a la firma | Contar todo el historial | Contar desviaciones posteriores a la firma es ver el futuro (fuga). |
| Censura por fecha de fin **pactada** (inicio + duración del proceso) | Por `estado_contrato` / por la fecha de fin publicada | El estado no se actualiza (22 % de los contratos de 2021 siguen "En ejecución"). La fecha de fin publicada se corre con cada prórroga: censurar con ella excluía justo a los prorrogados (sesgo). |

## Corrección hecha: censura sin sesgo (evidencia)

Primera versión: censura con `fecha_de_fin_del_contrato`. Resultado: 1.757 censurados con 72–83 % de desviación,
casi todo prórroga. **Causa:** esa fecha se actualiza con cada prórroga; un contrato prorrogado "termina más tarde"
y caía en la censura. Excluirlos escondía positivos (sesgo de selección).

Corrección: `fin_pactado = inicio (o firma) + duración pactada del proceso`, que no cambia con las prórrogas.
Si la duración no es plausible, respaldo: `fin publicado − días adicionados` (el fin original sin las prórrogas).

**Duración plausible: (0, 20 años].** Al entrenar apareció un `fin_pactado` en el año 24.608. Revisando la fuente:
14.049 procesos del alcance reportan duración **0** (en SECOP significa "no reportada") y solo 13 tienen duraciones
absurdas. Ambos casos → nulo (15.803 contratos), igual que las fechas imposibles en trusted. LightGBM usa el nulo
como información ("no reportó duración") sin inventar un valor.

| | V1 (fin publicado) | V2 (fin pactado) | V3 (V2 + duración plausible + respaldo) |
|---|---|---|---|
| Censurados | 1.757 | 577 | **669** |
| Tasa `y` de censurados en entrenamiento | ~75 % | 20,4 % | **21,1 %** (no censurados: 20,0 %) |

En entrenamiento los censurados ya se parecen al resto: la regla ya no "elige" por el resultado. En validación y
prueba los censurados aún muestran ~49 %; son pocos (527) y son contratos largos que ya registraron una prórroga
temprana; se declara como limitación menor.

## 3 preguntas que te haría el jurado

1. **"¿Cómo evitan la fuga de información?"** → Variables solo conocidas al firmar (precio base del proceso, no el
   valor del contrato); historial que cuenta solo eventos anteriores a la firma; partición temporal (se entrena con
   el pasado y se prueba con 2024).
2. **"¿Cómo unieron contratos con procesos?"** → Por el `noticeUID`: relación 1 a 1 en el 99,98 % de los casos. El
   portafolio era 1 a muchos en el 30 % y duplicaba contratos.
3. **"¿Qué es un contrato censurado?"** → Uno cuyo fin **pactado** es posterior al 18-ago-2026 (corte − 90 días):
   todavía no se sabe si se desviará, así que no se usa para entrenar ni evaluar. Se usa el fin pactado y no el
   publicado porque el publicado se mueve con las prórrogas y sesgaba la muestra (pasamos de 1.757 a 669 censurados).
