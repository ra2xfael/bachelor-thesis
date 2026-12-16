import sys

import requests
import os
import json

# Config
JAEGER_URL = "http://localhost:8080/jaeger/ui/api/traces"
SERVICE_NAME = "frontend-proxy"
OUTPUT_DIR = "jaeger_traces"
NUM_TRACES = 2000
MAX_TIME = "30m"

def main():
    start = 0
    end = 0
    if len(sys.argv) >= 2:
        OUTPUT_DIR = sys.argv[1]
    if len(sys.argv) >= 4:
        MAX_TIME = "custom"
        start = sys.argv[2]
        end = sys.argv[3]

    print(f"Retrieving traces as old as {MAX_TIME} and store in {OUTPUT_DIR}")

    os.makedirs(OUTPUT_DIR, exist_ok=True)

    params = {
        "service": SERVICE_NAME,
        "limit": NUM_TRACES,
        "lookback": MAX_TIME,
    }
    if start != end:
        params = params | {
            "start": start,
            "end": end
        }

    response = requests.get(JAEGER_URL, params=params)
    response.raise_for_status()

    print(f"GETTING: {params}")

    traces = response.json().get("data", [])

    print(f"Found {len(traces)} traces")

    # Save each trace
    for trace in traces:
        trace_id = trace["traceID"]
        trace_data = requests.get(f"{JAEGER_URL}/{trace_id}").json()
        with open(os.path.join(OUTPUT_DIR, f"{trace_id}.json"), "w") as f:
            json.dump(trace_data, f, indent=2)
        print(f"Saved trace {trace_id}")

if __name__ == "__main__":
    main()
