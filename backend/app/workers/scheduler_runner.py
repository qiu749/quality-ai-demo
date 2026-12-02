"""独立定时巡检调度器进程入口（方案 B 单实例调度，彻底杜绝多 Worker 重复巡检）。

运行方式：
    PYTHONPATH=backend python -m app.workers.scheduler_runner
"""

from __future__ import annotations

import logging
import signal
import threading
import time

from app.core.scheduler import restore_jobs, start_scheduler, stop_scheduler

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("quality.worker.scheduler")


def main() -> None:
    stop_event = threading.Event()

    def _handle_sig(signum, _frame):
        logger.info("收到退出信号 (%s)，正在停止定时巡检调度器…", signum)
        stop_event.set()

    signal.signal(signal.SIGTERM, _handle_sig)
    signal.signal(signal.SIGINT, _handle_sig)

    start_scheduler()
    logger.info("独立定时巡检调度器已启动（每 30 秒同步数据库最新巡检配置）")
    try:
        while not stop_event.is_set():
            stop_event.wait(timeout=30.0)
            if not stop_event.is_set():
                try:
                    restore_jobs()
                except Exception:
                    logger.exception("同步定时巡检配置失败")
    finally:
        stop_scheduler()
        logger.info("独立定时巡检调度器已退出")


if __name__ == "__main__":
    main()
