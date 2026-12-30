# 运维手册

## 1. 日常检查

```bash
cd /data/projects/carprice
docker compose ps
curl -s http://127.0.0.1/api/health
curl -s http://127.0.0.1/ai/health
curl -s http://127.0.0.1/ai/debug/config
cat /data/ci/status/carprice.status
systemctl is-active cloudflared-tunnel
```

期望状态：9 个核心容器 healthy/running，健康接口返回 `{"status":"ok",...}`，流水线状态以 `PASS` 开头。

## 2. 日志

```bash
docker compose logs -f --tail=100 ai_service
docker compose logs -f --tail=100 backend
docker logs -f vehicle_nginx
ls -lt /data/ci/logs | head
```

容器日志已限制为单文件 20MB、最多 5 个，不会无限增长；流水线日志由 `/data/ci` 管理。

## 3. 数据库备份与恢复

MySQL 逻辑备份：

```bash
docker exec vehicle_mysql mysqldump -uroot -p123456 --single-transaction vehicle_price_db \
  | gzip > /data/backups/carprice-$(date +%F-%H%M).sql.gz
```

恢复前先停写或停后端，再导入：

```bash
gunzip -c /data/backups/carprice-YYYY-MM-DD-HHMM.sql.gz \
  | docker exec -i vehicle_mysql mysql -uroot -p123456 vehicle_price_db
```

AI 数据（会话与 RAG 文档）在宿主机卷/挂载目录 `ai_service/data/`，直接打包备份：

```bash
tar czf /data/backups/carprice-ai-$(date +%F).tar.gz -C /data/projects/carprice/ai_service data
```

## 4. 发布与回滚

- 发布：本地通过质量门禁后 `git push origin main`（R7000 远端），自动触发 `/data/ci/pipeline.sh`。
- 流水线失败：若已在部署阶段，会自动 `git checkout` 上一版本、重建并健康检查；观察 `/data/ci/status/carprice.status` 与最新日志。
- 手动回滚：`git log --oneline -5` 找到目标提交，`git checkout -f <sha>` 后执行 `bash deploy.sh`，或让流水线以该提交为 `main` 重新部署。
- 注意：流水线不会自动回滚数据库，涉及迁移时需人工确认。

## 5. 常见故障速查

| 现象 | 排查 |
| --- | --- |
| 网页能开但接口 502 | `docker compose ps` 看 backend/ai_service 是否 healthy；`docker compose logs --tail=100 backend` |
| AI 回答报 401 | 检查请求是否带登录 Token；后端 `/api/crawl-cars` 需要 Bearer Token，AI 服务已透传，若仍 401 查 nginx 是否丢失 Authorization 头 |
| AI 404 | 检查前端构建环境变量 `VITE_AI_BASE_URL` 应为空；Nginx `/ai/` 路由是否存在 |
| 公网打不开但本机 curl 正常 | `systemctl status cloudflared-tunnel`、`/etc/cloudflared/config.yml` |
| 磁盘被日志占满 | `docker system df`；compose 已配置日志轮转，清理旧镜像 `docker image prune -f` |
| 本地兜底模型不可用 | 宿主机 `ollama list` 确认 `qwen3.5:4b`；`curl http://127.0.0.1:11434/v1/models` |
