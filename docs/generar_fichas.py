"""
Convierte el perfil de Spark (perfil_raw_<fecha>.json) en fichas legibles (fase0_fichas.md).
Compara el tipo sugerido por los datos con el tipo que declara Socrata en sus metadatos.

Uso (desde senal-temprana/):  .venv/bin/python docs/generar_fichas.py docs/perfil_raw_2026-11-16.json
"""
import json
import sys
from pathlib import Path

import requests

IDS = {"contratos": "jbjy-vk9h", "procesos": "p6dx-8zbt", "adiciones": "cb9c-h8sn"}
TRADUCCION = {"text": "texto", "number": "numérica", "calendar_date": "fecha", "url": "url"}


def tipos_socrata(dataset_id):
    meta = requests.get(f"https://www.datos.gov.co/api/views/{dataset_id}.json", timeout=60).json()
    return {c["fieldName"]: TRADUCCION.get(c["dataTypeName"], c["dataTypeName"]) for c in meta["columns"]}


def fmt(n):
    return f"{n:,}".replace(",", ".") if isinstance(n, int) else str(n)


def main(ruta_json):
    perfil = json.loads(Path(ruta_json).read_text())
    L = [f"# Fase 0 · Fichas de los datasets (raw, fecha de corte {perfil['fecha_corte']})", "",
         "Generado por `docs/generar_fichas.py` a partir del perfil calculado con Spark en EMR "
         "Serverless sobre el 100 % de las filas de la zona raw.", "",
         "- **Tipo Socrata:** lo que declara el publicador. **Tipo sugerido:** lo que muestran los datos "
         "(≥99 % convertible a fecha o a número).",
         "- **Distintos ≈:** conteo aproximado (HyperLogLog, error ~2 %). Los conteos exactos de llaves "
         "están en la sección de llaves.", ""]
    for ds, info in perfil["datasets"].items():
        soc = tipos_socrata(IDS[ds])
        L += [f"## {ds.capitalize()} (`{IDS[ds]}`)", "",
              f"**Filas:** {fmt(info['filas'])} · **Columnas:** {info['n_columnas']} "
              f"(incluye `socrata_id`) · **Peso en S3 (CSV gzip):** {info['peso_s3_mb']:,.0f} MB", "",
              "| Columna | Tipo Socrata | Tipo sugerido | % nulos | Distintos ≈ | Largo máx | Valores más frecuentes |",
              "|---|---|---|---|---|---|---|"]
        for c in info["columnas"]:
            top = "; ".join(f"{v} ({fmt(n)})" for v, n in c.get("top", [])[:5]) if c.get("top") else ""
            alerta = " ⚠️" if soc.get(c["columna"]) and c["tipo_sugerido"] not in ("vacía", soc[c["columna"]]) \
                and soc[c["columna"]] != "url" else ""
            L.append(f"| `{c['columna']}` | {soc.get(c['columna'], '—')} | {c['tipo_sugerido']}{alerta} | "
                     f"{c['pct_nulos']} | {fmt(c['distintos_aprox'])} | {c['largo_max']} | {top} |")
        L.append("")
    L += ["## Llaves (conteos exactos)", "", "```json", json.dumps(perfil["llaves"], indent=1), "```", "",
          "## Cruces entre tablas", "", "| Cruce | Claves | Con pareja | % |", "|---|---|---|---|"]
    for k, v in perfil["cruces"].items():
        L.append(f"| {k} | {fmt(v['claves_izq'])} | {fmt(v['con_pareja'])} | {v['pct']} |")
    L += ["", "## Alcance del proyecto", "",
          f"Contratos de los 5 tipos firmados entre 2021 y 2024: **{fmt(perfil['alcance']['contratos_en_alcance'])}**", ""]
    L += [f"- {t}: {fmt(n)}" for t, n in sorted(perfil["alcance"]["por_tipo"], key=lambda x: -x[1])]
    salida = Path(ruta_json).parent / "fase0_fichas.md"
    salida.write_text("\n".join(L) + "\n")
    print(f"Escrito {salida}")


if __name__ == "__main__":
    main(sys.argv[1])
