# 项目架构

```mermaid
flowchart LR
  U["Flutter Web 用户端"] -->|"Nginx /api/v1"| G["Spring Cloud Gateway"]
  A["React 管理端"] -->|"Nginx /admin"| G
  G --> S["Java 业务微服务"]
  G --> M["Java Admin 服务"]
  S -->|"简历解析、面试轮次、评估"| P["FastAPI AI 服务"]
  M -->|"题库同步、运行配置"| P
  S --> PG[("PostgreSQL")]
  M --> PG
  S --> R[("Redis")]
  S --> O[("MinIO")]
  P --> D[("SQLite 检查点与状态")]
  P --> V[("Chroma 向量库")]
  P --> L["OpenAI 兼容模型与向量服务"]
```

| 目录 | 职责 |
| --- | --- |
| `ai_interviewer_front` | Flutter 用户端，包含 Web 和 iOS 工程。管理登录、简历上传、面试会话、历史分支和评估报告 |
| `ai_interviewer_admin_front` | React 和 Vite 管理端。包含运营总览、用户与职位、题库、面试工作台、审计与 AI 观测 |
| `ai_interview_backend` | Java 21、Spring Boot、Spring Cloud Alibaba。包含网关以及用户、简历、职位、面试、评估、通知服务和公共模块 |
| `ai_interviewer_admin` | Java 21、Spring Boot。负责管理认证和管理 API，包括模型运行参数、题库和审计 |
| `ai_interviewer` | Python 3.12、FastAPI 和 LangChain。实现简历解析、面试阶段、模型调用、AI 代答、评估和向量检索 |

## 一场面试如何运行

1. 用户端通过网关登录并上传 PDF。简历服务把文件存入 MinIO，将解析请求交给 Python，并在 PostgreSQL 记录简历与版本。
2. 面试服务为新面试及每次回答创建持久化尝试。客户端通过 SSE 读取进度和文本，完成后刷新已提交的对话。Java 业务数据用于回放、恢复和分支关系，Python 检查点用于恢复 AI 侧运行状态。
3. 技术问答可结合后台题库。向量由 Chroma 保存，切换嵌入模型时应为新模型同步到独立集合。
4. 完成的分支可请求评估。评估服务持久化报告，报告页读取已保存的结果。管理后台可查看业务统计，并在启用 AI 观测后查看调用数据。

Nacos 负责服务发现，Gateway 将已认证的请求路由到服务。PostgreSQL 保存业务记录，Redis 支持会话相关能力，MinIO 保存文件。Compose 默认仅在回环地址开放两个前端和网关，其余服务留在项目内部网络。

AI 观测默认关闭。Compose 在启用观测时仍保持原始提示词和原始响应的保存关闭。连接模型供应方时，简历解析内容和面试问答可能作为模型输入，请按实际使用场景选择服务供应方。
