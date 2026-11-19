FROM python:3.12-slim
WORKDIR /app
COPY tablero/requirements.txt tablero/
RUN pip install --no-cache-dir -r tablero/requirements.txt
COPY tablero/ tablero/
RUN useradd -m senal
USER senal
# Se corre desde tablero/ para que Streamlit lea el tema institucional de tablero/.streamlit/config.toml.
WORKDIR /app/tablero
EXPOSE 8501
CMD ["streamlit", "run", "app.py", "--server.port=8501", "--server.address=0.0.0.0"]
