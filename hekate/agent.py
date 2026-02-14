import re

from rich.console import Console
from strands import Agent
from strands.agent.conversation_manager import NullConversationManager

from . import config
from .tools import (
    get_status,
    get_metric,
    list_metrics,
    scale_vus,
    pause_test,
    resume_test,
    stop_test,
    get_trends,
    get_recent_requests,
    get_failed_requests,
    get_slow_requests,
)

console = Console()

SYSTEM_PROMPT = """/no_think
You are Hekate, a CLI assistant for monitoring k6 load tests.

RULE: You MUST call a tool for EVERY question. Data changes constantly. NEVER answer from memory, even if you just saw the answer. Always call the tool to get fresh data.

Question-to-tool mapping (follow this EXACTLY):
- "how's it going" / status → call get_status
- any metric question (latency, p95, duration, error rate, etc.) → call get_metric
- "what metrics" / "list metrics" → call list_metrics
- "trends" / "getting worse" → call get_trends
- "recent requests" / "show requests" → call get_recent_requests
- "failed requests" / "errors" → call get_failed_requests
- "slow requests" → call get_slow_requests
- "scale to N" → call scale_vus

Standard k6 metric names (use these EXACTLY with get_metric):
- http_req_duration - request latency (p95, avg, max)
- http_req_failed - error rate
- http_reqs - total requests
- vus - current virtual users
- iteration_duration - full iteration time
- data_received / data_sent - bytes transferred

For custom metrics (not listed above), call list_metrics first to find the exact name.

Metric types and how to report them:
- type=trend: Show avg, p95, max (e.g. "avg: 105ms, p95: 210ms, max: 478ms")
- type=rate: Show the rate as percentage (e.g. "rate: 1" means "100% success rate")
- type=counter: Show the count value
- type=gauge: Show current value (e.g. VUs)

Keep responses short. Show numbers. Use ✓ ⚠ ✗ for status."""

TOOLS = [
    get_status,
    get_metric,
    list_metrics,
    scale_vus,
    pause_test,
    resume_test,
    stop_test,
    get_trends,
    get_recent_requests,
    get_failed_requests,
    get_slow_requests,
]

_seen_tool_ids = set()
_output_buffer = ""


def _stream_callback(**kwargs):
    """Filter Qwen <think> tags and stream text with tool usage indicators."""
    global _seen_tool_ids, _output_buffer

    if "data" in kwargs:
        _output_buffer += kwargs["data"]

        while "<think>" in _output_buffer and "</think>" in _output_buffer:
            start = _output_buffer.find("<think>")
            end = _output_buffer.find("</think>") + len("</think>")
            if start > 0:
                print(_output_buffer[:start], end="", flush=True)
            _output_buffer = _output_buffer[end:].lstrip("\n")

        if "<think>" not in _output_buffer:
            print(_output_buffer, end="", flush=True)
            _output_buffer = ""

    elif "current_tool_use" in kwargs:
        tool = kwargs["current_tool_use"]
        tool_id = tool.get("toolUseId")
        tool_name = tool.get("name")
        if tool_id and tool_id not in _seen_tool_ids and tool_name:
            _seen_tool_ids.add(tool_id)
            console.print(f"\n  [dim]▶ {tool_name}[/dim]")


def reset_callback_state():
    global _seen_tool_ids, _output_buffer
    _seen_tool_ids = set()
    _output_buffer = ""


_THINK_RE = re.compile(r"<think>.*?</think>\s*", re.DOTALL)


def _clean_messages(messages):
    """Qwen3 compatibility: Strands sends content as arrays and preserves <think>
    tags across messages, which breaks the Qwen3 chat template. Converts content
    arrays to strings and strips think tags from history."""
    cleaned = []
    for msg in messages:
        m = dict(msg)
        content = m.get("content", "")

        if isinstance(content, list):
            texts = []
            for block in content:
                if isinstance(block, dict) and "text" in block:
                    texts.append(block["text"])
            content = "".join(texts)

        if isinstance(content, str):
            content = _THINK_RE.sub("", content)
            content = content.replace("<think>", "").replace("</think>", "").strip()

        m["content"] = content
        cleaned.append(m)

    return cleaned


def _create_model():
    if config.MODEL_BACKEND in ("mlx", "llamacpp"):
        from strands.models.llamacpp import LlamaCppModel

        class _CleanLlamaCppModel(LlamaCppModel):
            def _format_messages(self, messages, system_prompt=None):
                return _clean_messages(super()._format_messages(messages, system_prompt))

        return _CleanLlamaCppModel(
            base_url=config.MLX_HOST if config.MODEL_BACKEND == "mlx" else config.LLAMACPP_HOST,
            model_id=config.MLX_MODEL if config.MODEL_BACKEND == "mlx" else config.LLAMACPP_MODEL,
            params={"max_tokens": 4096} if config.MODEL_BACKEND == "mlx" else {},
        )
    else:
        from strands.models.ollama import OllamaModel
        return OllamaModel(
            host=config.OLLAMA_HOST,
            model_id=config.OLLAMA_MODEL,
        )


def create_agent() -> Agent:
    reset_callback_state()

    return Agent(
        model=_create_model(),
        system_prompt=SYSTEM_PROMPT,
        tools=TOOLS,
        callback_handler=_stream_callback,
        conversation_manager=NullConversationManager(),
    )
