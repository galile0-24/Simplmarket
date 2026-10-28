# Une seule image pour l'API et le worker : seule la commande change.
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app

RUN useradd --create-home --uid 1000 app
USER app

# 8000 : API ; 9100 : métriques du worker
EXPOSE 8000 9100

# API par défaut. Pour le worker : arq app.worker.WorkerSettings
CMD ["uvicorn", "app.api:app", "--host", "0.0.0.0", "--port", "8000"]
