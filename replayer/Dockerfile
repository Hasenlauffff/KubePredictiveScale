# replayer/Dockerfile
FROM python:3.10-slim

WORKDIR /app

COPY replayer_requirements.txt .
RUN pip install --no-cache-dir -r replayer_requirements.txt

COPY data_host.csv  /app/data_host.csv
COPY replayer.py    /app/replayer.py

RUN useradd -m -u 1000 replayer
USER replayer

ENV PYTHONUNBUFFERED=1 \
    PUSHGATEWAY_URL="http://192.168.180.43:30060" \
    NAMESPACE="carserv" \
    DATA_FILE="/app/data_host.csv" \
    INTERVAL_SEC="300" \
    RESAMPLE_MIN="5" \
    LOOP="true"

CMD ["python", "-u", "/app/replayer.py"]
