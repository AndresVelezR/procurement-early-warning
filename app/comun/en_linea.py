"""
Motor de variables EN LÍNEA: calcula, para un contrato que llega de SECOP II (API de datos.gov.co), exactamente las
mismas variables que spark/trusted.py + spark/refined.py, con las mismas reglas de limpieza.

Lo usan la consulta en vivo (/consultar) y el actualizador diario. Su equivalencia con Spark se comprueba con
app/pruebas/paridad.py (mismo contrato por los dos caminos -> mismas variables).

Historial de entidad y proveedor: foto a la fecha de corte (refined/historial_actores) + contratos llegados después
+ desviaciones detectadas después (comun/seguimiento.historial_vivo).
"""
import hashlib
import math
import os
import re
import time
from datetime import date, datetime, timezone

import requests

SODA = "https://www.datos.gov.co/resource"
CONTRATOS, PROCESOS = "jbjy-vk9h", "p6dx-8zbt"
TIPOS = ["Obra", "Interventoría", "Consultoría", "Suministros", "Compraventa"]
# Igual que spark/refined.py
GARANTIAS = [("2021-11-13", "2022-06-19"), ("2023-06-29", "2023-10-29"), ("2025-11-08", "2026-06-21")]
DURACION_MAX = 7300
FECHA_MIN, FECHA_MAX = datetime(2000, 1, 1), datetime(2100, 1, 1)


# ------------------------------------------------------------------ referencias que pega el usuario
def interpretar_referencia(texto: str):
    """Acepta el ID del contrato, el enlace de SECOP (noticeUID) o el ID del portafolio del proceso."""
    texto = (texto or "").strip()
    for patron, tipo in ((r"CO1\.PCCNTR\.\d+", "contrato"), (r"CO1\.NTC\.\d+", "notice"), (r"CO1\.BDOS\.\d+", "portafolio")):
        m = re.search(patron, texto)
        if m:
            return tipo, m.group(0)
    raise ValueError("No reconozco la referencia. Pega el ID del contrato (CO1.PCCNTR...), el enlace del proceso en "
                     "SECOP (con noticeUID=CO1.NTC...) o el ID del portafolio (CO1.BDOS...).")


# ------------------------------------------------------------------ cliente de datos.gov.co
class Secop:
    def __init__(self, token: str | None = None):
        self.s = requests.Session()
        if token:
            self.s.headers["X-App-Token"] = token

    def consultar(self, dataset: str, _timeout: int = 30, _intentos: int = 4, _espera: float = 1.5, **params) -> list:
        """Consulta con reintentos y espera creciente (datos.gov.co responde 503 de forma intermitente)."""
        for intento in range(_intentos):
            try:
                r = self.s.get(f"{SODA}/{dataset}.json", params=params, timeout=_timeout)
                r.raise_for_status()
                return r.json()
            except requests.RequestException:
                if intento == _intentos - 1:
                    raise
                time.sleep(_espera * 2 ** intento)
        return []

    def publicado(self, dataset: str) -> str | None:
        """Cuándo publicó datos.gov.co la última versión del dataset (rowsUpdatedAt, UTC). Se reemplaza entero una
        vez al día; un contrato firmado hoy aparece cuando la entidad lo registra Y el dataset se republica."""
        try:
            r = self.s.get(f"https://www.datos.gov.co/api/views/{dataset}.json", timeout=20)
            r.raise_for_status()
            t = r.json().get("rowsUpdatedAt")
            return datetime.fromtimestamp(t, timezone.utc).isoformat() if t else None
        except (requests.RequestException, ValueError):
            return None

    def contrato(self, id_contrato: str) -> dict | None:
        filas = self.consultar(CONTRATOS, id_contrato=id_contrato)
        return filas[0] if filas else None

    def contratos_de_proceso(self, portafolio: str) -> list:
        return self.consultar(CONTRATOS, proceso_de_compra=portafolio, **{"$limit": 50})

    def procesos_de_portafolio(self, portafolios: list) -> list:
        lista = ",".join(f"'{p}'" for p in portafolios)
        return self.consultar(PROCESOS, **{"$where": f"id_del_portafolio in({lista})", "$limit": 5000})

    def proceso_por_notice(self, notice: str) -> dict | None:
        filas = self.consultar(PROCESOS, **{"$where": f"urlproceso.url like '%{notice}%'", "$limit": 5})
        return elegir_proceso(filas, notice)


# ------------------------------------------------------------------ limpieza (igual que trusted.py)
def _texto(v):
    if isinstance(v, dict):          # columnas tipo URL llegan como {"url": ...}
        v = v.get("url")
    if v is None:
        return None
    v = str(v).strip()
    return v or None


def _numero(v):
    v = _texto(v)
    try:
        return float(v) if v is not None else None
    except ValueError:
        return None


def _fecha(v):
    v = _texto(v)
    if v is None:
        return None
    try:
        f = datetime.fromisoformat(v.replace("Z", "")[:26])
    except ValueError:
        return None
    return f if FECHA_MIN <= f <= FECHA_MAX else None


def notice_uid(url):
    m = re.search(r"noticeUID=([^&]+)", _texto(url) or "")
    return m.group(1) if m else None


def elegir_proceso(filas: list, notice: str | None) -> dict | None:
    """refined.py une por noticeUID y, si hay varias versiones, toma la de publicación más reciente."""
    candidatas = [f for f in filas if notice and notice_uid(f.get("urlproceso")) == notice]
    if not candidatas:
        return None
    return max(candidatas, key=lambda f: _texto(f.get("fecha_de_ultima_publicaci")) or "")


def seudonimo(documento, sal: str):
    d = _texto(documento)
    return hashlib.sha256((sal + d).encode("utf-8")).hexdigest() if d is not None and sal else None


def _dias(a, b):
    return (a.date() - b.date()).days if a and b else None


def _si(v):
    v = _texto(v)
    return None if v is None else int(v == "Si")


# ------------------------------------------------------------------ variables (igual que refined.py)
def variables(contrato: dict, proceso: dict | None) -> dict:
    c, p = contrato, proceso or {}
    firma = _fecha(c.get("fecha_de_firma"))
    pub, adj = _fecha(p.get("fecha_de_publicacion_del")), _fecha(p.get("fecha_adjudicacion"))
    precio = _numero(p.get("precio_base"))
    valor_adj = _numero(p.get("valor_total_adjudicacion"))
    unidad = _texto(p.get("unidad_de_duracion")) or ""
    factor = 1 if unidad.startswith("día") else 7 if unidad.startswith("Semana") else \
        30 if unidad.startswith("Mes") else 365 if unidad.startswith("Año") else None
    dur = _numero(p.get("duracion"))
    dur = dur * factor if dur is not None and factor else None
    dur = dur if dur is not None and 0 < dur <= DURACION_MAX else None
    unicos = _numero(p.get("proveedores_unicos_con"))
    codigo = _texto(c.get("codigo_de_categoria_principal"))
    categoria = re.search(r"(\d{2})", codigo) if codigo is not None else None   # Spark: nulo -> nulo; sin match -> ""
    en_garantias = int(any(date.fromisoformat(i) <= firma.date() <= date.fromisoformat(f) for i, f in GARANTIAS)) \
        if firma else None
    return {
        # categóricas
        **{k: _texto(c.get(k)) for k in ("tipo_de_contrato", "modalidad_de_contratacion", "justificacion_modalidad_de",
                                         "orden", "sector", "rama", "departamento", "entidad_centralizada",
                                         "origen_de_los_recursos", "destino_gasto")},
        "segmento_unspsc": None if codigo is None else (categoria.group(1) if categoria else ""),
        # temporales
        "mes_firma": firma.month if firma else None,
        "cierre_vigencia": int(firma.month >= 11) if firma else None,
        "ley_garantias": en_garantias,
        "dias_publicacion_a_firma": _dias(firma, pub),
        "dias_publicacion_a_adjudicacion": _dias(adj, pub),
        # económicas
        "log_precio_base": math.log1p(precio) if precio and precio > 0 else None,
        "descuento_adjudicacion": (1 - valor_adj / precio) if precio and precio > 0 and valor_adj is not None else None,
        "duracion_pactada_dias": dur,
        # competencia (del proceso)
        **{k: _numero(p.get(k)) for k in ("proveedores_invitados", "proveedores_que_manifestaron",
                                          "respuestas_al_procedimiento", "proveedores_unicos_con", "numero_de_lotes")},
        "oferente_unico": None if unicos is None else int(unicos == 1),
        # contractuales
        "es_grupo": _si(c.get("es_grupo")), "es_pyme": _si(c.get("es_pyme")),
        "pago_adelantado": _si(c.get("habilita_pago_adelantado")),
        "recursos_pgn": int((_numero(c.get("presupuesto_general_de_la_nacion_pgn")) or 0) > 0),
        "recursos_sgp": int((_numero(c.get("sistema_general_de_participaciones")) or 0) > 0),
        "recursos_regalias": int((_numero(c.get("sistema_general_de_regal_as")) or 0) > 0),
        "tiene_proceso": int(bool(proceso)),
    }


def ficha_basica(contrato: dict, proceso: dict | None) -> dict:
    """Datos para mostrar (no son variables del modelo)."""
    c, p = contrato, proceso or {}
    firma = _fecha(c.get("fecha_de_firma"))
    return {
        "id_contrato": _texto(c.get("id_contrato")), "proceso_de_compra": _texto(c.get("proceso_de_compra")),
        "nombre_entidad": _texto(c.get("nombre_entidad")), "nit_entidad": _texto(c.get("nit_entidad")),
        "proveedor": _texto(c.get("proveedor_adjudicado")) if _texto(c.get("tipodocproveedor")) == "NIT" else None,
        "objeto": _texto(c.get("descripcion_del_proceso")) or _texto(c.get("objeto_del_contrato")),
        "fecha_de_firma": firma.isoformat() if firma else None, "anio_firma": firma.year if firma else None,
        "precio_base": _numero(p.get("precio_base")), "valor_del_contrato": _numero(c.get("valor_del_contrato")),
        "url_secop": _texto(c.get("urlproceso")), "estado_contrato": _texto(c.get("estado_contrato")),
        "dias_adicionados": _numero(c.get("dias_adicionados")),
    }


def token_y_sal():
    """En AWS se leen de SSM con el rol del servidor; en local, de variables de entorno."""
    token, sal = os.environ.get("SOCRATA_APP_TOKEN"), os.environ.get("SAL_SEUDONIMOS")
    if token and sal:
        return token, sal
    try:
        import boto3
        ssm = boto3.client("ssm", region_name="us-east-2")
        leer = lambda n: ssm.get_parameter(Name=n, WithDecryption=True)["Parameter"]["Value"]  # noqa: E731
        return token or leer("/senal-temprana/socrata_app_token"), sal or leer("/senal-temprana/sal_seudonimos")
    except Exception:  # noqa: BLE001  sin credenciales: funciona sin token y sin historial de proveedor
        return token, sal
