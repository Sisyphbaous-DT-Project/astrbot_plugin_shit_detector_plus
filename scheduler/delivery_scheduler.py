# -*- coding: utf-8 -*-
"""搬史定时任务模块"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger
from astrbot.api import logger
from astrbot.api.event import MessageChain

from ..utils.helpers import generate_delivery_text

if TYPE_CHECKING:
    from astrbot.api import Context

    from ..core.data_store import ShitDataStore


class DeliveryScheduler:
    """
    搬史定时调度器
    
    定时将分析好的项目推送到指定群聊/私聊
    使用双LLM流水线：分析员已评分保存 -> 品鉴师搬运时生成文案
    """

    def __init__(
        self,
        context: Context,
        data_store: ShitDataStore,
        config: dict[str, Any],
        analyzer=None,
    ) -> None:
        """
        初始化搬史调度器

        Args:
            context: AstrBot上下文
            data_store: 数据存储
            config: 配置
            analyzer: AI分析器（用于品鉴师生成文案）
        """
        self.context = context
        self.data_store = data_store
        self.config = config
        self.analyzer = analyzer

        # 配置参数
        self.enabled = config.get("delivery_enabled", False)
        self.interval_minutes = config.get("delivery_interval_minutes", 60)
        self.delivery_count = config.get("delivery_count", 1)
        self.targets = config.get("delivery_targets", [])
        self.use_default_persona = config.get("delivery_use_default_persona", True)
        self.min_shit_level = config.get("min_shit_level", "小史")

        # 调度器
        self.scheduler: AsyncIOScheduler | None = None
        self.job_id = "delivery_job"
        self._lock = asyncio.Lock()

    async def start(self) -> bool:
        """
        启动搬史调度器

        Returns:
            是否成功启动
        """
        async with self._lock:
            if not self.enabled:
                logger.info("自动搬史已禁用")
                return False

            if not self.targets:
                logger.warning("未配置搬史目标，无法启动")
                return False

            if self.scheduler and self.scheduler.running:
                logger.warning("搬史调度器已在运行")
                return False

            try:
                self.scheduler = AsyncIOScheduler()
                self.scheduler.add_job(
                    self._do_delivery,
                    trigger=IntervalTrigger(minutes=self.interval_minutes),
                    id=self.job_id,
                    replace_existing=True,
                )
                self.scheduler.start()
                logger.info(
                    f"搬史调度器已启动: 每{self.interval_minutes}分钟推送"
                    f"{self.delivery_count}个项目到{len(self.targets)}个目标"
                )
                return True

            except Exception as e:
                logger.error(f"启动搬史调度器失败: {e}")
                return False

    async def stop(self) -> None:
        """停止搬史调度器"""
        if self.scheduler and self.scheduler.running:
            self.scheduler.shutdown()
            logger.info("搬史调度器已停止")

    async def _do_delivery(self) -> None:
        """执行搬史任务（原子性标记，避免状态不一致，按分数优先）"""
        logger.info("开始定时搬史...")

        try:
            # 1. 为每个目标获取分数最高的待推送项目
            # （已过滤已推送到该目标的项目）
            all_projects = []
            for target in self.targets:
                target_id = target.get("id")
                projects = self.data_store.get_highest_score_projects(
                    count=self.delivery_count,
                    min_level=self.min_shit_level,
                    target_id=target_id,
                )
                all_projects.extend(projects)

            # 去重：同一项目可能适合多个目标
            seen = set()
            projects = []
            for p in all_projects:
                fn = p.get("full_name")
                if fn and fn not in seen:
                    seen.add(fn)
                    projects.append(p)

            # 限制数量
            projects = projects[:self.delivery_count]

            if not projects:
                logger.info("没有待推送的项目")
                return

            logger.info(f"准备推送 {len(projects)} 个分数最高的项目")

            # 2. 推送到每个目标（原子性标记，避免状态不一致）
            for project in projects:
                full_name = project.get("full_name")
                successful_targets = []  # 记录成功推送的目标

                for target in self.targets:
                    target_id = target.get("id")
                    target_type = target.get("type", "group")

                    # 检查是否已推送到该目标
                    if self.data_store.is_project_delivered_to_target(full_name, target_id):
                        logger.debug(f"{full_name} 已推送到 {target_id}，跳过")
                        continue

                    try:
                        # 生成消息
                        message = await self._generate_message(project)

                        # 发送消息
                        await self._send_message(target_id, message, target_type, target)

                        successful_targets.append(target_id)
                        logger.info(f"已推送 {full_name} 到 {target_type}:{target_id}")

                        # 频率控制：每发送一条等待0.5秒
                        await asyncio.sleep(0.5)

                    except Exception as e:
                        logger.error(f"推送失败 {full_name} -> {target_id}: {e}")

                # 原子性标记：批量记录所有成功推送的目标
                if successful_targets:
                    await self.data_store.mark_delivered_multi(full_name, successful_targets)

            logger.info("定时搬史完成")

        except Exception as e:
            logger.exception(f"定时搬史任务出错: {e}")

    async def _generate_message(self, project: dict[str, Any]) -> str:
        """
        生成推送消息（调用品鉴师）

        Args:
            project: 项目数据

        Returns:
            消息文本
        """
        analysis = project.get("analysis", {})
        
        # 如果有分析器，调用品鉴师生成文案
        if self.analyzer:
            try:
                logger.info(f"[品鉴师] 生成搬运文案: {project.get('full_name')}")
                # 尝试获取本地项目文件（如果还存在的话）
                from ..utils.repo_downloader import RepoDownloader
                repo_downloader = RepoDownloader()
                full_name = project.get("full_name", "")
                local_files = None
                
                # 检查项目是否还在本地
                repo_path = repo_downloader._get_repo_path(full_name)
                if repo_path.exists():
                    logger.info(f"[品鉴师] 发现本地项目文件，读取中...")
                    dir_structure = repo_downloader.get_directory_structure(repo_path)
                    code_files = repo_downloader.get_code_files(repo_path, max_files=10)
                    local_files = {
                        "dir_structure": dir_structure,
                        "code_files": code_files
                    }
                else:
                    logger.info(f"[品鉴师] 本地项目文件已删除，仅使用分析结果")
                
                return await self.analyzer.criticize_project(project, analysis, local_files)
            except Exception as e:
                logger.error(f"[品鉴师] 生成文案失败: {e}")
        
        # 回退到模板
        return generate_delivery_text(project)

    def _build_delivery_prompt(self, project: dict[str, Any]) -> str:
        """
        构建让LLM生成推送文案的prompt

        Args:
            project: 项目数据

        Returns:
            prompt文本
        """
        name = project.get("full_name", "未知")
        url = project.get("html_url", "")
        desc = project.get("description", "")
        analysis = project.get("analysis", {})
        shit_level = analysis.get("shit_level", "未知")
        summary = analysis.get("summary", "")

        return f"""请用你的人设，向大家推荐这个GitHub上的"{shit_level}"级项目：

项目名称: {name}
项目描述: {desc}
项目评级: {shit_level}
AI点评: {summary}
项目链接: {url}

要求：
1. 用符合你人设的语气介绍这个项目
2. 调侃一下这个项目的"史"程度
3. 吸引大家点击链接查看
4. 不要太长，50-100字即可
5. 每次推荐都要有不同的说法

直接输出要发送的文案："""

    async def _send_message(
        self, target_id: str, message: str, target_type: str = "group", target: dict[str, Any] | None = None
    ) -> bool:
        """
        发送消息到目标

        Args:
            target_id: 目标ID
            message: 消息内容
            target_type: 目标类型 group/private
            target: 目标配置字典，用于获取adapter信息

        Returns:
            是否成功
        """
        try:
            # 从target配置获取适配器名称，默认为aiocqhttp
            adapter_name = "aiocqhttp"
            if target and isinstance(target, dict):
                adapter_name = target.get("adapter", "aiocqhttp")

            # 通过适配器名称找到对应平台的实例ID
            # platform.meta().id 是配置中的平台ID，不是适配器名称
            platform_id = None
            for platform in self.context.platform_manager.platform_insts:
                if platform.meta().name == adapter_name:
                    platform_id = platform.meta().id
                    break
            
            if not platform_id:
                logger.error(f"找不到适配器 {adapter_name} 对应的平台实例")
                return False

            # 构造 unified_msg_origin (UMO)
            # 正确格式: platform_id:message_type:session_id (3段！)
            # 参考: astrbot/core/platform/message_session.py
            if target_type == "group":
                message_type = "GroupMessage"
            else:
                message_type = "FriendMessage"
            
            umo = f"{platform_id}:{message_type}:{target_id}"

            # 构造消息链
            chain = MessageChain().message(message)

            # 发送
            await self.context.send_message(umo, chain)
            return True

        except Exception as e:
            logger.error(f"发送消息失败: {e}")
            return False

    async def trigger_now(
        self,
        targets: list[dict[str, Any]] | None = None,
        count: int | None = None,
    ) -> list[dict[str, Any]]:
        """
        立即触发一次搬史

        Args:
            targets: 目标列表，None则使用配置
            count: 推送数量

        Returns:
            推送的项目列表
        """
        delivery_targets = targets if targets is not None else self.targets
        delivery_count = count if count is not None else self.delivery_count

        if not delivery_targets:
            logger.warning("没有配置推送目标")
            return []

        logger.info(f"手动触发搬史: {delivery_count}个项目到{len(delivery_targets)}个目标")

        # 获取分数最高的项目（已过滤已推送到目标的项目）
        all_projects = []
        for target in delivery_targets:
            target_id = target.get("id")
            projects = self.data_store.get_highest_score_projects(
                count=delivery_count,
                min_level=self.min_shit_level,
                target_id=target_id,
            )
            all_projects.extend(projects)

        # 去重
        seen = set()
        projects = []
        for p in all_projects:
            fn = p.get("full_name")
            if fn and fn not in seen:
                seen.add(fn)
                projects.append(p)

        # 限制数量
        projects = projects[:delivery_count]

        if not projects:
            logger.info("没有待推送的项目")
            return []

        # 检查项目是否有分析数据，如果没有则调用分析师分析
        projects_with_analysis = []
        for project in projects:
            analysis = project.get("analysis", {})
            score = analysis.get("score", 0)
            
            if not analysis or score == 0:
                # 没有分析数据，需要重新分析
                logger.info(f"[分析师] 项目 {project.get('full_name')} 没有分析数据，开始分析...")
                try:
                    from ..utils.repo_downloader import RepoDownloader
                    
                    repo_downloader = RepoDownloader()
                    full_name = project.get("full_name", "")
                    
                    # 下载项目
                    repo_path = await repo_downloader.download(full_name)
                    if repo_path:
                        dir_structure = repo_downloader.get_directory_structure(repo_path)
                        code_files = repo_downloader.get_code_files(repo_path, max_files=10)
                        local_files = {
                            "dir_structure": dir_structure,
                            "code_files": code_files
                        }
                        
                        # 调用分析师分析
                        if self.analyzer:
                            analysis = await self.analyzer.analyze_project(project, local_files)
                            project["analysis"] = analysis
                            # 更新数据库中的分析结果
                            await self.data_store.update_analysis(full_name, analysis)
                            logger.info(f"[分析师] 项目 {full_name} 分析完成: {analysis.get('score', 0)}分")
                        
                        # 删除本地项目（节省空间）
                        repo_downloader.delete(full_name)
                    
                    projects_with_analysis.append(project)
                except Exception as e:
                    logger.error(f"[分析师] 分析项目失败: {e}")
            else:
                projects_with_analysis.append(project)
        
        projects = projects_with_analysis
        if not projects:
            logger.info("没有可推送的项目（分析失败）")
            return []

        # 推送（原子性标记）
        for project in projects:
            full_name = project.get("full_name")
            successful_targets = []

            for target in delivery_targets:
                target_id = target.get("id")
                target_type = target.get("type", "group")

                # 检查是否已推送到该目标
                if self.data_store.is_project_delivered_to_target(full_name, target_id):
                    logger.debug(f"{full_name} 已推送到 {target_id}，跳过")
                    continue

                try:
                    message = await self._generate_message(project)
                    await self._send_message(target_id, message, target_type, target)
                    successful_targets.append(target_id)
                    # 频率控制
                    await asyncio.sleep(0.5)
                except Exception as e:
                    logger.error(f"手动推送失败: {e}")

            # 原子性标记
            if successful_targets:
                await self.data_store.mark_delivered_multi(full_name, successful_targets)

        return projects

    def update_runtime_config(
        self,
        *,
        enabled: bool,
        interval_minutes: int,
        delivery_count: int,
        targets: list[dict[str, Any]],
        use_default_persona: bool,
        min_shit_level: str,
        analyzer: Any,
    ) -> None:
        """
        更新运行时配置

        用于配置热刷新时同步更新所有字段
        """
        self.enabled = enabled
        self.interval_minutes = interval_minutes
        self.delivery_count = delivery_count
        self.targets = targets
        self.use_default_persona = use_default_persona
        self.min_shit_level = min_shit_level
        self.analyzer = analyzer
        logger.debug("DeliveryScheduler 运行时配置已更新")

    def add_target(self, target_id: str, target_type: str = "group", name: str | None = None) -> bool:
        """
        添加推送目标

        Args:
            target_id: 目标ID
            target_type: 目标类型
            name: 目标名称

        Returns:
            是否成功
        """
        # 检查是否已存在
        for target in self.targets:
            if target.get("id") == target_id and target.get("type") == target_type:
                return False

        self.targets.append({
            "id": target_id,
            "type": target_type,
            "name": name or target_id,
        })
        return True

    def remove_target(self, target_id: str, target_type: str = "group") -> bool:
        """
        移除推送目标

        Args:
            target_id: 目标ID
            target_type: 目标类型

        Returns:
            是否成功
        """
        for i, target in enumerate(self.targets):
            if target.get("id") == target_id and target.get("type") == target_type:
                self.targets.pop(i)
                return True
        return False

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
            "interval_minutes": self.interval_minutes,
            "targets_count": len(self.targets),
            "targets": self.targets,
            "next_run_time": str(job.next_run_time) if job else None,
        }
