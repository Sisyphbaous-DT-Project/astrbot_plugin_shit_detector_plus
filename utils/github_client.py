# -*- coding: utf-8 -*-
"""GitHub API客户端模块"""

from __future__ import annotations

import base64
import time
from typing import TYPE_CHECKING, Any

import aiohttp
from astrbot.api import logger

if TYPE_CHECKING:
    from ..core.network_config import GitHubNetworkConfig


class GitHubClient:
    """GitHub API异步客户端"""

    BASE_URL = "https://api.github.com"
    RAW_URL = "https://raw.githubusercontent.com"
    TRENDING_URL = "https://github.com/trending"

    def __init__(
        self,
        token: str | None = None,
        network_config: GitHubNetworkConfig | None = None,
    ) -> None:
        """
        初始化GitHub客户端

        Args:
            token: GitHub Personal Access Token（可选）
            network_config: 网络配置对象（可选，包含代理和超时设置）
        """
        self.token = token
        self.network_config = network_config
        self.session: aiohttp.ClientSession | None = None
        self.headers = {
            "Accept": "application/vnd.github.v3+json",
            "User-Agent": "AstrBot-ShitDetector/1.0",
        }
        if token:
            self.headers["Authorization"] = f"token {token}"

    async def __aenter__(self) -> GitHubClient:
        """异步上下文管理器入口"""
        # 获取超时设置
        timeout_seconds = 30
        trust_env = False
        if self.network_config:
            timeout_seconds = self.network_config.request_timeout_seconds
            trust_env = self.network_config.use_env_proxy

        timeout = aiohttp.ClientTimeout(total=timeout_seconds)
        self.session = aiohttp.ClientSession(
            headers=self.headers,
            timeout=timeout,
            trust_env=trust_env,
        )
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        """异步上下文管理器出口"""
        if self.session:
            await self.session.close()
            self.session = None

    def _log_error(self, context: str, error: Exception, url: str = "") -> None:
        """
        统一记录错误日志，根据异常类型给出友好提示

        Args:
            context: 错误上下文描述
            error: 异常对象
            url: 请求的URL（可选）
        """
        url_info = f" [{url}]" if url else ""

        if isinstance(error, aiohttp.ClientConnectorError):
            logger.error(f"GitHub {context}连接失败: 无法连接到服务器{url_info}")
            if self.network_config and (self.network_config.proxy_url or self.network_config.use_env_proxy):
                logger.error(f"  提示: 当前已启用代理，请检查代理配置是否正确")
            else:
                logger.error(f"  提示: 可能需要配置代理才能访问GitHub，请在插件设置中配置github_proxy_url")
        elif isinstance(error, aiohttp.ServerTimeoutError):
            logger.error(f"GitHub {context}请求超时{url_info}")
            if self.network_config:
                logger.error(f"  提示: 当前超时时间为{self.network_config.request_timeout_seconds}秒，可在配置中调整")
        elif isinstance(error, aiohttp.ClientError) and "proxy" in str(error).lower():
            logger.error(f"GitHub {context}代理错误: {error}{url_info}")
            logger.error(f"  提示: 请检查配置的代理地址是否正确")
        elif isinstance(error, aiohttp.ClientError):
            logger.error(f"GitHub {context}请求异常: {error}{url_info}")
        else:
            logger.error(f"GitHub {context}未知异常: {error}{url_info}")

    def _get_proxy(self) -> str | None:
        """
        获取代理URL

        Returns:
            代理URL或None
        """
        if self.network_config:
            return self.network_config.get_proxy_for_http()
        return None

    async def _request(
        self, endpoint: str, params: dict[str, Any] | None = None
    ) -> dict[str, Any] | None:
        """
        发送HTTP GET请求

        Args:
            endpoint: API端点
            params: 查询参数

        Returns:
            响应JSON数据，失败返回None

        Raises:
            RuntimeError: 如果未使用上下文管理器创建session
        """
        if not self.session:
            raise RuntimeError(
                "GitHubClient必须使用上下文管理器（async with）或确保session已创建"
            )

        url = f"{self.BASE_URL}{endpoint}"
        proxy = self._get_proxy()

        try:
            async with self.session.get(url, params=params, proxy=proxy) as response:
                if response.status == 200:
                    return await response.json()
                elif response.status == 401:
                    logger.error("GitHub API 401未授权: Token无效或已过期，请检查配置的GitHub Token")
                    return None
                elif response.status == 403:
                    remaining = response.headers.get("X-RateLimit-Remaining")
                    reset_time = response.headers.get("X-RateLimit-Reset")
                    if remaining == "0":
                        reset_str = "未知时间"
                        if reset_time:
                            reset_dt = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(int(reset_time)))
                            reset_str = reset_dt
                        logger.error(f"GitHub API速率限制已达到上限，将在 {reset_str} 后重置，建议配置Token以提高限制")
                    else:
                        logger.warning(f"GitHub API 403禁止访问: 可能是权限不足或IP被限制")
                    return None
                elif response.status == 404:
                    logger.warning(f"GitHub API 404未找到: 请求的资源不存在 [{url}]")
                    return None
                elif response.status == 500:
                    logger.warning(f"GitHub API 500服务器错误: 请稍后重试 [{url}]")
                    return None
                elif response.status == 502:
                    logger.warning(f"GitHub API 502网关错误: GitHub服务可能暂时不可用 [{url}]")
                    return None
                else:
                    logger.warning(f"GitHub API请求失败: HTTP {response.status} [{url}]")
                    return None
        except aiohttp.ClientConnectorError as e:
            self._log_error("API", e, url)
            return None
        except aiohttp.ServerTimeoutError as e:
            self._log_error("API", e, url)
            return None
        except aiohttp.ClientError as e:
            self._log_error("API", e, url)
            return None
        except Exception as e:
            logger.error(f"GitHub API未知异常: {e} [{url}]")
            return None

    async def search_repositories(
        self,
        query: str = "",
        language: str = "",
        min_stars: int = 10,
        sort: str = "updated",
        order: str = "desc",
        per_page: int = 30,
        page: int = 1,
    ) -> list[dict[str, Any]]:
        """
        搜索GitHub仓库

        Args:
            query: 搜索关键词
            language: 编程语言过滤
            min_stars: 最小Star数
            sort: 排序方式
            order: 排序顺序
            per_page: 每页结果数
            page: 页码

        Returns:
            仓库列表
        """
        search_query = query if query else ""
        if language and language != "any":
            search_query += f" language:{language}"
        if min_stars > 0:
            search_query += f" stars:>={min_stars}"

        params = {
            "q": search_query.strip() or "stars:>=10",
            "sort": sort,
            "order": order,
            "per_page": per_page,
            "page": page,
        }

        result = await self._request("/search/repositories", params)
        if result and "items" in result:
            return result["items"]
        return []

    async def get_repository(self, owner: str, repo: str) -> dict[str, Any] | None:
        """
        获取仓库详情

        Args:
            owner: 仓库所有者
            repo: 仓库名

        Returns:
            仓库详情
        """
        return await self._request(f"/repos/{owner}/{repo}")

    async def get_readme(self, owner: str, repo: str) -> str:
        """
        获取仓库README内容

        Args:
            owner: 仓库所有者
            repo: 仓库名

        Returns:
            README内容，失败返回空字符串
        """
        readme_data = await self._request(f"/repos/{owner}/{repo}/readme")
        if readme_data and "content" in readme_data:
            try:
                content = base64.b64decode(readme_data["content"]).decode("utf-8")
                return content
            except Exception as e:
                logger.warning(f"解码README失败: {e}")

        return await self._get_raw_readme(owner, repo)

    async def _get_raw_readme(self, owner: str, repo: str) -> str:
        """
        从raw.githubusercontent.com获取README

        Args:
            owner: 仓库所有者
            repo: 仓库名

        Returns:
            README内容
        """
        if not self.session:
            raise RuntimeError(
                "GitHubClient必须使用上下文管理器（async with）或确保session已创建"
            )

        default_branch = "main"
        try:
            repo_info = await self._request(f"/repos/{owner}/{repo}")
            if repo_info:
                default_branch = repo_info.get("default_branch", "main")
        except Exception as e:
            logger.debug(f"获取仓库默认分支失败，使用默认'main': {e}")

        # 获取超时设置
        timeout_seconds = 10
        if self.network_config:
            timeout_seconds = min(self.network_config.request_timeout_seconds, 30)

        proxy = self._get_proxy()
        filenames = ["README.md", "readme.md", "README.MD", "Readme.md"]
        branches = [default_branch, "main", "master"]

        for branch in branches:
            for filename in filenames:
                url = f"{self.RAW_URL}/{owner}/{repo}/{branch}/{filename}"
                try:
                    async with self.session.get(
                        url,
                        timeout=aiohttp.ClientTimeout(total=timeout_seconds),
                        proxy=proxy,
                    ) as response:
                        if response.status == 200:
                            return await response.text()
                except aiohttp.ClientConnectorError as e:
                    self._log_error("README", e, url)
                    return ""  # 连接失败就不用继续尝试了
                except aiohttp.ServerTimeoutError as e:
                    self._log_error("README", e, url)
                    return ""  # 超时也不用继续了
                except Exception:
                    pass  # 其他错误继续尝试

        return ""

    async def get_trending_repositories(
        self, language: str = "", since: str = "daily"
    ) -> list[dict[str, Any]]:
        """
        获取Trending仓库（通过搜索API模拟）

        Args:
            language: 编程语言
            since: 时间范围 daily/weekly/monthly

        Returns:
            热门仓库列表
        """
        from datetime import datetime, timedelta

        if since == "daily":
            date_from = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
        elif since == "weekly":
            date_from = (datetime.now() - timedelta(days=7)).strftime("%Y-%m-%d")
        elif since == "monthly":
            date_from = (datetime.now() - timedelta(days=30)).strftime("%Y-%m-%d")
        else:
            date_from = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")

        query_parts = [f"pushed:>{date_from}", "stars:>50"]
        if language and language != "any":
            query_parts.append(f"language:{language}")

        params = {
            "q": " ".join(query_parts),
            "sort": "stars",
            "order": "desc",
            "per_page": 30,
        }

        result = await self._request("/search/repositories", params)
        if result and "items" in result:
            return result["items"]
        return []

    async def search_chinese_projects(
        self, count: int = 10, min_stars: int = 10, exclude_names: set | None = None
    ) -> list[dict[str, Any]]:
        """
        搜索中文项目（优先策略）

        Args:
            count: 需要获取的数量
            min_stars: 最小Star数
            exclude_names: 已分析过的项目名集合（去重）

        Returns:
            项目列表
        """
        projects = []
        exclude_names = exclude_names or set()
        
        chinese_keywords = [
            "工具", "框架", "系统", "平台", "助手", "引擎", "库", "组件",
            "爬虫", "机器人", "自动化", "可视化", "监控", "管理",
            "聊天", "游戏", "商城", "博客", "论坛", "网盘", "播放器",
            "AI", "人工智能", "机器学习", "深度学习", "区块链", "Web3",
            "搞笑", "有趣", "沙雕", "离谱", "抽象", "整活", "摸鱼",
            "教程", "案例", "Demo", "示例", "脚手架", "模板",
            "微信", "QQ", "抖音", "B站", "知乎", "微博",
            "小说", "音乐", "视频", "图片", "地图", "天气",
            "股票", "基金", "比特币", "挖矿", "抢购", "秒杀",
            "破解", "越狱", "翻墙", "科学上网", "VPN",
            "毒鸡汤", "彩虹屁", "语录", "生成器",
        ]
        
        logger.info(f"开始搜索中文项目，目标: {count} 个，已排除: {len(exclude_names)} 个")

        for keyword in chinese_keywords:
            if len(projects) >= count * 3:
                break
            
            results = await self.search_repositories(
                query=keyword, min_stars=min_stars, per_page=10
            )
            
            for item in results:
                full_name = item.get("full_name", "")
                if full_name in exclude_names:
                    logger.debug(f"跳过已分析项目: {full_name}")
                    continue
                if item not in projects:
                    projects.append(item)
                    logger.debug(f"找到新项目: {full_name}")
                if len(projects) >= count * 3:
                    break

        if len(projects) < count:
            logger.info(f"关键词搜索不足，补充Trending项目...")
            trending = await self.get_trending_repositories(since="weekly")
            for item in trending:
                full_name = item.get("full_name", "")
                if full_name in exclude_names:
                    continue
                if item not in projects and item.get("stargazers_count", 0) >= min_stars:
                    projects.append(item)
                if len(projects) >= count:
                    break

        final_projects = projects[:count]
        logger.info(f"搜索完成，找到 {len(final_projects)} 个新项目")
        return final_projects
