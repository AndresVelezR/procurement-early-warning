# Señal Temprana: Early Warning for Public Contract Overruns

Señal Temprana estimates, **using only what is known on the day a contract is signed**, the probability that a Colombian public contract (SECOP II) will end up with a **value increase** or a **deadline extension**. It also tracks every day which contracts have already deviated, so audit teams can decide where to look first.

The scope covers works, supervision, consulting, supply and purchase contracts signed since 2021: 250,913 contracts at the November 16, 2026 cutoff, plus the new ones that arrive every day.

![Model figures](docs/figuras/precision_vs_k.png)

## Highlights

- **Zone-based AWS data lake with a Lambda architecture.** Raw → trusted → refined on S3, processed with Spark on EMR Serverless, orchestrated with Step Functions and queryable from Athena through the Glue Data Catalog.
- **Leakage-free modeling.** Only features known at signing, temporal splits (train 2021–2022, tune 2023, a single test in 2024), censoring by the agreed end date, calibrated probabilities and comparison against rule-based and random baselines. Logistic regression, random forest and LightGBM are compared; SHAP explains each score.
- **Live operation.** Twice a day an updater pulls new contracts from datos.gov.co, scores them and reconciles which ones already had an increase or extension. Any contract can be scored on demand by ID, with the same feature code as training (training/serving parity is tested).
- **Decision-oriented dashboard.** Streamlit over FastAPI and PostgreSQL. An auditor view covers prioritization by capacity, regions and entities, the contract file with per-feature contributions and a what-if simulator, risk conditions and list reliability. A separate technical view shows the evaluation.
- **Privacy by design.** No personal data in the trusted zone, and supplier IDs are pseudonymized with a secret salt.

## Architecture

```
datos.gov.co (SODA API)
   │  ephemeral EC2 ingestion · monthly counts → _SUCCESS
   ▼
S3 raw/       compressed CSV, immutable copy per cutoff date (23M rows)
   │  Step Functions: verified raw → EMR Serverless trusted → refined → Glue catalog → [retrain]
   ▼
S3 trusted/   typed Parquet by year, no personal data, pseudonymized suppliers
S3 refined/   one row per contract: label, signing-time features, point-in-time history
   │                                   └─► Glue Data Catalog ─► Athena
   ▼  EC2 · Docker Compose
[training] ─► PostgreSQL ─► FastAPI ─► Streamlit (HTTPS)
```

There are two models and one method: the evaluation model (trained on 2021–2022, tested once on 2024) is the evidence, and the operational model (trained on 2021–2023, calibrated on 2024, validated on 2025–2026) is the one that scores. Full rationale, alternatives and scalability evidence are in [docs/arquitectura.md](docs/arquitectura.md).

## Run it locally with synthetic data

No AWS account is needed:

```bash
cd app && cp .env.example .env
docker compose --profile entrenamiento run --rm -v "$PWD/pruebas:/app/pruebas:ro" -e SUBIR_S3=0 \
  -e RUTA_REFINED=/tmp/sint entrenamiento \
  sh -c "python pruebas/generar_sinteticos.py /tmp/sint && python modelo/entrenar.py && python modelo/cargar_db.py"
docker compose up -d api tablero      # dashboard on http://localhost:8501
```

## Deploying on AWS

Export `AWS_ACCOUNT_ID` first; the scripts refuse to run against any other account. The `infra/` scripts are numbered in the order they run: data lake, permissions, ingestion, EMR Serverless, pseudonymization salt, Spark jobs, application server, public HTTPS access, Glue/Athena catalog, orchestration and model versioning. Day-to-day operation takes one command each:

```bash
./infra/abrir_app.sh      # start the server, allow your IP, open dashboard and API
./infra/probar_app.sh     # smoke tests
./infra/apagar_app.sh     # stop the server to save credits
```

## Repository layout

| Folder | Contents |
|---|---|
| `infra/` | Numbered provisioning and operation scripts; `orquestacion/` holds the Step Functions definition |
| `ingesta/` | Month-partitioned download with `:id` pagination and count verification |
| `spark/` | Profiling, trusted zone, refined zone and EDA |
| `app/comun/` | Single feature definition shared by training and the API |
| `app/modelo/` | Training, evaluation, calibration, SHAP and loading into PostgreSQL |
| `app/api/`, `app/tablero/` | FastAPI and Streamlit |
| `app/actualizador/` | Twice-daily update from datos.gov.co |
| `app/pruebas/` | Synthetic data and the online-vs-Spark parity test |
| `docs/` | Problem statement, architecture, EDA, profiling reports and a decision log per phase |

## Key decisions

Each phase has a decision log in `docs/` (`faseN_hoja_de_dominio.md`) with alternatives and evidence. Among them:

- Contracts are linked to their procurement process through `noticeUID`.
- An awarded value of 0 in SECOP II means "no formal award" (direct and special-regime contracting), not a $0 contract, so the signing value falls back to the base price.
- When a process is split into several contracts (lots), its total is not the contract's value.

> The documentation, dashboard and code identifiers are in Spanish, because the users are Colombian audit teams.

## Tech stack

Python · PySpark · AWS (S3, EMR Serverless, Step Functions, Glue, Athena, EC2) · LightGBM · scikit-learn · SHAP · PostgreSQL · FastAPI · Streamlit · Docker
