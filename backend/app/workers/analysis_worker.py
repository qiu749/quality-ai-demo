"""独立 Analysis Worker 进程入口（方案 B 多进程生产部署）。

运行方式：
    PYTHONPATH=backend python -m app.workers.analysis_worker

职责：
- 从 Redis 队列（qai:queue:analysis / qai:queue:patrol）按受控并发线程池消费分析任务；
- 执行真正的 Tool-Calling Agent、写入 PostgreSQL/SQLite、推送跨进程 SSE 事件到 Redis；
- 通过 Redis 响应任意 API 节点转发来的 HITL 确认与取消信号，彻底消除“串 Worker”。
"""

from __future__ import annotations

import logging
import signal
import threading
from concurrent.futures import ThreadPoolExecutor

from app.config import get_settings
from app.core.agent.jobs import execute_redis_job
from app.core.agent.skills import sync_builtin_skills
from app.core.redis_bus import QUEUE_ANALYSIS, QUEUE_PATROL, dequeue_job, redis_ping
from app.db.knowledge import seed_builtin_documents

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("quality.worker.analysis")


def main() -> None:
    settings = get_settings()
    if settings.effective_broker != "redis":
        raise SystemExit("Analysis Worker 需要配置 REDIS_URL（且 JOB_BROKER=redis 或 auto）")

    ping = redis_ping()
    if not ping.get("connected"):
        raise SystemExit(f"无法连接 Redis：{ping}")

    seed_builtin_documents()
    sync_builtin_skills()

    max_workers = max(1, int(settings.max_analysis_concurrency or 8))
    stop_event = threading.Event()

    def _handle_sig(signum, _frame):
        logger.info("收到退出信号 (%s)，等待在途任务优雅结束…", signum)
        stop_event.set()

    signal.signal(signal.SIGTERM, _handle_sig)
    signal.signal(signal.SIGINT, _handle_sig)

    logger.info(
        "Analysis Worker 启动成功（并发=%d，存储=%s，数据源=%s）",
        max_workers,
        "postgres" if settings.is_postgres else "sqlite",
        settings.source_code,
    )
    sem = threading.Semaphore(max_workers)
    with ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="qai-worker") as pool:
        while not stop_event.is_set():
            # 若池已满，先等槽位释放再 pop，避免把队列里的任务提前取走积压在内存
            if not sem.acquire(timeout=0.5):
                continue
            item = dequeue_job(queues=(QUEUE_ANALYSIS, QUEUE_PATROL), timeout_sec=3)
            if not item:
                sem.release()
                continue
            job_id = str(item.get("job_id") or "")
            req = item.get("request") or {}

            def _run(jid: str = job_id, payload: dict = req) -> None:
                try:
                    execute_redis_job(jid, payload)
                except Exception:
                    logger.exception("Worker 执行任务 %s 失败", jid)
                finally:
                    sem.release()

            pool.submit(_run)

    logger.info("Analysis Worker 已退出")


if __name__ == "__main__":
    main()
