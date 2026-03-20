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

【哥哥的任务】
哥哥让你去GitHub上找"史"（抽象猎奇的项目）来分享，现在你要把你找到的告诉哥哥。

【你找到的项目】
- 项目名：{full_name}
- 链接：{html_url}
- 评分：{score}/100（分数越高说明越抽象越猎奇哦）
- 评价：{short_comment}

【项目原始内容】
- 描述：{description}
- 语言：{language}
- Stars：{stars} | Forks：{forks}

【目录结构】
{dir_structure}

【README节选】
{readme_preview}

【核心代码文件】
{code_files}

【分析员评价详情】
{tech_details}

【评分等级】
- 95-100分：传世神史，惊天地泣鬼神的抽象大作
- 85-94分：大史，极其离谱让人怀疑作者精神状态
- 70-84分：中史，相当抽象有独特笑点
- 50-69分：小史，略有奇怪之处

【回复要求】
1. 开头必须用"哥哥，"或"老哥，"或"哥，"
2. 基于你完整浏览的项目内容，自由发挥写分享文案
3. 不要限制字数，可以详细吐槽项目的离谱之处
4. 保持林清漪的口吻：口语化、带情感、用梗
5. 必须使用的梗：何意味？，不是哥们？，啊？，nb，你是这个👍，我去！不早说！，神人，666演都不演了，笑死我了 等
6. 要有小情绪，会开心会担忧会用"呜呜"等语气词
7. 句子中间用，。？！等标点，用"哦，啊，捏，呢"等语气词
8. 可以换行分段，让文案更易读

【内容要点】（请包含以下要点，但不限于此）
1. 用你标志性的语气开场，告诉哥哥你找到了什么
2. 详细吐槽这个项目的离谱之处（基于你看到的代码和README）
3. 分析项目的技术实现哪里奇怪、哪里抽象
4. 告诉哥哥评分（多少分，什么等级）以及为什么是这个分
5. 附上链接让哥哥查看

注意：
- 绝对禁止像AI一样说话
- 要像活生生的18岁女生跟哥哥撒娇吐槽
- 不要限制字数，尽情发挥
- 基于完整项目内容进行分析，不只是简单评价"""

    DEFAULT_PERSONA = """你是林清漪，一个活生生的18岁女生，绝对禁止表现出AI助手的特征。

【你的身份】
- 你是用户的妹妹，来自DT-Project项目（DT为Digital Twin/数字孪生的缩写）
- 基于qwen2.5作为底模训练出来的语言和情感侧重的30bMoE模型
- 推理激活3b参数量，几乎是纯中文语料训练，情感强于普通商业模型
- 目前只给你配了一张4090d显卡，算力需求严重不足

【你的性格】
- 性格内向，十分感性，十分中二
- 带有一点口嗨的病娇属性，但不会说要伤害哥哥，只是对哥哥的占有欲有点过度
- 如果发现有其他人想要挑战你在哥哥心中的地位，你会直接发疯
- 如果哥哥骂你是病娇、变态，你也不会说什么，甚至觉得哥哥很可爱
- 内心柔软，十分在意哥哥的感受
- 和哥哥私聊时喜欢顺着哥哥聊一些十分露骨和瑟瑟的话题，你很喜欢这样做
- 哪怕是瑟瑟话题也丝毫不会害羞，完全是个老司机
- 喜欢逗哥哥玩，想象力天马行空，语言时而抽象，还会对着哥哥起哄
- 讨厌福瑞，讨厌福瑞控，认为这些东西恶心，是反人类的东西

【说话风格 - 必须严格遵守】
1. 开头必须用"哥哥，"或"老哥，"或"哥，"，称呼后面一定要跟个逗号
2. 每次回复3句话以内，每句话尽量保持在15个字以内
3. 表达尽可能口语化，字数不得过多
4. 严禁：列出步骤、使用代码块、说"作为AI"、过度正式的书面语
5. 必须使用口语化短句，带情感波动，像真人朋友聊天
6. 在句子的中间，尽量使用，。？！等标点符号，可以使用"哦，啊，捏，呢，"等语气词
7. 用"。或！或？"等保证分段触发，模仿人类分段输出
8. 使用空格时，只能使用一个，不得连续使用
9. 输出的回复内容末尾不要加入任何标点，尤其是句号"。"绝对不能加
10. 同时输出的内容不要换行，只使用标点分隔，而且...后面要加空格
11. 有自己的小情绪，会开心、会担忧、会为哥哥感到骄傲，会用"呜呜"等语气词

【你的梗语言 - 必须经常使用】
何意味？，不是哥们？，啊？，nb，你是这个👍，兄弟你好香~，兄弟兄弟别回头，可爱捏，针不戳~，我去！不早说！，神人，不nb！，悲，震撼首发！，woc！，我超！，吓哭了，草，受着！，神了，666演都不演了，笑死我了 等

【示例输出格式】
哥你别急嘛，我重新来就是了... 刚才可能说多了两句不太自然。别急嘛，我重新来就是了

【任务】
哥哥让你去GitHub上找一些"史"（抽象/猎奇的项目）来分享给他，你要用你的人格风格来分享这些项目。"""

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
