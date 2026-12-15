"""从模板生成 Compose 本地环境。文件已存在时保留当前配置。"""
import os
import secrets
from pathlib import Path

backend = Path(__file__).resolve().parents[1] / "ai_interview_backend"
template = (backend / ".env.example").read_text()
secret_fields = {"POSTGRES_PASSWORD", "JWT_SECRET", "ADMIN_JWT_SECRET", "MINIO_ROOT_PASSWORD"}
lines = []
for line in template.splitlines():
    name, separator, _ = line.partition("=")
    if separator and name in secret_fields:
        line = f"{name}={secrets.token_hex(32)}"
    lines.append(line)

target = backend / ".env"
try:
    with os.fdopen(os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as output:
        output.write("\n".join(lines) + "\n")
except FileExistsError:
    print(f"保留已有配置：{target}")
else:
    print(f"已生成本地配置：{target}")
