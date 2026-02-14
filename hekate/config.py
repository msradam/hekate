import os

K6_REST_ADDR = os.getenv("K6_REST_ADDR", "http://localhost:6565")
K6_SSE_ADDR = os.getenv("K6_SSE_ADDR", "http://localhost:5665")
K6_JSON_OUTPUT = os.path.join(os.getcwd(), "k6-output.json")

MODEL_BACKEND = os.getenv("MODEL_BACKEND", "mlx")

MLX_HOST = os.getenv("MLX_HOST", "http://localhost:8080")
MLX_MODEL = os.getenv("MLX_MODEL", "mlx-community/Qwen3-8B-4bit")

LLAMACPP_HOST = os.getenv("LLAMACPP_HOST", "http://localhost:8080")
LLAMACPP_MODEL = os.getenv("LLAMACPP_MODEL", "default")

OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen3:14b")
