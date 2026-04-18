# -*- coding: utf-8 -*-
"""项目下载和代码分析模块"""

from __future__ import annotations

import asyncio
import os
import shutil
from pathlib import Path
from typing import TYPE_CHECKING, Any

from astrbot.api import logger

if TYPE_CHECKING:
    from ..core.network_config import GitHubNetworkConfig


class RepoDownloader:
    """GitHub项目下载器"""

    def __init__(
        self,
        base_dir: str = "data/shit_detector_repos",
        network_config: GitHubNetworkConfig | None = None,
    ) -> None:
        """
        初始化下载器

        Args:
            base_dir: 项目下载存放的基础目录
            network_config: 网络配置对象（可选，包含代理和超时设置）
        """
        self.base_dir = Path(base_dir)
        self.base_dir.mkdir(parents=True, exist_ok=True)
        self.network_config = network_config
        logger.info(f"项目下载目录: {self.base_dir.absolute()}")

    def _get_repo_path(self, full_name: str) -> Path:
        """获取项目本地路径"""
        safe_name = full_name.replace("/", "_")
        return self.base_dir / safe_name

    def _get_git_clone_command(
        self, repo_url: str, repo_path: Path, branch: str | None = None
    ) -> list[str]:
        """
        构建git clone命令

        Args:
            repo_url: 仓库URL
            repo_path: 本地路径
            branch: 分支名（可选）

        Returns:
            命令参数列表
        """
        cmd = ["git", "clone", "--depth", "1"]

        # 添加代理配置
        if self.network_config and self.network_config.proxy_url:
            proxy_url = self.network_config.proxy_url
            cmd.extend([
                "-c", f"http.proxy={proxy_url}",
                "-c", f"https.proxy={proxy_url}",
            ])

        if branch:
            cmd.extend(["--branch", branch])

        cmd.extend([repo_url, str(repo_path)])
        return cmd

    def _get_clone_timeout(self) -> int:
        """获取克隆超时时间（秒）"""
        if self.network_config:
            return self.network_config.clone_timeout_seconds
        return 120

    def _get_env_for_clone(self) -> dict[str, str] | None:
        """
        获取git clone需要的环境变量

        Returns:
            环境变量字典，如无特殊配置则返回None表示使用当前环境
        """
        if not self.network_config:
            return None

        # 获取代理环境变量
        proxy_env = self.network_config.get_env_proxy()

        if proxy_env:
            # 合并当前环境和代理变量
            env = os.environ.copy()
            env.update(proxy_env)
            return env

        return None

    def _log_clone_error(self, full_name: str, stderr: str, is_second_try: bool = False) -> None:
        """
        分析并记录clone错误

        Args:
            full_name: 项目全名
            stderr: git标准错误输出
            is_second_try: 是否是第二次尝试（回退默认分支）
        """
        stderr_lower = stderr.lower()

        # 分类错误
        if "timeout" in stderr_lower or "unable to access" in stderr_lower and "timed out" in stderr_lower:
            logger.error(f"❌ 克隆超时: {full_name}")
            logger.error(f"   提示: 请检查网络连接或增加超时时间设置")
        elif "proxy" in stderr_lower or "407" in stderr_lower or "access denied" in stderr_lower:
            logger.error(f"❌ 代理错误: {full_name}")
            logger.error(f"   提示: 请检查代理配置是否正确")
        elif "not found" in stderr_lower or "could not resolve host" in stderr_lower:
            logger.error(f"❌ 仓库不存在或无法访问: {full_name}")
        elif "authentication failed" in stderr_lower or "401" in stderr_lower:
            logger.error(f"❌ 认证失败: {full_name}")
            logger.error(f"   提示: 该仓库可能需要身份验证")
        elif "couldn't find remote ref" in stderr_lower or "invalid ref" in stderr_lower:
            if not is_second_try:
                logger.warning(f"指定分支不存在: {full_name}")
            else:
                logger.error(f"❌ 仓库无可用分支: {full_name}")
        elif stderr.strip():
            logger.error(f"❌ 克隆失败 [{full_name}]: {stderr[:500]}")
        else:
            logger.error(f"❌ 克隆失败，返回码非0: {full_name}")

        # 如果配置了代理但仍然失败，给出提示
        if self.network_config and self.network_config.proxy_url and "proxy" not in stderr_lower:
            logger.debug(f"   当前使用的是代理: {self.network_config.proxy_url}")

    async def download(self, full_name: str, branch: str = "main") -> Path | None:
        """
        下载GitHub项目

        Args:
            full_name: 项目全名 (owner/repo)
            branch: 分支名

        Returns:
            本地路径，失败返回None
        """
        repo_path = self._get_repo_path(full_name)
        repo_url = f"https://github.com/{full_name}.git"
        timeout_seconds = self._get_clone_timeout()

        if repo_path.exists():
            logger.info(f"删除已存在的项目目录: {repo_path}")
            shutil.rmtree(repo_path)

        try:
            logger.info(f"开始克隆项目: {full_name}")
            logger.info(f"  仓库地址: {repo_url}")
            logger.info(f"  本地路径: {repo_path}")
            logger.info(f"  超时时间: {timeout_seconds}秒")
            if self.network_config and self.network_config.proxy_url:
                proxy_display = self.network_config.proxy_url.replace("//", "//***:***@") if "@" in self.network_config.proxy_url else self.network_config.proxy_url
                logger.info(f"  代理设置: 已启用 ({proxy_display})")

            # 构建clone命令
            cmd = self._get_git_clone_command(repo_url, repo_path, branch)
            env = self._get_env_for_clone()

            # 使用异步子进程，避免阻塞事件循环
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env=env,
            )

            try:
                stdout, stderr = await asyncio.wait_for(
                    proc.communicate(),
                    timeout=timeout_seconds
                )
            except asyncio.TimeoutError:
                proc.kill()
                try:
                    await proc.wait()
                except:
                    pass
                logger.error(f"❌ 克隆超时: {full_name}")
                logger.error(f"   提示: 当前超时时间为{timeout_seconds}秒，可在配置中调整 github_clone_timeout_seconds")
                # 清理可能部分下载的目录
                if repo_path.exists():
                    shutil.rmtree(repo_path, ignore_errors=True)
                return None

            if proc.returncode == 0:
                logger.info(f"✅ 项目克隆成功: {full_name}")
                size = self._get_dir_size(repo_path)
                logger.info(f"  项目大小: {size:.2f} MB")
                return repo_path
            else:
                stderr_str = stderr.decode('utf-8', errors='ignore')
                self._log_clone_error(full_name, stderr_str, is_second_try=False)

                # 清理失败的目录
                if repo_path.exists():
                    shutil.rmtree(repo_path, ignore_errors=True)

                # 尝试不指定分支克隆
                logger.warning(f"尝试使用默认分支克隆...")
                cmd = self._get_git_clone_command(repo_url, repo_path, branch=None)

                proc = await asyncio.create_subprocess_exec(
                    *cmd,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                    env=env,
                )

                try:
                    stdout, stderr = await asyncio.wait_for(
                        proc.communicate(),
                        timeout=timeout_seconds
                    )
                except asyncio.TimeoutError:
                    proc.kill()
                    try:
                        await proc.wait()
                    except:
                        pass
                    logger.error(f"❌ 默认分支克隆超时: {full_name}")
                    if repo_path.exists():
                        shutil.rmtree(repo_path, ignore_errors=True)
                    return None

                if proc.returncode == 0:
                    logger.info(f"✅ 项目克隆成功(默认分支): {full_name}")
                    size = self._get_dir_size(repo_path)
                    logger.info(f"  项目大小: {size:.2f} MB")
                    return repo_path
                else:
                    stderr_str = stderr.decode('utf-8', errors='ignore')
                    self._log_clone_error(full_name, stderr_str, is_second_try=True)
                    if repo_path.exists():
                        shutil.rmtree(repo_path, ignore_errors=True)
                    return None

        except Exception as e:
            logger.error(f"❌ 克隆异常: {full_name} - {e}")
            if repo_path.exists():
                shutil.rmtree(repo_path, ignore_errors=True)
            return None

    def _get_dir_size(self, path: Path) -> float:
        """获取目录大小(MB)"""
        total = 0
        for dirpath, dirnames, filenames in os.walk(path):
            if '.git' in dirpath:
                continue
            for f in filenames:
                fp = Path(dirpath) / f
                if fp.exists():
                    total += fp.stat().st_size
        return total / (1024 * 1024)

    def get_code_files(self, repo_path: Path, max_files: int = 20) -> list[dict[str, Any]]:
        """
        获取项目中的代码文件

        Args:
            repo_path: 项目本地路径
            max_files: 最大文件数

        Returns:
            文件列表，包含路径和内容
        """
        code_files = []
        code_extensions = {
            '.py', '.js', '.ts', '.java', '.go', '.rs', '.cpp', '.c', '.h',
            '.rb', '.php', '.swift', '.kt', '.scala', '.r', '.m', '.mm',
            '.vue', '.jsx', '.tsx', '.html', '.css', '.scss', '.less',
        }
        
        skip_dirs = {'.git', 'node_modules', '__pycache__', '.venv', 'venv', 
                     'dist', 'build', '.idea', '.vscode', 'target', 'vendor'}

        logger.info(f"扫描代码文件: {repo_path.name}")

        for root, dirs, files in os.walk(repo_path):
            dirs[:] = [d for d in dirs if d not in skip_dirs]

            for file in files:
                if len(code_files) >= max_files:
                    break

                file_path = Path(root) / file
                ext = file_path.suffix.lower()

                if ext in code_extensions:
                    try:
                        content = file_path.read_text(encoding='utf-8', errors='ignore')[:5000]
                        rel_path = file_path.relative_to(repo_path)
                        
                        code_files.append({
                            "path": str(rel_path),
                            "content": content,
                            "size": file_path.stat().st_size,
                        })
                        logger.debug(f"  读取文件: {rel_path}")
                    except Exception as e:
                        logger.warning(f"  读取文件失败: {file_path} - {e}")

        logger.info(f"  找到 {len(code_files)} 个代码文件")
        return code_files

    def get_directory_structure(self, repo_path: Path, max_depth: int = 3) -> str:
        """
        获取目录结构

        Args:
            repo_path: 项目本地路径
            max_depth: 最大深度

        Returns:
            目录结构字符串
        """
        skip_dirs = {'.git', 'node_modules', '__pycache__', '.venv', 'venv', 
                     'dist', 'build', '.idea', '.vscode'}
        
        lines = [f"📁 {repo_path.name}/"]
        
        for root, dirs, files in os.walk(repo_path):
            depth = len(Path(root).relative_to(repo_path).parts)
            if depth >= max_depth:
                dirs[:] = []
                continue
            
            dirs[:] = [d for d in dirs if d not in skip_dirs]
            
            indent = "  " * (depth + 1)
            for d in sorted(dirs):
                lines.append(f"{indent}📁 {d}/")
            for f in sorted(files)[:10]:
                if not f.startswith('.'):
                    lines.append(f"{indent}📄 {f}")
            if len(files) > 10:
                lines.append(f"{indent}  ... 还有 {len(files) - 10} 个文件")

        return "\n".join(lines)

    def delete(self, full_name: str) -> bool:
        """
        删除本地项目

        Args:
            full_name: 项目全名

        Returns:
            是否成功
        """
        repo_path = self._get_repo_path(full_name)
        if repo_path.exists():
            try:
                shutil.rmtree(repo_path)
                logger.info(f"🗑️ 已删除项目: {full_name}")
                return True
            except Exception as e:
                logger.error(f"❌ 删除失败: {full_name} - {e}")
                return False
        return True

    def cleanup_all(self) -> None:
        """清理所有下载的项目"""
        if self.base_dir.exists():
            try:
                shutil.rmtree(self.base_dir)
                self.base_dir.mkdir(parents=True, exist_ok=True)
                logger.info("🧹 已清理所有下载的项目")
            except Exception as e:
                logger.error(f"❌ 清理失败: {e}")
