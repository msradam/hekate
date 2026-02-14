#!/usr/bin/env python3
"""
Hekate Benchmark Suite

Runs practical queries against a live k6 test and scores responses.
Uses demo.js (QuickPizza) as the test workload.

Usage:
    python tests/benchmark.py              # Start k6 + run benchmark
    python tests/benchmark.py --skip-k6    # Use already-running k6
"""

import subprocess
import sys
import time
import json
import signal
import os
from dataclasses import dataclass, field

from hekate import config
from hekate.agent import create_agent, reset_callback_state
from hekate.k6_client import connect
from hekate.state import state


# =============================================================================
# BENCHMARK QUERIES - practical questions a user would actually ask
# =============================================================================

QUERIES = [
    # Status
    {
        "category": "Status",
        "query": "How's the test going?",
        "expected_tools": ["get_status"],
        "expected_keywords": ["VU", "running"],
    },

    # Metrics
    {
        "category": "Metrics",
        "query": "What's the current http_req_duration?",
        "expected_tools": ["get_metric"],
        "expected_keywords": ["avg", "p(95)"],
    },
    {
        "category": "Metrics",
        "query": "What's the p95 latency?",
        "expected_tools": ["get_metric"],
        "expected_keywords": ["p(95)", "ms"],
    },
    {
        "category": "Metrics",
        "query": "What's the error rate?",
        "expected_tools": ["get_metric"],
        "expected_keywords": ["http_req_failed", "rate"],
    },
    {
        "category": "Metrics",
        "query": "How's the pizza request time?",
        "expected_tools": ["get_metric"],
        "expected_keywords": ["pizza_request_time", "avg"],
    },
    {
        "category": "Metrics",
        "query": "What's the pizza success rate?",
        "expected_tools": ["get_metric"],
        "expected_keywords": ["pizza_success_rate", "rate"],
    },

    # Discovery
    {
        "category": "Discovery",
        "query": "What metrics are available?",
        "expected_tools": ["list_metrics"],
        "expected_keywords": ["http_req", "pizza"],
    },

    # Requests
    {
        "category": "Requests",
        "query": "Show me the most recent requests",
        "expected_tools": ["get_recent_requests"],
        "expected_keywords": ["200", "avg"],
    },
    {
        "category": "Requests",
        "query": "Are there any failed requests?",
        "expected_tools": ["get_failed_requests"],
        "expected_keywords": ["fail", "no"],
    },
    {
        "category": "Requests",
        "query": "Any requests slower than 200ms?",
        "expected_tools": ["get_slow_requests"],
        "expected_keywords": ["200", "ms"],
    },

    # Control
    {
        "category": "Control",
        "query": "Scale to 20 VUs",
        "expected_tools": ["scale_vus"],
        "expected_keywords": ["20", "VU"],
    },

    # Trends
    {
        "category": "Trends",
        "query": "Any concerning trends?",
        "expected_tools": ["get_trends"],
        "expected_keywords": ["snapshot", "change"],
    },
]


# =============================================================================
# SCORING
# =============================================================================

@dataclass
class QueryResult:
    query: str
    category: str
    response: str
    tools_used: list
    duration_ms: float
    expected_tools: list
    expected_keywords: list
    tool_score: float = 0.0
    keyword_score: float = 0.0
    score: float = 0.0


@dataclass
class Results:
    total: int = 0
    passed: int = 0
    failed: int = 0
    avg_ms: float = 0.0
    score: float = 0.0
    by_category: dict = field(default_factory=dict)
    queries: list = field(default_factory=list)


# =============================================================================
# BENCHMARK RUNNER
# =============================================================================

class Benchmark:
    def __init__(self):
        self.agent = None
        self.k6_process = None

    def start_k6(self) -> bool:
        """Start k6 with demo.js."""
        print("Starting k6...")
        project_root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
        demo_js = os.path.join(project_root, "demo.js")
        json_out = os.path.join(project_root, "k6-output.json")

        if os.path.exists(json_out):
            os.remove(json_out)

        env = os.environ.copy()
        env["K6_WEB_DASHBOARD"] = "true"

        try:
            self.k6_process = subprocess.Popen(
                ["k6", "run", "--out", f"json={json_out}", demo_js],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env=env,
            )
            time.sleep(5)

            if self.k6_process.poll() is not None:
                print("  k6 failed to start")
                return False

            print(f"  k6 started (PID: {self.k6_process.pid})")
            return True

        except FileNotFoundError:
            print("  k6 not found. Install k6 first.")
            return False

    def stop_k6(self):
        """Stop k6."""
        if self.k6_process:
            self.k6_process.terminate()
            try:
                self.k6_process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.k6_process.kill()

    def setup_agent(self) -> bool:
        """Connect to k6 and create agent."""
        print("Connecting to k6...")
        connect()
        time.sleep(2)

        rest = "✓" if state.control_available else "✗"
        sse = "✓" if state.metrics_streaming else "✗"
        print(f"  REST: {rest}  SSE: {sse}  Metrics: {len(state.current_metrics)}")

        print("Loading model...")
        try:
            self.agent = create_agent()
            reset_callback_state()
            self.agent("Say 'ready' in one word.")
            self.agent.messages.clear()  # Clean slate for benchmark
            print("  Model ready")
            return True
        except Exception as e:
            print(f"  Failed: {e}")
            return False

    def run_query(self, q: dict) -> QueryResult:
        """Run one query and score it."""
        tools_used = []
        original_cb = self.agent.callback_handler

        def tracking_cb(**kwargs):
            if "current_tool_use" in kwargs:
                name = kwargs["current_tool_use"].get("name")
                if name and name not in tools_used:
                    tools_used.append(name)
            if original_cb:
                original_cb(**kwargs)

        self.agent.callback_handler = tracking_cb

        start = time.time()
        response = ""
        try:
            reset_callback_state()
            result = self.agent(q["query"])
            response = str(getattr(result, "message", result))
        except Exception as e:
            response = f"ERROR: {e}"

        ms = (time.time() - start) * 1000
        self.agent.callback_handler = original_cb

        # Score
        tool_score = 0.0
        if q["expected_tools"]:
            hits = sum(1 for t in q["expected_tools"] if t in tools_used)
            tool_score = hits / len(q["expected_tools"])
        else:
            tool_score = 1.0

        kw_score = 0.0
        if q["expected_keywords"]:
            resp_lower = response.lower()
            hits = sum(1 for k in q["expected_keywords"] if k.lower() in resp_lower)
            kw_score = hits / len(q["expected_keywords"])
        else:
            kw_score = 1.0

        score = (tool_score * 0.5) + (kw_score * 0.5)

        return QueryResult(
            query=q["query"],
            category=q["category"],
            response=response,
            tools_used=tools_used,
            duration_ms=ms,
            expected_tools=q["expected_tools"],
            expected_keywords=q["expected_keywords"],
            tool_score=tool_score,
            keyword_score=kw_score,
            score=score,
        )

    def run(self, queries=None) -> Results:
        """Run all queries."""
        queries = queries or QUERIES
        results = Results(total=len(queries))

        print(f"\n{'='*60}")
        print(f"BENCHMARK - {len(queries)} queries")
        print(f"{'='*60}\n")

        total_ms = 0.0
        for i, q in enumerate(queries, 1):
            print(f"[{i}/{len(queries)}] {q['query']}")

            r = self.run_query(q)
            results.queries.append(r)

            if "ERROR" in r.response:
                results.failed += 1
                print(f"  FAIL")
            else:
                results.passed += 1
                print(f"  {r.score:.0%} | {r.duration_ms:.0f}ms | tools: {r.tools_used}")

            total_ms += r.duration_ms
            time.sleep(0.5)

        # Aggregate
        passed = [r for r in results.queries if "ERROR" not in r.response]
        if passed:
            results.avg_ms = total_ms / len(queries)
            results.score = sum(r.score for r in passed) / len(passed)

            cats = set(r.category for r in passed)
            for cat in cats:
                cat_results = [r for r in passed if r.category == cat]
                results.by_category[cat] = sum(r.score for r in cat_results) / len(cat_results)

        return results

    def print_results(self, results: Results):
        """Print summary."""
        print(f"\n{'='*60}")
        print("RESULTS")
        print(f"{'='*60}")
        print(f"Passed:  {results.passed}/{results.total}")
        print(f"Score:   {results.score:.0%}")
        print(f"Avg:     {results.avg_ms:.0f}ms")

        if results.by_category:
            print(f"\nBy category:")
            for cat, score in sorted(results.by_category.items()):
                print(f"  {cat:12} {score:.0%}")

        print(f"{'='*60}\n")

    def save_results(self, results: Results, path: str = "benchmark-results.json"):
        """Save to JSON."""
        data = {
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
            "model": config.MODEL_BACKEND,
            "score": results.score,
            "passed": results.passed,
            "total": results.total,
            "avg_ms": results.avg_ms,
            "by_category": results.by_category,
            "queries": [
                {
                    "query": r.query,
                    "category": r.category,
                    "tools": r.tools_used,
                    "score": r.score,
                    "ms": r.duration_ms,
                    "response": r.response[:500],
                }
                for r in results.queries
            ],
        }

        with open(path, "w") as f:
            json.dump(data, f, indent=2)
        print(f"Saved to {path}")


# =============================================================================
# MAIN
# =============================================================================

def main():
    import argparse

    parser = argparse.ArgumentParser(description="Hekate Benchmark")
    parser.add_argument("--skip-k6", action="store_true", help="Use already-running k6")
    args = parser.parse_args()

    b = Benchmark()

    def cleanup(sig=None, frame=None):
        b.stop_k6()
        sys.exit(0)

    signal.signal(signal.SIGINT, cleanup)
    signal.signal(signal.SIGTERM, cleanup)

    try:
        if not args.skip_k6:
            if not b.start_k6():
                sys.exit(1)

        # Wait for snapshots
        print("Collecting snapshots (25s)...")
        time.sleep(25)

        if not b.setup_agent():
            sys.exit(1)

        results = b.run()
        b.print_results(results)
        b.save_results(results)

    finally:
        b.stop_k6()


if __name__ == "__main__":
    main()
