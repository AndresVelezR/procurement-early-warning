# Fase 4 · Hoja de dominio: despliegue (PostgreSQL + FastAPI + Streamlit en Docker sobre EC2)

## Qué hicimos (en 5 líneas)

1. **Cuatro contenedores** orquestados con Docker Compose: `db` (PostgreSQL 16), `entrenamiento` (corre una vez),
   `api` (FastAPI) y `tablero` (Streamlit).
2. **Un servidor EC2** `senal-app` (t3.large, Amazon Linux 2023) en la cuenta Do the Thing, que al primer arranque
   instala Docker, descarga el código de `artifacts/app/`, entrena con `refined/` y levanta la API y el tablero.
3. **Carga a la base** con `COPY` (la carga masiva nativa de PostgreSQL): contratos con su riesgo, contribuciones
   SHAP, importancia de variables, métricas y vistas por entidad y departamento.
4. **El tablero solo habla con la API**, y la API es el único acceso a la base y al modelo.
5. **Probado antes en el portátil** de punta a punta con datos **sintéticos** (nunca con datos reales).

## Arquitectura

```
S3 refined/ ──► [entrenamiento] ──► /modelos (volumen) ──► [api :8000] ◄── [tablero :8501] ◄── navegador (solo tu IP)
                      │                                        │
                      └──► artifacts/modelos/ (S3)             └──► [db PostgreSQL] (sin puerto público)
```

## Por qué así (y qué se descartó)

| Decisión | Alternativa descartada | Por qué |
|---|---|---|
| Docker Compose en un EC2 | Kubernetes / ECS | Tres servicios y un usuario: Kubernetes agrega complejidad sin beneficio. Compose es reproducible y el mismo archivo corre en el portátil y en AWS. |
| PostgreSQL en contenedor | Amazon RDS | RDS es lo correcto en producción (copias automáticas, alta disponibilidad), pero cuesta más y tarda en crearse. Los datos se pueden regenerar desde S3 en minutos: perderlos no es grave. Se declara como mejora. |
| La base sin puerto publicado | Exponer 5432 | Solo la API (red interna de Docker) llega a la base. Menos superficie de ataque. |
| El tablero consume la API | El tablero lee la base directo | Un solo punto de acceso: la misma API sirve a otros sistemas de la entidad y se documenta sola en `/docs`. |
| Firewall solo con tu IP (8501, 8000) | Abierto a internet | Mínima exposición. `infra/09_permitir_mi_ip.sh` actualiza la IP si cambias de red (p. ej. en la sustentación). |
| Credenciales por rol de IAM (IMDSv2, hop limit 2) | Llaves de acceso en un `.env` | No hay llaves que robar ni rotar: la máquina recibe credenciales temporales. |
| Contraseña de la base generada en el servidor | Escribirla en el código | Nunca sale de la máquina ni entra a git. |
| Actualizaciones por SSM `send-command` | SSH con llave | Sin puerto 22 abierto, sin llaves, y queda registro en AWS. |
| Mismas versiones de librerías en entrenamiento y API | Versiones sueltas | El modelo guardado (joblib) se carga idéntico; evita fallas silenciosas. |
| Módulo `comun/caracteristicas.py` compartido | Copiar el código de variables en la API | Evita que el modelo reciba en producción algo distinto de lo que vio al entrenar. |
| Entrenar en el servidor | Entrenar en el portátil | Los datos reales no salen de AWS. |

## Cómo se usa

| Acción | Comando (desde el portátil) |
|---|---|
| Desplegar código nuevo | `./infra/08_desplegar_app.sh` |
| Desplegar y reentrenar | `./infra/08_desplegar_app.sh --entrenar` |
| Cambié de red | `./infra/09_permitir_mi_ip.sh` |
| Apagar (ahorrar) | `aws ec2 stop-instances --instance-ids <id>` (o `./infra/apagar_app.sh`; la IP es fija desde `infra/11_acceso_publico.sh`, Elastic IP) |

## 3 preguntas que te haría el jurado

1. **"¿Cómo garantizan que lo que predice la API es lo mismo que evaluaron?"** → La API transforma las variables con
   el mismo módulo del entrenamiento, y la consulta en vivo se comprobó con la prueba de paridad (100 % en 31
   variables). Desde la fase 5 el modelo en servicio es el operativo (2021–2023), validado en 2025–2026 antes de
   desplegarse; el de evaluación (2024) se conserva como evidencia en `modelo_evaluacion.joblib`.
2. **"¿Qué pasa si se cae el servidor?"** → Nada se pierde: datos y artefactos del modelo están en S3. Un
   `08_desplegar_app.sh` en una máquina nueva reconstruye todo.
3. **"¿Es seguro?"** → Base sin puerto público, firewall con una sola IP, sin llaves SSH ni de acceso, rol con
   mínimo privilegio (no puede tocar raw ni trusted), datos personales excluidos o seudonimizados desde trusted.
