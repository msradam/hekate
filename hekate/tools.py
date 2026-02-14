from strands import tool
import json
import os

from .state import state
from .config import K6_JSON_OUTPUT
from . import k6_client


@tool
def get_status() -> dict:
    """Get the current test status.

    Returns running state, VU count, and whether paused.
    Use this to check if the test is running and how many VUs are active.

    Returns:
        running: True if test is running
        paused: True if test is paused
        vus: Current number of virtual users
        vus_max: Maximum VUs configured
    """
    result = k6_client.get_status()
    if "error" in result:
        return {"error": result["error"]}

    attrs = result.get("data", {}).get("attributes", {})
    return {
        "running": attrs.get("running", False),
        "paused": attrs.get("paused", False),
        "vus": attrs.get("vus", 0),
        "vus_max": attrs.get("vus-max", 0),
    }


@tool
def get_metric(metric_name: str) -> dict:
    """Get current values for a specific metric.

    Returns the metric's type and values. For trend metrics (timing data),
    returns avg, p95, max, min. For rate metrics (success rates), returns
    the rate as a decimal (1.0 = 100%).

    Args:
        metric_name: Exact metric name (e.g., 'http_req_duration', 'journey_payment_success')

    Returns:
        For trend metrics: {name, type, avg, med, max, min, p(90), p(95)}
        For rate metrics: {name, type, rate}  (rate=1.0 means 100%)
        For counters: {name, type, count}
    """
    metrics = k6_client.get_metrics()

    if "error" in metrics:
        return {"error": metrics["error"]}

    if not metrics:
        return {"error": "No metrics available"}

    if metric_name in metrics:
        return {"name": metric_name, **metrics[metric_name]}

    matches = [k for k in metrics.keys() if metric_name.lower() in k.lower()]
    if matches:
        return {"error": f"Metric '{metric_name}' not found", "similar": matches[:5]}

    return {"error": f"Metric '{metric_name}' not found"}


@tool
def list_metrics() -> list:
    """List all available metric names.

    Use this to discover what metrics are available in the current test.
    Common metrics include http_req_duration, http_reqs, vus, and custom
    metrics like journey_payment_time.

    Returns:
        List of metric names sorted alphabetically
    """
    metrics = k6_client.get_metrics()
    if "error" in metrics:
        return []
    return sorted(metrics.keys())


@tool
def get_trends() -> dict:
    """Check if metrics are getting better or worse over time.

    Use this when asked about trends, changes, degradation, or anything concerning.
    Compares recent snapshots to detect if latency is increasing, error rates
    are rising, or throughput is dropping.

    Returns:
        snapshot_count: Number of snapshots available
        time_span_seconds: Time between oldest and newest snapshot
        trends: Dict of metrics with significant changes (>1%)
    """
    if len(state.snapshots) < 2:
        return {"error": "Need at least 2 snapshots (taken every 10s)"}

    snapshots_list = list(state.snapshots)
    oldest = snapshots_list[0]
    newest = snapshots_list[-1]

    oldest_metrics = oldest.get("metrics", {})
    newest_metrics = newest.get("metrics", {})
    time_span = newest.get("timestamp", 0) - oldest.get("timestamp", 0)

    key_metrics = ["http_req_duration", "http_req_failed", "http_reqs", "vus"]
    for name in newest_metrics:
        if "time" in name or "duration" in name or "success" in name:
            if name not in key_metrics:
                key_metrics.append(name)

    trends = {}
    for metric_name in key_metrics:
        if metric_name in newest_metrics and metric_name in oldest_metrics:
            old_val = oldest_metrics[metric_name]
            new_val = newest_metrics[metric_name]

            if isinstance(new_val, dict) and isinstance(old_val, dict):
                metric_trends = {}
                for key in ["avg", "p(95)", "rate"]:
                    if key in new_val and key in old_val:
                        old_v, new_v = old_val[key], new_val[key]
                        if isinstance(old_v, (int, float)) and old_v != 0:
                            change = ((new_v - old_v) / old_v) * 100
                            if abs(change) >= 1:
                                metric_trends[key] = {
                                    "old": round(old_v, 2),
                                    "new": round(new_v, 2),
                                    "change_pct": round(change, 1),
                                }
                if metric_trends:
                    trends[metric_name] = metric_trends

    return {
        "snapshot_count": len(snapshots_list),
        "time_span_seconds": round(time_span),
        "trends": trends or "No significant changes",
    }


@tool
def scale_vus(target_vus: int) -> str:
    """Scale the number of virtual users.

    Changes the VU count dynamically during the test.
    Only works with externally-controlled executor.

    Args:
        target_vus: Desired number of VUs (0 to vus_max)

    Returns:
        Success or error message
    """
    if target_vus < 0:
        return "Error: VU count cannot be negative"

    result = k6_client.patch_status({"vus": target_vus})

    if "error" in result:
        if "500" in result["error"]:
            return "Cannot scale: test doesn't use externally-controlled executor"
        return f"Failed: {result['error']}"

    return f"Scaled to {target_vus} VUs"


@tool
def pause_test() -> str:
    """Pause the running test.

    Pauses all VUs. Use resume_test() to continue.
    Only works with externally-controlled executor.

    Returns:
        Success or error message
    """
    result = k6_client.patch_status({"paused": True})

    if "error" in result:
        if "500" in result["error"]:
            return "Cannot pause: test doesn't use externally-controlled executor"
        return f"Failed: {result['error']}"

    return "Test paused"


@tool
def resume_test() -> str:
    """Resume a paused test.

    Resumes all VUs that were paused.
    Only works with externally-controlled executor.

    Returns:
        Success or error message
    """
    result = k6_client.patch_status({"paused": False})

    if "error" in result:
        if "500" in result["error"]:
            return "Cannot resume: test doesn't use externally-controlled executor"
        return f"Failed: {result['error']}"

    return "Test resumed"


@tool
def stop_test() -> str:
    """Stop the test entirely.

    Ends the test run. Cannot be undone.

    Returns:
        Success or error message
    """
    result = k6_client.patch_status({"stopped": True})

    if "error" in result:
        return f"Failed: {result['error']}"

    return "Test stopped"


def _read_new_json_lines() -> list[dict]:
    """Incrementally read new lines from k6 JSON output since last file position."""
    if not os.path.exists(K6_JSON_OUTPUT):
        return []

    entries = []
    try:
        with open(K6_JSON_OUTPUT, "r") as f:
            f.seek(state.json_file_position)
            for line in f:
                line = line.strip()
                if line:
                    try:
                        entries.append(json.loads(line))
                    except json.JSONDecodeError:
                        continue
            state.json_file_position = f.tell()
    except Exception:
        pass
    return entries


def _process_http_entries(entries: list[dict]) -> None:
    for entry in entries:
        if entry.get("type") == "Point" and entry.get("metric") == "http_req_duration":
            data = entry.get("data", {})
            tags = data.get("tags", {})
            state.recent_requests.append({
                "url": tags.get("url", ""),
                "method": tags.get("method", "GET"),
                "status": tags.get("status", "0"),
                "duration_ms": data.get("value", 0),
                "operation": tags.get("operation", ""),
                "journey": tags.get("journey", ""),
            })


@tool
def get_recent_requests(count: int = 5) -> dict:
    """Get the most recent HTTP requests with a summary.

    Shows a summary of recent request performance plus individual samples.
    Requires k6 to run with: --out json=k6-output.json

    Args:
        count: Number of individual requests to show (default 5)

    Returns:
        Summary stats and a sample of recent requests
    """
    _process_http_entries(_read_new_json_lines())

    if not state.recent_requests:
        return {"error": "No data. Run k6 with: --out json=k6-output.json"}

    recent = list(state.recent_requests)
    durations = [r["duration_ms"] for r in recent]
    statuses = [str(r["status"]) for r in recent]
    errors = sum(1 for s in statuses if not s.startswith("2") and s != "0")

    sample = [
        {
            "status": r["status"],
            "duration_ms": round(r["duration_ms"], 1),
            "operation": r["operation"],
        }
        for r in recent[-count:]
    ]

    return {
        "total": len(recent),
        "avg_ms": round(sum(durations) / len(durations), 1),
        "max_ms": round(max(durations), 1),
        "min_ms": round(min(durations), 1),
        "errors": errors,
        "sample": sample,
    }


@tool
def get_failed_requests(count: int = 20) -> list:
    """Get recent failed HTTP requests (non-2xx status).

    Shows requests that returned error status codes.
    Requires k6 to run with: --out json=k6-output.json

    Args:
        count: Maximum number of failed requests to return

    Returns:
        List of failed requests or message if none found
    """
    _process_http_entries(_read_new_json_lines())

    if not state.recent_requests:
        return {"error": "No data. Run k6 with: --out json=k6-output.json"}

    failed = [
        r for r in state.recent_requests
        if not str(r["status"]).startswith("2") and r["status"] != "0"
    ]

    if not failed:
        return {"message": "No failed requests", "checked": len(state.recent_requests)}

    return [
        {
            "url": r["url"],
            "status": r["status"],
            "duration_ms": round(r["duration_ms"], 1),
            "operation": r["operation"],
        }
        for r in list(failed)[-count:]
    ]


@tool
def get_slow_requests(threshold_ms: float = 500, count: int = 20) -> list:
    """Get HTTP requests slower than threshold.

    Finds requests exceeding the specified duration.
    Requires k6 to run with: --out json=k6-output.json

    Args:
        threshold_ms: Duration threshold in milliseconds (default 500)
        count: Maximum number of slow requests to return

    Returns:
        List of slow requests sorted by duration (slowest first)
    """
    _process_http_entries(_read_new_json_lines())

    if not state.recent_requests:
        return {"error": "No data. Run k6 with: --out json=k6-output.json"}

    slow = [r for r in state.recent_requests if r["duration_ms"] > threshold_ms]

    if not slow:
        return {"message": f"No requests over {threshold_ms}ms", "checked": len(state.recent_requests)}

    slow_sorted = sorted(slow, key=lambda x: x["duration_ms"], reverse=True)[:count]

    return [
        {
            "url": r["url"],
            "status": r["status"],
            "duration_ms": round(r["duration_ms"], 1),
            "operation": r["operation"],
            "journey": r["journey"],
        }
        for r in slow_sorted
    ]
