# 测试用例

| 场景 | 自动化或验证位置 | 预期 |
| --- | --- | --- |
| 模型兼容接口、会话状态、恢复与观测 | `ai_interviewer/tests/` | 使用测试替身验证模型参数、持久化状态和失败处理 |
| 用户端面试和历史 | `ai_interviewer_front/test/` | 登录页、流式展示、面试恢复、回放、评分以及错误状态符合契约 |
| 无模型密钥启动 | `ai_interviewer/tests/test_health_without_provider.py` | API 可启动并响应健康检查，模型功能按需读取凭据 |
| 管理 JWT 配置 | `AdminJwtSecretValidatorTest.java` | 拒绝空值和过短的签名密钥，接受长度合规的配置 |
| 空库启动 | [本地验证](tooling-guide.md#本地验证) | 初始化角色，用户表无预置账号 |
| 演示截图 | `tests/demo/serve.py` | 实际前端显示合成的首页、上传页、工作台、历史、回放、报告和管理总览 |
