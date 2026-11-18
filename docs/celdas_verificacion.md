# Celdas para verificar en tu notebook (fases 2 a 5)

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

## 8. El catálogo de Glue tiene las 5 tablas y sus particiones (AWS, solo metadatos)

Requiere haber hecho `aws login --profile senal`. No lee datos: solo el catálogo.

```python
import boto3
s = boto3.Session(profile_name="senal", region_name="us-east-2")
glue = s.client("glue")
for t in glue.get_tables(DatabaseName="senal_temprana")["TableList"]:
    n = len(glue.get_partitions(DatabaseName="senal_temprana", TableName=t["Name"])["Partitions"])
    print(f'{t["Name"]:28} {len(t["StorageDescriptor"]["Columns"]):3} columnas  '
          f'particionada por {[k["Name"] for k in t["PartitionKeys"]]}  {n} particiones')
# Esperado: trusted_contratos, trusted_adiciones, trusted_procesos, refined_modelo, refined_historial_actores
```

## 9. Athena: la partición y el formato columnar leen mucho menos (cuesta centavos)

```python
import time
ath = s.client("athena")
def consulta(sql):
    q = ath.start_query_execution(QueryString=sql, WorkGroup="senal",
                                  QueryExecutionContext={"Database": "senal_temprana"})["QueryExecutionId"]
    while (e := ath.get_query_execution(QueryExecutionId=q)["QueryExecution"])["Status"]["State"] in ("QUEUED", "RUNNING"):
        time.sleep(1)
    filas = ath.get_query_results(QueryExecutionId=q)["ResultSet"]["Rows"]
    return e["Statistics"]["DataScannedInBytes"] / 1e6, [[c.get("VarCharValue") for c in f["Data"]] for f in filas]
base = "SELECT tipo, count(*) AS n FROM trusted_adiciones WHERE fecha_corte = '2026-11-16' AND "
mb_con, r_con = consulta(base + "anio = '2024' GROUP BY 1 ORDER BY 2 DESC LIMIT 5")                # usa la partición
mb_sin, r_sin = consulta(base + "year(fecharegistro) = 2024 GROUP BY 1 ORDER BY 2 DESC LIMIT 5")   # la ignora
print(f"con partición {mb_con:.1f} MB | sin partición {mb_sin:.1f} MB | mismo resultado: {r_con == r_sin}")
# Esperado: ~0,5 MB contra ~77,8 MB (unas 145 veces menos) y mismo resultado = True
```

## 10. La orquestación corrió de punta a punta (Step Functions)

```python
sf = s.client("stepfunctions")
sm = "arn:aws:states:us-east-2:<AWS_ACCOUNT_ID>:stateMachine:senal-pipeline-lotes"
for e in sf.list_executions(stateMachineArn=sm, maxResults=10)["executions"]:
    print(e["name"], e["status"], e["startDate"].strftime("%Y-%m-%d %H:%M"),
          e.get("stopDate") and round((e["stopDate"] - e["startDate"]).total_seconds() / 60, 1), "min")
# Esperado: corridas SUCCEEDED; en la consola de Step Functions se ve el diagrama con cada paso en verde.
```
