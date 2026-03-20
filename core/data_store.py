# -*- coding: utf-8 -*-
"""数据存储管理模块"""

from __future__ import annotations

import asyncio
import json
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from astrbot.api import logger

from ..utils.helpers import shit_level_to_score


class ShitDataStore:
    """
    JSON数据存储管理器
    
    负责项目数据的持久化、索引维护和统计
    数据存储于AstrBot的data目录下，而非插件目录
    """

    DEFAULT_FILENAME = "shit_detector_data.json"

    def __init__(self, data_dir: str | None = None, context=None) -> None:
        """
        初始化数据存储

        Args:
            data_dir: 数据目录路径，None则使用默认路径
            context: AstrBot上下文，用于获取标准数据目录
        """
        if data_dir:
            self.data_path = Path(data_dir)
        elif context and hasattr(context, 'get_data_dir'):
            # 优先使用AstrBot标准数据目录
            self.data_path = Path(context.get_data_dir()) / self.DEFAULT_FILENAME
        else:
            # 回退到相对路径
            self.data_path = Path("data") / self.DEFAULT_FILENAME

        self._data: dict[str, Any] = {}
        self._lock = asyncio.Lock()  # 用于保护并发写操作
        self._ensure_data_dir()
        self._load()

    def _ensure_data_dir(self) -> None:
        """确保数据目录存在"""
        self.data_path.parent.mkdir(parents=True, exist_ok=True)

    def _load(self) -> None:
        """从文件加载数据"""
        if self.data_path.exists():
            try:
                with open(self.data_path, "r", encoding="utf-8") as f:
                    self._data = json.load(f)
                logger.info(f"已加载数据文件: {self.data_path}")
            except json.JSONDecodeError as e:
                logger.error(f"数据文件损坏: {e}，创建新数据")
                self._init_empty_data_sync()
            except Exception as e:
                logger.error(f"加载数据失败: {e}")
                self._init_empty_data_sync()
        else:
            logger.info("数据文件不存在，创建新数据")
            self._init_empty_data_sync()

    def _init_empty_data_sync(self) -> None:
        """同步初始化空数据结构（用于构造函数和同步加载）"""
        self._data = {
            "metadata": {
                "version": "1.0.0",
                "created_at": datetime.now().isoformat(),
                "last_updated": datetime.now().isoformat(),
                "total_projects": 0,
                "delivered_count": 0,
            },
            "projects": {},
            "index": {
                "by_shit_level": {
                    "特别史": [],
                    "大史": [],
                    "中史": [],
                    "小史": [],
                    "不史": [],
                },
                "pending_delivery": [],
                "delivered": [],
                "blacklisted": [],
            },
            "stats": {
                "daily_search_count": 0,
                "daily_delivery_count": 0,
                "last_search_at": None,
                "last_delivery_at": None,
            },
        }
        self._save_sync()

    async def _init_empty_data(self) -> None:
        """异步初始化空数据结构（用于异步上下文）"""
        self._init_empty_data_sync()

    def _save_sync(self) -> bool:
        """
        同步保存数据到文件（用于构造函数）

        Returns:
            是否成功
        """
        try:
            self._data["metadata"]["last_updated"] = datetime.now().isoformat()
            with open(self.data_path, "w", encoding="utf-8") as f:
                json.dump(self._data, f, ensure_ascii=False, indent=2)
            return True
        except Exception as e:
            logger.error(f"保存数据失败: {e}")
            return False

    async def _save(self) -> bool:
        """
        保存数据到文件（非阻塞IO）

        Returns:
            是否成功
        """
        try:
            self._data["metadata"]["last_updated"] = datetime.now().isoformat()

            def _write():
                with open(self.data_path, "w", encoding="utf-8") as f:
                    json.dump(self._data, f, ensure_ascii=False, indent=2)

            loop = asyncio.get_event_loop()
            await loop.run_in_executor(None, _write)
            return True
        except Exception as e:
            logger.error(f"保存数据失败: {e}")
            return False

    async def add_project(self, project: dict[str, Any]) -> bool:
        """
        添加新项目

        Args:
            project: 项目数据，必须包含full_name

        Returns:
            是否添加成功（重复项目返回False）
        """
        async with self._lock:
            full_name = project.get("full_name")
            if not full_name:
                logger.warning("项目缺少full_name，无法添加")
                return False

            # 检查是否已存在
            if full_name in self._data["projects"]:
                logger.debug(f"项目已存在: {full_name}")
                return False

            # 检查是否在黑名单
            if full_name in self._data["index"]["blacklisted"]:
                logger.debug(f"项目在黑名单中: {full_name}")
                return False

            # 补充元数据
            project["id"] = str(uuid4())
            project["added_at"] = datetime.now().isoformat()
            project["status"] = "pending"  # pending/analyzed/delivered
            project["delivered_to"] = []
            project["delivered_count"] = 0
            project["downloaded"] = False  # 是否已下载代码
            project["downloaded_at"] = None  # 下载时间
            project["delivered_history"] = {}  # 搬运历史 {target_id: timestamp}

            # 存储项目
            self._data["projects"][full_name] = project
            self._data["index"]["pending_delivery"].append(full_name)
            self._data["metadata"]["total_projects"] += 1

            await self._save()
            logger.info(f"添加新项目: {full_name}")
            return True

    async def update_project_field(self, full_name: str, field: str, value: Any) -> bool:
        """
        更新项目指定字段

        Args:
            full_name: 项目完整名
            field: 字段名
            value: 字段值

        Returns:
            是否成功
        """
        async with self._lock:
            if full_name not in self._data["projects"]:
                return False

            self._data["projects"][full_name][field] = value
            await self._save()
            return True

    async def update_analysis(self, full_name: str, analysis: dict[str, Any]) -> bool:
        """
        更新项目分析结果

        Args:
            full_name: 项目完整名
            analysis: 分析结果

        Returns:
            是否成功
        """
        async with self._lock:
            if full_name not in self._data["projects"]:
                return False

            project = self._data["projects"][full_name]
            project["analysis"] = analysis
            project["analyzed_at"] = datetime.now().isoformat()
            project["status"] = "analyzed"

            # 更新索引：先移除所有旧等级索引（防止项目同时存在于多个等级列表中）
            for level_list in self._data["index"]["by_shit_level"].values():
                if full_name in level_list:
                    level_list.remove(full_name)

            # 添加新索引
            shit_level = analysis.get("shit_level", "不史")
            if full_name not in self._data["index"]["by_shit_level"].get(shit_level, []):
                self._data["index"]["by_shit_level"][shit_level].append(full_name)

            await self._save()
            logger.info(f"更新分析结果: {full_name} -> {shit_level}")
            return True

    def get_pending_delivery(self, count: int = 1, min_level: str = "小史") -> list[dict[str, Any]]:
        """
        获取待推送的项目

        Args:
            count: 获取数量
            min_level: 最小史等级

        Returns:
            项目列表
        """
        min_score = shit_level_to_score(min_level)
        pending = self._data["index"]["pending_delivery"]
        result = []

        for full_name in pending[:]:
            if len(result) >= count:
                break

            project = self._data["projects"].get(full_name)
            if not project:
                continue

            # 检查等级
            analysis = project.get("analysis", {})
            level = analysis.get("shit_level", "不史")
            if shit_level_to_score(level) >= min_score:
                result.append(project)

        return result

    async def mark_delivered(self, full_name: str, target_id: str) -> bool:
        """
        标记项目已推送到指定目标
        内部调用 mark_delivered_multi 实现

        Args:
            full_name: 项目完整名
            target_id: 目标ID

        Returns:
            是否成功
        """
        return await self.mark_delivered_multi(full_name, [target_id])

    async def mark_delivered_multi(self, full_name: str, target_ids: list[str]) -> bool:
        """
        原子性标记项目已推送到多个目标

        Args:
            full_name: 项目完整名
            target_ids: 目标ID列表

        Returns:
            是否成功
        """
        async with self._lock:
            if full_name not in self._data["projects"]:
                return False

            project = self._data["projects"][full_name]

            # 更新项目状态（批量）
            if "delivered_history" not in project:
                project["delivered_history"] = {}
            if "delivered_to" not in project:
                project["delivered_to"] = []

            for target_id in target_ids:
                if target_id not in project["delivered_to"]:
                    project["delivered_to"].append(target_id)
                # 记录搬运历史（永久保存，防止重复搬运）
                if target_id not in project["delivered_history"]:
                    project["delivered_history"][target_id] = datetime.now().isoformat()

            project["delivered_count"] += len(target_ids)
            project["status"] = "delivered"
            project["last_delivered_at"] = datetime.now().isoformat()
            if not project.get("first_delivered_at"):
                project["first_delivered_at"] = datetime.now().isoformat()

            # 更新索引
            if full_name in self._data["index"]["pending_delivery"]:
                self._data["index"]["pending_delivery"].remove(full_name)
            if full_name not in self._data["index"]["delivered"]:
                self._data["index"]["delivered"].append(full_name)

            # 更新统计
            self._data["metadata"]["delivered_count"] += len(target_ids)
            self._data["stats"]["daily_delivery_count"] += len(target_ids)
            self._data["stats"]["last_delivery_at"] = datetime.now().isoformat()

            await self._save()
            logger.info(f"标记已推送: {full_name} -> {target_ids}")
            return True

    async def add_to_blacklist(self, full_name: str) -> bool:
        """
        将项目加入黑名单
        如果项目已存在，会同时删除项目数据

        Args:
            full_name: 项目完整名

        Returns:
            是否成功
        """
        async with self._lock:
            # 如果项目已存在，先删除项目数据
            if full_name in self._data["projects"]:
                await self._remove_project_data(full_name)
                logger.info(f"删除已存在的项目数据: {full_name}")

            # 加入黑名单
            if full_name not in self._data["index"]["blacklisted"]:
                self._data["index"]["blacklisted"].append(full_name)
                await self._save()
                logger.info(f"加入黑名单: {full_name}")
            return True

    async def _remove_project_data(self, full_name: str) -> bool:
        """
        内部方法：删除项目数据（不加锁，需要在已加锁的上下文中调用）

        Args:
            full_name: 项目完整名

        Returns:
            是否成功
        """
        if full_name not in self._data["projects"]:
            return False

        # 从所有索引中移除
        for level_list in self._data["index"]["by_shit_level"].values():
            if full_name in level_list:
                level_list.remove(full_name)
        if full_name in self._data["index"]["pending_delivery"]:
            self._data["index"]["pending_delivery"].remove(full_name)
        if full_name in self._data["index"]["delivered"]:
            self._data["index"]["delivered"].remove(full_name)

        # 删除项目
        del self._data["projects"][full_name]
        self._data["metadata"]["total_projects"] -= 1

        return True

    async def remove_project(self, full_name: str) -> bool:
        """
        删除项目

        Args:
            full_name: 项目完整名

        Returns:
            是否成功
        """
        async with self._lock:
            if await self._remove_project_data(full_name):
                await self._save()
                logger.info(f"删除项目: {full_name}")
                return True
            return False

    async def mark_downloaded(self, full_name: str) -> bool:
        """
        标记项目已下载代码

        Args:
            full_name: 项目完整名

        Returns:
            是否成功
        """
        async with self._lock:
            if full_name not in self._data["projects"]:
                return False

            self._data["projects"][full_name]["downloaded"] = True
            self._data["projects"][full_name]["downloaded_at"] = datetime.now().isoformat()
            await self._save()
            logger.info(f"标记项目已下载: {full_name}")
            return True

    def get_expired_projects(self, days: int = 3) -> list[str]:
        """
        获取超过指定天数未搬运的项目

        Args:
            days: 过期天数，默认3天

        Returns:
            过期项目 full_name 列表
        """
        expired_projects = []
        now = datetime.now()

        for full_name, project in self._data["projects"].items():
            # 只检查已下载但未搬运的项目
            if not project.get("downloaded"):
                continue

            # 已搬运的项目不过期
            if project.get("status") == "delivered":
                continue

            downloaded_at_str = project.get("downloaded_at")
            if not downloaded_at_str:
                continue

            try:
                downloaded_at = datetime.fromisoformat(downloaded_at_str)
                elapsed = now - downloaded_at

                if elapsed.days >= days:
                    expired_projects.append(full_name)
            except (ValueError, TypeError):
                continue

        return expired_projects

    async def remove_project_completely(self, full_name: str) -> bool:
        """
        完全删除项目（包括本地代码、数据和索引）

        Args:
            full_name: 项目完整名

        Returns:
            是否成功
        """
        async with self._lock:
            if full_name not in self._data["projects"]:
                return False

            # 删除本地代码
            try:
                from ..utils.repo_downloader import RepoDownloader
                repo_downloader = RepoDownloader()
                repo_downloader.delete(full_name)
                logger.debug(f"删除本地代码: {full_name}")
            except Exception as e:
                logger.warning(f"删除本地代码失败: {e}")

            # 删除项目数据
            await self._remove_project_data(full_name)
            await self._save()
            logger.info(f"完全删除项目: {full_name}")
            return True

    def get_highest_score_projects(self, count: int = 1, min_level: str = "小史", target_id: str = None) -> list[dict[str, Any]]:
        """
        获取分数最高的待推送项目

        Args:
            count: 获取数量
            min_level: 最小史等级
            target_id: 目标ID，用于过滤已推送到该目标的项目

        Returns:
            按分数从高到低排序的项目列表（分数相同时随机排序）
        """
        import random

        min_score = shit_level_to_score(min_level)
        pending = self._data["index"]["pending_delivery"]
        candidates = []

        for full_name in pending:
            project = self._data["projects"].get(full_name)
            if not project:
                continue

            # 检查等级
            analysis = project.get("analysis", {})
            level = analysis.get("shit_level", "不史")
            score = analysis.get("score", 0)

            if shit_level_to_score(level) < min_score:
                continue

            # 如果指定了目标，检查是否已推送到该目标
            if target_id:
                delivered_history = project.get("delivered_history", {})
                if target_id in delivered_history:
                    continue

            candidates.append((project, score))

        # 按分数降序排序，分数相同时随机排序
        candidates.sort(key=lambda x: (x[1], random.random()), reverse=True)

        # 返回前 count 个
        return [project for project, score in candidates[:count]]

    def is_project_delivered_to_target(self, full_name: str, target_id: str) -> bool:
        """
        检查项目是否已推送到指定目标

        Args:
            full_name: 项目完整名
            target_id: 目标ID

        Returns:
            是否已推送
        """
        if full_name not in self._data["projects"]:
            return False

        project = self._data["projects"][full_name]
        delivered_history = project.get("delivered_history", {})
        return target_id in delivered_history

    async def record_delivery_to_target(self, full_name: str, target_id: str) -> bool:
        """
        记录项目已推送到指定目标

        Args:
            full_name: 项目完整名
            target_id: 目标ID

        Returns:
            是否成功
        """
        async with self._lock:
            if full_name not in self._data["projects"]:
                return False

            project = self._data["projects"][full_name]

            if "delivered_history" not in project:
                project["delivered_history"] = {}

            project["delivered_history"][target_id] = datetime.now().isoformat()
            await self._save()
            return True

    def get_project(self, full_name: str) -> dict[str, Any] | None:
        """
        获取项目详情

        Args:
            full_name: 项目完整名

        Returns:
            项目数据或None
        """
        return self._data["projects"].get(full_name)

    def list_projects(
        self, status: str | None = None, shit_level: str | None = None, limit: int = 20
    ) -> list[dict[str, Any]]:
        """
        列出项目

        Args:
            status: 状态过滤
            shit_level: 等级过滤
            limit: 返回数量限制

        Returns:
            项目列表
        """
        projects = list(self._data["projects"].values())

        if status:
            projects = [p for p in projects if p.get("status") == status]

        if shit_level:
            projects = [
                p for p in projects
                if p.get("analysis", {}).get("shit_level") == shit_level
            ]

        # 按添加时间倒序
        projects.sort(key=lambda x: x.get("added_at", ""), reverse=True)
        return projects[:limit]

    def get_stats(self) -> dict[str, Any]:
        """
        获取统计数据

        Returns:
            统计数据
        """
        by_level = {
            level: len(projects)
            for level, projects in self._data["index"]["by_shit_level"].items()
        }

        return {
            "total_projects": self._data["metadata"]["total_projects"],
            "delivered_count": self._data["metadata"]["delivered_count"],
            "pending_count": len(self._data["index"]["pending_delivery"]),
            "by_shit_level": by_level,
            "last_search_at": self._data["stats"]["last_search_at"],
            "last_delivery_at": self._data["stats"]["last_delivery_at"],
        }

    async def update_search_stats(self) -> None:
        """更新搜索统计"""
        async with self._lock:
            self._data["stats"]["daily_search_count"] += 1
            self._data["stats"]["last_search_at"] = datetime.now().isoformat()
            await self._save()
