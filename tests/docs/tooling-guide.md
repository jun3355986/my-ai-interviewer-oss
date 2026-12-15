# 本地验证

在仓库根目录运行下列命令。Java 使用 JDK 21 和 Maven，Python 使用 uv，两个前端分别使用 Flutter 和 Node.js。

```bash
(cd ai_interviewer && uv sync --frozen && uv run pytest -q tests)
(cd ai_interviewer_front && flutter pub get && flutter test)
(cd ai_interviewer_admin_front && npm ci && npm run build)
(cd ai_interview_backend && mvn -DskipTests package)
(cd ai_interviewer_admin && mvn -Dtest=AdminJwtSecretValidatorTest test)
python3 scripts/init-local-env.py
docker compose -f ai_interview_backend/docker-compose.yml config --quiet
```

Java 的部分集成测试使用 Testcontainers，需要运行中的 Docker。下面的可选步骤只启动开源版的 PostgreSQL，可验证初始化不包含预置账号。

```bash
docker compose -f ai_interview_backend/docker-compose.yml up -d --wait postgres
docker compose -f ai_interview_backend/docker-compose.yml exec -T postgres \
  psql -U postgres -d ai_interviewer -c 'SELECT count(*) FROM t_user;'
```

## 页面演示

演示后端仅绑定本机，使用虚构数据，无需数据库、模型密钥或容器。访问页面时可输入任意非空演示用户名和符合页面长度要求的演示密码。

```bash
(cd ai_interviewer_front && flutter pub get && flutter build web --no-web-resources-cdn --dart-define=GATEWAY_BASE_URL=/)
(cd ai_interviewer_admin_front && npm ci && npm run build)
```

分别在两个终端启动用户端和管理端。用户端地址为 `http://127.0.0.1:18081`，管理端为 `http://127.0.0.1:18091`。

```bash
python3 tests/demo/serve.py user
python3 tests/demo/serve.py admin
```

用户端从首页进入简历上传和面试历史。在历史页回放已有分支，或继续 Java 后端开发练习并发送一条回答，再打开评估报告。后台登录后进入运营总览。
