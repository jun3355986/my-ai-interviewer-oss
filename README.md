# AI 面试助手

面向技术岗位的模拟面试工具。上传 PDF 简历、选择目标岗位，和 AI 面试官完成项目追问与技术问答。可以从历史记录续答、回放或从某一道题创建补答分支，完成后查看评估报告。

## 功能

| 使用场景 | 功能 |
| --- | --- |
| 面试准备 | 解析 PDF 简历，选择目标岗位，也可跳过简历直接练习 |
| 面试练习 | 开场、自我介绍、项目追问、技术问答和总结。支持流式问题展示，以及由 AI 扮演候选人的演练模式 |
| 历史复盘 | 浏览面试记录、恢复已保存的对话、从历史问题分叉作答 |
| 练习评估 | 查看技术能力、沟通表达、逻辑和项目经验等维度，以及个人练习趋势 |
| 后台管理 | 管理用户、职位、简历、题库与面试记录，查看运营统计、审计日志和已启用的模型调用观测 |

## 页面截图

以下截图由本仓库前端渲染。岗位、候选人、对话和评分均为演示数据。

| 用户端首页 | 简历上传 |
| --- | --- |
| ![用户端首页，展示最近练习与趋势](docs/screenshots/home.png) | ![上传 PDF 简历并选择岗位](docs/screenshots/resume.png) |

| 面试工作台 | 面试历史 |
| --- | --- |
| ![面试工作台，展示阶段和问答](docs/screenshots/workspace.png) | ![面试历史，展示进行中及已完成的分支](docs/screenshots/history.png) |

| 分支回放 | 面试评估 |
| --- | --- |
| ![分支树和历史对话回放](docs/screenshots/replay.png) | ![总评分、维度分数及改进建议](docs/screenshots/report.png) |

### 管理后台

![运营总览，展示样例活动、数据统计和分数分布](docs/screenshots/admin.png)

## 本地启动

安装 Docker Engine 或 Docker Desktop、Docker Compose v2 和 Python 3。首次构建需要拉取依赖和容器镜像。

```bash
python3 scripts/init-local-env.py
docker compose -f ai_interview_backend/docker-compose.yml up -d --build --wait
```

| 入口 | 地址 |
| --- | --- |
| 用户端 | http://127.0.0.1:18080 |
| 管理后台 | http://127.0.0.1:18090 |
| API 网关健康检查 | http://127.0.0.1:19090/actuator/health |

在用户端注册自己的账号。有管理需要时，可将刚注册的开发账号提升为本机管理员。

```bash
bash scripts/grant-local-admin.sh <刚注册的用户名>
```

面试生成和 AI 评估需要模型服务。打开本机 `ai_interview_backend/.env`，填入同一服务的 `AI_OPENAI_COMPAT_API_KEY`、`AI_OPENAI_COMPAT_BASE_URL`（兼容 API 根地址）和 `AI_OPENAI_COMPAT_CHAT_MODEL`，再执行以下命令。

```bash
docker compose -f ai_interview_backend/docker-compose.yml up -d --force-recreate python-ai
```

向量检索还需要 `AI_EMBEDDING_API_KEY`、`AI_EMBEDDING_BASE_URL`、`AI_EMBEDDING_MODEL` 和对应维度。新实例从空题库开始，可通过后台新建题目，再按所用模型同步向量。

只想浏览页面时，可以运行[演示预览](tests/docs/tooling-guide.md#页面演示)，使用离线样例 API。查看[架构与数据流](docs/ARCHITECTURE.md)、[发布范围](docs/RELEASE-REVIEW.md)和[测试命令](tests/docs/tooling-guide.md)。

## 许可证

本项目采用 [MIT 许可证](LICENSE)。
