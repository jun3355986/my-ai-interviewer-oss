import os
from pathlib import Path
import subprocess
import sys


def test_health_is_available_without_model_credentials():
    env = os.environ.copy()
    for key in ("AI_OPENAI_COMPAT_API_KEY", "AZURE_OPENAI_API_KEY", "DEEPSEEK_API_KEY"):
        env.pop(key, None)
    env["AI_OBSERVABILITY_ENABLED"] = "false"
    env["PHOENIX_TRACING_ENABLED"] = "false"

    check = subprocess.run(
        [
            sys.executable,
            "-c",
            "from fastapi.testclient import TestClient; from main import app; "
            "assert TestClient(app).get('/health').json() == {'status': 'ok'}",
        ],
        cwd=Path(__file__).resolve().parents[1],
        env=env,
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert check.returncode == 0, check.stderr
