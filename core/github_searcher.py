# -*- coding: utf-8 -*-
"""GitHub搜索模块"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from astrbot.api import logger

from ..utils.github_client import GitHubClient

if TYPE_CHECKING:
    from .data_store import ShitDataStore
    from ..core.network_config import GitHubNetworkConfig


class GitHubSearcher:
    """
    GitHub项目搜索器
    
    负责搜索GitHub项目、获取README、并存储到数据仓库
    """

    def __init__(
        self,
        data_store: ShitDataStore,
        token: str | None = None,
        min_stars: int = 10,
        network_config: GitHubNetworkConfig | None = None,
    ) -> None:
        """
        初始化搜索器

        Args:
            data_store: 数据存储
            token: GitHub Token
            min_stars: 最小Star数
            network_config: 网络配置对象（可选，包含代理和超时设置）
        """
        self.data_store = data_store
        self.token = token
        self.min_stars = min_stars
        self.network_config = network_config

    async def search(
        self,
        count: int = 10,
        language: str = "zh",
    ) -> list[dict[str, Any]]:
        """
        搜索GitHub项目

        Args:
            count: 需要获取的项目数
            language: 优先语言

        Returns:
            成功添加的项目列表
        """
        added_projects = []

        async with GitHubClient(
            self.token, network_config=self.network_config
        ) as client:
            # 根据语言策略选择搜索方式
            if language == "zh":
                candidates = await client.search_chinese_projects(
                    count=count * 2,  # 多搜索一些，过滤后可能不够
                    min_stars=self.min_stars,
                )
            else:
                candidates = await client.search_repositories(
                    query="",
                    language=language if language != "any" else "",
                    min_stars=self.min_stars,
                    per_page=count * 2,
                )

            logger.info(f"搜索到 {len(candidates)} 个候选项目")

            # 尝试添加项目（先获取README确保数据完整）
            for item in candidates:
                if len(added_projects) >= count:
                    break

                # 构造项目数据
                project = self._format_project_data(item)
                full_name = project["full_name"]

                # 先获取README确保数据完整
                try:
                    owner, repo = full_name.split("/")
                    readme = await client.get_readme(owner, repo)
                    project["readme_content"] = readme
                except Exception as e:
                    logger.warning(f"获取README失败 {full_name}: {e}")
                    project["readme_content"] = ""

                # 添加到数据存储（README已包含在project中）
                if await self.data_store.add_project(project):
                    added_projects.append(project)
                    logger.info(f"成功添加项目: {full_name}")

        # 更新搜索统计
        await self.data_store.update_search_stats()

        logger.info(f"本次搜索成功添加 {len(added_projects)} 个新项目")
        return added_projects

    def _format_project_data(self, item: dict[str, Any]) -> dict[str, Any]:
        """
        格式化GitHub API返回的项目数据

        Args:
            item: GitHub API返回的原始数据

        Returns:
            格式化后的项目数据
        """
        return {
            "github_id": item.get("id"),
            "full_name": item.get("full_name"),
            "name": item.get("name"),
            "owner": item.get("owner", {}).get("login"),
            "description": item.get("description") or "暂无描述",
            "html_url": item.get("html_url"),
            "language": item.get("language"),
            "stargazers_count": item.get("stargazers_count", 0),
            "forks_count": item.get("forks_count", 0),
            "open_issues_count": item.get("open_issues_count", 0),
            "created_at": item.get("created_at"),
            "updated_at": item.get("updated_at"),
            "pushed_at": item.get("pushed_at"),
            "topics": item.get("topics", []),
            "license": item.get("license", {}).get("name") if item.get("license") else None,
        }

    async def analyze_and_store(
        self,
        count: int = 10,
        language: str = "zh",
    ) -> list[dict[str, Any]]:
        """
        搜索并返回项目（供AI分析前使用）

        Args:
            count: 数量
            language: 语言

        Returns:
            项目列表
        """
        return await self.search(count=count, language=language)

    async def get_project_with_readme(self, owner: str, repo: str) -> dict[str, Any] | None:
        """
        获取项目及其README内容

        Args:
            owner: 仓库所有者
            repo: 仓库名

        Returns:
            包含readme_content的项目数据，失败返回None
        """
        async with GitHubClient(
            self.token, network_config=self.network_config
        ) as client:
            project_data = await client.get_repository(owner, repo)
            if not project_data:
                return None

            # 格式化数据保持与search方法一致
            project = self._format_project_data(project_data)
            readme = await client.get_readme(owner, repo)
            project["readme_content"] = readme
            return project
