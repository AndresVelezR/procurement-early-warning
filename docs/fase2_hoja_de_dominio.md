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
| Entrenamiento | 2021–2022 | 68.469 | 19,7 % | 9,3 % | 11,4 % |
| Validación | 2023 | 44.101 | 19,8 % | 8,7 % | 12,0 % |
| Prueba | 2024 | 43.175 | 20,2 % | 8,5 % | 12,5 % |
| **Total** | | **155.745** | | | |

Censurados (excluidos del modelo): 1.757 (1,1 %). Por tipo: Interventoría 45 %, Obra 32 %, Consultoría 23 %,
Suministros 17,5 %, Compraventa 14 %.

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
| Censura por fecha de fin | Por `estado_contrato` | El estado no se actualiza: 22 % de contratos de 2021 siguen "En ejecución". |

## Limitación detectada (para declararla)

Los 1.757 censurados tienen tasas de desviación de 72–83 %, casi todo prórroga. Razón: `fecha_de_fin_del_contrato`
se actualiza con las prórrogas, así que un contrato prorrogado "termina más tarde" y cae en la censura. Excluirlos
baja levemente la tasa observada. Mejora posible: censurar con la fecha de fin **pactada** (inicio + duración del
proceso), que no cambia con las prórrogas.

## 3 preguntas que te haría el jurado

1. **"¿Cómo evitan la fuga de información?"** → Variables solo conocidas al firmar (precio base del proceso, no el
   valor del contrato); historial que cuenta solo eventos anteriores a la firma; partición temporal (se entrena con
   el pasado y se prueba con 2024).
2. **"¿Cómo unieron contratos con procesos?"** → Por el `noticeUID`: relación 1 a 1 en el 99,98 % de los casos. El
   portafolio era 1 a muchos en el 30 % y duplicaba contratos.
3. **"¿Qué es un contrato censurado?"** → Uno que aún no termina (o terminó hace menos de 90 días): todavía no se
   sabe si se desviará, así que no puede usarse para entrenar ni evaluar.
