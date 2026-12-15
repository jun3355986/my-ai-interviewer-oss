# Python AI 服务

FastAPI 服务，负责简历解析、面试阶段控制、流式模型调用、候选人代答、面试评估和题库检索。

使用根目录 README 的 Docker Compose 启动完整应用。单独开发请使用 Python 3.12 与 uv，执行 `uv sync --frozen` 后运行 `uv run python main.py`。健康检查为 `GET /health`。涉及模型的功能需要配置自己的服务凭据。
