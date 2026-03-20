# -*- coding: utf-8 -*-
"""
常量定义模块

集中管理插件中使用的各种常量和阈值
"""

from __future__ import annotations


class ShitLevel:
    """史等级定义"""

    SPECIAL = "特别史"
    LARGE = "大史"
    MEDIUM = "中史"
    SMALL = "小史"
    NONE = "不史"

    ALL_LEVELS = [SPECIAL, LARGE, MEDIUM, SMALL, NONE]

    # 分数阈值
    SCORE_THRESHOLDS = {
        SPECIAL: (90, 100),
        LARGE: (70, 89),
        MEDIUM: (40, 69),
        SMALL: (20, 39),
        NONE: (0, 19),
    }

    @classmethod
    def get_level_by_score(cls, score: int) -> str:
        """根据分数获取等级"""
        for level, (min_score, max_score) in cls.SCORE_THRESHOLDS.items():
            if min_score <= score <= max_score:
                return level
        return cls.NONE


class ConfigDefaults:
    """配置默认值"""

    # LLM配置
    LLM_PROVIDER = "default"
    ANALYSIS_MODEL = ""

    # GitHub配置
    GITHUB_MIN_STARS = 10
    GITHUB_SEARCH_ENABLED = True
    GITHUB_SEARCH_INTERVAL_HOURS = 24
    GITHUB_SEARCH_COUNT = 10
    GITHUB_SEARCH_LANGUAGE = "zh"

    # 分析配置
    MIN_SHIT_LEVEL = ShitLevel.SMALL

    # 搬史配置
    DELIVERY_ENABLED = False
    DELIVERY_INTERVAL_MINUTES = 60
    DELIVERY_COUNT = 1
    DELIVERY_USE_DEFAULT_PERSONA = True


class Limits:
    """各种限制值"""

    # 搜索数量限制
    MIN_SEARCH_COUNT = 1
    MAX_SEARCH_COUNT = 20

    # 推送数量限制
    MIN_DELIVERY_COUNT = 1
    MAX_DELIVERY_COUNT = 10

    # 间隔时间限制（分钟）
    MIN_DELIVERY_INTERVAL = 5
    MAX_DELIVERY_INTERVAL = 1440  # 24小时

    # README预览最大长度
    MAX_README_PREVIEW_LENGTH = 2000

    # 项目列表默认限制
    DEFAULT_PROJECT_LIST_LIMIT = 20


# 评级体系说明
RATING_SYSTEM = """
【评级体系】（史的大小）：
- 特别史(90-100分): 传世经典，让人怀疑作者精神状态，值得供起来的神作
- 大史(70-89分): 极其离谱，代码和思想都很超前，一般人理解不了
- 中史(40-69分): 有点抽象，但有可取之处，属于能跑就行
- 小史(20-39分): 勉强正常，只是有些小槽点
- 不史(0-19分): 正常项目，不值得品鉴
"""
