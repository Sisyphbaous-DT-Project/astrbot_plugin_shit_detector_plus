# -*- coding: utf-8 -*-
"""项目下载和代码分析模块"""

from __future__ import annotations

import asyncio
import os
import shutil
from pathlib import Path
from typing import Any

from astrbot.api import logger


class RepoDownloader:
    """GitHub项目下载器"""

    def __init__(self, base_dir: str = "data/shit_detector_repos") -> None:
        """
        初始化下载器

        Args:
            base_dir: 项目下载存放的基础目录
        """
        self.base_dir = Path(base_dir)
        self.base_dir.mkdir(parents=True, exist_ok=True)
        logger.info(f"项目下载目录: {self.base_dir.absolute()}")

    def _get_repo_path(self, full_name: str) -> Path:
        """获取项目本地路径"""
        safe_name = full_name.replace("/", "_")
        return self.base_dir / safe_name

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

        if repo_path.exists():
            logger.info(f"删除已存在的项目目录: {repo_path}")
            shutil.rmtree(repo_path)

        try:
            logger.info(f"开始克隆项目: {full_name}")
            logger.info(f"  仓库地址: {repo_url}")
            logger.info(f"  本地路径: {repo_path}")

            # 使用异步子进程，避免阻塞事件循环
            proc = await asyncio.create_subprocess_exec(
                "git", "clone", "--depth", "1", "--branch", branch, repo_url, str(repo_path),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            
            try:
                stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=120)
            except asyncio.TimeoutError:
                proc.kill()
                logger.error(f"❌ 克隆超时: {full_name}")
                return None

            if proc.returncode == 0:
                logger.info(f"✅ 项目克隆成功: {full_name}")
                size = self._get_dir_size(repo_path)
                logger.info(f"  项目大小: {size:.2f} MB")
                return repo_path
            else:
                logger.warning(f"指定分支克隆失败，尝试默认分支...")
                proc = await asyncio.create_subprocess_exec(
                    "git", "clone", "--depth", "1", repo_url, str(repo_path),
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                )
                
                try:
                    stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=120)
                except asyncio.TimeoutError:
                    proc.kill()
                    logger.error(f"❌ 克隆超时: {full_name}")
                    return None
                
                if proc.returncode == 0:
                    logger.info(f"✅ 项目克隆成功(默认分支): {full_name}")
                    size = self._get_dir_size(repo_path)
                    logger.info(f"  项目大小: {size:.2f} MB")
                    return repo_path
                else:
                    logger.error(f"❌ 克隆失败: {stderr.decode()[:500]}")
                    return None

        except Exception as e:
            logger.error(f"❌ 克隆异常: {full_name} - {e}")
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
