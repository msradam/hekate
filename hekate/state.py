from dataclasses import dataclass, field
from collections import deque
from typing import Any


@dataclass
class HekateState:
    connected: bool = False
    control_available: bool = False
    metrics_streaming: bool = False

    current_metrics: dict[str, Any] = field(default_factory=dict)

    snapshots: deque = field(default_factory=lambda: deque(maxlen=10))
    last_snapshot_time: float = 0.0

    # File offset for incremental JSON reading
    json_file_position: int = 0
    recent_requests: deque = field(default_factory=lambda: deque(maxlen=100))


state = HekateState()
