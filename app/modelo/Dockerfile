FROM python:3.12-slim
# libgomp1: LightGBM entrena en paralelo con OpenMP.
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements-modelo.txt ./
COPY modelo/requirements.txt modelo/
RUN pip install --no-cache-dir -r modelo/requirements.txt
COPY comun/ comun/
COPY modelo/ modelo/
RUN useradd -m senal && mkdir /modelos && chown senal /modelos
USER senal
CMD ["sh", "-c", "python modelo/entrenar.py && python modelo/cargar_db.py"]
