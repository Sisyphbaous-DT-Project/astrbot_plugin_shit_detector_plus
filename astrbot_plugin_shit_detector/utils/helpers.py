# -*- coding: utf-8 -*-
"""辅助函数模块"""

from __future__ import annotations

from typing import Any


def truncate_readme(readme: str, max_length: int = 2000) -> str:
    """
    截断README内容，保留关键信息

    Args:
        readme: 原始README内容
        max_length: 最大长度

    Returns:
        截断后的内容
    """
    if not readme:
        return ""
    
    if len(readme) <= max_length:
        return readme

    # 保留开头和中间部分，跳过安装说明等
    # 策略：保留前30%和后20%
    head_len = int(max_length * 0.3)
    tail_len = int(max_length * 0.2)

    head = readme[:head_len]
    tail = readme[-tail_len:]

    return f"{head}\n\n... [内容已截断] ...\n\n{tail}"


def format_project_info(project: dict[str, Any]) -> str:
    """
    格式化项目信息为可读文本

    Args:
        project: 项目数据

    Returns:
        格式化后的文本
    """
    analysis = project.get("analysis", {})

    msg = (
        f"📦 项目详情\n"
        f"━━━━━━━━━━━━\n"
        f"名称: {project.get('full_name', '未知')}\n"
        f"描述: {project.get('description', '暂无描述')}\n"
        f"语言: {project.get('language') or '未知'}\n"
        f"⭐ Stars: {project.get('stargazers_count', 0)}\n"
        f"🍴 Forks: {project.get('forks_count', 0)}\n"
        f"\n📊 评级结果\n"
        f"等级: {analysis.get('shit_level', '未评级')}\n"
        f"总分: {analysis.get('shit_score', 0)}分\n"
        f"代码质量: {analysis.get('code_quality_score', 0)}分\n"
        f"猎奇尺度: {analysis.get('weirdness_score', 0)}分\n"
        f"抽象程度: {analysis.get('abstract_score', 0)}分\n"
        f"\n💬 点评:\n{analysis.get('summary', '暂无点评')}\n"
        f"\n🔗 链接: {project.get('html_url', '')}"
    )

    return msg


def format_shit_stats(stats: dict[str, Any]) -> str:
    """
    格式化统计数据

    Args:
        stats: 统计数据

    Returns:
        格式化后的文本
    """
    by_level = stats.get("by_shit_level", {})

    msg = (
        f"📊 史库统计\n"
        f"━━━━━━━━━━━━\n"
        f"总项目数: {stats.get('total_projects', 0)}\n"
        f"已推送: {stats.get('delivered_count', 0)}\n"
        f"待推送: {stats.get('pending_count', 0)}\n"
        f"\n📈 等级分布\n"
        f"特别史: {by_level.get('特别史', 0)}\n"
        f"大史: {by_level.get('大史', 0)}\n"
        f"中史: {by_level.get('中史', 0)}\n"
        f"小史: {by_level.get('小史', 0)}\n"
        f"不史: {by_level.get('不史', 0)}\n"
    )

    if stats.get("last_search_at"):
        msg += f"\n🔍 上次搜索: {stats['last_search_at']}"
    if stats.get("last_delivery_at"):
        msg += f"\n📦 上次推送: {stats['last_delivery_at']}"

    return msg


def shit_level_to_score(level: str) -> int:
    """
    将史等级转换为分数

    Args:
        level: 等级字符串

    Returns:
        分数(0-4)
    """
    levels = {
        "特别史": 4,
        "大史": 3,
        "中史": 2,
        "小史": 1,
        "不史": 0,
    }
    return levels.get(level, 0)


def score_to_shit_level(score: int) -> str:
    """
    将分数转换为史等级

    Args:
        score: 分数(0-100)

    Returns:
        等级字符串
    """
    if score >= 90:
        return "特别史"
    elif score >= 70:
        return "大史"
    elif score >= 40:
        return "中史"
    elif score >= 20:
        return "小史"
    else:
        return "不史"


def generate_delivery_text(project: dict[str, Any]) -> str:
    """
    生成推送文案（模板方式）

    Args:
        project: 项目数据

    Returns:
        文案文本
    """
    analysis = project.get("analysis", {})
    level = analysis.get("shit_level", "未知")
    score = analysis.get("shit_score", 0)
    summary = analysis.get("summary", "")

    templates = {
        "特别史": [
            f"🚨 发现传世经典！{project.get('full_name')} 被评为「{level}」({score}分)！\n{summary}\n🔗 {project.get('html_url')}",
            f"💎 今日神作推荐！{project.get('full_name')} - {level}级神码！\n{summary}\n🔗 {project.get('html_url')}",
        ],
        "大史": [
            f"😱 离谱他妈给离谱开门！{project.get('full_name')} 荣获「{level}」称号({score}分)！\n{summary}\n🔗 {project.get('html_url')}",
            f"🎪 抽象艺术鉴赏！{project.get('full_name')} - {level}级作品！\n{summary}\n🔗 {project.get('html_url')}",
        ],
        "中史": [
            f"🤔 有点东西！{project.get('full_name')} 获评「{level}」({score}分)\n{summary}\n🔗 {project.get('html_url')}",
            f"📦 新货上架！{project.get('full_name')} - {level}级代码\n{summary}\n🔗 {project.get('html_url')}",
        ],
        "小史": [
            f"📝 小槽点报道：{project.get('full_name')} ({level}级)\n{summary}\n🔗 {project.get('html_url')}",
            f"☕ 茶余饭后：{project.get('full_name')} 被评为{level}\n{summary}\n🔗 {project.get('html_url')}",
        ],
        "不史": [
            f"📋 正常项目记录：{project.get('full_name')}\n{summary}\n🔗 {project.get('html_url')}",
        ],
    }

    import random
    texts = templates.get(level, templates["中史"])
    return random.choice(texts)
