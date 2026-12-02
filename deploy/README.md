# 生产服务器部署指南（方案 B：PostgreSQL + Redis + 多进程解耦 + RBAC）

## 架构组件
- **web (Nginx + Vue 3)**：托管前端静态资源并反代 `/api/`；已对 `/api/agent/jobs/*/stream` 关闭 Nginx 缓冲，保证 SSE 流式输出零卡顿。
- **api (FastAPI, 2+ workers, `RUN_SCHEDULER=false`)**：无状态 HTTP/SSE 网关，负责认证、RBAC 权限、场景隔离、审计与读取 Redis 流。
- **worker-analysis (独立进程)**：受控并发池（`MAX_ANALYSIS_CONCURRENCY=8`）消费 Redis 队列执行 Agent 分析，推送跨进程 SSE 与 HITL 审批，彻底消除「串 Worker」。
- **scheduler (单实例进程)**：独立运行 APScheduler + Redis 分布式防重锁，彻底杜绝多 Worker 重复巡检与重复告警。
- **postgres (PostgreSQL 16)**：主业务持久化（用户/角色/Session/审计/会话/长期记忆/技能/风险/巡检/Trace）。
- **redis (Redis 7)**：任务队列 + 跨进程 SSE/HITL 总线 + Session 快缓存与秒级踢人 + 全集群共享 MOM 只读 Token/数据缓存。

## 一键部署步骤
1. 复制环境变量并填写厂内 MOM 只读账号、LLM 网关、数据库密码与初始管理员密码：
   ```bash
   cp .env.prod.example .env.prod
   ```
2. 启动全套服务：
   ```bash
   docker compose -f docker-compose.prod.yml --env-file .env.prod up -d --build
   ```
3. 浏览器打开 `http://<服务器IP>:8080`：
   - 使用 `.env.prod` 中的 `BOOTSTRAP_ADMIN_USERNAME` / `BOOTSTRAP_ADMIN_PASSWORD` 登录；
   - 首次登录将强制修改管理员初始密码；
   - 登录后进入左侧 **「用户与审计」** 为团队创建 `viewer` / `engineer` / `qa_lead` / `admin` 账号并分配业务场景权限。

## 备份 PostgreSQL
```bash
docker compose -f docker-compose.prod.yml exec postgres \
  pg_dump -U qai quality_ai > backup_$(date +%Y%m%d).sql
```
