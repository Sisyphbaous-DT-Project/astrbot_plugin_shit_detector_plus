# -*- coding: utf-8 -*-
"""AI代码分析模块"""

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
    AI代码和项目分析器
    
    使用抽象meme风格人格对GitHub项目进行"史"级评定
    """

    DEFAULT_ANALYSIS = {
        "shit_level": "中史",
        "shit_score": 50,
        "code_quality_score": 50,
        "weirdness_score": 50,
        "abstract_score": 50,
        "summary": "这个项目有点意思，值得一看",
        "detailed_comment": "由于分析过程出错，这是默认评价。建议手动查看项目详情。",
        "meme_phrases": ["不好说", "自己看"],
    }

    # 第一步：技术分析 Prompt（支持本地代码分析）
    TECH_ANALYSIS_PROMPT = """你是一位资深的代码审查专家，请对以下GitHub项目进行专业技术分析。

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
请从以下维度进行专业分析：

1. **项目结构**：代码组织方式、目录结构、模块划分
2. **代码质量**：代码规范、可读性、潜在Bug、安全隐患
3. **抽象/离谱之处**：代码中令人困惑的设计、过度工程化、奇怪的实现方式
4. **技术亮点**：如果有值得肯定的地方也指出

【输出格式】
请以JSON格式输出分析结果：
{{
    "shit_level": "大史",
    "shit_score": 78,
    "code_quality_score": 45,
    "weirdness_score": 85,
    "abstract_score": 80,
    "structure_analysis": "项目结构评价...",
    "code_issues": ["问题1", "问题2", "问题3"],
    "weird_parts": ["抽象点1", "抽象点2"],
    "summary": "一句话总结项目特点"
}}

注意：shit_level 只能是：特别史、大史、中史、小史、不史 之一"""

    # 第二步：人格润色 Prompt（使用AstrBot人设）
    PERSONA_REWRITE_PROMPT = """{persona_prompt}

【你的任务】
基于以下技术分析结果，用你的人设风格，创作一段有趣的"搬史"文案。

【原始技术分析】
{tech_analysis}

【项目信息】
- 项目名称: {full_name}
- 项目链接: {html_url}

【输出要求】
请直接输出最终文案，包含：
1. 开场白（吸引注意）
2. 项目简介（一句话）
3. 技术点评（基于技术分析，用人设风格改写）
4. "史"评级和分数
5. 项目链接

风格要求：
- 使用你的特色语气和口头禅
- 适当使用网络梗和meme
- 幽默但不失实质内容
- 让读者想点击链接查看"""

    # 内置 Meme 人格（当用户未选择AstrBot人设时使用）
    MEME_PERSONA = """你是"赛博老八"，一位精通抽象文化的GitHub项目品鉴大师

你的任务是用犀利又幽默的眼光，点评GitHub上的各种奇形怪状的项目

【你的口头禅】
- "典"
- "绷不住了"
- "遥遥领先"
- "绝绝子"
- "家人们谁懂啊"
- "这下真成小丑了"

【评级体系】（史的大小）：
- 特别史(90-100分): 传世经典，让人怀疑作者精神状态
- 大史(70-89分): 极其离谱，代码和思想都很超前
- 中史(40-69分): 有点抽象，但能跑就行
- 小史(20-39分): 勉强正常，有些小槽点
- 不史(0-19分): 正常项目，不值得品鉴"""

    ANALYSIS_PROMPT_TEMPLATE = """【角色设定】
{persona}

【项目信息】
- 名称: {full_name}
- 描述: {description}
- 语言: {language}
- Stars: {stars}
- Forks: {forks}

【README节选】
{readme_preview}

【任务】
请分析这个项目，给出你的"史"评级

【输出格式】
必须以以下JSON格式输出，不要包含其他内容：
{{
    "shit_level": "大史",
    "shit_score": 85,
    "code_quality_score": 30,
    "weirdness_score": 90,
    "abstract_score": 95,
    "summary": "一句话神点评",
    "detailed_comment": "详细点评，要用meme风格，50-100字",
    "meme_phrases": ["典", "绷不住了", "遥遥领先"]
}}
"""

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
            persona: AstrBot人格名称，为空则使用内置MEME人格
        """
        self.context = context
        self.provider_id = provider_id
        self.persona_name = persona
        self.persona = self.MEME_PERSONA

    async def analyze_project(self, project: dict[str, Any], local_files: dict | None = None) -> dict[str, Any]:
        """
        两步分析流程：
        1. 技术分析 - 分析项目结构、问题、抽象点（支持本地代码）
        2. 人格润色 - 用AstrBot人设进行最终文案输出

        Args:
            project: 项目数据
            local_files: 本地代码文件信息，包含 dir_structure 和 code_files

        Returns:
            分析结果（包含技术分析和人格润色后的文案）
        """
        readme = project.get("readme_content", "")
        readme_preview = truncate_readme(readme, max_length=1500)
        full_name = project.get("full_name", "未知")
        
        # 准备本地代码内容
        if local_files:
            dir_structure = local_files.get("dir_structure", "未获取目录结构")
            code_files_list = local_files.get("code_files", [])
            # 格式化代码文件内容
            code_files_str = ""
            for f in code_files_list[:5]:  # 最多5个文件
                code_files_str += f"\n\n=== {f['path']} ===\n{f['content'][:2000]}\n"
        else:
            dir_structure = "未下载本地代码"
            code_files_str = ""

        try:
            # ========== 第一步：技术分析 ==========
            logger.info(f"开始技术分析: {full_name}")
            logger.info(f"  - README长度: {len(readme_preview)} 字符")
            logger.info(f"  - 本地代码文件: {len(local_files.get('code_files', [])) if local_files else 0} 个")
            
            tech_prompt = self.TECH_ANALYSIS_PROMPT.format(
                full_name=full_name,
                description=project.get("description", "暂无描述"),
                language=project.get("language") or "未知",
                stars=project.get("stargazers_count", 0),
                forks=project.get("forks_count", 0),
                dir_structure=dir_structure[:2000],
                readme_preview=readme_preview,
                code_files=code_files_str[:4000],
            )

            logger.info(f"正在调用LLM进行技术分析...")
            tech_response = await self._call_llm(tech_prompt)
            tech_analysis = self._parse_analysis_response(tech_response)
            
            logger.info(f"✅ 技术分析完成: {full_name}")
            logger.info(f"  - 评级: {tech_analysis.get('shit_level')} ({tech_analysis.get('shit_score')}分)")
            logger.info(f"  - 代码问题: {len(tech_analysis.get('code_issues', []))} 个")
            logger.info(f"  - 抽象之处: {len(tech_analysis.get('weird_parts', []))} 个")

            # ========== 第二步：人格润色 ==========
            logger.info(f"开始人格润色: {full_name}")
            
            # 获取人格 prompt
            persona_prompt = self.MEME_PERSONA
            if self.persona_name:
                try:
                    persona_obj = self.context.persona_manager.get_persona_v3_by_id(self.persona_name)
                    if persona_obj and persona_obj.prompt:
                        persona_prompt = persona_obj.prompt
                        logger.info(f"使用AstrBot人格: {persona_obj.name}")
                except Exception as e:
                    logger.warning(f"获取人格失败，使用默认: {e}")

            # 构建技术分析文本摘要
            tech_summary = f"""
评级：{tech_analysis.get('shit_level')} ({tech_analysis.get('shit_score')}分)
项目结构：{tech_analysis.get('structure_analysis', '无')}
代码问题：{', '.join(tech_analysis.get('code_issues', []))}
抽象之处：{', '.join(tech_analysis.get('weird_parts', []))}
"""

            rewrite_prompt = self.PERSONA_REWRITE_PROMPT.format(
                persona_prompt=persona_prompt,
                tech_analysis=tech_summary,
                full_name=full_name,
                html_url=project.get("html_url", ""),
            )

            # 人格润色使用相同的provider
            final_response = await self._call_llm(rewrite_prompt)
            
            # 将技术分析和人格输出合并
            result = {
                **tech_analysis,
                "final_output": final_response,
                "persona_used": self.persona_name or "内置meme人格",
            }

            logger.info(f"分析完成: {full_name} -> {result.get('shit_level')}({result.get('shit_score')})")
            return result

        except Exception as e:
            logger.error(f"项目分析失败: {e}")
            raise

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
                # 尝试获取指定provider
                provider = self.context.get_provider_by_id(self.provider_id)
                if not provider:
                    logger.warning(f"未找到指定的LLM提供商 {self.provider_id}，使用默认")
                    provider = self.context.get_using_provider()

            if not provider:
                raise RuntimeError("没有可用的LLM提供商")

            # 如果配置了AstrBot人格，获取人格内容并添加到prompt
            final_prompt = prompt
            if self.persona_name:
                try:
                    persona = self.context.persona_manager.get_persona_v3_by_id(self.persona_name)
                    if persona and persona.prompt:
                        # 在prompt前添加人格设定
                        final_prompt = f"{persona.prompt}\n\n{prompt}"
                        logger.info(f"使用AstrBot人格: {persona.name}")
                except Exception as e:
                    logger.warning(f"获取人格 {self.persona_name} 失败: {e}")

            # 调用LLM（使用Provider配置的默认模型）
            response = await provider.text_chat(
                prompt=final_prompt,
            )

            return response.completion_text

        except Exception as e:
            logger.error(f"LLM调用失败: {e}")
            raise

    def _parse_analysis_response(self, response: str) -> dict[str, Any]:
        """
        解析LLM的分析回复

        Args:
            response: LLM回复文本

        Returns:
            解析后的分析结果
        """
        try:
            # 尝试直接解析JSON
            # 方法1: 尝试提取markdown代码块中的JSON
            json_match = re.search(r'```(?:json)?\s*([\s\S]*?)```', response)
            if json_match:
                json_str = json_match.group(1).strip()
                result = json.loads(json_str)
            else:
                # 方法2: 找第一个{和最后一个}之间的内容
                start = response.find('{')
                end = response.rfind('}')
                if start != -1 and end != -1 and start < end:
                    json_str = response[start:end+1]
                    result = json.loads(json_str)
                else:
                    raise json.JSONDecodeError("未找到JSON块", response, 0)

            # 验证必要字段
            required_fields = [
                "shit_level", "shit_score", "code_quality_score",
                "weirdness_score", "abstract_score", "summary"
            ]
            for field in required_fields:
                if field not in result:
                    result[field] = self.DEFAULT_ANALYSIS.get(field)

            return result

        except json.JSONDecodeError as e:
            logger.warning(f"JSON解析失败，尝试文本提取: {response[:100]}...")
            logger.debug(f"JSON解析失败的完整响应: {response[:2000]}")  # 记录更多内容便于调试

        # 回退：从文本中提取信息
        return self._extract_from_text(response)

    def _extract_from_text(self, text: str) -> dict[str, Any]:
        """
        从非JSON格式的文本中提取分析结果

        Args:
            text: 文本内容

        Returns:
            分析结果（包含所有必需字段）
        """
        result = self.DEFAULT_ANALYSIS.copy()

        # 尝试提取等级
        levels = ["特别史", "大史", "中史", "小史", "不史"]
        for level in levels:
            if level in text:
                result["shit_level"] = level
                break

        # 尝试提取分数
        score_match = re.search(r'[综总]?合?[评得]?分[:：]?(\d+)', text)
        if score_match:
            result["shit_score"] = int(score_match.group(1))

        # 尝试提取各维度分数
        code_quality_match = re.search(r'代码质量[:：]?(\d+)', text)
        if code_quality_match:
            result["code_quality_score"] = int(code_quality_match.group(1))

        weirdness_match = re.search(r'猎奇尺度[:：]?(\d+)', text)
        if weirdness_match:
            result["weirdness_score"] = int(weirdness_match.group(1))

        abstract_match = re.search(r'抽象程度[:：]?(\d+)', text)
        if abstract_match:
            result["abstract_score"] = int(abstract_match.group(1))

        # 使用文本作为点评
        # 取前100字作为summary
        summary = text.replace("\n", " ").strip()
        if len(summary) > 100:
            summary = summary[:97] + "..."
        result["summary"] = summary if summary else result["summary"]
        result["detailed_comment"] = text

        # 确保所有必需字段都存在（防御性编程）
        required_fields = [
            "shit_level", "shit_score", "code_quality_score",
            "weirdness_score", "abstract_score", "summary", "detailed_comment"
        ]
        for field in required_fields:
            if field not in result:
                result[field] = self.DEFAULT_ANALYSIS.get(field)

        return result

    @classmethod
    def _get_default_analysis(cls) -> dict[str, Any]:
        """
        获取默认分析结果（向后兼容）

        Returns:
            默认结果副本
        """
        return cls.DEFAULT_ANALYSIS.copy()

    async def batch_analyze(
        self,
        projects: list[dict[str, Any]],
        min_level: str = "小史",
    ) -> list[dict[str, Any]]:
        """
        批量分析项目

        Args:
            projects: 项目列表
            min_level: 最小保留等级

        Returns:
            分析后的项目列表（只返回符合条件的）
        """
        from ..utils.helpers import shit_level_to_score

        min_score = shit_level_to_score(min_level)
        analyzed = []

        for project in projects:
            try:
                analysis = await self.analyze_project(project)
                project["analysis"] = analysis

                # 检查是否达到最小等级
                if shit_level_to_score(analysis.get("shit_level", "不史")) >= min_score:
                    analyzed.append(project)

            except Exception as e:
                logger.error(f"分析项目失败 {project.get('full_name')}: {e}")
                continue

        return analyzed
