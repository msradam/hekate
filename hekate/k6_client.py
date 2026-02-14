import json
import sys
import threading
import time
import requests
import sseclient

from .state import state
from .config import K6_REST_ADDR, K6_SSE_ADDR

SNAPSHOT_INTERVAL = 10


def connect():
    try:
        r = requests.get(f"{K6_REST_ADDR}/v1/status", timeout=2)
        state.control_available = r.ok
    except Exception:
        state.control_available = False

    threading.Thread(target=_sse_listener, daemon=True).start()
    threading.Thread(target=_fallback_poller, daemon=True).start()

    state.connected = True


def _sse_listener():
    """Primary data source: subscribes to k6 SSE stream for real-time metrics."""
    retry_count = 0
    max_retries = 5

    while retry_count < max_retries:
        try:
            response = requests.get(
                f"{K6_SSE_ADDR}/events",
                stream=True,
                timeout=(5, None),
            )
            response.raise_for_status()
            client = sseclient.SSEClient(response)
            state.metrics_streaming = True
            retry_count = 0

            for event in client.events():
                try:
                    data = json.loads(event.data)
                except json.JSONDecodeError:
                    continue

                if not isinstance(data, dict):
                    continue

                if event.event == "snapshot":
                    _process_snapshot(data)
                elif event.event == "metric":
                    state.current_metrics.update(data)
                elif event.event == "cumulative":
                    state.current_metrics.update(data)

        except requests.exceptions.ConnectionError:
            state.metrics_streaming = False
            retry_count += 1
            if retry_count < max_retries:
                time.sleep(2 ** retry_count)
        except Exception as e:
            print(f"SSE Error: {e}", file=sys.stderr)
            state.metrics_streaming = False
            retry_count += 1
            if retry_count < max_retries:
                time.sleep(2)


def _process_snapshot(data: dict):
    now = time.time()
    state.current_metrics.update(data)

    if now - state.last_snapshot_time >= SNAPSHOT_INTERVAL:
        state.snapshots.append({
            "timestamp": now,
            "metrics": dict(state.current_metrics),
        })
        state.last_snapshot_time = now


def _fallback_poller():
    """Polls REST API when SSE is unavailable."""
    while True:
        try:
            if not state.metrics_streaming:
                now = time.time()
                if now - state.last_snapshot_time >= SNAPSHOT_INTERVAL:
                    metrics = get_metrics_rest()
                    if metrics and "error" not in metrics:
                        state.current_metrics.update(metrics)
                        state.snapshots.append({
                            "timestamp": now,
                            "metrics": metrics,
                        })
                        state.last_snapshot_time = now
        except Exception:
            pass
        time.sleep(SNAPSHOT_INTERVAL)


def get_status() -> dict:
    try:
        r = requests.get(f"{K6_REST_ADDR}/v1/status", timeout=5)
        r.raise_for_status()
        return r.json()
    except requests.RequestException as e:
        return {"error": str(e)}


def get_metrics() -> dict:
    """Returns SSE-cached metrics, falls back to REST if cache empty."""
    if state.current_metrics:
        return dict(state.current_metrics)
    return get_metrics_rest()


def get_metrics_rest() -> dict:
    try:
        r = requests.get(f"{K6_REST_ADDR}/v1/metrics", timeout=5)
        r.raise_for_status()
        data = r.json()

        metrics = {}
        for item in data.get("data", []):
            name = item.get("id", "")
            attrs = item.get("attributes", {})
            sample = attrs.get("sample", {})
            metrics[name] = {
                "type": attrs.get("type"),
                "tainted": attrs.get("tainted"),
                **sample,
            }
        return metrics
    except requests.RequestException as e:
        return {"error": str(e)}


def patch_status(attrs: dict) -> dict:
    payload = {"data": {"attributes": attrs}}
    try:
        r = requests.patch(f"{K6_REST_ADDR}/v1/status", json=payload, timeout=5)
        r.raise_for_status()
        return r.json()
    except requests.RequestException as e:
        return {"error": str(e)}
