"""
Seguimiento de lo que pasa DESPUÉS de la firma: qué contratos ya se desviaron (adición en valor o prórroga),
cuándo se supo y de qué tamaño fue. Lo usan el actualizador diario, la API y el historial en vivo.

Por qué una reconciliación completa y no incremental: datos.gov.co reemplaza los datasets enteros cada día (todos
los registros quedan con la misma fecha de carga), así que no hay una marca confiable de "qué cambió". Se recalcula
el estado de todos los contratos del alcance y se fusiona con lo que ya había (idempotente: correrlo dos veces da
lo mismo).

Fechas de cada desviación:
  t_spark  = la regla de refined.py: adición -> cuando se registró; prórroga -> a más tardar al terminar el
             contrato. Sirve para saber si la foto del historial al corte YA la contaba (t_spark < corte).
  t_viva   = cuándo la conoció el sistema: igual que t_spark, pero una prórroga cuenta desde el día en que el
             actualizador la vio por primera vez si eso fue antes (ya está registrada, no hay que esperar al fin).
"""
from datetime import date

from sqlalchemy import text

from comun.normas import TOPE_ADICION, smmlv_sql

ADICIONES = "cb9c-h8sn"
CONTRATOS = "jbjy-vk9h"
DESDE_ALCANCE = "2021-01-01"
PAGINA = 50_000
TOPE_LEGAL_ADICION = TOPE_ADICION   # Ley 80 de 1993, art. 40 (detalle y excepciones en comun/normas.py)

ESQUEMA = [
    "ALTER TABLE contratos_riesgo ADD COLUMN IF NOT EXISTS cargado timestamptz",
    """CREATE TABLE IF NOT EXISTS desviaciones_observadas (
        id_contrato text PRIMARY KEY, n_adiciones_valor int, primera_adicion_valor timestamp,
        dias_adicionados double precision, fecha_fin_publicada timestamp, valor_actual double precision,
        fecha_detectada date, t_spark timestamp, t_viva timestamp, actualizado timestamptz DEFAULT now())""",
    # Valor del contrato que publica SECOP II hoy, para TODOS los contratos del alcance (no solo los desviados): es
    # lo que el tablero muestra como «valor hoy». Solo se muestra; el modelo no lo usa (cambia con las adiciones).
    """CREATE TABLE IF NOT EXISTS valores_contrato (
        id_contrato text PRIMARY KEY, valor_secop double precision, actualizado timestamptz DEFAULT now())""",
    """CREATE TABLE IF NOT EXISTS actualizaciones (
        ejecutada timestamptz DEFAULT now(), tipo text, desde date, contratos_nuevos int, detalle jsonb)""",
    # Vistas que usan la API y el tablero: el contrato, su riesgo AL FIRMAR y su estado HOY. Se recrean siempre
    # (DROP + CREATE) para poder agregar columnas; ninguna otra vista depende de ellas.
    "DROP VIEW IF EXISTS v_contratos, v_contratos_base CASCADE",
    """CREATE VIEW v_contratos_base AS
       SELECT c.*, coalesce(c.cargado, c.fecha_de_firma) AS llegada,
              (o.id_contrato IS NOT NULL) AS ya_desviado, o.t_viva AS fecha_desviacion,
              coalesce(o.n_adiciones_valor, 0) AS n_adiciones_valor, coalesce(o.dias_adicionados, 0) AS dias_adicionados,
              CASE WHEN o.dias_adicionados > 0 AND c.duracion_pactada_dias > 0
                   THEN o.dias_adicionados / c.duracion_pactada_dias END AS pct_plazo_adicionado,
              CASE WHEN o.n_adiciones_valor > 0 AND o.valor_actual / nullif(vi.valor_inicial, 0) - 1 BETWEEN 0 AND 5
                   THEN o.valor_actual / vi.valor_inicial - 1 END AS pct_valor_adicionado,
              vi.valor_inicial, vi.valor_inicial_fuente,
              coalesce(o.valor_actual, vc.valor_secop) AS valor_actual, o.primera_adicion_valor,
              coalesce(c.modalidad_de_contratacion ILIKE '%régimen especial%', false) AS regimen_especial,
              -- Ley 80, art. 40: el 50 % se mide en salarios mínimos. Valor actual al SMMLV del año de la primera
              -- adición; valor inicial al del año de firma (comun/normas.py).
              CASE WHEN o.n_adiciones_valor > 0 AND o.valor_actual > 0 AND o.primera_adicion_valor IS NOT NULL
                        AND vi.valor_inicial > 0
                   THEN (o.valor_actual / """ + smmlv_sql("CAST(extract(year FROM o.primera_adicion_valor) AS int)") + """)
                        / (vi.valor_inicial / """ + smmlv_sql("c.anio_firma") + """) - 1
              END AS pct_smmlv_crudo
       FROM contratos_riesgo c LEFT JOIN desviaciones_observadas o USING (id_contrato)
            LEFT JOIN valores_contrato vc USING (id_contrato)
            -- Valor al firmar. SECOP II no lo publica aparte («valor del contrato» se sobrescribe con cada adición),
            -- así que se reconstruye con el proceso: precio base menos el descuento de adjudicación. Cuando el proceso
            -- no pasó por la etapa formal de adjudicación (adjudicado = "No": toda la contratación directa y la de
            -- régimen especial), SECOP publica el valor adjudicado como 0, lo que daría un descuento del 100 % y un
            -- contrato de $0. Ese 0 es la marca de «sin adjudicación», no un valor: se usa el precio base, que en esas
            -- modalidades es la cuantía con que se firma.
            CROSS JOIN LATERAL (SELECT
                CASE WHEN c.precio_base * (1 - coalesce(c.descuento_adjudicacion, 0)) > 0 THEN c.precio_base * (1 - coalesce(c.descuento_adjudicacion, 0))
                     WHEN c.descuento_adjudicacion >= 1 AND c.precio_base > 0 THEN c.precio_base END AS valor_inicial,
                CASE WHEN c.precio_base * (1 - coalesce(c.descuento_adjudicacion, 0)) > 0 THEN 'adjudicacion'
                     WHEN c.descuento_adjudicacion >= 1 AND c.precio_base > 0 THEN 'precio_base' END AS valor_inicial_fuente
            ) vi""",
    # Tamaño de la desviación (solo se muestra; la etiqueta del modelo sigue siendo sí/no):
    #   valor agregado: < 10 % leve · 10–30 % moderada · 30–45 % alta · ≥ 45 % muy alta (cerca del tope legal del 50 %)
    #   plazo agregado: < 10 % leve · 10–30 % moderada · 30–100 % alta · ≥ 100 % muy alta (el plazo se duplicó)
    #   tamaño del contrato = la más grave de las dos; "Sin medir" si se desvió pero no hay con qué calcular el %.
    # excede_tope: adición > 50 % en SMMLV donde la Ley 80 aplica sin excepción conocida (no régimen especial, no
    # interventoría). En obra es un exceso "posible" (las mayores cantidades de obra no cuentan): el tablero lo dice.
    """CREATE VIEW v_contratos AS
       SELECT b.*,
              CASE WHEN b.pct_smmlv_crudo BETWEEN -0.01 AND 5 THEN b.pct_smmlv_crudo END AS pct_valor_smmlv,
              coalesce(b.pct_smmlv_crudo > 0.5 AND b.pct_smmlv_crudo <= 5, false) AND NOT b.regimen_especial
                AND b.tipo_de_contrato <> 'Interventoría' AS excede_tope,
              CASE greatest(b.nivel_valor, b.nivel_plazo) WHEN 1 THEN 'Leve' WHEN 2 THEN 'Moderada' WHEN 3 THEN 'Alta'
                   WHEN 4 THEN 'Muy alta' ELSE CASE WHEN b.ya_desviado THEN 'Sin medir' END END AS tamano
       FROM (SELECT d.*,
                    CASE WHEN d.pct_valor_adicionado < 0.10 THEN 1 WHEN d.pct_valor_adicionado < 0.30 THEN 2
                         WHEN d.pct_valor_adicionado < 0.45 THEN 3 WHEN d.pct_valor_adicionado >= 0.45 THEN 4 END AS nivel_valor,
                    CASE WHEN d.pct_plazo_adicionado < 0.10 THEN 1 WHEN d.pct_plazo_adicionado < 0.30 THEN 2
                         WHEN d.pct_plazo_adicionado < 1.00 THEN 3 WHEN d.pct_plazo_adicionado >= 1.00 THEN 4 END AS nivel_plazo
             FROM v_contratos_base d) b""",
]


def asegurar_esquema(cx):
    for sql in ESQUEMA:
        cx.execute(text(sql))


def historial_vivo(cx, tipo_actor, actor, columna, antes_de, corte):
    """Historial de una entidad o proveedor JUSTO antes de una firma, con la misma regla de refined.py:
    foto al corte + contratos llegados después + desviaciones conocidas después del corte (sin contar dos veces
    las que la foto ya tenía)."""
    if not actor:
        return 0, 0
    antes_de = antes_de or "2100-01-01"
    foto = cx.execute(text("SELECT contratos, desviaciones FROM historial_actores WHERE tipo_actor = :t AND actor = :a"),
                      {"t": tipo_actor, "a": actor}).first()
    recorte_c = recorte_d = 0
    if foto and str(antes_de)[:10] < str(corte)[:10]:
        # Firma ANTERIOR al corte (p. ej. un contrato publicado tarde): la foto ya trae contratos firmados y
        # desviaciones conocidas entre la firma y el corte. Se descuentan para no mirar el futuro (misma regla de
        # refined.py: la desviación cuenta desde t_spark). Solo quedan fuera los contratos que no están en la base.
        recorte_c = cx.execute(text(f"""SELECT count(*) FROM contratos_riesgo WHERE origen = 'corte' AND {columna} = :a
                                        AND fecha_de_firma >= CAST(:f AS timestamp)
                                        AND fecha_de_firma < CAST(:corte AS timestamp)"""),
                               {"a": actor, "f": antes_de, "corte": corte}).scalar()
        recorte_d = cx.execute(text(f"""SELECT count(*) FROM desviaciones_observadas o JOIN contratos_riesgo c
                                        USING (id_contrato) WHERE c.{columna} = :a
                                        AND o.t_spark >= CAST(:f AS timestamp) AND o.t_spark < CAST(:corte AS timestamp)"""),
                               {"a": actor, "f": antes_de, "corte": corte}).scalar()
    nuevos = cx.execute(text(f"""SELECT count(*) FROM contratos_riesgo WHERE origen = 'diario' AND {columna} = :a
                                 AND fecha_de_firma < CAST(:f AS timestamp)"""), {"a": actor, "f": antes_de}).scalar()
    desv = cx.execute(text(f"""SELECT count(*) FROM desviaciones_observadas o JOIN contratos_riesgo c USING (id_contrato)
                               WHERE c.{columna} = :a AND o.t_viva < CAST(:f AS timestamp)
                                 AND (o.t_spark IS NULL OR o.t_spark >= CAST(:corte AS timestamp))"""),
                      {"a": actor, "f": antes_de, "corte": corte}).scalar()
    contratos = (int(foto[0] or 0) if foto else 0) - int(recorte_c) + int(nuevos)
    desviaciones = (int(foto[1] or 0) if foto else 0) - int(recorte_d) + int(desv)
    return max(contratos, 0), max(min(desviaciones, max(contratos, 0)), 0)


def _paginar(secop, dataset, select, where, log=None):
    """Pagina por :id (el mismo método de la ingesta): estable y liviano para el servidor de datos.gov.co.
    Reintentos largos: la fuente responde 503 de forma intermitente."""
    filas, ultimo = [], ""
    while True:
        pagina = secop.consultar(dataset, _timeout=300, _intentos=7, _espera=10, **{
            "$select": f"{select}, :id", "$order": ":id", "$limit": PAGINA,
            "$where": where + (f" AND :id > '{ultimo}'" if ultimo else "")})
        filas += pagina
        if log:
            log(f"  {dataset}: {len(filas):,} filas")
        if len(pagina) < PAGINA:
            return filas
        ultimo = pagina[-1][":id"]


def _copiar(cx, tabla, columnas, filas):
    raw = cx.connection.driver_connection
    with raw.cursor() as cur, cur.copy(f"COPY {tabla} ({', '.join(columnas)}) FROM STDIN") as cp:
        for f in filas:
            cp.write_row(f)


def reconciliar(motor, secop, tipos, corte, log=print, hoy=None):
    """Trae de datos.gov.co el estado actual de desviación de todos los contratos del alcance y actualiza
    desviaciones_observadas. Devuelve un resumen."""
    hoy = hoy or date.today()
    tipos_sql = ",".join(f"'{t}'" for t in tipos)
    # 1. Adiciones en valor (filas crudas; se agrupan aquí: agrupar en datos.gov.co es lento y se cae).
    crudas = _paginar(secop, ADICIONES, "id_contrato, fecharegistro",
                      f"tipo = 'Adicion en el valor' AND fecharegistro >= '{DESDE_ALCANCE}'", log)
    agrupadas = {}
    for a in crudas:
        i, f = a.get("id_contrato"), a.get("fecharegistro")
        if not i:
            continue
        g = agrupadas.setdefault(i, {"id_contrato": i, "primera": f, "n": 0})
        g["n"] += 1
        if f and (g["primera"] is None or f < g["primera"]):
            g["primera"] = f
    adic = list(agrupadas.values())
    # 2. Estado actual (días adicionados, fin publicado, valor actual) de los contratos del alcance.
    est = _paginar(secop, CONTRATOS, "id_contrato, dias_adicionados, fecha_de_fin_del_contrato, valor_del_contrato",
                   f"tipo_de_contrato in({tipos_sql}) AND fecha_de_firma >= '{DESDE_ALCANCE}'", log)
    num = lambda v: float(v) if v not in (None, "") else None  # noqa: E731
    with motor.begin() as cx:
        asegurar_esquema(cx)
        antes = cx.execute(text("SELECT count(*) FROM desviaciones_observadas")).scalar()
        cx.execute(text("CREATE TEMP TABLE tmp_adic (id_contrato text, primera timestamp, n int) ON COMMIT DROP"))
        cx.execute(text("CREATE TEMP TABLE tmp_est (id_contrato text, dias double precision, fin timestamp, valor double precision) ON COMMIT DROP"))
        _copiar(cx, "tmp_adic", ["id_contrato", "primera", "n"],
                [(a["id_contrato"], a.get("primera"), int(a["n"])) for a in adic if a.get("id_contrato")])
        _copiar(cx, "tmp_est", ["id_contrato", "dias", "fin", "valor"],
                [(e["id_contrato"], num(e.get("dias_adicionados")), e.get("fecha_de_fin_del_contrato"),
                  num(e.get("valor_del_contrato"))) for e in est if e.get("id_contrato")])
        cx.execute(text("CREATE INDEX ON tmp_adic (id_contrato)"))
        cx.execute(text("CREATE INDEX ON tmp_est (id_contrato)"))
        cx.execute(text("""
            CREATE TEMP TABLE tmp_obs ON COMMIT DROP AS
            SELECT c.id_contrato, coalesce(a.n, 0) AS n, a.primera, coalesce(e.dias, 0) AS dias, e.fin, e.valor
            FROM contratos_riesgo c LEFT JOIN tmp_adic a USING (id_contrato) LEFT JOIN tmp_est e USING (id_contrato)
            WHERE coalesce(a.n, 0) > 0 OR coalesce(e.dias, 0) > 0"""))
        # Fusión: los datos se refrescan; la fecha de detección y las fechas de desviación solo pueden adelantarse.
        cx.execute(text("""
            INSERT INTO desviaciones_observadas AS o (id_contrato, n_adiciones_valor, primera_adicion_valor,
                   dias_adicionados, fecha_fin_publicada, valor_actual, fecha_detectada, t_spark, t_viva, actualizado)
            SELECT id_contrato, n, primera, dias, fin, valor, CAST(:hoy AS date),
                   least(primera, CASE WHEN dias > 0 THEN fin END),
                   least(primera, CASE WHEN dias > 0 THEN least(fin, CAST(:hoy AS timestamp)) END), now()
            FROM tmp_obs
            ON CONFLICT (id_contrato) DO UPDATE SET
                n_adiciones_valor = EXCLUDED.n_adiciones_valor, primera_adicion_valor = EXCLUDED.primera_adicion_valor,
                dias_adicionados = EXCLUDED.dias_adicionados, fecha_fin_publicada = EXCLUDED.fecha_fin_publicada,
                valor_actual = EXCLUDED.valor_actual, actualizado = now(),
                t_spark = least(o.t_spark, EXCLUDED.t_spark), t_viva = least(o.t_viva, EXCLUDED.t_viva)"""),
                   {"hoy": hoy.isoformat()})
        cx.execute(text("""
            INSERT INTO valores_contrato AS v (id_contrato, valor_secop, actualizado)
            SELECT DISTINCT ON (e.id_contrato) e.id_contrato, e.valor, now()
            FROM tmp_est e JOIN contratos_riesgo c USING (id_contrato) WHERE e.valor IS NOT NULL
            ORDER BY e.id_contrato
            ON CONFLICT (id_contrato) DO UPDATE SET valor_secop = EXCLUDED.valor_secop, actualizado = now()"""))
        # Si SECOP corrigió un registro y el contrato ya no muestra desviación, deja de contarse.
        retiradas = cx.execute(text("""DELETE FROM desviaciones_observadas o
                                       WHERE NOT EXISTS (SELECT 1 FROM tmp_obs t WHERE t.id_contrato = o.id_contrato)""")).rowcount
        total = cx.execute(text("SELECT count(*) FROM desviaciones_observadas")).scalar()
        nuevas = cx.execute(text("SELECT count(*) FROM desviaciones_observadas WHERE fecha_detectada = CAST(:h AS date)"),
                            {"h": hoy.isoformat()}).scalar()
        despues_corte = cx.execute(text("SELECT count(*) FROM desviaciones_observadas WHERE t_viva >= CAST(:c AS timestamp)"),
                                   {"c": corte}).scalar()
    return {"adiciones_leidas": len(crudas), "contratos_con_adicion": len(adic), "contratos_leidos": len(est), "desviados_total": int(total),
            "detectados_hoy": int(nuevas), "conocidos_despues_del_corte": int(despues_corte),
            "retirados": int(retiradas), "primera_corrida": antes == 0}
