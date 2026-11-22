"""Pruebas de humo contra la app desplegada. Cada línea dice OK o FALLA.
Uso: python3 infra/probar_app.py <ip> [publico]   ("publico" = también probar el acceso HTTPS con contraseña)"""
import json
import os
import socket
import sys
import urllib.error
import urllib.request

IP = sys.argv[1]
PUBLICO = len(sys.argv) > 2 and sys.argv[2] == "publico"
API, TABLERO = f"http://{IP}:8000", f"http://{IP}:8501"
fallas = 0


def get(url, datos=None):
    req = urllib.request.Request(url, data=json.dumps(datos).encode() if datos else None,
                                 headers={"content-type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        cuerpo = r.read().decode()
    try:
        return json.loads(cuerpo)
    except ValueError:
        return cuerpo


def prueba(nombre, f):
    global fallas
    try:
        detalle = f()
        print(f"OK     {nombre} → {detalle}")
    except Exception as e:  # noqa: BLE001  (una prueba de humo reporta cualquier falla)
        fallas += 1
        print(f"FALLA  {nombre} → {type(e).__name__}: {e}")


def salud():
    n = get(f"{API}/salud")["contratos_puntuados"]
    assert n >= 250913, n
    return f"{n:,} contratos (2021 a hoy)"


def metricas():
    r = {x["modelo"]: x["precision_top10"] for x in get(f"{API}/metricas")["prueba_2024"]}
    regla = max(v for k, v in r.items() if k.startswith("Regla"))
    assert r["LightGBM"] > regla > r["Azar"]
    return f"precisión top 10 %: modelo {r['LightGBM']:.1%} > mejor regla {regla:.1%} > azar {r['Azar']:.1%}"


def ranking():
    d = get(f"{API}/ranking?anio=2024&limite=50")
    s = [x["riesgo"] for x in d]
    assert len(d) == 50 and s == sorted(s, reverse=True)
    return f"50 contratos de 2024, riesgo máximo {s[0]:.2f}"


def ficha():
    idc = get(f"{API}/ranking?limite=1")[0]["id_contrato"]
    d = get(f"{API}/contratos/{idc}")
    assert len(d["contribuciones"]) == 35 and d["contrato"]["motivo_1"]
    # Efecto de cada dato en puntos de la probabilidad calibrada (lo que dibuja el expediente): uno por variable y
    # ninguno puede mover la probabilidad más allá de [0, 1].
    ef = d["efectos"]
    assert len(ef) == 35, "faltan los efectos en puntos de probabilidad"
    r = d["contrato"]["riesgo"]
    assert all(r - 1 - 1e-9 <= x <= r + 1e-9 for x in ef.values()), "efecto fuera de rango"
    top = max(ef, key=lambda k: abs(ef[k]))
    return f"{idc}: «{d['contrato']['motivo_1'][:60]}…»; mayor efecto {top} {100 * ef[top]:+.0f} pts"


def no_existe():
    try:
        get(f"{API}/contratos/NO-EXISTE")
    except urllib.error.HTTPError as e:
        assert e.code == 404
        return "404 como se espera"
    raise AssertionError("debió responder 404")


def puntuar():
    d = get(f"{API}/puntuar", {"variables": {"tipo_de_contrato": "Obra", "duracion_pactada_dias": 360, "oferente_unico": 1}})
    assert 0 <= d["riesgo"] <= 1
    return f"riesgo {d['riesgo']:.2f}; motivos: {', '.join(d['motivos'])}"


def bandeja():
    d = get(f"{API}/bandeja?dias=7&limite=20")
    s = [x["riesgo"] for x in d["contratos"]]
    assert d["resumen"]["firmados"] > 0 and s == sorted(s, reverse=True)
    a = get(f"{API}/bandeja?dias=7&limite=200&estado=alerta")
    assert not any(x["ya_desviado"] for x in a["contratos"]), "el filtro de alertas deja pasar desviados"
    return (f"{d['resumen']['firmados']:,} llegados en 7 días, {d['resumen']['riesgo_alto']:,} con riesgo alto, "
            f"{d['resumen']['publicados_tarde'] or 0:,} publicados tarde, {d['resumen']['ya_desviados'] or 0:,} ya desviados")


def definiciones():
    """Una sola definición de alerta abierta y totales que no dependen del límite de filas."""
    t = get(f"{API}/territorio")
    abiertas = sum(x["alertas_vigentes"] for x in t)
    lista = get(f"{API}/ranking?estado=abierto&limite=5000")
    assert all(x["riesgo"] >= 0.5 and not x["ya_desviado"] for x in lista), "estado=abierto deja pasar riesgo < 50 %"
    assert len(lista) == min(abiertas, 5000), f"indicador {abiertas} y lista {len(lista)} no cuadran"
    b = get(f"{API}/bandeja?dias=90&limite=5")
    assert b["resumen"]["firmados"] >= len(b["contratos"]), "el resumen debe contar todos, no solo las filas devueltas"
    return f"{abiertas:,} alertas abiertas en indicador y lista; 90 días: {b['resumen']['firmados']:,} en el resumen"


def bandeja_niveles():
    """Bandeja del auditor: niveles excluyentes que suman el total (circular válido), esperadas y azar, y fecha de
    cálculo de las probabilidades del corte."""
    b = get(f"{API}/bandeja?dias=7&estado=alerta&limite=5000")
    r = b["resumen"]
    assert r["riesgo_alto"] + r["riesgo_medio_n"] + r["riesgo_bajo_n"] == r["firmados"], "los niveles no suman el total"
    filas = b["contratos"]
    assert len(filas) == r["firmados"], "la lista debe traer todos los elegibles con limite=5000"
    esperadas, azar = sum(x["riesgo"] for x in filas[:10]), min(10, len(filas)) * r["riesgo_medio"]
    assert esperadas >= azar - 1e-9, "la lista ordenada no puede esperar menos que el azar"
    assert get(f"{API}/frescura").get("corte_calculado"), "falta la fecha de cálculo del corte"
    # Valor hoy (SECOP II tal cual) para casi todos; un valor adjudicado 0 («sin adjudicación») no deja el valor al
    # firmar vacío: se usa el precio base y se marca la fuente.
    con_hoy = sum(1 for x in filas if x.get("valor_actual"))
    assert con_hoy >= 0.97 * len(filas), f"solo {con_hoy} de {len(filas)} elegibles tienen valor hoy"
    assert all(x.get("valor_inicial_fuente") in ("adjudicacion", "precio_base", "contrato", "proceso_compartido", None)
               for x in filas)
    # Sin adiciones en valor, el valor al firmar no puede quedar por encima del valor de hoy (pasaba cuando el proceso
    # terminó en varios contratos y se tomaba su total). Y el plazo: del proceso o, si no lo reporta, del contrato.
    raros = [x["id_contrato"] for x in filas if not x.get("n_adiciones_valor") and x.get("valor_inicial")
             and x.get("valor_actual") and x["valor_inicial"] > 1.01 * x["valor_actual"]]
    assert not raros, f"valor al firmar mayor que el de hoy sin adiciones: {raros[:3]}"
    con_plazo = sum(1 for x in filas if x.get("plazo_dias"))
    assert con_plazo >= 0.97 * len(filas), f"solo {con_plazo} de {len(filas)} elegibles tienen plazo"
    return f"{r['firmados']:,} elegibles = {r['riesgo_alto']} alto + {r['riesgo_medio_n']} medio + " \
           f"{r['riesgo_bajo_n']} bajo; 10 cupos esperan {esperadas:.1f} frente a {azar:.1f} al azar; " \
           f"valor hoy en {con_hoy:,}; plazo en {con_plazo:,}".replace(",", ".")


def priorizacion():
    """Priorización del auditor: la distribución, los periodos y las condiciones cuadran con la bandeja, y los días
    abiertos tienen tope (1 a 90)."""
    r = get(f"{API}/bandeja?dias=7&estado=alerta&limite=1")["resumen"]
    d = get(f"{API}/distribucion?dias=7")
    riesgos = d["riesgos"]
    assert len(riesgos) == r["firmados"] and riesgos == sorted(riesgos, reverse=True), "curva distinta a la bandeja"
    assert sum(g["por_revisar"] for g in d["por_departamento"]) == len(riesgos), "los departamentos no suman el total"
    assert sum(1 for x in riesgos if x >= 0.5) == r["riesgo_alto"], "probabilidad alta distinta a la bandeja"
    p = get(f"{API}/periodos?dias=7&n=8")
    assert len(p) == 8 and p[0]["por_revisar"] == r["firmados"] and p[0]["alta"] == r["riesgo_alto"], \
        "el periodo actual no cuadra con la bandeja"
    assert abs(p[0]["esperadas"] - sum(riesgos)) < 0.05 * max(1, sum(riesgos)), "esperadas no cuadran"
    try:
        get(f"{API}/distribucion?dias=91")
        raise AssertionError("acepta más de 90 días")
    except urllib.error.HTTPError as e:
        assert e.code == 422
    c = get(f"{API}/condiciones")
    assert len(c["condiciones"]) == 7, f"{len(c['condiciones'])} condiciones (deben ser 7)"
    assert all(x["con_n"] + x["sin_n"] >= 0.95 * c["terminados"] for x in c["condiciones"]), "condiciones sin dato"
    mayor = max(c["condiciones"], key=lambda x: (x["con_tasa"] or 0) - (x["sin_tasa"] or 0))
    return (f"{r['firmados']:,} por revisar en 7 días (= bandeja), periodo anterior {p[1]['por_revisar']:,}; "
            f"7 condiciones sobre {c['terminados']:,} terminados, mayor diferencia: {mayor['condicion']}").replace(",", ".")


def proveedor():
    c = get(f"{API}/ranking?anio=2024&limite=1")[0]
    d = get(f"{API}/contratos/{c['id_contrato']}")["contrato"]
    p = get(f"{API}/proveedores/{d['documento_proveedor']}?antes_de={str(d['fecha_de_firma'])[:10]}")
    r = p["resumen"]
    assert r["contratos"] >= 1 and r["previos"] <= r["contratos"] and r["previos_desviados_conocidos"] <= r["previos"]
    return f"contratista con {r['contratos']} contratos; {r['previos']} anteriores a la firma consultada"


def seguimiento():
    d = get(f"{API}/seguimiento")
    f = get(f"{API}/frescura")
    assert f["ultimo_seguimiento"], "el seguimiento diario no ha corrido"
    fr = {x["franja"][:4]: x["tasa"] for x in d["por_franja"]}
    assert fr.get("Alto", 0) >= fr.get("Bajo", 1), "los de riesgo alto deberían desviarse más que los de riesgo bajo"
    return (f"{d['vigentes_y_nuevos']['n']:,} vigilados; ya desviados: alto {100 * fr.get('Alto', 0):.0f} %, "
            f"bajo {100 * fr.get('Bajo', 0):.0f} %")


def operativo():
    o = get(f"{API}/metricas")["operativo"]
    t = {r["modelo"]: r for r in o["validacion"]["tabla"]}
    g = t["LightGBM operativo (2021-2023)"]
    assert g["precision_top10"] > t["Regla: tipo de contrato"]["precision_top10"]
    return f"entrena {o['entrena']}, valida 2025-26: precisión top 10 % {100 * g['precision_top10']:.1f} %"


def frescura():
    d = get(f"{API}/frescura")
    assert d["ultima_actualizacion"] and d["contratos_vigentes"] > 0
    assert (d.get("secop_publicado") or {}).get("contratos"), "falta cuándo publicó SECOP II"
    return (f"SECOP publicó {d['secop_publicado']['contratos'][:16]} UTC, "
            f"última firma {str(d['ultima_firma'])[:10]}, revisión {d['ultima_actualizacion']['tipo']} "
            f"{str(d['ultima_actualizacion']['ejecutada'])[:16]}, {d['contratos_vigentes']:,} vigentes")


def consulta_en_vivo():
    idc = get(f"{API}/bandeja?dias=7&limite=1")["contratos"][0]["id_contrato"]
    d = get(f"{API}/consultar?ref={idc}")
    r = d["resultados"][0]
    assert 0 <= r["riesgo"] <= 1 and r["motivos_sube"] and "ya_desviado" in r["desenlace"]
    v = r["valores"]
    assert "valor_inicial" in v and "estado" in v["tope"], "falta el bloque de valores y tope legal"
    return (f"{idc} traído de SECOP ahora: riesgo {r['riesgo']:.2f}, ¿ya se desvió? {r['desenlace']['ya_desviado']}, "
            f"valor inicial {v['valor_inicial'] or 0:,.0f}, tope: {v['tope']['estado']}").replace(",", ".")


def simulador():
    idc = get(f"{API}/ranking?anio=2024&limite=1")[0]["id_contrato"]
    d = get(f"{API}/simular", {"id_contrato": idc, "cambios": {"proveedores_unicos_con": 5, "duracion_pactada_dias": 90}})
    assert 0 <= d["riesgo_simulado"] <= 1
    return f"riesgo {d['riesgo_actual']:.2f} → {d['riesgo_simulado']:.2f} con 5 oferentes y 90 días"


def territorio():
    d = get(f"{API}/territorio?anio=2024")
    geo = os.path.join(os.path.dirname(__file__), "..", "app", "tablero", "datos", "colombia_departamentos.geojson")
    mapa = {f["id"] for f in json.load(open(geo, encoding="utf-8"))["features"]}
    con_datos = {x["departamento"] for x in d}
    faltan = con_datos - mapa - {"No Definido", None}
    assert not faltan, f"departamentos de SECOP que no están en el mapa: {faltan}"
    return f"{len(con_datos & mapa)} de {len(mapa)} departamentos del mapa con datos de 2024; nombres 100 % compatibles"


def tope_legal():
    filas = get(f"{API}/ranking?estado=tope&limite=50")
    assert filas, "ningún contrato marcado sobre el tope"
    assert all(f["excede_tope"] and f["pct_valor_smmlv"] > 0.5 and not f["regimen_especial"]
               and f["tipo_de_contrato"] != "Interventoría" for f in filas)
    t = sum(x["excede_tope"] for x in get(f"{API}/territorio"))
    c = get(f"{API}/contratos/{filas[0]['id_contrato']}")["contrato"]["tope"]
    return f"{t:,} contratos superan el 50 % en SMMLV (sin régimen especial ni interventoría); ficha: {c['estado']}".replace(",", ".")


def entidades():
    e = get(f"{API}/entidades?anio=2025&min_contratos=10&limite=20")
    assert e and all(e[i]["alertas_abiertas"] >= e[i + 1]["alertas_abiertas"] for i in range(len(e) - 1))
    assert all(0 <= x["contratos_top10"] <= x["contratos"] for x in e), "columna «en el 10 % más riesgoso»"
    r = get(f"{API}/ranking?nit={e[0]['nit_entidad']}&anio=2025&limite=5")
    assert r and all(x["nit_entidad"] == e[0]["nit_entidad"] for x in r)
    # Ficha: el estado de sus contratos son cuatro categorías excluyentes que suman el total (circular válido) y la
    # evolución por año cuadra con los totales de la tabla.
    q = "desde=2025-01-01&hasta=2025-12-31"
    f = get(f"{API}/entidades/{e[0]['nit_entidad']}/perfil?{q}")
    st_ = f["estado"]
    partes = (st_["terminados_desviados"] + st_["terminados_sin_desviacion"] + st_["en_ejecucion_desviados"]
              + st_["en_ejecucion_sin_desviacion"])
    assert partes == st_["total"] == e[0]["contratos"], f"estado {partes} / {st_['total']} / tabla {e[0]['contratos']}"
    assert sum(a["terminados"] for a in f["por_anio"]) == e[0]["terminados"], "por año no cuadra con la tabla"
    return (f"{len(e)} entidades de 2025 ordenadas por alertas abiertas; detalle por NIT con {len(r)} contratos; "
            f"ficha: {st_['total']} contratos en 4 estados que suman el total")


def diagnostico():
    d = get(f"{API}/diagnostico")
    ap, vc = d["aprendizaje"], d["validacion"]
    assert len(ap) == 5 and vc["arboles"] and d["segmentos_2024"]
    return (f"PR-AUC 2023 con 10 % → 100 % de los datos: {ap[0]['pr_auc_2023']:.3f} → {ap[-1]['pr_auc_2023']:.3f}; "
            f"mejor número de árboles en 2023: {vc['mejor_2023']} (elegidos {vc['arboles_elegidos']}); "
            f"{len(d['segmentos_2024'])} segmentos")


def costo_beneficio():
    c = get(f"{API}/costo_beneficio")
    p, b = c["prueba_2024"], c["bootstrap_2024"]["dif_precision_top10"]
    assert p["lightgbm"]["top10"]["revisados"] == p["logistica"]["top10"]["revisados"], "mismo esfuerzo para los dos"
    return (f"auditando el 10 % de 2024: LightGBM {p['lightgbm']['top10']['encontrados']:,} vs logística "
            f"{p['logistica']['top10']['encontrados']:,} desviados (+{p['extra_encontrados_top10']:,}); "
            f"IC95 de la ventaja [{100 * b['ic95'][0]:.1f}; {100 * b['ic95'][1]:.1f}] pts").replace(",", ".")


def busqueda():
    m = get(f"{API}/metricas")
    b = m["busqueda"]
    mejor = max(x["pr_auc_2023"] for x in b["lightgbm"])
    assert len(b["lightgbm"]) >= 20 and b["logistica"] and b["random_forest"], "búsqueda sistemática de 3 familias"
    assert any(x["modelo"] == "Random Forest" for x in m["prueba_2024"]), "Random Forest en la comparación de 2024"
    assert any(x.get("anterior") for x in b["lightgbm"]), "la configuración anterior compite en la búsqueda"
    return (f"{len(b['lightgbm'])} configuraciones de LightGBM, {len(b['random_forest'])} de Random Forest y "
            f"{len(b['logistica'])} de logística; mejor PR-AUC 2023 = {mejor:.3f}")


def impacto():
    i = get(f"{API}/impacto")
    c10 = next(c for c in i["prueba_2024"]["capacidades"] if abs(c["capacidad"] - 0.10) < 1e-9)
    assert c10["modelo"]["desviados"] > c10["azar"]["desviados"] and len(i["casos_2024"]) == 4
    assert {c["caso"] for c in i["casos_2024"]} == {"acierto", "falsa_alarma", "no_detectado", "entidad_nueva"}
    return (f"revisando el 10 % de 2024 cubre {c10['cobertura_modelo']['desviados']:.0%} de los desviados y "
            f"{c10['cobertura_modelo']['pesos']:.0%} de los pesos adicionados (al azar 10 %); 4 casos aplicados")


def evidencia():
    e, lg = get(f"{API}/eda"), get(f"{API}/lago")
    assert e["conjunto"].startswith("entrenamiento"), "el EDA solo usa 2021-2022"
    assert len(lg["catalogo"]) == 5 and lg["corridas"], "5 tablas en el catálogo y corridas de la orquestación"
    sv = get(f"{API}/suavizado")
    assert {x["m"] for x in sv["filas"]} >= {0, 20}, "experimento de suavizado con el modelo completo en 2023"
    return f"EDA sobre {e['n']:,} contratos de entrenamiento; {len(lg['catalogo'])} tablas en Glue; {len(lg['corridas'])} corridas orquestadas".replace(",", ".")


def publico():
    import ssl
    url = f"https://{IP.replace('.', '-')}.sslip.io"
    try:
        urllib.request.urlopen(url, timeout=20, context=ssl.create_default_context())
    except urllib.error.HTTPError as e:
        assert e.code == 401, f"respondió {e.code}"
        return f"{url} con certificado válido; sin contraseña responde 401 (acceso denegado)"
    raise AssertionError("¡el tablero público abrió sin contraseña!")


def base_cerrada():
    s = socket.socket()
    s.settimeout(4)
    abierto = s.connect_ex((IP, 5432)) == 0
    s.close()
    assert not abierto, "¡el puerto 5432 responde!"
    return "puerto 5432 cerrado"


prueba("API viva y todos los contratos puntuados", salud)
prueba("Tablero vivo", lambda: get(f"{TABLERO}/_stcore/health"))
prueba("Modelo supera a las reglas y al azar (2024)", metricas)
prueba("Ranking ordenado de mayor a menor riesgo", ranking)
prueba("Ficha de contrato con explicación en puntos de probabilidad", ficha)
prueba("Contrato inexistente", no_existe)
prueba("Bandeja de los últimos 7 días (y filtro de alertas)", bandeja)
prueba("Una sola definición de alerta abierta y totales completos", definiciones)
prueba("Bandeja: niveles que suman el total, esperadas frente al azar y valor hoy", bandeja_niveles)
prueba("Priorización: curva, periodos y condiciones cuadran con la bandeja; días con tope", priorizacion)
prueba("Perfil del contratista (seudonimizado)", proveedor)
prueba("Seguimiento diario de desviaciones", seguimiento)
prueba("Modelo operativo validado en 2025-2026", operativo)
prueba("Frescura de los datos", frescura)
prueba("Consulta EN VIVO a SECOP II", consulta_en_vivo)
prueba("Exploración ¿qué pesa en la alerta?", simulador)
prueba("Puntuar un contrato nuevo (POST /puntuar)", puntuar)
prueba("Mapa: nombres de departamentos compatibles", territorio)
prueba("Tope legal de adición en salarios mínimos (Ley 80, art. 40)", tope_legal)
prueba("Entidades con filtros, detalle por NIT y ficha (estado y años)", entidades)
prueba("Diagnóstico: curvas de aprendizaje y validación, errores por segmento", diagnostico)
prueba("Costo-beneficio LightGBM vs regresión logística", costo_beneficio)
prueba("Búsqueda sistemática de hiperparámetros (3 familias)", busqueda)
prueba("Impacto en pesos y días frente al azar + casos aplicados", impacto)
prueba("Evidencia del EDA y del data lake (Glue, Athena, orquestación)", evidencia)
if PUBLICO:
    prueba("Acceso público por HTTPS exige contraseña", publico)
prueba("La base de datos NO es accesible desde internet", base_cerrada)
print("\nTODO OK" if fallas == 0 else f"\n{fallas} prueba(s) fallaron")
sys.exit(1 if fallas else 0)
