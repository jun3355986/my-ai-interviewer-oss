"""Phoenix (Arize) OTLP trace 上报。

把面试主流程的 LangChain / LangGraph 调用链通过 OpenInference 语义约定导出到
本地 Phoenix UI，与 services.observability 的自建落库（AI_OBSERVABILITY_*）相互
独立、互不依赖：一个负责 span 级过程观测，一个负责业务聚合指标。

启用方式（默认关闭，不影响现有部署行为）：
    PHOENIX_TRACING_ENABLED=true
    PHOENIX_COLLECTOR_ENDPOINT=http://127.0.0.1:6006   # 容器内用 host.docker.internal
    PHOENIX_PROJECT_NAME=ai-interviewer-interview-flow

Phoenix 本身由 tests/scripts/start-phoenix-local.sh 在宿主机启动。
"""
from __future__ import annotations

import logging
import os
import threading

logger = logging.getLogger(__name__)

_instrument_lock = threading.Lock()
_instrumented = False


def is_phoenix_tracing_enabled() -> bool:
    return os.getenv("PHOENIX_TRACING_ENABLED", "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def setup_phoenix_tracing() -> bool:
    """注册全局 TracerProvider 并挂载 LangChain instrumentation。

    进程内幂等；任何失败只记日志并返回 False，不阻断服务启动。
    """
    global _instrumented

    if not is_phoenix_tracing_enabled():
        return False

    with _instrument_lock:
        if _instrumented:
            return True

        try:
            from openinference.instrumentation.langchain import LangChainInstrumentor
            from phoenix.otel import register

            endpoint = (
                os.getenv("PHOENIX_COLLECTOR_ENDPOINT", "http://127.0.0.1:6006").strip()
                or "http://127.0.0.1:6006"
            )
            # phoenix.otel 对显式 endpoint 不自动补 OTLP 路径，缺失会把 span
            # POST 到根路径并被 Phoenix 以 405 拒绝，必须传完整 /v1/traces。
            if not endpoint.endswith("/v1/traces"):
                endpoint = endpoint.rstrip("/") + "/v1/traces"
            project_name = (
                os.getenv("PHOENIX_PROJECT_NAME", "ai-interviewer-interview-flow").strip()
                or "ai-interviewer-interview-flow"
            )

            # 显式传 endpoint/project 而不依赖 .env.phoenix 发现：服务进程可能在
            # 没有该文件的容器里运行。protocol 固定 http/protobuf，OTLP 走 6006，
            # 不依赖 gRPC 4317 端口。
            tracer_provider = register(
                endpoint=endpoint,
                project_name=project_name,
                protocol="http/protobuf",
                auto_instrument=False,
            )
            LangChainInstrumentor(tracer_provider=tracer_provider).instrument()
            _instrumented = True
            logger.info(
                "Phoenix tracing enabled: project=%s endpoint=%s",
                project_name,
                endpoint,
            )
            return True
        except Exception:
            logger.exception("Phoenix tracing setup failed; continuing without Phoenix export")
            return False
