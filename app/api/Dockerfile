FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 curl && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements-modelo.txt ./
COPY api/requirements.txt api/
RUN pip install --no-cache-dir -r api/requirements.txt
COPY comun/ comun/
COPY api/ api/
COPY actualizador/ actualizador/
COPY pruebas/ pruebas/
RUN useradd -m senal
USER senal
EXPOSE 8000
HEALTHCHECK CMD curl -fs http://localhost:8000/salud || exit 1
CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2"]
