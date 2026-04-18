# -*- coding: utf-8 -*-
"""网络配置相关类和工具"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass
class GitHubNetworkConfig:
    """
    GitHub网络访问统一配置类
    
    用于统一配置GitHub HTTP请求和git clone的代理行为
    """
    
    proxy_url: str = ""
    use_env_proxy: bool = False
    clone_timeout_seconds: int = 120
    request_timeout_seconds: int = 30
    
    @classmethod
    def from_config(cls, config: dict[str, Any]) -> "GitHubNetworkConfig":
        """
        从插件配置字典创建网络配置对象
        
        Args:
            config: 插件配置字典
            
        Returns:
            GitHubNetworkConfig实例
        """
        return cls(
            proxy_url=(config.get("github_proxy_url", "") or "").strip(),
            use_env_proxy=bool(config.get("github_use_env_proxy", False)),
            clone_timeout_seconds=int(config.get("github_clone_timeout_seconds", 120)),
            request_timeout_seconds=int(config.get("github_request_timeout_seconds", 30)),
        )
    
    def get_proxy_for_http(self) -> str | None:
        """
        获取HTTP请求使用的代理URL
        
        Returns:
            代理URL，如无代理配置则返回None
        """
        return self.proxy_url if self.proxy_url else None
    
    def get_git_proxy_config(self) -> dict[str, str]:
        """
        获取git命令的代理配置参数
        
        返回可作为git -c参数的代理配置字典
        
        Returns:
            git配置参数字典，如 {"http.proxy": "http://127.0.0.1:7890", ...}
        """
        if not self.proxy_url:
            return {}
        
        return {
            "http.proxy": self.proxy_url,
            "https.proxy": self.proxy_url,
        }
    
    def get_env_proxy(self) -> dict[str, str]:
        """
        获取环境变量代理配置
        
        Returns:
            环境变量字典，可用于 subprocess 的环境变量注入
        """
        env_vars = {}
        
        if self.proxy_url:
            env_vars.update({
                "http_proxy": self.proxy_url,
                "https_proxy": self.proxy_url,
                "HTTP_PROXY": self.proxy_url,
                "HTTPS_PROXY": self.proxy_url,
            })
        elif self.use_env_proxy:
            # 如果启用环境代理但未设置显式代理，则从系统环境读取
            import os
            for key in ["http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY"]:
                if value := os.environ.get(key):
                    env_vars[key] = value
        
        return env_vars
    
    def __repr__(self) -> str:
        """安全的字符串表示（不暴露敏感信息）"""
        proxy_status = "已启用" if self.proxy_url else ("从环境变量" if self.use_env_proxy else "未启用")
        return (
            f"GitHubNetworkConfig("
            f"proxy={proxy_status}, "
            f"clone_timeout={self.clone_timeout_seconds}s, "
            f"request_timeout={self.request_timeout_seconds}s)"
        )
