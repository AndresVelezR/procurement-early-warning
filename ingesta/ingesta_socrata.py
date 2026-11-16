"""
Ingesta de SECOP II (datos.gov.co, API Socrata) hacia la zona raw del data lake en S3.

Qué hace, en una frase: baja cada dataset COMPLETO, sin filtrar, en pedazos, y lo guarda tal cual
(CSV comprimido) en s3://<bucket>/raw/<dataset>/fecha_corte=<AAAA-MM-DD>/...

Decisiones (el porqué de cada una):
- Completo y sin filtrar: raw es una copia fiel de la fuente. Los filtros de negocio (tipos de
  contrato, años) van en trusted, así un cambio de alcance no obliga a volver a descargar.
- fecha_corte en la ruta: la fuente cambia a diario (Procesos cambió de forma entre el 15 y el 16 de
  noviembre). Cada descarga queda congelada en su propia carpeta y nunca se sobrescribe.
- Particiones por mes: la API entrega unas 50.000 filas por petición y es lenta (~40 s por página).
  Si se pide cada mes en un hilo distinto, se bajan muchos meses a la vez (medido: 6 en paralelo
  tardan lo mismo que 1).
- Paginación por llave (keyset) con la columna de sistema :id, no por $offset: cada página pide
  "las filas con :id mayor que la última que ya tengo". Con $offset, si la fuente inserta filas
  durante la descarga, las páginas se corren y se duplican o se pierden filas.
- Guarda de conteo: al terminar cada partición se compara lo descargado con count(*) de la fuente.
  Solo si todo cuadra se escribe el archivo _SUCCESS, la señal de que raw está completo.
"""

import argparse
import csv
import gzip
import json
import logging
import os
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone

import boto3
import requests

BASE = "https://www.datos.gov.co/resource"
DATASETS = {
    # nombre: id en datos.gov.co y la columna de fecha que se usa para partir la descarga por meses
    "contratos": {"id": "jbjy-vk9h", "fecha": "fecha_de_firma"},
    "procesos": {"id": "p6dx-8zbt", "fecha": "fecha_de_publicacion_del"},
    "adiciones": {"id": "cb9c-h8sn", "fecha": "fecharegistro"},
}
FILAS_POR_PAGINA = 50_000
ANIO_INICIO = 2014          # SECOP II arrancó en 2015; lo anterior cae en la partición "fuera_de_rango"
INTENTOS = 6                # reintentos ante errores de red o del servidor (429/5xx)

csv.field_size_limit(sys.maxsize)   # hay campos de texto libre muy largos; sin esto csv lanza error
log = logging.getLogger("ingesta")


def particiones(col_fecha, anio_fin):
    """Lista de (clave, filtro SoQL). Juntas cubren TODAS las filas, sin traslaparse."""
    partes = []
    for anio in range(ANIO_INICIO, anio_fin + 1):
        for mes in range(1, 13):
            sig_anio, sig_mes = (anio + 1, 1) if mes == 12 else (anio, mes + 1)
            filtro = (f"{col_fecha} >= '{anio}-{mes:02d}-01' AND "
                      f"{col_fecha} < '{sig_anio}-{sig_mes:02d}-01'")
            partes.append((f"{anio}-{mes:02d}", filtro))
    partes.append(("sin_fecha", f"{col_fecha} IS NULL"))
    partes.append(("fuera_de_rango",
                   f"{col_fecha} < '{ANIO_INICIO}-01-01' OR {col_fecha} >= '{anio_fin + 1}-01-01'"))
    return partes


def con_reintentos(funcion, descripcion):
    """Ejecuta funcion(); si falla por red o por un error temporal del servidor, espera y reintenta."""
    for intento in range(1, INTENTOS + 1):
        try:
            return funcion()
        except (requests.RequestException, ErrorTemporal) as e:
            if intento == INTENTOS:
                raise
            espera = 2 ** intento          # 2, 4, 8, 16, 32 s: "backoff exponencial"
            log.warning("%s: intento %d falló (%s); reintento en %ds", descripcion, intento, e, espera)
            time.sleep(espera)


class ErrorTemporal(Exception):
    pass


def nueva_sesion(token):
    sesion = requests.Session()           # reutiliza la conexión HTTPS entre páginas (más rápido)
    if token:
        sesion.headers["X-App-Token"] = token
    return sesion


def contar(sesion, dataset_id, filtro):
    def _pedir():
        r = sesion.get(f"{BASE}/{dataset_id}.json", timeout=(30, 300),
                       params={"$select": "count(*) AS n", "$where": filtro})
        if r.status_code in (429, 500, 502, 503, 504):
            raise ErrorTemporal(f"HTTP {r.status_code}")
        r.raise_for_status()
        return int(r.json()[0]["n"])
    return con_reintentos(_pedir, f"count {dataset_id} [{filtro[:40]}]")


def bajar_pagina(sesion, dataset_id, where, ruta_tmp):
    """Baja una página como CSV directo a un .gz en disco. Devuelve (encabezado, n_filas, ultimo_id)."""
    params = {"$select": "*,:id", "$where": where, "$order": ":id", "$limit": FILAS_POR_PAGINA}
    with sesion.get(f"{BASE}/{dataset_id}.csv", params=params, timeout=(30, 900), stream=True) as r:
        if r.status_code in (429, 500, 502, 503, 504):
            raise ErrorTemporal(f"HTTP {r.status_code}")
        if r.status_code != 200:
            raise RuntimeError(f"HTTP {r.status_code}: {r.text[:300]}")
        with gzip.open(ruta_tmp, "wb", compresslevel=6) as gz:
            for bloque in r.iter_content(chunk_size=1 << 20):    # bloques de 1 MB: no llena la RAM
                gz.write(bloque)
    # Segunda pasada: contar registros con el lector CSV (no líneas: hay textos con saltos de línea).
    with gzip.open(ruta_tmp, "rt", encoding="utf-8", newline="") as f:
        lector = csv.reader(f)
        encabezado = next(lector)
        if encabezado[-1] != ":id":
            raise RuntimeError(f"Encabezado inesperado, la última columna no es :id: {encabezado[-3:]}")
        n, ultimo = 0, None
        for fila in lector:
            n += 1
            ultimo = fila[-1]
    return encabezado, n, ultimo


def bajar_particion(nombre, cfg, clave, filtro, destino, token, s3, bucket, max_paginas):
    sesion = nueva_sesion(token)
    ultimo, parte, total, columnas = None, 0, 0, None
    while True:
        where = f"({filtro})" + (f" AND :id > '{ultimo}'" if ultimo else "")
        fd, tmp = tempfile.mkstemp(suffix=".csv.gz")
        os.close(fd)
        try:
            columnas, n, ult = con_reintentos(
                lambda: bajar_pagina(sesion, cfg["id"], where, tmp), f"{nombre}/{clave}/p{parte}")
            if n > 0:
                llave_s3 = f"{destino}/particion={clave}/part-{parte:05d}.csv.gz"
                s3.upload_file(tmp, bucket, llave_s3)
        finally:
            os.remove(tmp)
        if n == 0:
            break
        total += n
        parte += 1
        ultimo = ult
        if n < FILAS_POR_PAGINA or (max_paginas and parte >= max_paginas):
            break
    esperado = contar(sesion, cfg["id"], filtro)
    if total != esperado and not max_paginas:
        log.warning("%s/%s: descargadas %d, la fuente dice %d", nombre, clave, total, esperado)
    else:
        log.info("%s/%s: %d filas en %d partes", nombre, clave, total, parte)
    return {"particion": clave, "filas": total, "filas_fuente": esperado, "partes": parte,
            "columnas": columnas}


def leer_token(args):
    if args.token_ssm:   # en EC2: el token vive cifrado en SSM Parameter Store, no en el código
        ssm = boto3.client("ssm")
        return ssm.get_parameter(Name=args.token_ssm, WithDecryption=True)["Parameter"]["Value"]
    return os.environ.get("SOCRATA_APP_TOKEN")   # en local: variable de entorno (.env)


def main():
    global FILAS_POR_PAGINA
    p = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    p.add_argument("--bucket", required=True)
    p.add_argument("--prefijo", default="raw", help="zona destino (raw; 'pruebas' para ensayos)")
    p.add_argument("--fecha-corte", default=datetime.now(timezone.utc).strftime("%Y-%m-%d"))
    p.add_argument("--datasets", default=",".join(DATASETS), help="ej. contratos,adiciones")
    p.add_argument("--hilos", type=int, default=12, help="particiones descargando a la vez")
    p.add_argument("--token-ssm", help="nombre del parámetro SSM con el app token")
    p.add_argument("--solo-particiones", help="ensayo: ej. 2023-03,sin_fecha")
    p.add_argument("--max-paginas", type=int, default=0, help="ensayo: tope de páginas por partición")
    p.add_argument("--filas-por-pagina", type=int, default=FILAS_POR_PAGINA, help="ensayo: páginas pequeñas")
    args = p.parse_args()
    FILAS_POR_PAGINA = args.filas_por_pagina

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    token = leer_token(args)
    s3 = boto3.client("s3")              # el cliente de boto3 se puede compartir entre hilos
    anio_fin = int(args.fecha_corte[:4])
    sesion = nueva_sesion(token)
    ok_global = True

    for nombre in args.datasets.split(","):
        cfg = DATASETS[nombre]
        destino = f"{args.prefijo}/{nombre}/fecha_corte={args.fecha_corte}"
        partes = particiones(cfg["fecha"], anio_fin)
        if args.solo_particiones:
            elegidas = set(args.solo_particiones.split(","))
            partes = [x for x in partes if x[0] in elegidas]

        inicio = time.time()
        filas_fuente_inicio = contar(sesion, cfg["id"], "1=1")
        log.info("== %s (%s): la fuente tiene %d filas; %d particiones",
                 nombre, cfg["id"], filas_fuente_inicio, len(partes))

        resultados = []
        with ThreadPoolExecutor(max_workers=args.hilos) as pool:
            futuros = [pool.submit(bajar_particion, nombre, cfg, clave, filtro, destino, token,
                                   s3, args.bucket, args.max_paginas) for clave, filtro in partes]
            for f in as_completed(futuros):
                resultados.append(f.result())   # si una partición falló del todo, aquí se detiene

        filas_fuente_fin = contar(sesion, cfg["id"], "1=1")
        descargadas = sum(r["filas"] for r in resultados)
        cuadran = all(r["filas"] == r["filas_fuente"] for r in resultados)
        completo = (not args.solo_particiones and not args.max_paginas
                    and filas_fuente_inicio <= descargadas <= filas_fuente_fin)
        estado = "OK" if (cuadran and completo) else ("ENSAYO" if args.max_paginas or args.solo_particiones else "REVISAR")
        ok_global &= estado in ("OK", "ENSAYO")

        columnas = next((r["columnas"] for r in resultados if r["columnas"]), None)
        manifiesto = {
            "dataset": nombre, "id_socrata": cfg["id"], "fecha_corte": args.fecha_corte,
            "descargado_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "columna_particion": cfg["fecha"], "filas_fuente_inicio": filas_fuente_inicio,
            "filas_fuente_fin": filas_fuente_fin, "filas_descargadas": descargadas,
            "estado": estado, "n_columnas": len(columnas) if columnas else 0, "columnas": columnas,
            "segundos": round(time.time() - inicio),
            "particiones": sorted((dict(r, columnas=None) for r in resultados), key=lambda r: r["particion"]),
        }
        s3.put_object(Bucket=args.bucket, Key=f"{destino}/_manifest.json",
                      Body=json.dumps(manifiesto, ensure_ascii=False, indent=2).encode())
        if estado == "OK":
            s3.put_object(Bucket=args.bucket, Key=f"{destino}/_SUCCESS", Body=b"")
        log.info("== %s: %s. Descargadas %d (fuente %d -> %d) en %ds",
                 nombre, estado, descargadas, filas_fuente_inicio, filas_fuente_fin, manifiesto["segundos"])

    sys.exit(0 if ok_global else 1)


if __name__ == "__main__":
    main()
