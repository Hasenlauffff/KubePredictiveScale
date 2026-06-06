# replayer/replayer.py
import os, time, logging
import pandas as pd
import requests

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("replayer")

PUSHGATEWAY_URL = os.getenv("PUSHGATEWAY_URL", "http://192.168.180.43:30060")
NAMESPACE       = os.getenv("NAMESPACE",        "carserv")
DATA_FILE       = os.getenv("DATA_FILE",        "/app/data_host.csv")
INTERVAL_SEC    = int(os.getenv("INTERVAL_SEC", "300"))
RESAMPLE_MIN    = int(os.getenv("RESAMPLE_MIN", "5"))
LOOP            = os.getenv("LOOP", "true").lower() == "true"

def load_data() -> pd.Series:
    log.info(f"Đọc dữ liệu từ {DATA_FILE}...")
    df = pd.read_csv(DATA_FILE)
    df['timestamp'] = pd.to_datetime(df['timestamp'])
    df = df.sort_values('timestamp').reset_index(drop=True)
    df = df[(df['host_cpu_usage'] >= 0) & (df['host_cpu_usage'] <= 100)]
    series = df.set_index('timestamp')['host_cpu_usage'] \
               .resample(f'{RESAMPLE_MIN}min').mean().dropna()
    log.info(f"Tổng {len(series)} điểm | CPU [{series.min():.1f}% → {series.max():.1f}%]")
    return series

def push_cpu(cpu: float, step: int, total: int, orig_ts: str):
    payload = "\n".join([
        "# HELP testbed_cpu_usage Replayed CPU usage from dataset (%)",
        "# TYPE testbed_cpu_usage gauge",
        f"testbed_cpu_usage {cpu:.4f}",
        "",
    ])
    resp = requests.post(
        f"{PUSHGATEWAY_URL}/metrics/job/testbed/namespace/{NAMESPACE}",
        data=payload, timeout=5,
    )
    resp.raise_for_status()
    log.info(f"[{step}/{total}] {orig_ts}  CPU={cpu:.2f}%  → Pushgateway ✓")

def main():
    log.info("=" * 55)
    log.info("  TESTBED REPLAYER — khởi động")
    log.info(f"  Data     : {DATA_FILE}")
    log.info(f"  Gateway  : {PUSHGATEWAY_URL}")
    log.info(f"  Namespace: {NAMESPACE}")
    log.info(f"  Interval : {INTERVAL_SEC}s  Loop: {LOOP}")
    log.info("=" * 55)

    series = load_data()
    total  = len(series)
    run    = 0

    while True:
        run += 1
        log.info(f"=== Lần replay #{run} ===")
        for i, (ts, cpu) in enumerate(series.items()):
            t0 = time.time()
            try:
                push_cpu(cpu, i+1, total, ts.strftime('%Y-%m-%d %H:%M'))
            except Exception as e:
                log.error(f"Lỗi push: {e}")
            time.sleep(max(0, INTERVAL_SEC - (time.time() - t0)))
        log.info(f"✅ Xong lần #{run}")
        if not LOOP:
            break

if __name__ == "__main__":
    main()