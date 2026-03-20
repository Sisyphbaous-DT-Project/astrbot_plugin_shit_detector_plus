# -*- coding: utf-8 -*-
"""清理调度器模块 - 自动清理过期项目"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger
from astrbot.api import logger

if TYPE_CHECKING:
    from ..core.data_store import ShitDataStore


class CleanupScheduler:
    """
    清理调度器
    
    定期清理超过3天未搬运的项目，释放磁盘空间
    """

    def __init__(
        self,
        data_store: ShitDataStore,
        cleanup_interval_hours: int = 1,  # 默认每小时检查一次
        expire_days: int = 3,  # 默认3天过期
    ) -> None:
        """
        初始化清理调度器

        Args:
            data_store: 数据存储
            cleanup_interval_hours: 清理间隔（小时）
            expire_days: 项目过期天数
        """
        self.data_store = data_store
        self.cleanup_interval_hours = cleanup_interval_hours
        self.expire_days = expire_days

        # 调度器
        self.scheduler: AsyncIOScheduler | None = None
        self.job_id = "cleanup_job"
        self._lock = asyncio.Lock()

    async def start(self) -> bool:
        """
        启动清理调度器

        Returns:
            是否成功启动
        """
        async with self._lock:
            if self.scheduler and self.scheduler.running:
                logger.warning("清理调度器已在运行")
                return False

            try:
                self.scheduler = AsyncIOScheduler()
                self.scheduler.add_job(
                    self._do_cleanup,
                    trigger=IntervalTrigger(hours=self.cleanup_interval_hours),
                    id=self.job_id,
                    replace_existing=True,
                )
                self.scheduler.start()
                logger.info(
                    f"清理调度器已启动: 每{self.cleanup_interval_hours}小时检查一次，"
                    f"过期时间: {self.expire_days}天"
                )
                return True

            except Exception as e:
                logger.error(f"启动清理调度器失败: {e}")
                return False

    async def stop(self) -> None:
        """停止清理调度器"""
        if self.scheduler and self.scheduler.running:
            self.scheduler.shutdown()
            logger.info("清理调度器已停止")

    async def _do_cleanup(self) -> None:
        """执行清理任务"""
        logger.info(f"开始清理过期项目（>{self.expire_days}天未搬运）...")

        try:
            # 获取过期项目
            expired_projects = self.data_store.get_expired_projects(days=self.expire_days)

            if not expired_projects:
                logger.info("没有过期项目需要清理")
                return

            logger.info(f"发现 {len(expired_projects)} 个过期项目")

            # 清理每个过期项目
            cleaned_count = 0
            for full_name in expired_projects:
                try:
                    # 从数据库完全删除项目（会同时删除本地代码）
                    success = await self.data_store.remove_project_completely(full_name)
                    if success:
                        cleaned_count += 1
                        logger.info(f"清理过期项目: {full_name}")

                except Exception as e:
                    logger.error(f"清理项目 {full_name} 失败: {e}")

            logger.info(f"清理完成: 共清理 {cleaned_count} 个过期项目")

        except Exception as e:
            logger.exception(f"清理任务执行失败: {e}")

    async def trigger_now(self) -> int:
        """
        立即触发一次清理

        Returns:
            清理的项目数量
        """
        await self._do_cleanup()
        return 0  # 实际数量在日志中输出
