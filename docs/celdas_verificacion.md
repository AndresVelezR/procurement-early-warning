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

## 5. ¿Por qué el actualizador compara IDs y no pide "lo nuevo"? (datos.gov.co recarga todo cada día)

```python
# Si el dataset se recargara por partes, :created_at tendría muchas fechas distintas. Tiene una sola: la de hoy.
q = {"$select": "count(*) AS n", "$where": ":created_at > '2026-01-01'"}
print("filas con fecha de carga reciente:",
      requests.get("https://www.datos.gov.co/resource/jbjy-vk9h.json", params=q, headers=H, timeout=120).json())
print(requests.get("https://www.datos.gov.co/resource/jbjy-vk9h.json", headers=H, timeout=120,
                   params={"$select": "id_contrato, fecha_de_firma, :created_at", "$limit": 3}).json())
# Esperado: TODAS las filas (≈ 5,7 millones) con la misma fecha de carga -> no sirve para saber qué es nuevo.
```

## 6. ¿El valor del contrato en SECOP incluye las adiciones? (base para medir el tamaño)

```python
ad = requests.get("https://www.datos.gov.co/resource/cb9c-h8sn.json", headers=H, timeout=120, params={
    "$where": "tipo='Adicion en el valor' AND fecharegistro > '2026-10-01'", "$select": "id_contrato", "$limit": 200}).json()
ids = ",".join(f"'{a['id_contrato']}'" for a in ad)
cs = requests.get("https://www.datos.gov.co/resource/jbjy-vk9h.json", headers=H, timeout=120, params={
    "$where": f"id_contrato in({ids}) AND tipo_de_contrato in({TIPOS})",
    "$select": "id_contrato, proceso_de_compra, valor_del_contrato", "$limit": 5}).json()
for c in cs:
    p = requests.get("https://www.datos.gov.co/resource/p6dx-8zbt.json", headers=H, timeout=120, params={
        "id_del_portafolio": c["proceso_de_compra"], "$select": "precio_base, valor_total_adjudicacion"}).json()
    print(c["id_contrato"], "valor hoy:", c["valor_del_contrato"], "| adjudicado:", [x.get("valor_total_adjudicacion") for x in p])
# Esperado: valor hoy MAYOR que el adjudicado (p. ej. 146,8 M vs 97,9 M = +50 %).
```

## 7. Estado hoy y aciertos en vivo (API desplegada)

```python
s = requests.get(f"{API}/seguimiento").json()
print(pd.DataFrame(s["por_franja"]))          # % que ya se desvió por franja de riesgo: debe crecer con el riesgo
b = requests.get(f"{API}/bandeja", params={"dias": 7, "estado": "alerta", "limite": 5}).json()
pd.DataFrame(b["contratos"])[["id_contrato", "riesgo", "ya_desviado", "fecha_de_firma", "llegada"]]
```
