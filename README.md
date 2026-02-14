# Hekate

Conversational CLI for monitoring k6 load tests using natural language.

```
  _   _      _         _
 | | | | ___| | ____ _| |_ ___
 | |_| |/ _ \ |/ / _` | __/ _ \
 |  _  |  __/   < (_| | ||  __/
 |_| |_|\___|_|\_\__,_|\__\___|
```

## What it does

Ask questions about your running k6 test in plain English:

```
hekate> how's it going?
Running ✓ VUs: 50/100

hekate> what's the p95 latency?
http_req_duration: avg=34ms, p95=41ms, max=89ms ✓

hekate> show me failed requests
No failed requests ✓

hekate> scale to 75
Scaled to 75 VUs ✓
```

## Quick Start

1. Install Hekate:
```bash
pip install -e .
```

2. Start k6 with dashboard enabled:
```bash
K6_WEB_DASHBOARD=true k6 run --out json=k6-output.json demo.js
```

3. In another terminal, start Hekate:
```bash
hekate
```

4. Ask questions!

## Requirements

- Python 3.10+
- k6 (with `K6_WEB_DASHBOARD=true`)
- Local LLM server (MLX, llama.cpp, or Ollama)

### LLM setup (choose one)

**MLX (Apple Silicon - recommended):**
```bash
pip install mlx-lm
mlx_lm.server --model mlx-community/Qwen3-8B-4bit
```

**Ollama:**
```bash
ollama pull qwen3:14b
```

**llama.cpp:**
```bash
llama-server -m model.gguf --port 8080
```

## How it works

Hekate connects to k6's dashboard endpoints:
- **SSE stream** (port 5665): Real-time metrics
- **REST API** (port 6565): Status and control

For request-level data, it also tails the JSON output file.

## Available tools

| Tool | Description |
|------|-------------|
| `get_status` | VUs, running state, paused |
| `get_metric` | Query specific metric values |
| `list_metrics` | Show all available metrics |
| `scale_vus` | Change VU count |
| `pause_test` / `resume_test` | Pause/resume |
| `stop_test` | End the test |
| `get_trends` | Analyze metric changes over time |
| `get_recent_requests` | Individual request data |
| `get_failed_requests` | Find failures |
| `get_slow_requests` | Find slow requests |

## Configuration

Copy `.env.example` to `.env` and modify as needed:

```bash
cp .env.example .env
```

Key settings:
```bash
MODEL_BACKEND=mlx    # mlx, llamacpp, or ollama
MLX_HOST=http://localhost:8080
OLLAMA_MODEL=qwen3:14b
```

## Built with

- [Strands Agents SDK](https://github.com/strands-agents/sdk-python) - Agent framework
- [k6](https://k6.io/) - Load testing tool
