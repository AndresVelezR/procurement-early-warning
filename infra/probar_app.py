"""Pruebas de humo contra la app desplegada. Cada línea dice OK o FALLA. Uso: python3 infra/probar_app.py <ip>"""
import json
import socket
import sys
import urllib.error
import urllib.request

IP = sys.argv[1]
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
    assert n == 157502, n
    return f"{n:,} contratos"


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
    assert len(d["contribuciones"]) == 35
    return f"{idc} con 35 contribuciones SHAP"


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
prueba("Ficha de contrato con explicación", ficha)
prueba("Contrato inexistente", no_existe)
prueba("Puntuar un contrato nuevo (POST /puntuar)", puntuar)
prueba("La base de datos NO es accesible desde internet", base_cerrada)
print("\nTODO OK" if fallas == 0 else f"\n{fallas} prueba(s) fallaron")
sys.exit(1 if fallas else 0)
