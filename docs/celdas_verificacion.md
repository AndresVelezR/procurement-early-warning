# Celdas para verificar en tu notebook (fases 2 a 4)

Corre estas celdas en `notebooks_exploracion/` (ya tiene `SOCRATA_APP_TOKEN` en su `.env`).
No bajan datos masivos: hacen conteos en la fuente y consultas a la API desplegada.

## 1. ¿Cuadran los 157.502 contratos del alcance con la fuente?

```python
import os, requests, pandas as pd
from dotenv import load_dotenv
load_dotenv()
H = {"X-App-Token": os.environ["SOCRATA_APP_TOKEN"]}
TIPOS = "'Obra','Interventoría','Consultoría','Suministros','Compraventa'"
q = {
    "$select": "date_extract_y(fecha_de_firma) AS anio, tipo_de_contrato, count(*) AS n",
    "$where": f"tipo_de_contrato IN ({TIPOS}) AND fecha_de_firma BETWEEN '2021-01-01' AND '2024-12-31T23:59:59'",
    "$group": "anio, tipo_de_contrato", "$limit": 100,
}
r = requests.get("https://www.datos.gov.co/resource/jbjy-vk9h.json", params=q, headers=H, timeout=120)
t = pd.DataFrame(r.json()).astype({"n": int}).pivot(index="tipo_de_contrato", columns="anio", values="n")
t["total"] = t.sum(axis=1); t
# Esperado: total general ≈ 157.502 (puede variar unas decenas: la fuente cambia a diario y nuestro corte es 2026-11-16).
```

## 2. La API desplegada responde

```python
API = "http://<IP-DEL-SERVIDOR>:8000"     # la IP la imprime ./infra/08_desplegar_app.sh
print(requests.get(f"{API}/salud").json())
m = requests.get(f"{API}/metricas").json()
pd.DataFrame(m["prueba_2024"]).set_index("modelo")[["pr_auc", "precision_top10", "lift_top10"]]
```

## 3. Auditar al modelo con un contrato real: ¿lo que dice SECOP coincide con nuestra etiqueta?

```python
top = pd.DataFrame(requests.get(f"{API}/ranking", params={"anio": 2024, "limite": 5}).json())
idc = top.loc[0, "id_contrato"]; print(idc, "riesgo:", top.loc[0, "riesgo"], "etiqueta y:", top.loc[0, "y"])

# Adiciones en valor registradas en la fuente para ese contrato
a = requests.get("https://www.datos.gov.co/resource/cb9c-h8sn.json",
                 params={"id_contrato": idc, "$limit": 50}, headers=H).json()
print(pd.DataFrame(a)[["tipo", "fecharegistro"]] if a else "sin adiciones")
# Días adicionados (prórroga) según Contratos
c = requests.get("https://www.datos.gov.co/resource/jbjy-vk9h.json",
                 params={"id_contrato": idc, "$select": "id_contrato,dias_adicionados,tipo_de_contrato"}, headers=H).json()
print(c)
# Regla: y = 1 si hay alguna "Adicion en el valor" o dias_adicionados > 0.
```

## 4. Puntuar un contrato inventado (lo que haría una entidad antes de firmar)

```python
nuevo = {"variables": {"tipo_de_contrato": "Obra", "departamento": "Chocó", "duracion_pactada_dias": 360,
                       "oferente_unico": 1, "log_precio_base": 21.0, "ent_contratos_previos": 30,
                       "ent_desviaciones_previas": 18}}
requests.post(f"{API}/puntuar", json=nuevo).json()
```
