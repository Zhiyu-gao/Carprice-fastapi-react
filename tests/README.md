# Carprice 自动化测试

- 运行：`bash scripts/ci/test.sh`
- 范围：前端/后端/AI 服务健康检查、登录与角色权限矩阵、预测/论坛/私信/购买意向/AI 会话/RAG 流程。
- 依赖：R7000 本机已启动的服务（nginx 80 端口）和 `vehicle_mysql` 容器（用于清理测试数据）。
- 可用环境变量：`CARPRICE_BASE_URL`、`CARPRICE_BUYER_USER`、`CARPRICE_SELLER_USER`、`CARPRICE_ADMIN_USER`、`CARPRICE_DEMO_PASSWORD`（默认使用演示账号 buyer/seller/admin）。
- 测试数据统一带 `CI_TEST_` 前缀，用例结束自动清理；不会调用真实大模型（仅结构/权限/检索测试）。