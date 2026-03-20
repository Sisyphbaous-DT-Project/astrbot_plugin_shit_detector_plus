# -*- coding: utf-8 -*-
"""搜索定时任务模块"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger
from astrbot.api import logger

if TYPE_CHECKING:
    from ..core.ai_analyzer import AICodeAnalyzer
    from ..core.data_store import ShitDataStore
    from ..core.github_searcher import GitHubSearcher

# 重试配置
MAX_RETRY_ATTEMPTS = 3
RETRY_DELAY_BASE = 5  # 基础重试延迟（秒）


class SearchScheduler:
    """
    GitHub搜索定时调度器
    
    定时搜索GitHub项目并进行AI分析
    """

    def __init__(
        self,
        data_store: ShitDataStore,
        searcher: GitHubSearcher,
        analyzer: AICodeAnalyzer,
        config: dict[str, Any],
    ) -> None:
        """
        初始化搜索调度器

        Args:
            data_store: 数据存储
            searcher: 搜索器
            analyzer: 分析器
            config: 配置
        """
        self.data_store = data_store
        self.searcher = searcher
        self.analyzer = analyzer
        self.config = config

        # 配置参数
        self.enabled = config.get("github_search_enabled", True)
        self.interval_hours = config.get("github_search_interval_hours", 24)
        self.search_count = config.get("github_search_count", 10)
        self.language = config.get("github_search_language", "zh")
        self.min_shit_level = config.get("min_shit_level", "小史")

        # 调度器
        self.scheduler: AsyncIOScheduler | None = None
        self.job_id = "github_search_job"
        self._lock = asyncio.Lock()
        self._is_running = False  # 防止任务重叠执行

    async def start(self) -> bool:
        """
        启动搜索调度器

        Returns:
            是否成功启动
        """
        async with self._lock:
            if not self.enabled:
                logger.info("GitHub自动搜索已禁用")
                return False

            if self.scheduler and self.scheduler.running:
                logger.warning("搜索调度器已在运行")
                return False

            try:
                self.scheduler = AsyncIOScheduler()
                self.scheduler.add_job(
                    self._do_search,
                    trigger=IntervalTrigger(hours=self.interval_hours),
                    id=self.job_id,
                    replace_existing=True,
                )
                self.scheduler.start()
                logger.info(
                    f"搜索调度器已启动: 每{self.interval_hours}小时搜索{self.search_count}个项目"
                )
                return True

            except Exception as e:
                logger.error(f"启动搜索调度器失败: {e}")
                return False

    async def stop(self) -> None:
        """停止搜索调度器"""
        if self.scheduler and self.scheduler.running:
            self.scheduler.shutdown()
            logger.info("搜索调度器已停止")

    async def _do_search(self) -> None:
        """执行搜索任务（带重试机制和重叠保护）"""
        # 防止任务重叠执行
        if self._is_running:
            logger.warning("上一次搜索尚未完成，跳过本次执行")
            return

        self._is_running = True
        logger.info("开始定时搜索GitHub项目...")

        try:
            await self._do_search_with_retry()
        finally:
            self._is_running = False

    async def _do_search_with_retry(self) -> None:
        """执行搜索任务（带重试机制）"""
        for attempt in range(MAX_RETRY_ATTEMPTS):
            try:
                # 1. 搜索项目
                projects = await self.searcher.search(
                    count=self.search_count,
                    language=self.language,
                )

                if not projects:
                    logger.info("未找到新项目")
                    return

                logger.info(f"搜索到 {len(projects)} 个新项目，开始AI分析...")

                # 2. AI分析
                analyzed = await self.analyzer.batch_analyze(
                    projects=projects,
                    min_level=self.min_shit_level,
                )

                # 3. 保存分析结果
                for project in analyzed:
                    full_name = project.get("full_name")
                    analysis = project.get("analysis", {})
                    if full_name and analysis:
                        await self.data_store.update_analysis(full_name, analysis)

                logger.info(f"定时搜索完成，成功分析 {len(analyzed)} 个项目")
                return  # 成功完成，直接返回

            except Exception as e:
                logger.warning(f"搜索尝试 {attempt + 1}/{MAX_RETRY_ATTEMPTS} 失败: {e}")
                if attempt < MAX_RETRY_ATTEMPTS - 1:
                    delay = RETRY_DELAY_BASE * (attempt + 1)  # 指数退避
                    logger.info(f"将在 {delay} 秒后重试...")
                    await asyncio.sleep(delay)
                else:
                    logger.error("搜索任务最终失败，放弃重试")

    async def trigger_now(self, count: int | None = None) -> list[dict[str, Any]]:
        """
        立即触发一次搜索

        Args:
            count: 搜索数量，None则使用配置值

        Returns:
            分析后的项目列表
        """
        search_count = count if count is not None else self.search_count

        logger.info(f"手动触发搜索: {search_count}个项目")

        # 1. 搜索
        projects = await self.searcher.search(
            count=search_count,
            language=self.language,
        )

        if not projects:
            return []

        # 2. 分析
        analyzed = await self.analyzer.batch_analyze(
            projects=projects,
            min_level=self.min_shit_level,
        )

        # 3. 保存结果
        for project in analyzed:
            full_name = project.get("full_name")
            analysis = project.get("analysis", {})
            if full_name and analysis:
                await self.data_store.update_analysis(full_name, analysis)

        return analyzed

    def get_status(self) -> dict[str, Any]:
        """
        获取调度器状态

        Returns:
            状态信息
        """
        job = None
        if self.scheduler:
            job = self.scheduler.get_job(self.job_id)

        return {
            "enabled": self.enabled,
            "running": self.scheduler.running if self.scheduler else False,
            "interval_hours": self.interval_hours,
            "next_run_time": str(job.next_run_time) if job else None,
        }
