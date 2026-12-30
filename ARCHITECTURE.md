# 架构说明

## 服务拓扑

```text
浏览器 / 手机浏览器
        │ HTTPS (car.nrydawang.shop)
        ▼
Cloudflare Tunnel (宿主机 systemd)
        │ HTTP 127.0.0.1:80
        ▼
vehicle_nginx
  ├─ /            → frontend（桌面）/ frontend_mobile（移动 UA）
  ├─ /api/        → backend:8000（FastAPI）
  ├─ /ai/         → ai_service:8080（FastAPI + SSE）
  └─ /public/     → backend 静态资源
        │
        ├─ MySQL (vehicle_mysql)       主业务数据：用户、车辆、爬虫结果、意向等
        ├─ Redis (vehicle_redis)       验证码、缓存、分布式锁
        ├─ MongoDB (vehicle_mongo)     爬虫详情/字段原文
        ├─ Qdrant (vehicle_qdrant)     RAG 向量集合（可选）
        └─ 宿主机 Ollama :11434        本地兜底模型 qwen3.5:4b / qwen3-vl:4b

ai_service 本地数据：
  ├─ /app/data/chat.db              会话与消息
  └─ /app/data/rag/rag.db           RAG 文档与切片
```

所有应用容器由根目录 `docker-compose.yml` 管理，采用 `restart: unless-stopped`、健康检查和 json-file 日志轮转。业务与中间件端口仅绑定 `127.0.0.1`，公网入口只有 Nginx。

## AI 请求链路

1. 前端 `AiChatPage` 调 `POST /ai/chat/stream`，固定携带 `rag_enabled=true`、`mcp_enabled=true`（界面不再提供手动开关，RAG 按需触发、MCP 默认开启）。
2. `ai_service/app/chat.py` 从 `Authorization: Bearer` 取用户 Token，先用 `query_rewrite.py` 结合历史做指代消解（如「它多少钱」→「特斯拉 Model 3 2021款多少钱」）。
3. **MCP 工具阶段**：`mcp/tools.py` 用同一 Token 调主后端 `/api/crawl-cars` 等接口，读取真实车辆库数据。结果作为系统上下文交给模型，不短路模型回答；若接口返回 401/失败，则注入错误说明，要求模型不编造价格、不直接输出 401 原文。
4. **RAG 决策阶段**：`_should_use_rag()` 按规则决定是否检索知识库（见下）。
5. **模型生成阶段**：`providers/registry.py` 选主 provider（DeepSeek），调用失败自动切本地 Ollama `qwen3.5:4b`，流式返回给前端。

## RAG 触发规则

| 条件 | 是否检索 RAG |
| --- | --- |
| 知识库没有文档 | 否 |
| 问题含「文档 / 资料 / 知识库 / 手册 / 指南 / 上传 / 文件里 / 表格里」 | 是 |
| MCP 已返回有效车辆数据 | 否 |
| 问题是车辆/价格类（多少钱、售价、车型、品牌、年款、有哪些车等） | 否 |
| 知识类问题（选购、避坑、检测、保养、过户、售后、流程、电池、怎么选等） | 是 |
| 其他普通闲聊 | 否 |

检索流程：文档切片入库 → 查询改写 → 向量检索（Qdrant 或本地）与 BM25 关键词检索 → RRF 融合排序 → 取 TopK 片段拼进提示词；embedding 服务不可用时自动降级到 BM25，不会让问答整体失败。

## 数据与配置原则

- 密钥只放在服务器 `.env`（权限 600），仓库只保留 `.env.example`。
- 网页端生产 `VITE_AI_BASE_URL` 必须为空，AI 请求走同源 `/ai/`，避免出现 `/ai/ai` 双前缀 404。
- 车辆查询结果以数据库实时返回为准，模型只负责组织和解释数据，不臆造价格。
