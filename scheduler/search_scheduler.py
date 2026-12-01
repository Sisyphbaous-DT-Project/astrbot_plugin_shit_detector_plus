# -*- coding: utf-8 -*-
"""搜索定时任务模块 - 双LLM流水线架构"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger
from astrbot.api import logger

from ..core.network_config import GitHubNetworkConfig
from ..utils.github_client import GitHubClient
from ..utils.repo_downloader import RepoDownloader

if TYPE_CHECKING:
    from ..core.ai_analyzer import AICodeAnalyzer
    from ..core.data_store import ShitDataStore

# 重试配置
MAX_RETRY_ATTEMPTS = 3
RETRY_DELAY_BASE = 5  # 基础重试延迟（秒）


class SearchScheduler:
    """
    GitHub搜索定时调度器 - 双LLM流水线
    
    流程：
    1. 搜索项目
    2. 下载到本地
    3. 分析员评分（>=50保存，<50丢弃）
    4. 等待搬运调度器调用品鉴师
    """

    def __init__(
        self,
        data_store: ShitDataStore,
        analyzer: AICodeAnalyzer,
        config: dict[str, Any],
    ) -> None:
        """
        初始化搜索调度器

        Args:
            data_store: 数据存储
            analyzer: 分析器（分析员）
            config: 配置
        """
        self.data_store = data_store
        self.analyzer = analyzer
        self.config = config

        # 配置参数
        self.enabled = config.get("github_search_enabled", True)
        self.interval_hours = config.get("github_search_interval_hours", 24)
        self.search_count = config.get("github_search_count", 10)
        self.language = config.get("github_search_language", "zh")
        self.min_shit_level = config.get("min_shit_level", "小史")
        self.github_token = config.get("github_token", "")
        self.min_stars = config.get("github_min_stars", 10)

        # 网络配置
        network_config = config.get("network_config")
        if isinstance(network_config, GitHubNetworkConfig):
            self.network_config = network_config
        else:
            self.network_config = None

        # 已分析项目集合（去重）
        self._analyzed_projects: set[str] = set()

        # 工具初始化
        self.repo_downloader = RepoDownloader(
            network_config=self.network_config,
        )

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
                await self._search_and_analyze()
                return
            except Exception as e:
                logger.warning(f"搜索尝试 {attempt + 1}/{MAX_RETRY_ATTEMPTS} 失败: {e}")
                if attempt < MAX_RETRY_ATTEMPTS - 1:
                    delay = RETRY_DELAY_BASE * (attempt + 1)
                    logger.info(f"将在 {delay} 秒后重试...")
                    await asyncio.sleep(delay)
                else:
                    logger.error("搜索任务最终失败，放弃重试")

    async def _search_and_analyze(self) -> None:
        """
        搜索并分析项目
        
        流程：
        1. 搜索GitHub项目
        2. 下载到本地
        3. 分析员评分
        4. >=50分保存，<50分丢弃
        """
        saved_count = 0
        dropped_count = 0

        async with GitHubClient(
            self.github_token, network_config=self.network_config
        ) as client:
            # 1. 搜索候选项目
            if self.language == "zh":
                candidates = await client.search_chinese_projects(
                    count=self.search_count * 2,
                    min_stars=self.min_stars,
                    exclude_names=self._analyzed_projects,
                )
            else:
                # 使用 GitHubClient 进行非中文语言搜索
                candidates = await client.search_repositories(
                    query="",
                    language=self.language if self.language != "any" else "",
                    min_stars=self.min_stars,
                    per_page=self.search_count * 2,
                )

            logger.info(f"搜索到 {len(candidates)} 个候选项目")

            # 2. 逐个处理
            for item in candidates:
                if saved_count >= self.search_count:
                    break

                full_name = item.get("full_name", "")
                if not full_name or full_name in self._analyzed_projects:
                    continue

                try:
                    # 获取README
                    owner, repo = full_name.split("/")
                    readme = await client.get_readme(owner, repo)
                    item["readme_content"] = readme

                    # 下载项目
                    logger.info(f"[搜索] 下载项目: {full_name}")
                    repo_path = await self.repo_downloader.download(full_name)
                    if not repo_path:
                        logger.warning(f"[搜索] 下载失败: {full_name}")
                        continue

                    # 获取代码文件
                    dir_structure = self.repo_downloader.get_directory_structure(repo_path)
                    code_files = self.repo_downloader.get_code_files(repo_path, max_files=10)

                    # 分析员分析
                    logger.info(f"[搜索] 分析员评估: {full_name}")
                    local_files = {
                        "dir_structure": dir_structure,
                        "code_files": code_files
                    }

                    analysis = await self.analyzer.analyze_project(item, local_files)
                    score = analysis.get("score", 0)
                    short_comment = analysis.get("short_comment", "")

                    logger.info(f"[搜索] 分析员评分: {full_name} -> {score}分")
                    logger.info(f"[搜索] 评价: {short_comment}")

                    # 判断是否保存
                    if score < 50:
                        logger.info(f"[搜索] 评分{score}<50，丢弃项目: {full_name}")
                        self.repo_downloader.delete(full_name)
                        dropped_count += 1
                        self._analyzed_projects.add(full_name)
                        continue

                    # 保存项目
                    logger.info(f"[搜索] 评分达标，保存项目: {full_name}")
                    item["analysis"] = analysis
                    await self.data_store.add_project(item)
                    await self.data_store.update_analysis(full_name, analysis)
                    await self.data_store.mark_downloaded(full_name)  # 标记已下载

                    saved_count += 1
                    self._analyzed_projects.add(full_name)
                    logger.info(f"[搜索] 已保存项目: {full_name}")

                except Exception as e:
                    logger.error(f"[搜索] 处理项目失败 {full_name}: {e}")
                    # 清理下载的文件
                    try:
                        self.repo_downloader.delete(full_name)
                    except:
                        pass
                    continue

        # 更新搜索统计
        await self.data_store.update_search_stats()
        logger.info(f"搜索完成: 保存 {saved_count} 个，丢弃 {dropped_count} 个")

    async def trigger_now(self, count: int | None = None) -> list[dict[str, Any]]:
        """
        立即触发一次搜索

        Args:
            count: 搜索数量，None则使用配置值

        Returns:
            保存的项目列表
        """
        search_count = count if count is not None else self.search_count
        original_count = self.search_count
        self.search_count = search_count
        
        try:
            logger.info(f"手动触发搜索: {search_count}个项目")
            await self._search_and_analyze()
            # 返回最近保存的项目
            return self.data_store.list_projects(limit=search_count)
        finally:
            self.search_count = original_count  # 恢复原配置值

    def update_runtime_config(
        self,
        *,
        enabled: bool,
        interval_hours: int,
        search_count: int,
        language: str,
        min_shit_level: str,
        github_token: str,
        min_stars: int,
        network_config: Any,
        repo_downloader: Any,
        analyzer: Any,
    ) -> None:
        """
        更新运行时配置

        用于配置热刷新时同步更新所有字段
        """
        self.enabled = enabled
        self.interval_hours = interval_hours
        self.search_count = search_count
        self.language = language
        self.min_shit_level = min_shit_level
        self.github_token = github_token
        self.min_stars = min_stars
        self.network_config = network_config
        self.repo_downloader = repo_downloader
        self.analyzer = analyzer
        logger.debug("SearchScheduler 运行时配置已更新")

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
            "analyzed_count": len(self._analyzed_projects),
        }
