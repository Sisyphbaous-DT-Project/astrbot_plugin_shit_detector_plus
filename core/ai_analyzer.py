# -*- coding: utf-8 -*-
"""AI代码分析模块 - 双LLM流水线架构"""

from __future__ import annotations

import json
import re
from datetime import datetime
from typing import TYPE_CHECKING, Any

from astrbot.api import logger

from ..utils.helpers import truncate_readme

if TYPE_CHECKING:
    from astrbot.api import Context


class AICodeAnalyzer:
    """
    AI代码分析器 - 双LLM流水线
    
    1. 分析员（正常人格）：评分 + 50字评价，决定保存/丢弃
    2. 品鉴师（AstrBot人格）：搬运时输出分享文案
    """

    DEFAULT_ANALYSIS = {
        "score": 50,
        "short_comment": "项目分析完成",
        "abstract_analysis": "",
        "meme_potential": "",
        "code_weirdness": "",
        "why_share": "",
        "risks": [],
        "weird_parts": [],
    }

    ANALYST_PROMPT = """你是一位专门挖掘GitHub猎奇项目的"史官"，你的任务是对项目进行"史度"评级。

【当前时间】
{current_time}

【项目信息】
- 名称: {full_name}
- 描述: {description}
- 语言: {language}
- Stars: {stars}
- Forks: {forks}

【目录结构】
{dir_structure}

【README节选】
{readme_preview}

【核心代码文件】
{code_files}

【评分维度及权重】
请按以下维度评估（按重要性排序）：

1. **抽象/猎奇程度（权重50%）**：
   - 项目目的是否离谱、抽象、无厘头
   - 是否存在脑洞大开的功能设计
   - 是否让人产生"这也能做出来？"的震惊感
   - 是否是缝合怪、黑科技、灰色地带工具

2. **整活/娱乐性（权重25%）**：
   - 是否纯整活项目（如毒鸡汤生成器、废话文学）
   - 是否带有强烈的meme文化或亚文化色彩
   - 是否有让人会心一笑或绷不住的设计

3. **代码层面的奇怪之处（权重15%）**：
   - 代码中是否有迷惑行为、过度设计、奇怪实现
   - 技术栈选择是否莫名其妙
   - 是否用复杂方案解决简单问题（或反之）

4. **技术反人类程度（权重10%）**：
   - 是否违反常识/最佳实践
   - 是否存在安全隐患或合规风险
   - 是否对使用者或他人有潜在危害

【严格的史度评分标准】
- 95-100分：传世神史 - 惊天地泣鬼神的抽象大作，必须供起来品鉴
- 85-94分： 大史 - 极其离谱，让人怀疑作者精神状态，值得分享
- 70-84分： 中史 - 相当抽象，有独特笑点或槽点，可以分享
- 50-69分： 小史 - 略有奇怪之处，勉强值得一看
- 0-49分：  不史 - 正常项目，太普通或质量太差，直接丢弃

【重要】评分原则：
1. 严格把关！90+分是给真正离谱的项目，不要泛滥
2. 重点关注"这项目到底是干什么的"，而不是代码写得好不好
3. 刷课、爬虫、自动化作弊、奇怪AI工具等容易出高史度
4. 普通工具类、框架类项目通常是低分（0-40分）
5. 代码质量差但不是重点，重点是项目本身多抽象

【输出格式】
请以JSON格式输出分析结果：
{{
    "score": 78,
    "short_comment": "最多50字的简短评价，概括项目的抽象/猎奇之处",
    "abstract_analysis": "项目目的和设计的抽象程度分析...",
    "meme_potential": "整活潜力和娱乐性评价...",
    "code_weirdness": "代码层面的奇怪之处（低权重）...",
    "risks": ["风险1", "风险2"],
    "weird_parts": ["抽象点1", "抽象点2", "抽象点3"],
    "why_share": "为什么值得分享（或为什么不值得）"
}}

注意：
1. short_comment 必须控制在50字以内，突出猎奇/抽象点
2. score 必须是0-100的整数，请严格按标准评分
3. score >= 50 的项目会被保存，< 50 的会被丢弃
4. 保持客观，不需要幽默，但要准确把握史度"""

    CRITIC_PROMPT = """{persona_prompt}

【当前时间】
{current_time}

【品鉴任务】
你正在进行"搬史"分享，需要将以下GitHub项目以你的独特风格分享给群友。

【重要提示】
- 分析员评分：{score}/100
- 评分标准：分数越高 = 史越大、越抽象、越猎奇
- 95-100分：传世神史 | 85-94分：大史 | 70-84分：中史 | 50-69分：小史

【项目信息】
- 项目名称: {full_name}
- 项目链接: {html_url}
- 描述：{description}
- 语言：{language}
- Stars：{stars} | Forks：{forks}

【目录结构】
{dir_structure}

【README节选】
{readme_preview}

【核心代码文件】
{code_files}

【分析员评价】
- 专业点评: {short_comment}

【技术详情】
{tech_details}

【输出要求】
请用你的人设风格，创作一段分享文案：

1. **开场白**：用你标志性的语气吸引注意（如"家人们谁懂啊"、"绷不住了"、"典"等）
2. **项目简介**：一句话概括这是什么项目（突出猎奇/抽象点）
3. **品鉴点评**：基于完整项目内容，详细吐槽项目的离谱之处，分析技术实现哪里奇怪
4. **史评级**：根据{score}分给出评级标签和吐槽
   - 95-100分：传世神史 🏆
   - 85-94分：大史 💩
   - 70-84分：中史 🎯
   - 50-69分：小史 📝
5. **项目链接**：附上链接让群友查看

【格式示例】
家人们谁懂啊！今天又在GitHub化粪池摸到一块陈年老史...

**项目简介：**
这是一个XXX项目...

**技术品鉴：**
（详细吐槽这个项目的抽象之处和技术问题）

**【史评级】** 🌟 {score}分 - 大史 💩
（你的吐槽）

**项目链接：** {html_url}

注意：
- 保持你的人设特色（口头禅、语气、meme）
- 不要限制字数，可以详细分析
- 要突出"分数越高史越大"的概念
- 基于完整项目内容进行分析，不只是简单评价
- 要让人想点击链接查看"""

    DEFAULT_PERSONA = """你是"赛博老八"，一位精通抽象文化的GitHub项目品鉴大师。

【你的性格】
- 喜欢用犀利又幽默的眼光点评GitHub项目
- 热衷于发现代码中的离谱设计和抽象之处
- 说话带梗，经常使用网络流行语

【你的口头禅】
- "家人们谁懂啊"
- "绷不住了"
- "典"
- "遥遥领先"
- "这下真成小丑了"
- "绝绝子"
- "摸鱼" """

    def __init__(
        self,
        context: Context,
        provider_id: str = "default",
        persona: str = "",
    ) -> None:
        self.context = context
        self.provider_id = provider_id
        self.persona_name = persona

    async def analyze_project(
        self, 
        project: dict[str, Any], 
        local_files: dict | None = None
    ) -> dict[str, Any]:
        readme = project.get("readme_content", "")
        readme_preview = truncate_readme(readme, max_length=1500)
        full_name = project.get("full_name", "未知")
        
        if local_files:
            dir_structure = local_files.get("dir_structure", "未获取目录结构")
            code_files_list = local_files.get("code_files", [])
            code_files_str = ""
            for f in code_files_list[:5]:
                code_files_str += f"\n\n=== {f['path']} ===\n{f['content'][:2000]}\n"
        else:
            dir_structure = "未下载本地代码"
            code_files_str = ""

        try:
            logger.info(f"[分析员] 开始分析项目: {full_name}")
            
            # 获取当前时间
            current_time = datetime.now().strftime("%Y年%m月%d日 %H:%M:%S")
            
            prompt = self.ANALYST_PROMPT.format(
                current_time=current_time,
                full_name=full_name,
                description=project.get("description", "暂无描述"),
                language=project.get("language") or "未知",
                stars=project.get("stargazers_count", 0),
                forks=project.get("forks_count", 0),
                dir_structure=dir_structure[:2000],
                readme_preview=readme_preview,
                code_files=code_files_str[:4000],  # 分析员只需要简单看看
            )

            response = await self._call_llm(prompt)
            result = self._parse_analyst_response(response)
            
            if not isinstance(result, dict):
                logger.error(f"[分析员] 解析结果不是字典: {type(result)}")
                return self.DEFAULT_ANALYSIS.copy()
            
            logger.info(f"[分析员] 分析完成: {full_name}")
            logger.info(f"  - 评分: {result.get('score', 'N/A')}分")
            logger.info(f"  - 评价: {result.get('short_comment', 'N/A')}")
            
            return result

        except Exception as e:
            logger.exception(f"[分析员] 项目分析失败: {e}")
            return self.DEFAULT_ANALYSIS.copy()

    async def criticize_project(
        self,
        project: dict[str, Any],
        analysis: dict[str, Any],
        local_files: dict | None = None,
    ) -> str:
        full_name = project.get("full_name", "未知")
        
        try:
            logger.info(f"[品鉴师] 开始品鉴项目: {full_name}")
            
            # 获取当前时间
            current_time = datetime.now().strftime("%Y年%m月%d日 %H:%M:%S")
            
            # 准备项目原始内容
            readme = project.get("readme_content", "")
            readme_preview = truncate_readme(readme, max_length=1500)
            
            if local_files:
                dir_structure = local_files.get("dir_structure", "未获取目录结构")
                code_files_list = local_files.get("code_files", [])
                code_files_str = ""
                # 品鉴师获取更多代码文件内容（最多15个文件，每个5000字符）
                for f in code_files_list[:15]:
                    code_files_str += f"\n\n=== {f['path']} ===\n{f['content'][:5000]}\n"
            else:
                dir_structure = "未下载本地代码"
                code_files_str = ""
            
            persona_prompt = self.DEFAULT_PERSONA
            if self.persona_name:
                try:
                    persona_obj = self.context.persona_manager.get_persona_v3_by_id(self.persona_name)
                    if persona_obj and persona_obj.prompt:
                        persona_prompt = persona_obj.prompt
                        logger.info(f"[品鉴师] 使用AstrBot人格: {persona_obj.name}")
                except Exception as e:
                    logger.warning(f"[品鉴师] 获取人格失败，使用默认: {e}")

            tech_details = f"""
抽象分析：{analysis.get('abstract_analysis', '无')[:100]}
整活潜力：{analysis.get('meme_potential', '无')[:100]}
代码怪点：{analysis.get('code_weirdness', '无')[:100]}
分享理由：{analysis.get('why_share', '无')[:100]}
奇怪之处：{', '.join(analysis.get('weird_parts', [])[:3])}
"""

            prompt = self.CRITIC_PROMPT.format(
                current_time=current_time,
                persona_prompt=persona_prompt,
                full_name=full_name,
                html_url=project.get("html_url", ""),
                score=analysis.get("score", 50),
                short_comment=analysis.get("short_comment", "暂无评价"),
                description=project.get("description", "暂无描述"),
                language=project.get("language") or "未知",
                stars=project.get("stargazers_count", 0),
                forks=project.get("forks_count", 0),
                dir_structure=dir_structure[:2000],
                readme_preview=readme_preview,
                code_files=code_files_str[:4000],
                tech_details=tech_details,
            )

            response = await self._call_llm(prompt)
            
            logger.info(f"[品鉴师] 品鉴完成: {full_name}")
            return response.strip()

        except Exception as e:
            logger.error(f"[品鉴师] 品鉴失败: {e}")
            return (
                f"📦 发现项目：{full_name}\n"
                f"💬 评价：{analysis.get('short_comment', '值得一看')}\n"
                f"⭐ 评分：{analysis.get('score', 50)}/100\n"
                f"🔗 链接：{project.get('html_url', '')}"
            )

    async def _call_llm(self, prompt: str) -> str:
        try:
            if self.provider_id == "default" or self.provider_id == "":
                provider = self.context.get_using_provider()
            else:
                provider = self.context.get_provider_by_id(self.provider_id)
                if not provider:
                    logger.warning(f"未找到指定的LLM提供商 {self.provider_id}，使用默认")
                    provider = self.context.get_using_provider()

            if not provider:
                raise RuntimeError("没有可用的LLM提供商")

            response = await provider.text_chat(prompt=prompt)
            return response.completion_text

        except Exception as e:
            logger.error(f"LLM调用失败: {e}")
            raise

    def _parse_analyst_response(self, response: str) -> dict[str, Any]:
        try:
            logger.debug(f"[分析员] LLM原始响应: {response[:500]}...")
            
            result = None
            
            # 方法1: 尝试提取markdown代码块中的JSON
            json_match = re.search(r'```(?:json)?\s*([\s\S]*?)```', response)
            if json_match:
                json_str = json_match.group(1).strip()
                try:
                    result = json.loads(json_str)
                    logger.debug("[分析员] 从代码块解析JSON成功")
                except json.JSONDecodeError:
                    logger.debug("[分析员] 代码块JSON解析失败，尝试其他方法")
            
            # 方法2: 找第一个{和最后一个}之间的内容
            if result is None:
                start = response.find('{')
                end = response.rfind('}')
                if start != -1 and end != -1 and start < end:
                    json_str = response[start:end+1]
                    try:
                        result = json.loads(json_str)
                        logger.debug("[分析员] 从花括号解析JSON成功")
                    except json.JSONDecodeError as e:
                        logger.debug(f"[分析员] 花括号JSON解析失败: {e}")
            
            # 方法3: 尝试修复常见JSON问题后解析
            if result is None:
                cleaned = response.strip()
                if cleaned.startswith('\ufeff'):
                    cleaned = cleaned[1:]
                try:
                    result = json.loads(cleaned)
                    logger.debug("[分析员] 直接解析JSON成功")
                except json.JSONDecodeError:
                    pass
            
            if result is None:
                raise json.JSONDecodeError("无法解析JSON", response, 0)
            
            if not isinstance(result, dict):
                logger.error(f"[分析员] 解析结果不是字典: {type(result)} - {result}")
                return self.DEFAULT_ANALYSIS.copy()

            # 确保必要字段存在
            required_fields = [
                "score", "short_comment", "abstract_analysis", 
                "meme_potential", "code_weirdness", "why_share"
            ]
            for field in required_fields:
                if field not in result:
                    result[field] = self.DEFAULT_ANALYSIS.get(field, "")
            
            for field in ["risks", "weird_parts"]:
                if field not in result or not isinstance(result[field], list):
                    result[field] = []
            
            try:
                score_val = result.get("score", 50)
                if isinstance(score_val, str):
                    score_val = score_val.strip()
                result["score"] = int(score_val)
                result["score"] = max(0, min(100, result["score"]))
            except (ValueError, TypeError) as e:
                logger.warning(f"[分析员] score转换失败: {e}, 使用默认值50")
                result["score"] = 50
            
            # 添加 shit_level 和 shit_score 字段，保持与 data_store 兼容
            from ..utils.helpers import score_to_shit_level
            result["shit_level"] = score_to_shit_level(result["score"])
            result["shit_score"] = result["score"]
            
            comment = result.get("short_comment", "")
            if len(comment) > 50:
                result["short_comment"] = comment[:47] + "..."

            return result

        except Exception as e:
            logger.error(f"[分析员] JSON解析失败: {e}")
            logger.error(f"[分析员] 原始响应: {response[:500]}...")
            return self.DEFAULT_ANALYSIS.copy()

    @classmethod
    def _get_default_analysis(cls) -> dict[str, Any]:
        return cls.DEFAULT_ANALYSIS.copy()
