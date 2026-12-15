#!/usr/bin/env bash
set -euo pipefail

if [[ $# -ne 1 || -z "$1" ]]; then
  echo "用法：bash scripts/grant-local-admin.sh <已注册的本地用户名>" >&2
  exit 2
fi

root_dir=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
result=$(
  docker compose -f "$root_dir/ai_interview_backend/docker-compose.yml" exec -T postgres \
    psql -U postgres -d ai_interviewer -qAt -v ON_ERROR_STOP=1 -v "target_username=$1" <<'SQL'
WITH target AS (
  SELECT u.id AS user_id, r.id AS role_id
  FROM t_user u CROSS JOIN t_role r
  WHERE u.username = :'target_username' AND r.role_code = 'ROLE_ADMIN'
), granted AS (
  INSERT INTO t_user_role (user_id, role_id)
  SELECT user_id, role_id FROM target
  ON CONFLICT (user_id, role_id) DO NOTHING
)
SELECT EXISTS(SELECT 1 FROM target);
SQL
)
if [[ "$result" != 't' ]]; then
  echo "未找到本地用户或管理员角色，请先完成初始化和注册。" >&2
  exit 1
fi
echo "本地管理权限已就绪，请在后台重新登录。"
