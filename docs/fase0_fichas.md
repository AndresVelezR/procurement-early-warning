# Fase 0 · Fichas de los datasets (raw, fecha de corte 2026-11-16)

Generado por `docs/generar_fichas.py` a partir del perfil calculado con Spark en EMR Serverless sobre el 100 % de las filas de la zona raw.

- **Tipo Socrata:** lo que declara el publicador. **Tipo sugerido:** lo que muestran los datos (≥99 % convertible a fecha o a número).
- **Distintos ≈:** conteo aproximado (HyperLogLog, error ~2 %). Los conteos exactos de llaves están en la sección de llaves.

## Contratos (`jbjy-vk9h`)

**Filas:** 5.717.409 · **Columnas:** 96 (incluye `socrata_id`) · **Peso en S3 (CSV gzip):** 2,149 MB

| Columna | Tipo Socrata | Tipo sugerido | % nulos | Distintos ≈ | Largo máx | Valores más frecuentes |
|---|---|---|---|---|---|---|
| `nombre_entidad` | texto | texto | 0.0 | 5.997 | 147 |  |
| `nit_entidad` | numérica | numérica | 0.0 | 4.854 | 10 |  |
| `departamento` | texto | texto | 0.0 | 34 | 40 |  |
| `ciudad` | texto | texto | 0.0 | 913 | 27 |  |
| `localizaci_n` | texto | texto | 0.0 | 1.152 | 66 |  |
| `orden` | texto | texto | 0.0 | 4 | 20 | Territorial (3.740.715); Nacional (1.895.788); Corporación Autónoma (80.887); No Definido (19) |
| `sector` | texto | texto | 0.0 | 25 | 50 | Servicio Público (1.444.180); No aplica/No pertenece (874.649); Salud y Protección Social (828.127); Educación Nacional (315.928); Trabajo (272.598) |
| `rama` | texto | texto | 0.0 | 5 | 20 | Ejecutivo (4.668.317); Corporación Autónoma (961.347); Legislativo (46.509); Judicial (41.217); No Definido (19) |
| `entidad_centralizada` | texto | texto | 0.0 | 2 | 15 | Centralizada (4.624.413); Descentralizada (1.092.996) |
| `proceso_de_compra` | texto | texto | 0.0 | 5.129.066 | 17 |  |
| `id_contrato` | texto | texto | 0.0 | 5.852.184 | 19 |  |
| `referencia_del_contrato` | texto | texto | 0.0 | 4.424.114 | 200 |  |
| `estado_contrato` | texto | texto | 0.0 | 11 | 17 | En ejecución (1.756.942); Cerrado (1.748.372); Modificado (1.114.405); terminado (794.994); Aprobado (202.214) |
| `codigo_de_categoria_principal` | texto | texto | 0.0 | 14.388 | 11 |  |
| `descripcion_del_proceso` | texto | texto | 0.0 | 3.193.757 | 300 |  |
| `tipo_de_contrato` | texto | texto | 0.0 | 25 | 30 | Prestación de servicios (4.907.801); Otro (206.227); Decreto 092 de 2017 (204.987); Suministros (138.043); Compraventa (111.262) |
| `modalidad_de_contratacion` | texto | texto | 0.0 | 14 | 59 | Contratación directa (4.362.126); Contratación régimen especial (770.868); Mínima cuantía (315.228); Contratación Directa (con ofertas) (73.332); Selección Abreviada de Menor Cuantía (58.718) |
| `justificacion_modalidad_de` | texto | texto | 0.0 | 46 | 90 |  |
| `fecha_de_firma` | fecha | fecha | 1.16 | 5.808.145 | 23 |  |
| `fecha_de_inicio_del_contrato` | fecha | fecha | 2.12 | 504.045 | 23 |  |
| `fecha_de_fin_del_contrato` | fecha | fecha | 0.0 | 89.240 | 23 |  |
| `condiciones_de_entrega` | texto | texto | 0.0 | 34 | 58 |  |
| `tipodocproveedor` | texto | texto | 0.0 | 10 | 31 | Cédula de Ciudadanía (4.826.063); NIT (861.561); Otro (10.901); No Definido (9.447); Cédula de Extranjería (6.902) |
| `documento_proveedor` | texto | numérica ⚠️ | 0.0 | 1.267.570 | 74 |  |
| `proveedor_adjudicado` | texto | texto | 0.0 | 1.196.868 | 150 |  |
| `es_grupo` | texto | texto | 0.0 | 2 | 2 | No (5.679.863); Si (37.546) |
| `es_pyme` | texto | texto | 0.0 | 2 | 2 | No (4.895.447); Si (821.962) |
| `habilita_pago_adelantado` | texto | texto | 0.0 | 3 | 11 | No (5.198.086); No Definido (515.293); Si (4.030) |
| `liquidaci_n` | texto | texto | 0.0 | 2 | 2 | No (5.065.529); Si (651.880) |
| `obligaci_n_ambiental` | texto | texto | 0.0 | 2 | 2 | No (5.575.708); Si (141.701) |
| `obligaciones_postconsumo` | texto | texto | 0.0 | 2 | 2 | No (5.715.814); Si (1.595) |
| `reversion` | texto | texto | 0.0 | 2 | 2 | No (5.716.703); Si (706) |
| `origen_de_los_recursos` | texto | texto | 0.0 | 2 | 16 | Distribuido (4.600.425); Recursos Propios (1.116.984) |
| `destino_gasto` | texto | texto | 0.0 | 4 | 14 | Inversión (3.529.240); Funcionamiento (2.149.989); No Definido (24.797); No aplica (13.383) |
| `valor_del_contrato` | numérica | numérica | 0.0 | 1.319.030 | 18 |  |
| `valor_de_pago_adelantado` | numérica | numérica | 0.0 | 4.912 | 17 |  |
| `valor_facturado` | numérica | numérica | 0.0 | 870.370 | 16 |  |
| `valor_pendiente_de_pago` | numérica | numérica | 0.0 | 1.081.064 | 18 |  |
| `valor_pagado` | numérica | numérica | 0.0 | 798.256 | 16 |  |
| `valor_amortizado` | numérica | numérica | 0.0 | 1.333 | 17 |  |
| `valor_pendiente_de` | numérica | numérica | 0.0 | 4.431 | 17 |  |
| `valor_pendiente_de_ejecucion` | numérica | numérica | 0.0 | 1.081.820 | 18 |  |
| `saldo_cdp` | numérica | numérica | 0.0 | 734.662 | 18 |  |
| `saldo_vigencia` | numérica | numérica | 0.0 | 34.307 | 15 |  |
| `espostconflicto` | texto | texto | 0.0 | 2 | 2 | No (5.682.242); Si (35.167) |
| `dias_adicionados` | numérica | numérica | 0.0 | 1.004 | 6 |  |
| `puntos_del_acuerdo` | texto | texto | 0.0 | 8 | 38 | No aplica (5.685.361); FinConflicto (12.402); VictimasConflicto (10.585); ReformaRuralIntegral (8.695); ImplementacionVerificacionRefrendacion (275) |
| `pilares_del_acuerdo` | texto | texto | 0.0 | 29 | 22 |  |
| `urlproceso` | url | texto | 0.0 | 5.126.604 | 150 |  |
| `nombre_representante_legal` | texto | texto | 0.0 | 1.226.330 | 80 |  |
| `nacionalidad_representante_legal` | texto | texto | 0.0 | 98 | 11 |  |
| `domicilio_representante_legal` | texto | texto | 0.0 | 375.635 | 500 |  |
| `tipo_de_identificaci_n_representante_legal` | texto | texto | 0.0 | 10 | 31 | Sin Descripcion (3.844.767); Cédula de Ciudadanía (1.796.968); NIT (64.707); Otro (5.376); Cédula de Extranjería (4.253) |
| `identificaci_n_representante_legal` | texto | texto | 0.0 | 382.993 | 20 |  |
| `g_nero_representante_legal` | texto | texto | 0.0 | 4 | 11 | Mujer (2.207.323); Hombre (1.868.780); No Definido (1.627.417); Otro (13.889) |
| `presupuesto_general_de_la_nacion_pgn` | numérica | numérica | 0.0 | 377.594 | 16 |  |
| `sistema_general_de_participaciones` | numérica | numérica | 0.0 | 88.328 | 15 |  |
| `sistema_general_de_regal_as` | numérica | numérica | 0.0 | 23.326 | 12 |  |
| `recursos_propios_alcald_as_gobernaciones_y_resguardos_ind_genas_` | numérica | numérica | 0.0 | 434.131 | 15 |  |
| `recursos_de_credito` | numérica | numérica | 0.0 | 9.573 | 13 |  |
| `recursos_propios` | numérica | numérica | 0.0 | 336.264 | 17 |  |
| `ultima_actualizacion` | fecha | fecha | 37.69 | 3.530.212 | 23 |  |
| `codigo_entidad` | numérica | numérica | 0.0 | 5.760 | 9 |  |
| `codigo_proveedor` | texto | numérica ⚠️ | 0.0 | 1.295.480 | 9 |  |
| `fecha_inicio_liquidacion` | fecha | fecha | 88.53 | 48.028 | 23 |  |
| `fecha_fin_liquidacion` | fecha | fecha | 88.53 | 63.378 | 23 |  |
| `objeto_del_contrato` | texto | texto | 0.0 | 3.286.102 | 500 |  |
| `duraci_n_del_contrato` | texto | texto | 0.0 | 3.269 | 17 |  |
| `nombre_del_banco` | texto | texto | 0.0 | 12.434 | 100 |  |
| `tipo_de_cuenta` | texto | texto | 0.0 | 3 | 11 | No Definido (3.870.112); Ahorros (1.640.711); Corriente (206.586) |
| `n_mero_de_cuenta` | texto | texto | 0.0 | 577.660 | 85 |  |
| `el_contrato_puede_ser_prorrogado` | texto | texto | 0.0 | 2 | 2 | No (4.741.823); Si (975.586) |
| `fecha_de_notificaci_n_de_prorrogaci_n` | fecha | fecha | 90.11 | 41.149 | 23 |  |
| `nombre_ordenador_del_gasto` | texto | texto | 0.0 | 23.835 | 80 |  |
| `tipo_de_documento_ordenador_del_gasto` | texto | texto | 0.0 | 14 | 31 | Cédula de Ciudadanía (4.004.908); No definido (1.611.270); Otro (34.529); NIT (29.783); Cédula de Extranjería (25.772) |
| `n_mero_de_documento_ordenador_del_gasto` | texto | texto | 0.0 | 19.221 | 20 |  |
| `nombre_supervisor` | texto | texto | 0.0 | 97.854 | 80 |  |
| `tipo_de_documento_supervisor` | texto | texto | 0.0 | 15 | 31 | Cédula de Ciudadanía (3.775.815); No definido (1.905.947); NIT (12.234); Citizenship Identification (10.695); Otro (7.670) |
| `n_mero_de_documento_supervisor` | texto | texto | 0.0 | 82.254 | 20 |  |
| `nombre_ordenador_de_pago` | texto | texto | 0.0 | 18.126 | 80 |  |
| `tipo_de_documento_ordenador_de_pago` | texto | texto | 0.0 | 12 | 31 | No definido (4.717.496); Cédula de Ciudadanía (961.098); Cédula de Extranjería (13.003); NIT (11.611); Otro (9.826) |
| `n_mero_de_documento_ordenador_de_pago` | texto | texto | 0.0 | 16.517 | 20 |  |
| `documentos_tipo` | texto | texto | 0.0 | 3 | 11 | No (4.776.812); No definido (918.917); Si (21.680) |
| `descripcion_documentos_tipo` | texto | texto | 0.0 | 19 | 100 | No definido (5.695.727); Infraestructura de transporte (7.758); Convenios solidarios - Régimen artículo 95, Ley 2166 de 2021 (7.638); Sector de infraestructura social (Cultura, recreación y deporte) (1.523); Infraestructura de transporte (interventoría de obra pública) (1.191) |
| `direcci_n_de_ejecuci_n_del_contrato` | texto | texto | 0.0 | 14.042 | 255 |  |
| `criterios_de_sostenibilidad_ambiental` | texto | texto | 0.0 | 3 | 11 | No definido (5.629.880); No (83.720); Sí (3.809) |
| `requisitos_ambientales_en_las_especificaciones_t_cnicas` | texto | texto | 0.0 | 3 | 11 | No definido (5.713.597); Sí (2.568); No (1.244) |
| `criterios_ambientales_en_la_evaluaci_n_de_las_ofertas` | texto | texto | 0.0 | 3 | 11 | No definido (5.713.597); Sí (2.083); No (1.729) |
| `obligaciones_contractuales_o_poscontractuales_a_nivel_ambiental` | texto | texto | 0.0 | 3 | 11 | No definido (5.713.597); Sí (3.527); No (285) |
| `uso_de_etiquetado_ecol_gico` | texto | texto | 0.0 | 3 | 11 | No definido (5.713.597); No (3.211); Sí (601) |
| `obligaciones_posconsumo` | texto | texto | 0.0 | 3 | 11 | No (5.715.265); Sí (1.595); No definido (549) |
| `fecha_inicio_obligaciones_posconsumo` | fecha | fecha | 99.97 | 1.352 | 23 |  |
| `fecha_fin_obligaciones_posconsumo` | fecha | fecha | 99.97 | 1.245 | 23 |  |
| `fecha_inicio_reversi_n` | fecha | fecha | 99.99 | 559 | 23 |  |
| `fecha_fin_reversi_n` | fecha | fecha | 99.99 | 559 | 23 |  |
| `socrata_id` | — | texto | 0.0 | 6.138.785 | 18 |  |

## Procesos (`p6dx-8zbt`)

**Filas:** 8.983.284 · **Columnas:** 61 (incluye `socrata_id`) · **Peso en S3 (CSV gzip):** 2,151 MB

| Columna | Tipo Socrata | Tipo sugerido | % nulos | Distintos ≈ | Largo máx | Valores más frecuentes |
|---|---|---|---|---|---|---|
| `entidad` | texto | texto | 0.0 | 11.579 | 150 |  |
| `nit_entidad` | texto | numérica ⚠️ | 0.0 | 10.844 | 11 |  |
| `departamento_entidad` | texto | texto | 0.0 | 34 | 40 |  |
| `ciudad_entidad` | texto | texto | 0.0 | 1.026 | 27 |  |
| `ordenentidad` | texto | texto | 0.0 | 4 | 20 | Territorial (6.091.397); Nacional (2.753.895); Corporación Autónoma (137.878); No Definido (114) |
| `entidad_centralizada` | texto | texto | 0.0 | 2 | 15 | Centralizada (7.481.338); Descentralizada (1.501.946) |
| `id_del_proceso` | texto | texto | 0.0 | 9.067.989 | 17 |  |
| `referencia_del_proceso` | texto | texto | 0.0 | 7.030.927 | 200 |  |
| `ppi` | texto | numérica ⚠️ | 0.0 | 12.356 | 13 |  |
| `id_del_portafolio` | texto | texto | 0.0 | 9.074.328 | 17 |  |
| `nombre_del_procedimiento` | texto | texto | 0.0 | 4.464.558 | 200 |  |
| `descripci_n_del_procedimiento` | texto | texto | 0.0 | 4.970.481 | 500 |  |
| `fase` | texto | texto | 0.98 | 14 | 47 | Presentación de oferta (7.795.215); Fase de ofertas (852.066); Presentación de observaciones (151.243); None (88.179); Manifestación de interés (Menor Cuantía) (63.898) |
| `fecha_de_publicacion_del` | fecha | fecha | 1.4 | 9.173.533 | 23 |  |
| `fecha_de_ultima_publicaci` | fecha | fecha | 1.4 | 9.173.533 | 23 |  |
| `fecha_de_publicacion_fase` | fecha | fecha | 100.0 | 14 | 23 | None (8.983.270); 2023-09-25T14:16:33.264 (1); 2024-06-11T16:39:11.901 (1); 2023-11-23T12:10:26.426 (1); 2023-11-14T07:35:51.042 (1) |
| `fecha_de_publicacion_fase_1` | fecha | fecha | 100.0 | 12 | 23 | None (8.983.272); 2024-06-19T13:00:50.301 (1); 2023-11-20T07:13:00.714 (1); 2022-11-22T14:08:14.560 (1); 2022-11-08T12:05:09.552 (1) |
| `fecha_de_publicacion` | fecha | fecha | 99.25 | 66.778 | 23 |  |
| `fecha_de_publicacion_fase_2` | fecha | fecha | 98.2 | 161.645 | 23 |  |
| `fecha_de_publicacion_fase_3` | fecha | fecha | 3.94 | 8.765.728 | 23 |  |
| `id_contrato` | texto | texto | 0.0 | 516.114 | 19 |  |
| `precio_base` | numérica | numérica | 0.0 | 1.674.084 | 18 |  |
| `modalidad_de_contratacion` | texto | texto | 0.0 | 16 | 59 | Contratación directa (4.196.728); Contratación régimen especial (3.689.012); Mínima cuantía (387.804); Selección Abreviada de Menor Cuantía (205.830); Solicitud de información a los Proveedores (175.616) |
| `justificaci_n_modalidad_de` | texto | texto | 0.0 | 38 | 90 |  |
| `duracion` | numérica | numérica | 0.0 | 2.409 | 9 |  |
| `unidad_de_duracion` | texto | texto | 0.0 | 6 | 15 | día(s) (5.391.696); Mes(es) (3.523.751); Año(s) (45.459); Semana(s) (8.737); Hora(s) (8.542) |
| `fecha_de_recepcion_de` | fecha | fecha | 87.9 | 90.634 | 23 |  |
| `fecha_de_apertura_de_respuesta` | fecha | fecha | 90.8 | 204.277 | 23 |  |
| `fecha_de_apertura_efectiva` | fecha | fecha | 88.86 | 803.658 | 23 |  |
| `ciudad_de_la_unidad_de` | texto | texto | 0.0 | 1.019 | 27 |  |
| `nombre_de_la_unidad_de` | texto | texto | 0.0 | 24.620 | 70 |  |
| `proveedores_invitados` | numérica | numérica | 0.0 | 7.011 | 5 |  |
| `proveedores_con_invitacion` | numérica | numérica | 0.0 | 435 | 4 |  |
| `visualizaciones_del` | numérica | numérica | 0.0 | 553 | 4 |  |
| `proveedores_que_manifestaron` | numérica | numérica | 0.0 | 1 | 1 | 0 (8.983.284) |
| `respuestas_al_procedimiento` | numérica | numérica | 0.0 | 207 | 4 |  |
| `respuestas_externas` | numérica | numérica | 0.0 | 31 | 2 |  |
| `conteo_de_respuestas_a_ofertas` | numérica | numérica | 0.0 | 72 | 3 |  |
| `proveedores_unicos_con` | numérica | numérica | 0.0 | 204 | 4 |  |
| `numero_de_lotes` | numérica | numérica | 0.0 | 180 | 3 |  |
| `estado_del_procedimiento` | texto | texto | 0.0 | 9 | 13 | Seleccionado (5.355.316); Publicado (2.828.836); Evaluación (567.093); Cancelado (157.475); Borrador (41.000) |
| `id_estado_del_procedimiento` | numérica | numérica | 0.0 | 6 | 3 | 70 (5.236.126); 50 (2.840.110); 60 (700.181); 100 (118.687); 0 (88.179) |
| `adjudicado` | texto | texto | 0.0 | 2 | 2 | No (8.446.212); Si (537.072) |
| `id_adjudicacion` | texto | texto | 0.0 | 537.787 | 15 |  |
| `codigoproveedor` | texto | texto | 0.0 | 196.455 | 13 |  |
| `departamento_proveedor` | texto | texto | 0.0 | 98 | 41 |  |
| `ciudad_proveedor` | texto | texto | 0.0 | 1.065 | 27 |  |
| `fecha_adjudicacion` | fecha | fecha | 94.05 | 523.159 | 23 |  |
| `valor_total_adjudicacion` | numérica | numérica | 0.0 | 330.758 | 19 |  |
| `nombre_del_adjudicador` | texto | texto | 0.0 | 26.025 | 80 |  |
| `nombre_del_proveedor` | texto | texto | 0.0 | 194.170 | 150 |  |
| `nit_del_proveedor_adjudicado` | texto | texto | 0.0 | 41.855 | 23 |  |
| `codigo_principal_de_categoria` | texto | texto | 0.0 | 19.226 | 11 |  |
| `estado_de_apertura_del_proceso` | texto | texto | 0.0 | 2 | 7 | Abierto (8.161.649); Cerrado (821.635) |
| `tipo_de_contrato` | texto | texto | 0.0 | 27 | 30 |  |
| `subtipo_de_contrato` | texto | texto | 0.0 | 1 | 11 | No Definido (8.983.284) |
| `categorias_adicionales` | texto | texto | 0.0 | 177.052 | 500 |  |
| `urlproceso` | url | texto | 0.0 | 9.351.432 | 98 |  |
| `codigo_entidad` | numérica | numérica | 0.0 | 12.356 | 9 |  |
| `estado_resumen` | texto | texto | 0.0 | 16 | 47 | Presentación de oferta (7.300.825); Fase de ofertas (824.918); Adjudicado (529.490); Presentación de observaciones (151.243); No Definido (88.179) |
| `socrata_id` | — | texto | 0.0 | 9.478.303 | 18 |  |

## Adiciones (`cb9c-h8sn`)

**Filas:** 8.516.931 · **Columnas:** 6 (incluye `socrata_id`) · **Peso en S3 (CSV gzip):** 712 MB

| Columna | Tipo Socrata | Tipo sugerido | % nulos | Distintos ≈ | Largo máx | Valores más frecuentes |
|---|---|---|---|---|---|---|
| `identificador` | texto | texto | 0.0 | 8.858.231 | 19 |  |
| `id_contrato` | texto | texto | 0.0 | 3.961.804 | 19 |  |
| `tipo` | texto | texto | 0.0 | 10 | 21 | Modificacion General (4.144.854); Conclusion (2.062.330); No definido (1.669.515); Adicion en el valor (259.406); Reactivación (142.576) |
| `descripcion` | texto | texto | 0.0 | 3.505.521 | 1000 |  |
| `fecharegistro` | fecha | fecha | 0.0 | 8.809.006 | 23 |  |
| `socrata_id` | — | texto | 0.0 | 7.971.253 | 18 |  |

## Llaves (conteos exactos)

```json
{
 "contratos": {
  "filas": 5717409,
  "id_contrato_distintos": 5717409,
  "id_contrato_nulos": 0,
  "socrata_id_distintos": 5717409
 },
 "procesos": {
  "filas": 8983284,
  "id_del_proceso_distintos": 8983198,
  "id_del_portafolio_distintos": 8747987,
  "id_contrato_no_nulos": 8983284,
  "id_contrato_distintos": 537055,
  "procesos_con_mas_de_1_fila": 86,
  "max_filas_por_proceso": 2
 },
 "adiciones": {
  "filas": 8516931,
  "identificador_distintos": 8516931,
  "id_contrato_distintos": 4021074
 }
}
```

## Cruces entre tablas

| Cruce | Claves | Con pareja | % |
|---|---|---|---|
| contratos.proceso_de_compra -> procesos.id_del_portafolio | 5.184.547 | 5.181.031 | 99.93 |
| contratos.id_contrato -> procesos.id_contrato | 5.717.409 | 529.482 | 9.26 |
| contratos.noticeUID(urlproceso) -> procesos.noticeUID(urlproceso) | 5.180.843 | 5.177.148 | 99.93 |
| adiciones.id_contrato -> contratos.id_contrato | 4.021.074 | 3.929.636 | 97.73 |
| contratos.id_contrato -> adiciones.id_contrato | 5.717.409 | 3.929.636 | 68.73 |
| ALCANCE contratos 2021-2024 (5 tipos) .proceso_de_compra -> procesos.id_del_portafolio | 148.061 | 148.055 | 100.0 |
| ALCANCE contratos 2021-2024 (5 tipos) .id_contrato -> procesos.id_contrato | 157.502 | 122.755 | 77.94 |

## Alcance del proyecto

Contratos de los 5 tipos firmados entre 2021 y 2024: **157.502**

- Suministros: 65.876
- Compraventa: 53.612
- Obra: 25.828
- Interventoría: 6.711
- Consultoría: 5.475
