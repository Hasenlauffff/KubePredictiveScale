X# predictor/predictor.py
import json, pickle, time, logging, math, os
import numpy as np
import pandas as pd
import torch
import torch.nn as nn
import requests
from datetime import datetime, timezone

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger(__name__)

PROMETHEUS_URL   = os.getenv("PROMETHEUS_URL",   "http://192.168.180.43:30090")
PUSHGATEWAY_URL  = os.getenv("PUSHGATEWAY_URL",  "http://192.168.180.43:30060")
MODEL_PATH       = "/app/lstm_pod_cpu.pth"
SCALER_PATH      = "/app/scaler.pkl"
CONFIG_PATH      = "/app/model_config.json"
NAMESPACE        = os.getenv("NAMESPACE",         "carserv")
TARGET_DEPLOYMENT= os.getenv("TARGET_DEPLOYMENT", "carserv-deploy")
CPU_PER_POD      = float(os.getenv("CPU_PER_POD", "20"))
BUFFER           = float(os.getenv("BUFFER",       "1.2"))
MIN_PODS         = int(os.getenv("MIN_PODS",       "1"))
MAX_PODS         = int(os.getenv("MAX_PODS",       "10"))
INTERVAL_SEC     = int(os.getenv("INTERVAL_SEC",   "300"))
TESTBED_MODE     = os.getenv("TESTBED_MODE", "false").lower() == "true"

# Tự động chọn query dựa theo mode
PROMETHEUS_QUERY = (
    f'testbed_cpu_usage{{job="testbed",namespace="{NAMESPACE}"}}'
    if TESTBED_MODE else
    f'avg(rate(container_cpu_usage_seconds_total{{namespace="{NAMESPACE}",'
    f'container!="",container!="POD"}}[5m])) * 100'
)

POD_COUNT_QUERIES = [
    (f'count(kube_pod_status_phase{{namespace="{NAMESPACE}",phase="Running"}})', "kube_pod_status_phase"),
    (f'count(kube_pod_info{{namespace="{NAMESPACE}"}})', "kube_pod_info"),
    (f'count(count by(pod)(container_cpu_usage_seconds_total{{namespace="{NAMESPACE}"}}))' , "cpu-metric"),
]

class LSTMModel(nn.Module):
    def __init__(self, input_size, hidden_size, num_layers, output_size=1, dropout=0.2):
        super().__init__()
        self.lstm = nn.LSTM(input_size, hidden_size, num_layers,
                            batch_first=True,
                            dropout=dropout if num_layers > 1 else 0.0)
        self.fc = nn.Linear(hidden_size, output_size)

    def forward(self, x):
        h0 = torch.zeros(self.lstm.num_layers, x.size(0), self.lstm.hidden_size)
        c0 = torch.zeros_like(h0)
        out, _ = self.lstm(x, (h0, c0))
        return self.fc(out[:, -1, :])

def load_artifacts():
    with open(CONFIG_PATH) as f: config = json.load(f)
    with open(SCALER_PATH, "rb") as f: scaler = pickle.load(f)
    model = LSTMModel(config["input_size"], config["hidden_size"],
                      config["num_layers"], dropout=config["dropout"])
    state = torch.load(MODEL_PATH, map_location="cpu", weights_only=True)
    model.load_state_dict(state)
    model.eval()
    log.info(f"Model loaded | look_back={config['look_back']} bước "
             f"({config['look_back']*config['resample_min']} phút)")
    return model, scaler, config

def fetch_cpu_history(look_back, resample_min):
    end   = int(datetime.now(timezone.utc).timestamp())
    start = end - look_back * resample_min * 60
    resp  = requests.get(f"{PROMETHEUS_URL}/api/v1/query_range",
                         params={"query": PROMETHEUS_QUERY, "start": start,
                                 "end": end, "step": f"{resample_min}m"}, timeout=10)
    resp.raise_for_status()
    results = resp.json()["data"]["result"]
    if not results:
        raise ValueError(f"Không có data! Query: {PROMETHEUS_QUERY}")
    values = results[0]["values"]
    series = pd.Series([float(v[1]) for v in values],
                       index=pd.to_datetime([v[0] for v in values], unit="s"))
    return series.rolling(3, center=True, min_periods=1).mean().ffill().bfill()

def fetch_current_pods():
    for query, source in POD_COUNT_QUERIES:
        try:
            resp = requests.get(f"{PROMETHEUS_URL}/api/v1/query",
                                params={"query": query}, timeout=8)
            results = resp.json().get("data", {}).get("result", [])
            if results:
                count = int(float(results[0]["value"][1]))
                log.info(f"Pod hiện tại: {count} (source={source})")
                return count
        except: pass
    return 0

def build_tensor(series, scaler, look_back):
    df = pd.DataFrame({"cpu": series.values}, index=series.index)
    df["minute"]      = df.index.minute
    df["hour"]        = df.index.hour
    df["day_of_week"] = df.index.weekday
    if len(df) < look_back:
        pad = pd.DataFrame([df.iloc[0].values]*(look_back-len(df)), columns=df.columns)
        df  = pd.concat([pad, df], ignore_index=True)
    scaled = scaler.transform(df.values[-look_back:])
    return torch.tensor(scaled, dtype=torch.float32).unsqueeze(0)

def predict_cpu(model, tensor, scaler):
    with torch.no_grad():
        out = model(tensor).squeeze().item()
    buf = np.zeros((1, scaler.n_features_in_))
    buf[0, 0] = out
    return float(np.clip(scaler.inverse_transform(buf)[0, 0], 0, 100))

def calc_n_pods(cpu):
    return max(MIN_PODS, min(MAX_PODS, math.ceil(cpu * BUFFER / CPU_PER_POD)))

def push_to_gateway(predicted_cpu, n_pods, current_pods):
    payload = "\n".join([
        "# HELP predicted_pod_cpu Predicted avg CPU per pod (%)",
        "# TYPE predicted_pod_cpu gauge",
        f"predicted_pod_cpu {predicted_cpu:.4f}",
        "# HELP predicted_n_pods Recommended number of pods",
        "# TYPE predicted_n_pods gauge",
        f"predicted_n_pods {n_pods}",
        "# HELP current_n_pods Current running pods",
        "# TYPE current_n_pods gauge",
        f"current_n_pods {current_pods}",
        "",
    ])
    resp = requests.post(
        f"{PUSHGATEWAY_URL}/metrics/job/predictor/namespace/{NAMESPACE}",
        data=payload, timeout=5)
    resp.raise_for_status()

def main():
    log.info("=" * 55)
    log.info("  LSTM Pod Predictor — khởi động")
    log.info(f"  Namespace    : {NAMESPACE}")
    log.info(f"  Deployment   : {TARGET_DEPLOYMENT}")
    log.info(f"  Prometheus   : {PROMETHEUS_URL}")
    log.info(f"  Pushgateway  : {PUSHGATEWAY_URL}")
    log.info(f"  CPU_PER_POD  : {CPU_PER_POD}%")
    log.info(f"  BUFFER       : {BUFFER}")
    log.info(f"  MIN/MAX Pods : {MIN_PODS}/{MAX_PODS}")
    log.info(f"  Interval     : {INTERVAL_SEC}s")
    log.info(f"  TESTBED_MODE : {TESTBED_MODE}")
    log.info(f"  Query        : {PROMETHEUS_QUERY}")
    log.info("=" * 55)

    model, scaler, config = load_artifacts()
    look_back    = config["look_back"]
    resample_min = config["resample_min"]

    cycle = 0
    while True:
        cycle += 1
        t_start = time.time()
        log.info(f"── Chu kỳ #{cycle} ──────────────────────")
        try:
            series       = fetch_cpu_history(look_back, resample_min)
            current_pods = fetch_current_pods()
            log.info(f"CPU lịch sử: avg={series.mean():.2f}%  "
                     f"max={series.max():.2f}%  ({len(series)} điểm)")
            tensor        = build_tensor(series, scaler, look_back)
            predicted_cpu = predict_cpu(model, tensor, scaler)
            n_pods        = calc_n_pods(predicted_cpu)
            push_to_gateway(predicted_cpu, n_pods, current_pods)
            delta  = n_pods - current_pods if current_pods > 0 else 0
            action = (f"SCALE UP +{delta}"   if delta > 0 else
                      f"SCALE DOWN {delta}"  if delta < 0 else "GIỮ NGUYÊN")
            log.info(f"→ {action} | cpu_pred={predicted_cpu:.2f}%  "
                     f"n_pods={n_pods}  current={current_pods}  "
                     f"({time.time()-t_start:.2f}s)")
        except Exception as e:
            log.error(f"Lỗi chu kỳ #{cycle}: {e}", exc_info=True)
        time.sleep(max(0, INTERVAL_SEC - (time.time() - t_start)))

if __name__ == "__main__":
    main()