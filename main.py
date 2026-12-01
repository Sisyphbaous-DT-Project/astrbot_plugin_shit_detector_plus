# -*- coding: utf-8 -*-
"""GitHub搬史专家插件主文件"""

from __future__ import annotations

import asyncio
import re
from typing import Any

from astrbot.api import AstrBotConfig, logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star

from .core.ai_analyzer import AICodeAnalyzer
from .core.constants import ShitLevel
from .core.data_store import ShitDataStore
from .core.network_config import GitHubNetworkConfig
from .scheduler.cleanup_scheduler import CleanupScheduler
from .scheduler.delivery_scheduler import DeliveryScheduler
from .scheduler.search_scheduler import SearchScheduler
from .utils.github_client import GitHubClient
from .utils.helpers import format_project_info, format_shit_stats
from .utils.repo_downloader import RepoDownloader


class ShitDetectorPlugin(Star):
    """
    GitHub搬史专家插件。
    
    如果你觉得你的 coding plan 额度用不完，不妨试着让 AI 给你自动搬史。
    """

    def __init__(self, context: Context, config: dict | None = None) -> None:
        """
        初始化插件。

        Args:
            context: AstrBot上下文
            config: 插件配置（由 AstrBot 传入）
        """
        super().__init__(context, config)
        self.context = context
        # 使用传入的插件配置（不是 context.get_config()，那是全局配置）
        self.config = config if config is not None else {}

        # 读取配置
        self._load_config()

        # 初始化网络配置
        self.network_config = GitHubNetworkConfig.from_config(self.config)
        logger.info(f"GitHub网络配置: {self.network_config}")

        # 初始化数据存储
        data_path = self.config.get("data_file_path", "")
        self.data_store = ShitDataStore(
            data_dir=data_path if data_path else None,
            context=context
        )

        # 初始化项目下载器
        self.repo_downloader = RepoDownloader(
            network_config=self.network_config,
        )

        # 已分析项目集合（用于去重）
        self._analyzed_projects: set[str] = set()

        # 从数据库加载已分析的项目（防止重启后重复分析）
        self._load_analyzed_projects()

        # 初始化分析器
        self.analyzer = AICodeAnalyzer(
            context=context,
            provider_id=self.llm_provider,
            persona=self.analysis_persona,
        )

        # 初始化搜索器（用于史评级等命令）
        from .core.github_searcher import GitHubSearcher
        self.searcher = GitHubSearcher(
            data_store=self.data_store,
            token=self.github_token,
            min_stars=self.github_min_stars,
            network_config=self.network_config,
        )

        # 初始化调度器
        self.search_scheduler = SearchScheduler(
            data_store=self.data_store,
            analyzer=self.analyzer,
            config=self._get_scheduler_config(),
        )

        self.delivery_scheduler = DeliveryScheduler(
            context=context,
            data_store=self.data_store,
            config=self._get_scheduler_config(),
            analyzer=self.analyzer,
        )

        # 初始化清理调度器
        self.cleanup_scheduler = CleanupScheduler(
            data_store=self.data_store,
            cleanup_interval_hours=1,  # 每小时检查一次
            expire_days=3,  # 3天未推送的已下载项目会被清理
        )

        # 启动调度器
        self._scheduler_tasks: list[asyncio.Task] = []
        self._start_schedulers()

        logger.info("GitHub搬史专家插件初始化完成")

    def _load_config(self) -> None:
        """加载配置。"""
        # LLM配置
        # 如果为空字符串，使用 "default" 表示使用 AstrBot 默认提供商
        llm_provider = self.config.get("llm_provider", "")
        self.llm_provider = llm_provider if llm_provider else "default"
        # 优先使用AstrBot人格，如果没有则使用内置人格设置
        self.analysis_persona = self.config.get("analysis_persona", "")

        # GitHub配置
        self.github_token = self.config.get("github_token", "")
        self.github_min_stars = self.config.get("github_min_stars", 10)

        # 搜索配置
        self.search_enabled = self.config.get("github_search_enabled", True)
        self.search_interval = self.config.get("github_search_interval_hours", 24)
        self.search_count = self.config.get("github_search_count", 10)
        self.search_language = self.config.get("github_search_language", "zh")

        # 分析配置
        self.min_shit_level = self.config.get("min_shit_level", "小史")

        # 搬史配置
        self.delivery_enabled = self.config.get("delivery_enabled", False)
        self.delivery_interval = self.config.get("delivery_interval_minutes", 60)
        self.delivery_count = self.config.get("delivery_count", 1)
        raw_targets = self.config.get("delivery_targets", [])
        logger.debug(f"从配置读取的原始目标: {raw_targets} (类型: {type(raw_targets).__name__})")
        
        self.delivery_targets = self._parse_delivery_targets(raw_targets)
        logger.info(f"解析后的搬史目标: {len(self.delivery_targets)} 个")
        for t in self.delivery_targets:
            logger.debug(f"  - {t.get('type')}:{t.get('id')} ({t.get('name')}) via {t.get('adapter')}")

    def _load_analyzed_projects(self) -> None:
        """从数据库加载已分析的项目（防止重启后重复分析）"""
        try:
            projects = self.data_store.list_projects(limit=10000)
            for project in projects:
                full_name = project.get("full_name")
                if full_name:
                    self._analyzed_projects.add(full_name)
            logger.info(f"已从数据库加载 {len(self._analyzed_projects)} 个已分析项目")
        except Exception as e:
            logger.error(f"加载已分析项目失败: {e}")

    def _get_scheduler_config(self) -> dict[str, Any]:
        """获取调度器配置。"""
        return {
            "llm_provider": self.llm_provider,
            "github_search_enabled": self.search_enabled,
            "github_search_interval_hours": self.search_interval,
            "github_search_count": self.search_count,
            "github_search_language": self.search_language,
            "github_min_stars": self.github_min_stars,
            "github_token": self.github_token,
            "min_shit_level": self.min_shit_level,
            "delivery_enabled": self.delivery_enabled,
            "delivery_interval_minutes": self.delivery_interval,
            "delivery_count": self.delivery_count,
            "delivery_targets": self.delivery_targets,
            "delivery_use_default_persona": True,
            "network_config": self.network_config,
        }

    def _start_schedulers(self) -> None:
        """启动调度器。"""

        async def start():
            try:
                await self.search_scheduler.start()
                await self.delivery_scheduler.start()
                await self.cleanup_scheduler.start()
            except Exception as e:
                logger.exception(f"调度器启动失败: {e}")
                raise

        def on_task_done(task: asyncio.Task) -> None:
            """任务完成回调，检查异常。"""
            try:
                task.result()
            except asyncio.CancelledError:
                pass  # 正常取消，不需要记录
            except Exception as e:
                logger.exception(f"调度器任务异常: {e}")

        try:
            task = asyncio.create_task(start())
            task.add_done_callback(on_task_done)
            self._scheduler_tasks.append(task)
        except Exception as e:
            logger.error(f"启动调度器失败: {e}")

    async def _reload_runtime_dependencies(self) -> None:
        """
        重新加载运行时配置和依赖对象

        用于在 WebUI 修改配置后，不重启插件即可生效新配置
        包括：网络配置、分析器、搜索器、调度器配置和 APScheduler job 重排程
        """
        # 保存旧配置用于比较变化
        old_search_enabled = self.search_enabled
        old_search_interval = self.search_interval
        old_delivery_enabled = self.delivery_enabled
        old_delivery_interval = self.delivery_interval

        # 1. 重新读取基础配置
        self._load_config()

        # 2. 重新构建网络配置对象
        self.network_config = GitHubNetworkConfig.from_config(self.config)

        # 3. 重新构建依赖 network_config 的对象
        self.repo_downloader = RepoDownloader(
            network_config=self.network_config,
        )

        # 4. 重建分析器（LLM provider / persona 变化需要重建）
        self.analyzer = AICodeAnalyzer(
            context=self.context,
            provider_id=self.llm_provider,
            persona=self.analysis_persona,
        )

        # 5. 重新初始化搜索器
        from .core.github_searcher import GitHubSearcher
        self.searcher = GitHubSearcher(
            data_store=self.data_store,
            token=self.github_token,
            min_stars=self.github_min_stars,
            network_config=self.network_config,
        )

        # 6. 完整刷新 SearchScheduler 运行时配置
        self.search_scheduler.update_runtime_config(
            enabled=self.search_enabled,
            interval_hours=self.search_interval,
            search_count=self.search_count,
            language=self.search_language,
            min_shit_level=self.min_shit_level,
            github_token=self.github_token,
            min_stars=self.github_min_stars,
            network_config=self.network_config,
            repo_downloader=RepoDownloader(network_config=self.network_config),
            analyzer=self.analyzer,
        )

        # 7. 完整刷新 DeliveryScheduler 运行时配置
        self.delivery_scheduler.update_runtime_config(
            enabled=self.delivery_enabled,
            interval_minutes=self.delivery_interval,
            delivery_count=self.delivery_count,
            targets=self.delivery_targets,
            use_default_persona=True,
            min_shit_level=self.min_shit_level,
            analyzer=self.analyzer,
        )

        # 8. 处理 SearchScheduler 的 interval/enabled 变化时的重排程
        search_config_changed = (
            old_search_enabled != self.search_enabled or
            old_search_interval != self.search_interval
        )
        if search_config_changed:
            await self.search_scheduler.stop()
            if self.search_enabled:
                await self.search_scheduler.start()
            logger.info(f"搜索调度器已重排程: enabled={self.search_enabled}, interval={self.search_interval}h")

        # 9. 处理 DeliveryScheduler 的 interval/enabled 变化时的重排程
        delivery_config_changed = (
            old_delivery_enabled != self.delivery_enabled or
            old_delivery_interval != self.delivery_interval
        )
        if delivery_config_changed:
            await self.delivery_scheduler.stop()
            if self.delivery_enabled:
                await self.delivery_scheduler.start()
            logger.info(f"搬史调度器已重排程: enabled={self.delivery_enabled}, interval={self.delivery_interval}m")

        # 10. 记录刷新完成的日志（安全版本，不打印敏感信息）
        logger.info(
            f"已刷新运行时配置: provider={self.llm_provider}, "
            f"search_interval={self.search_interval}h, "
            f"delivery_interval={self.delivery_interval}m, "
            f"network={self.network_config}"
        )

    # ========== 搬史指令 ==========

    @filter.command("搬史")
    async def cmd_delivery(self, event: AstrMessageEvent, sub_command: str = ""):
        """
        搬史管理指令。

        用法:
        /搬史 开始 - 启动自动搬史
        /搬史 停止 - 停止自动搬史
        /搬史 状态 - 查看搬史状态
        /搬史 现在 - 立即搬一次
        """
        action = sub_command.strip().lower()

        if action in ("开始", "start"):
            self.delivery_enabled = True
            await self.delivery_scheduler.start()
            yield event.plain_result("✅ 自动搬史已启动")

        elif action in ("停止", "stop", "暂停"):
            await self.delivery_scheduler.stop()
            self.delivery_enabled = False
            yield event.plain_result("⏸️ 自动搬史已停止")

        elif action in ("状态", "status", "state"):
            status = self.delivery_scheduler.get_status()
            stats = self.data_store.get_stats()

            msg = (
                f"📦 搬史状态\n"
                f"━━━━━━━━━━━━\n"
                f"状态: {'运行中' if status['running'] else '已停止'}\n"
                f"间隔: {status['interval_minutes']}分钟\n"
                f"目标数: {status['targets_count']}个\n"
                f"待搬项目: {stats['pending_count']}个\n"
            )
            if status.get("next_run_time"):
                msg += f"下次运行: {status['next_run_time']}\n"
            yield event.plain_result(msg)

        elif action in ("现在", "立即", "now"):
            # 重新加载运行时配置和依赖（WebUI修改后需要重新加载）
            await self._reload_runtime_dependencies()

            if not self.delivery_targets:
                yield event.plain_result(
                    "❌ 未配置搬史目标\n"
                    "━━━━━━━━━━━━\n"
                    "请在WebUI插件配置中设置【搬史目标列表】\n"
                    "格式: 适配器:类型:ID:名称\n"
                    "例如: aiocqhttp:group:123456:测试群"
                )
                return
            
            yield event.plain_result(f"🚚 准备搬史到 {len(self.delivery_targets)} 个目标...")

            try:
                # 先检查是否有待推送的项目
                projects = await self.delivery_scheduler.trigger_now(targets=self.delivery_targets)
                
                # 如果没有待推送的项目，搜索新项目并分析
                if not projects:
                    yield event.plain_result("🔍 没有待推送项目，正在搜索新项目...")
                    
                    # 搜索一个新项目
                    project = None
                    async with GitHubClient(
                        self.github_token, network_config=self.network_config
                    ) as client:
                        candidates = await client.search_chinese_projects(
                            count=5,
                            min_stars=self.github_min_stars,
                            exclude_names=self._analyzed_projects
                        )
                        
                        for item in candidates:
                            full_name = item.get("full_name", "")
                            if full_name not in self._analyzed_projects:
                                owner, repo = full_name.split("/")
                                readme = await client.get_readme(owner, repo)
                                item["readme_content"] = readme
                                project = item
                                break
                    
                    if not project:
                        yield event.plain_result("⚠️ 未找到新项目")
                        return
                    
                    full_name = project.get("full_name", "未知")
                    yield event.plain_result(f"📦 找到项目: {full_name}")
                    
                    # 下载项目
                    yield event.plain_result("📥 下载项目中...")
                    repo_path = await self.repo_downloader.download(full_name)
                    if not repo_path:
                        yield event.plain_result("❌ 项目下载失败")
                        return
                    
                    # 获取代码文件
                    dir_structure = self.repo_downloader.get_directory_structure(repo_path)
                    code_files = self.repo_downloader.get_code_files(repo_path, max_files=10)
                    local_files = {
                        "dir_structure": dir_structure,
                        "code_files": code_files
                    }
                    
                    # 分析师分析
                    yield event.plain_result("🤖 分析师评估中...")
                    analysis = await self.analyzer.analyze_project(project, local_files)
                    score = analysis.get("score", 0)
                    short_comment = analysis.get("short_comment", "")
                    
                    yield event.plain_result(f"📊 评分: {score}/100")
                    yield event.plain_result(f"💬 {short_comment}")
                    
                    # 如果分数>=50，保存并推送
                    if score >= 50:
                        self._analyzed_projects.add(full_name)
                        project["analysis"] = analysis
                        await self.data_store.add_project(project)
                        await self.data_store.update_analysis(full_name, analysis)
                        
                        # 推送到目标
                        yield event.plain_result(f"🚚 推送到 {len(self.delivery_targets)} 个目标...")
                        projects = await self.delivery_scheduler.trigger_now(targets=self.delivery_targets)
                        
                        if projects:
                            yield event.plain_result(f"✅ 已推送: {full_name}")
                        else:
                            yield event.plain_result("⚠️ 推送失败")
                    else:
                        yield event.plain_result(f"🗑️ 评分{score}低于50，已丢弃")
                        self.repo_downloader.delete(full_name)
                else:
                    # 有待推送的项目，直接推送
                    names = [p.get("full_name", "未知") for p in projects]
                    yield event.plain_result(f"✅ 已推送: {', '.join(names)}")
                    
            except Exception as e:
                logger.error(f"手动搬史失败: {e}")
                yield event.plain_result(f"❌ 搬史失败: {e}")

        else:
            yield event.plain_result(
                "📦 搬史指令\n"
                "━━━━━━━━━━━━\n"
                "/搬史 开始 - 启动自动搬史\n"
                "/搬史 停止 - 停止自动搬史\n"
                "/搬史 状态 - 查看状态\n"
                "/搬史 现在 - 立即搬一次\n"
                "/搬史测试 - 全流程测试（搜索+分析+推送）"
            )

    def _parse_delivery_targets(self, targets) -> list[dict]:
        """解析搬史目标列表，支持字符串格式
        
        支持格式:
        - 字符串: "adapter:type:id:name" (如 "aiocqhttp:group:123456:测试群")
        - 字典: {"adapter": "...", "type": "...", "id": "...", "name": "..."}
        """
        parsed = []
        
        # 处理 None 或空值
        if targets is None:
            return parsed
        
        # 处理字符串（如果是单个目标字符串）
        if isinstance(targets, str):
            if not targets.strip():
                return parsed
            # 如果是单个目标字符串，包装成列表
            if ":" in targets:
                targets = [targets]
            else:
                logger.warning(f"目标格式不正确，缺少冒号分隔符: {targets}")
                return parsed
        
        # 确保是可迭代对象
        try:
            iter(targets)
        except TypeError:
            logger.warning(f"目标类型不支持迭代: {type(targets).__name__}")
            return parsed
        
        for target in targets:
            if isinstance(target, dict):
                # 已经是字典格式，确保必要字段存在
                if target.get("id") and target.get("type"):
                    parsed.append({
                        "adapter": target.get("adapter", "aiocqhttp"),
                        "type": target.get("type", "group"),
                        "id": str(target.get("id")),
                        "name": target.get("name") or str(target.get("id")),
                        "platform": target.get("platform", target.get("adapter", "aiocqhttp")),
                    })
                else:
                    logger.warning(f"目标字典缺少必要字段(id/type): {target}")
            elif isinstance(target, str):
                # 格式: adapter:type:id:name
                parts = target.split(":")
                if len(parts) >= 3:
                    parsed.append({
                        "adapter": parts[0],
                        "type": parts[1],
                        "id": parts[2],
                        "name": parts[3] if len(parts) > 3 else parts[2],
                        "platform": parts[0],
                    })
                else:
                    logger.warning(f"目标字符串格式不正确(需要至少3段): {target}")
        
        return parsed

    @filter.command("搬史测试")
    async def cmd_delivery_test(self, event: AstrMessageEvent):
        """
        全流程测试：搜索一个项目 -> AI分析 -> 推送到当前群聊
        
        用法:
        /搬史测试 - 在当前群执行一次完整测试
        """
        # 获取当前群ID
        group_id = event.get_group_id()
        if not group_id:
            yield event.plain_result("❌ 请在群聊中使用此命令")
            return
        
        # 构建当前群作为目标
        delivery_targets = [{
            "adapter": "aiocqhttp",
            "type": "group", 
            "id": group_id,
            "name": f"当前群-{group_id}"
        }]
        
        yield event.plain_result(f"🧪 开始在当前群测试...\n群号: {group_id}")
        
        try:
            # 步骤1: 搜索项目（带去重）
            yield event.plain_result("🔍 步骤1/5: 搜索GitHub项目...")
            logger.info(f"[搬史测试] 开始搜索项目，当前已分析: {len(self._analyzed_projects)} 个")
            
            project = None
            async with GitHubClient(
                self.github_token, network_config=self.network_config
            ) as client:
                candidates = await client.search_chinese_projects(
                    count=5,
                    min_stars=self.github_min_stars,
                    exclude_names=self._analyzed_projects
                )

                for item in candidates:
                    full_name = item.get("full_name", "")
                    if full_name not in self._analyzed_projects:
                        owner, repo = full_name.split("/")
                        readme = await client.get_readme(owner, repo)
                        item["readme_content"] = readme
                        project = item
                        logger.info(f"[搬史测试] 选定新项目: {full_name}")
                        break
            
            if not project:
                yield event.plain_result("❌ 未找到新项目（所有项目都已分析过）")
                return
            
            full_name = project.get("full_name", "未知")
            yield event.plain_result(f"✅ 找到新项目: {full_name}")
            
            # 步骤2: 下载项目
            yield event.plain_result("📥 步骤2/5: 下载项目到本地...")
            logger.info(f"[搬史测试] 开始下载项目: {full_name}")
            
            repo_path = await self.repo_downloader.download(full_name)
            if not repo_path:
                yield event.plain_result("❌ 项目下载失败")
                return
            
            yield event.plain_result(f"✅ 项目下载完成")
            
            # 获取目录结构和代码文件
            dir_structure = self.repo_downloader.get_directory_structure(repo_path)
            code_files = self.repo_downloader.get_code_files(repo_path, max_files=10)
            logger.info(f"[搬史测试] 获取到 {len(code_files)} 个代码文件")
            
            # 步骤3: 分析员分析（正常人格）
            yield event.plain_result("🤖 步骤3/5: 分析员评估项目...")
            logger.info(f"[搬史测试] 开始分析员评估...")
            
            local_files = {
                "dir_structure": dir_structure,
                "code_files": code_files
            }
            
            analysis = await self.analyzer.analyze_project(project, local_files)
            score = analysis.get("score", 0)
            short_comment = analysis.get("short_comment", "")
            
            logger.info(f"[搬史测试] 分析员评估完成: {score}分")
            logger.info(f"[搬史测试] 评价: {short_comment}")
            yield event.plain_result(f"✅ 分析员评分: {score}/100")
            yield event.plain_result(f"💬 评价: {short_comment}")
            
            # 步骤4: 判断是否保存
            if score < 50:
                yield event.plain_result(f"⚠️ 步骤4/5: 评分低于50分，直接丢弃...")
                logger.info(f"[搬史测试] 项目评分{score}<50，删除项目")
                self.repo_downloader.delete(full_name)
                yield event.plain_result(f"🗑️ 已删除项目: {full_name}")
                return
            
            yield event.plain_result(f"✅ 步骤4/5: 评分达标，保存项目...")
            
            # 添加到已分析集合
            self._analyzed_projects.add(full_name)
            
            # 保存到数据存储（标记为待搬运）
            project["analysis"] = analysis
            await self.data_store.add_project(project)
            await self.data_store.update_analysis(full_name, analysis)
            
            # 步骤5: 品鉴师品鉴（AstrBot人格）并推送
            yield event.plain_result("🎭 步骤5/5: 品鉴师生成文案...")
            logger.info(f"[搬史测试] 开始品鉴师品鉴...")
            
            critic_output = await self.analyzer.criticize_project(project, analysis, local_files)
            logger.info(f"[搬史测试] 品鉴师文案生成完成")
            
            # 推送消息
            try:
                # 优先使用 event.unified_msg_origin，如果不存在则使用 event.session
                umo = getattr(event, 'unified_msg_origin', event.session)
                from astrbot.api.event import MessageChain
                chain = MessageChain().message(critic_output)
                await self.context.send_message(umo, chain)
                yield event.plain_result(f"✅ 已推送到当前群")
            except Exception as e:
                logger.error(f"推送失败: {e}")
                yield event.plain_result(f"❌ 推送失败: {e}")
            
            # 删除下载的项目（已搬运完成）
            logger.info(f"[搬史测试] 删除本地项目: {full_name}")
            self.repo_downloader.delete(full_name)
            
            # 测试完成
            yield event.plain_result(
                f"🎉 全流程测试完成！\n"
                f"━━━━━━━━━━━━\n"
                f"项目: {full_name}\n"
                f"评分: {score}/100\n"
                f"评价: {short_comment}\n\n"
                f"💡 该项目已添加到已分析列表"
            )
            
        except Exception as e:
            logger.exception("全流程测试失败")
            yield event.plain_result(f"❌ 测试失败: {e}")

    @filter.command("搬史配置")
    async def cmd_delivery_config(
        self, event: AstrMessageEvent, key: str = "", value: str = ""
    ):
        """
        搬史配置指令。

        用法:
        /搬史配置 添加群 <群ID> [名称]
        /搬史配置 移除群 <群ID>
        /搬史配置 间隔 <分钟>
        /搬史配置 数量 <数量>
        /搬史配置 列表
        """
        key = key.strip().lower()

        if key in ("添加群", "add"):
            if not value:
                yield event.plain_result("❌ 请提供群ID")
                return

            parts = value.split(maxsplit=1)
            group_id = parts[0]
            name = parts[1] if len(parts) > 1 else group_id

            # 添加到当前群
            if group_id == "本群":
                group_id = event.get_group_id()
                if not group_id:
                    yield event.plain_result("❌ 无法获取当前群ID")
                    return

            if self.delivery_scheduler.add_target(group_id, "group", name):
                yield event.plain_result(f"✅ 已添加群: {name}({group_id})")
            else:
                yield event.plain_result("⚠️ 该群已在列表中")

        elif key in ("移除群", "remove", "删除"):
            if not value:
                yield event.plain_result("❌ 请提供群ID")
                return

            group_id = value.strip()
            if self.delivery_scheduler.remove_target(group_id, "group"):
                yield event.plain_result(f"✅ 已移除群: {group_id}")
            else:
                yield event.plain_result("⚠️ 该群不在列表中")

        elif key in ("间隔", "interval"):
            try:
                minutes = int(value)
                if minutes < 5:
                    yield event.plain_result("❌ 间隔不能小于5分钟")
                    return
                self.delivery_scheduler.interval_minutes = minutes
                yield event.plain_result(f"✅ 搬史间隔已设置为 {minutes} 分钟")
            except ValueError:
                yield event.plain_result("❌ 请输入有效的数字")

        elif key in ("数量", "count"):
            try:
                count = int(value)
                if count < 1 or count > 10:
                    yield event.plain_result("❌ 数量范围1-10")
                    return
                self.delivery_scheduler.delivery_count = count
                yield event.plain_result(f"✅ 每次搬史数量已设置为 {count}")
            except ValueError:
                yield event.plain_result("❌ 请输入有效的数字")

        elif key in ("列表", "list", "目标"):
            targets = self.delivery_scheduler.targets
            if not targets:
                yield event.plain_result("📭 暂无推送目标")
                return

            msg = "📦 推送目标列表\n━━━━━━━━━━━━\n"
            for i, target in enumerate(targets, 1):
                t_type = "群" if target.get("type") == "group" else "私聊"
                name = target.get("name", "未命名")
                tid = target.get("id", "未知")
                msg += f"{i}. [{t_type}] {name} ({tid})\n"
            yield event.plain_result(msg)

        else:
            yield event.plain_result(
                "⚙️ 搬史配置指令\n"
                "━━━━━━━━━━━━\n"
                "/搬史配置 添加群 <群ID> [名称]\n"
                "/搬史配置 移除群 <群ID>\n"
                "/搬史配置 间隔 <分钟>\n"
                "/搬史配置 数量 <数量>\n"
                "/搬史配置 列表"
            )

    # ========== 搜索指令 ==========

    @filter.command("搜史")
    async def cmd_search(self, event: AstrMessageEvent, count: str = ""):
        """
        手动搜索GitHub项目。

        用法:
        /搜史 [数量] - 搜索指定数量项目
        /搜史 状态 - 查看搜索状态
        """
        if count.strip().lower() in ("状态", "status"):
            status = self.search_scheduler.get_status()
            yield event.plain_result(
                f"🔍 搜索状态\n"
                f"━━━━━━━━━━━━\n"
                f"启用: {'是' if status['enabled'] else '否'}\n"
                f"运行: {'是' if status['running'] else '否'}\n"
                f"间隔: {status['interval_hours']}小时\n"
                f"下次搜索: {status.get('next_run_time', '未安排')}"
            )
            return

        # 解析数量
        search_count = self.search_count
        if count:
            try:
                search_count = int(count)
                if search_count < 1 or search_count > 20:
                    yield event.plain_result("❌ 搜索数量范围1-20")
                    return
            except ValueError:
                pass

        yield event.plain_result(f"🔍 开始搜索GitHub，准备抓取 {search_count} 个新项目...")

        try:
            projects = await self.search_scheduler.trigger_now(count=search_count)

            if not projects:
                yield event.plain_result("⚠️ 没有找到新项目")
                return

            # 分析项目
            yield event.plain_result(f"🤖 正在用AI分析 {len(projects)} 个项目...")

            for project in projects:
                full_name = project.get("full_name")
                analysis = await self.analyzer.analyze_project(project)
                await self.data_store.update_analysis(full_name, analysis)

            # 显示结果
            msg = f"✅ 搜索完成！成功分析 {len(projects)} 个项目\n\n"
            for p in projects[:5]:
                analysis = p.get("analysis", {})
                level = analysis.get("shit_level", "未知")
                score = analysis.get("shit_score", 0)
                msg += f"📦 {p.get('full_name')} - 「{level}」({score}分)\n"

            if len(projects) > 5:
                msg += f"...还有 {len(projects) - 5} 个项目\n"

            yield event.plain_result(msg)

        except Exception as e:
            logger.exception("搜索失败")
            yield event.plain_result(f"❌ 搜索失败: {e}")

    # ========== 史库管理指令 ==========

    @filter.command("史库")
    async def cmd_repository(self, event: AstrMessageEvent, action: str = "", target: str = ""):
        """
        史库管理指令。

        用法:
        /史库 列表 - 列出所有项目
        /史库 查看 <项目名> - 查看项目详情
        /史库 删除 <项目名> - 删除项目
        /史库 黑名单 <项目名> - 拉黑项目
        /史库 统计 - 查看统计
        """
        action = action.strip().lower()

        if action in ("列表", "list", "ls"):
            projects = self.data_store.list_projects(limit=10)
            if not projects:
                yield event.plain_result("📭 史库为空")
                return

            msg = "📦 史库列表 (最近10个)\n━━━━━━━━━━━━\n"
            for p in projects:
                analysis = p.get("analysis", {})
                level = analysis.get("shit_level", "未评级")
                status = "✅" if p.get("status") == "delivered" else "⏳"
                msg += f"{status} {p.get('full_name')} [{level}]\n"

            stats = self.data_store.get_stats()
            msg += f"\n共 {stats['total_projects']} 个项目"
            yield event.plain_result(msg)

        elif action in ("查看", "view", "show"):
            if not target:
                yield event.plain_result("❌ 请提供项目名称，如: owner/repo")
                return

            project = self.data_store.get_project(target)
            if not project:
                yield event.plain_result(f"❌ 未找到项目: {target}")
                return

            yield event.plain_result(format_project_info(project))

        elif action in ("删除", "del", "remove"):
            if not target:
                yield event.plain_result("❌ 请提供项目名称")
                return

            if await self.data_store.remove_project(target):
                yield event.plain_result(f"✅ 已删除项目: {target}")
            else:
                yield event.plain_result(f"❌ 未找到项目: {target}")

        elif action in ("黑名单", "blacklist", "block"):
            if not target:
                yield event.plain_result("❌ 请提供项目名称")
                return

            await self.data_store.add_to_blacklist(target)
            yield event.plain_result(f"✅ 已将 {target} 加入黑名单")

        elif action in ("统计", "stats", "stat"):
            stats = self.data_store.get_stats()
            yield event.plain_result(format_shit_stats(stats))

        else:
            yield event.plain_result(
                "📦 史库管理指令\n"
                "━━━━━━━━━━━━\n"
                "/史库 列表 - 列出所有项目\n"
                "/史库 查看 <项目名> - 查看详情\n"
                "/史库 删除 <项目名> - 删除项目\n"
                "/史库 黑名单 <项目名> - 拉黑项目\n"
                "/史库 统计 - 查看统计"
            )

    # ========== 分析指令 ==========

    @filter.command("史评级")
    async def cmd_analyze(self, event: AstrMessageEvent, url: str = ""):
        """
        分析指定GitHub项目。

        用法:
        /史评级 <GitHub URL>
        例如: /史评级 https://github.com/torvalds/linux
        """
        if not url:
            yield event.plain_result(
                "🔍 史评级指令\n"
                "━━━━━━━━━━━━\n"
                "/史评级 <GitHub URL>\n"
                "例如: /史评级 https://github.com/torvalds/linux"
            )
            return

        # 解析URL
        match = re.search(r"github\.com/([^/]+)/([^/\s]+)", url)
        if not match:
            yield event.plain_result("❌ 无法解析GitHub URL，请使用标准格式")
            return

        owner, repo = match.groups()
        repo = repo.replace(".git", "")
        full_name = f"{owner}/{repo}"

        yield event.plain_result(f"🔍 正在分析项目: {full_name}...")

        try:
            # 获取项目信息（复用searcher中的client，避免重复创建）
            project_data = await self.searcher.get_project_with_readme(owner, repo)
            if not project_data:
                yield event.plain_result(f"❌ 无法获取项目信息: {full_name}")
                return

            # AI分析
            analysis = await self.analyzer.analyze_project(project_data)

            # 保存到数据存储
            project_data["analysis"] = analysis
            if await self.data_store.add_project(project_data):
                await self.data_store.update_analysis(full_name, analysis)

            # 显示结果
            score = analysis.get('score', 0)
            shit_level = ShitLevel.get_level_by_score(score)
            weird_parts = analysis.get('weird_parts', [])
            weird_parts_str = "、".join(weird_parts[:3]) if weird_parts else "暂无"

            msg = (
                f"📊 分析结果\n"
                f"━━━━━━━━━━━━\n"
                f"项目: {full_name}\n"
                f"评级: 「{shit_level}」\n"
                f"总分: {score}分\n"
                f"\n💬 短评:\n{analysis.get('short_comment', '暂无')}\n"
                f"\n🎭 抽象分析:\n{analysis.get('abstract_analysis', '暂无')}\n"
                f"\n🤣 整活潜力:\n{analysis.get('meme_potential', '暂无')}\n"
                f"\n💻 代码怪点:\n{analysis.get('code_weirdness', '暂无')}\n"
                f"\n🔍 抽象之处: {weird_parts_str}"
            )
            yield event.plain_result(msg)

        except Exception as e:
            logger.exception("分析失败")
            yield event.plain_result(f"❌ 分析失败: {e}")

    # ========== 设置指令 ==========

    @filter.command("搬史设置")
    async def cmd_settings(self, event: AstrMessageEvent, action: str = "", value: str = ""):
        """
        插件设置指令。

        用法:
        /搬史设置 模型 - 列出可用模型并选择
        /搬史设置 提供商 - 列出可用LLM提供商
        /搬史设置 查看 - 查看当前设置
        """
        action = action.strip().lower()

        if action in ("模型", "model"):
            # 获取所有提供商
            providers = self.context.get_all_providers()
            if not providers:
                yield event.plain_result("❌ 未配置任何LLM提供商，请先在WebUI中配置")
                return

            # 构建模型列表
            model_list = []
            for provider in providers:
                provider_id = getattr(provider, 'provider_id', 'unknown')
                current_model = getattr(provider, 'model_name', 'default')
                try:
                    models = await provider.get_models()
                    if models:
                        for model in models:
                            model_list.append({
                                "provider": provider_id,
                                "model": model,
                                "current": model == current_model
                            })
                except Exception as e:
                    logger.warning(f"获取提供商 {provider_id} 的模型列表失败: {e}")

            if not model_list:
                yield event.plain_result(
                    "⚠️ 无法获取模型列表\n"
                    "━━━━━━━━━━━━\n"
                    "请在WebUI的 provider 配置中查看可用模型"
                )
                return

            # 显示模型列表
            msg = "🤖 可用模型列表（仅供参考）\n━━━━━━━━━━━━\n"
            for i, item in enumerate(model_list[:20], 1):  # 最多显示20个
                current_mark = " ✅" if item["current"] else ""
                msg += f"{i}. {item['model']} ({item['provider']}){current_mark}\n"
            
            if len(model_list) > 20:
                msg += f"...还有 {len(model_list) - 20} 个模型\n"
            
            msg += (
                "\n💡 提示:\n"
                "模型已在WebUI的Provider配置中设置\n"
                "如需更换模型，请修改Provider配置"
            )
            yield event.plain_result(msg)

        elif action in ("提供商", "provider"):
            providers = self.context.get_all_providers()
            if not providers:
                yield event.plain_result("❌ 未配置任何LLM提供商")
                return

            msg = "🔌 可用LLM提供商\n━━━━━━━━━━━━\n"
            for i, provider in enumerate(providers, 1):
                provider_id = getattr(provider, 'provider_id', 'unknown')
                current_model = getattr(provider, 'model_name', 'default')
                msg += f"{i}. {provider_id} (当前模型: {current_model})\n"
            
            current_provider = self.llm_provider
            msg += f"\n📌 插件当前使用的提供商: {current_provider}"
            yield event.plain_result(msg)

        elif action in ("查看", "status", "config"):
            msg = (
                "⚙️ 当前设置\n"
                "━━━━━━━━━━━━\n"
                f"LLM提供商: {self.llm_provider}\n"
                f"AI人格: {self.analysis_persona or '插件内置meme风格'}\n"
                f"最小等级: {self.min_shit_level}\n"
                f"搜索语言: {self.search_language}\n"
                f"搜索间隔: {self.search_interval}小时\n"
                f"搬史间隔: {self.delivery_interval}分钟\n"
            )
            yield event.plain_result(msg)

        elif value:
            yield event.plain_result("❌ 未知设置项，使用 /搬史设置 查看帮助")
        else:
            yield event.plain_result(
                "⚙️ 搬史设置指令\n"
                "━━━━━━━━━━━━\n"
                "/搬史设置 模型 - 列出可用模型\n"
                "/搬史设置 提供商 - 列出可用提供商\n"
                "/搬史设置 查看 - 查看当前设置"
            )

    # ========== 生命周期 ==========

    async def terminate(self) -> None:
        """插件卸载时调用。"""
        logger.info("正在停止GitHub搬史专家插件...")

        # 安全地停止调度器（属性可能不存在如果初始化失败）
        if hasattr(self, 'search_scheduler'):
            await self.search_scheduler.stop()
        if hasattr(self, 'delivery_scheduler'):
            await self.delivery_scheduler.stop()
        if hasattr(self, 'cleanup_scheduler'):
            await self.cleanup_scheduler.stop()

        # 取消异步任务，避免内存泄漏
        if hasattr(self, '_scheduler_tasks'):
            for task in self._scheduler_tasks:
                if not task.done():
                    task.cancel()
                    try:
                        await task
                    except asyncio.CancelledError:
                        pass
            self._scheduler_tasks.clear()

        logger.info("GitHub搬史专家插件已停止")
