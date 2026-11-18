FROM python:3.12-slim
WORKDIR /app
COPY tablero/requirements.txt tablero/
RUN pip install --no-cache-dir -r tablero/requirements.txt
COPY tablero/ tablero/
RUN useradd -m senal
USER senal
EXPOSE 8501
CMD ["streamlit", "run", "tablero/app.py", "--server.port=8501", "--server.address=0.0.0.0", "--browser.gatherUsageStats=false", \
     "--theme.base=light", "--theme.primaryColor=#2a78d6", "--client.toolbarMode=minimal"]
