# -*- coding: utf-8 -*-
"""AI代码分析模块 - 双LLM流水线架构"""

from __future__ import annotations

import json
import re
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
        "structure_analysis": "",
        "code_quality": "",
        "functionality": "",
        "issues": [],
        "risks": [],
        "weird_parts": [],
    }

    # ========== 第一步：分析员 Prompt（正常人格，专业评分）==========
    ANALYST_PROMPT = """你是一位资深的代码审查专家，请对以下GitHub项目进行客观、专业的技术分析并评分。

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

【任务要求】
请从以下维度进行客观专业的技术分析：

1. **项目结构**：代码组织方式、目录结构、模块划分
2. **代码质量**：代码规范、可读性、潜在Bug、安全隐患
3. **功能意图**：项目主要功能、目标用户、使用场景
4. **技术亮点**：值得肯定的技术选择
5. **问题与风险**：代码问题、安全风险、合规性问题、奇怪的设计

【评分标准】
- 90-100分：传世经典，极其离谱或极其优秀，值得分享
- 70-89分：非常有趣，有明显特色或严重问题，值得分享
- 50-69分：有一定特点，可以分享
- 0-49分：普通项目或质量太低，不值得分享（将直接丢弃）

【输出格式】
请以JSON格式输出分析结果：
{{
    "score": 78,
    "short_comment": "最多50字的简短评价，概括项目特点和问题",
    "structure_analysis": "项目结构评价...",
    "code_quality": "代码质量评价...",
    "functionality": "功能意图分析...",
    "tech_highlights": ["亮点1", "亮点2"],
    "issues": ["问题1", "问题2"],
    "risks": ["风险1", "风险2"],
    "weird_parts": ["奇怪的设计1", "奇怪的设计2"]
}}

注意：
1. short_comment 必须控制在50字以内
2. score 必须是0-100的整数
3. score >= 50 的项目会被保存，< 50 的会被丢弃
4. 保持专业客观，不需要幽默"""

    # ========== 第二步：品鉴师 Prompt（AstrBot人格，分享文案）==========
    CRITIC_PROMPT = """{persona_prompt}

【品鉴任务】
你正在进行"搬史"分享，需要将以下GitHub项目以你的独特风格分享给群友。

【项目信息】
- 项目名称: {full_name}
- 项目链接: {html_url}

【分析员评价】
- 综合评分: {score}/100
- 专业点评: {short_comment}

【技术详情】
{tech_details}

【输出要求】
请用你的人设风格，创作一段分享文案：

1. **开场白**：用你标志性的语气吸引注意（如"家人们谁懂啊"、"绷不住了"等）
2. **项目简介**：一句话概括这是什么项目
3. **品鉴点评**：基于分析员的评价，用你的人格风格重新演绎
4. **评分展示**：展示分析员的评分，加上你的吐槽
5. **项目链接**：附上链接让群友查看

【格式示例】
家人们谁懂啊！今天又在GitHub摸到一块陈年老史...

**项目简介：** 
这是一个XXX项目...

**技术品鉴：**
（用你的风格吐槽技术问题）

**【史评级】** 🌟 {score}分 🌟
（你的吐槽）

**项目链接：** {html_url}

注意：
- 保持你的人设特色（口头禅、语气、meme）
- 文案控制在200字以内
- 要让人想点击链接查看"""

    # 内置默认人格（当用户未配置AstrBot人设时使用）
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
- "摸鱼"""

    def __init__(
        self,
        context: Context,
        provider_id: str = "default",
        persona: str = "",
    ) -> None:
        """
        初始化分析器

        Args:
            context: AstrBot上下文
            provider_id: LLM提供商ID
            persona: AstrBot人格名称，为空则使用内置人格
        """
        self.context = context
        self.provider_id = provider_id
        self.persona_name = persona

    async def analyze_project(
        self, 
        project: dict[str, Any], 
        local_files: dict | None = None
    ) -> dict[str, Any]:
        """
        第一步：分析员分析（正常人格）
        
        下载项目后立即调用，给出评分和评价，决定是否保存。

        Args:
            project: 项目数据
            local_files: 本地代码文件信息，包含 dir_structure 和 code_files

        Returns:
            分析结果：{score, short_comment, 技术分析字段...}
            score >= 50: 值得保存
            score < 50: 直接丢弃
        """
        readme = project.get("readme_content", "")
        readme_preview = truncate_readme(readme, max_length=1500)
        full_name = project.get("full_name", "未知")
        
        # 准备本地代码内容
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
            
            prompt = self.ANALYST_PROMPT.format(
                full_name=full_name,
                description=project.get("description", "暂无描述"),
                language=project.get("language") or "未知",
                stars=project.get("stargazers_count", 0),
                forks=project.get("forks_count", 0),
                dir_structure=dir_structure[:2000],
                readme_preview=readme_preview,
                code_files=code_files_str[:4000],
            )

            response = await self._call_llm(prompt)
            result = self._parse_analyst_response(response)
            
            logger.info(f"[分析员] 分析完成: {full_name}")
            logger.info(f"  - 评分: {result.get('score')}分")
            logger.info(f"  - 评价: {result.get('short_comment')}")
            
            return result

        except Exception as e:
            logger.error(f"[分析员] 项目分析失败: {e}")
            return self.DEFAULT_ANALYSIS.copy()

    async def criticize_project(
        self,
        project: dict[str, Any],
        analysis: dict[str, Any],
    ) -> str:
        """
        第二步：品鉴师品鉴（AstrBot人格）
        
        搬运时独立调用，基于分析结果输出分享文案。

        Args:
            project: 项目数据
            analysis: 分析员的分析结果（包含 score, short_comment 等）

        Returns:
            品鉴文案（直接发群）
        """
        full_name = project.get("full_name", "未知")
        
        try:
            logger.info(f"[品鉴师] 开始品鉴项目: {full_name}")
            
            # 获取人格 prompt
            persona_prompt = self.DEFAULT_PERSONA
            if self.persona_name:
                try:
                    persona_obj = self.context.persona_manager.get_persona_v3_by_id(self.persona_name)
                    if persona_obj and persona_obj.prompt:
                        persona_prompt = persona_obj.prompt
                        logger.info(f"[品鉴师] 使用AstrBot人格: {persona_obj.name}")
                except Exception as e:
                    logger.warning(f"[品鉴师] 获取人格失败，使用默认: {e}")

            # 构建技术详情摘要
            tech_details = f"""
项目结构：{analysis.get('structure_analysis', '无')[:100]}
代码质量：{analysis.get('code_quality', '无')[:100]}
功能意图：{analysis.get('functionality', '无')[:100]}
问题：{', '.join(analysis.get('issues', [])[:3])}
奇怪之处：{', '.join(analysis.get('weird_parts', [])[:3])}
"""

            prompt = self.CRITIC_PROMPT.format(
                persona_prompt=persona_prompt,
                full_name=full_name,
                html_url=project.get("html_url", ""),
                score=analysis.get("score", 50),
                short_comment=analysis.get("short_comment", "暂无评价"),
                tech_details=tech_details,
            )

            response = await self._call_llm(prompt)
            
            logger.info(f"[品鉴师] 品鉴完成: {full_name}")
            return response.strip()

        except Exception as e:
            logger.error(f"[品鉴师] 品鉴失败: {e}")
            # 返回默认文案
            return (
                f"📦 发现项目：{full_name}\n"
                f"💬 评价：{analysis.get('short_comment', '值得一看')}\n"
                f"⭐ 评分：{analysis.get('score', 50)}/100\n"
                f"🔗 链接：{project.get('html_url', '')}"
            )

    async def _call_llm(self, prompt: str) -> str:
        """
        调用LLM获取回复

        Args:
            prompt: 提示词

        Returns:
            LLM回复文本
        """
        try:
            # 获取LLM提供商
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
        """
        解析分析员的JSON回复

        Args:
            response: LLM回复文本

        Returns:
            解析后的分析结果
        """
        try:
            # 尝试提取markdown代码块中的JSON
            json_match = re.search(r'```(?:json)?\s*([\s\S]*?)```', response)
            if json_match:
                json_str = json_match.group(1).strip()
                result = json.loads(json_str)
            else:
                # 找第一个{和最后一个}之间的内容
                start = response.find('{')
                end = response.rfind('}')
                if start != -1 and end != -1 and start < end:
                    json_str = response[start:end+1]
                    result = json.loads(json_str)
                else:
                    raise json.JSONDecodeError("未找到JSON块", response, 0)

            # 确保必要字段存在
            required_fields = [
                "score", "short_comment", "structure_analysis", 
                "code_quality", "functionality"
            ]
            for field in required_fields:
                if field not in result:
                    result[field] = self.DEFAULT_ANALYSIS.get(field, "")
            
            # 确保列表字段是列表
            for field in ["tech_highlights", "issues", "risks", "weird_parts"]:
                if field not in result or not isinstance(result[field], list):
                    result[field] = []
            
            # 确保score是整数且在0-100范围内
            try:
                result["score"] = int(result.get("score", 50))
                result["score"] = max(0, min(100, result["score"]))
            except (ValueError, TypeError):
                result["score"] = 50
            
            # 确保short_comment不超过50字
            comment = result.get("short_comment", "")
            if len(comment) > 50:
                result["short_comment"] = comment[:47] + "..."

            return result

        except json.JSONDecodeError as e:
            logger.warning(f"JSON解析失败，使用默认值: {response[:100]}...")
            return self.DEFAULT_ANALYSIS.copy()

    @classmethod
    def _get_default_analysis(cls) -> dict[str, Any]:
        """
        获取默认分析结果

        Returns:
            默认结果副本
        """
        return cls.DEFAULT_ANALYSIS.copy()
