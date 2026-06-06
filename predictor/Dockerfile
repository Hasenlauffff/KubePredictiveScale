# predictor/Dockerfile
FROM python:3.10-slim

WORKDIR /app

RUN pip install --no-cache-dir \
    torch==2.2.0 \
    --index-url https://download.pytorch.org/whl/cpu

COPY predictor/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY model/lstm_pod_cpu.pth    /app/lstm_pod_cpu.pth
COPY model/scaler.pkl          /app/scaler.pkl
COPY model/model_config.json   /app/model_config.json
COPY predictor/predictor.py    /app/predictor.py

RUN useradd -m -u 1000 predictor
USER predictor

ENV PYTHONUNBUFFERED=1
CMD ["python", "-u", "/app/predictor.py"]
