<!-- AGENTS.md — GitHub搬史专家 Plus -->

> 本文件供 AI Coding Agent 阅读。项目主要使用中文注释和文档，Agent 应以中文进行交互和代码编写。

---

## 项目概览

**GitHub搬史专家 Plus** (`astrbot_plugin_shit_detector_plus`) 是一个基于 [AstrBot](https://github.com/Soulter/AstrBot) 框架的聊天机器人插件。

插件核心功能：
- 自动在 GitHub 搜索中文/英文的"抽象"、"猎奇"项目（俗称"史"）
- 下载项目到本地，提取目录结构和代码文件
- 使用**双 LLM 流水线**对项目进行评级和品鉴：
  1. **分析员**（正经人格）：给项目打分（0-100分），>=50分的项目才会被保存
  2. **品鉴师**（赛博老八/meme 人格）：搬运时生成幽默的分享文案
- 定时自动推送到指定的群聊/私聊目标
- 自动清理超过3天未搬运的已下载项目，节省磁盘空间

项目版本：`1.1.6`  
作者：`C₂₂H₂₅NO₆`  
仓库：https://github.com/Sisyphbaous-DT-Project/astrbot_plugin_shit_detector_plus

---

## 技术栈与运行环境

- **语言**：Python 3.10+
- **框架**：AstrBot 插件架构（`>=4.16`）
- **核心依赖**：
  - `aiohttp>=3.8.0` — GitHub API 异步 HTTP 请求
  - `apscheduler>=3.10.0` — 定时任务调度（搜索、搬运、清理）
- **外部工具**：系统必须安装 `git`（用于克隆仓库）
- **数据存储**：JSON 文件（非数据库），默认路径由 AstrBot 的 `context.get_data_dir()` 决定
- **平台支持**：`aiocqhttp`, `telegram`, `wecom`, `lark`, `discord`, `kook`

**没有构建步骤**。本项目是纯 Python 插件，AstrBot 直接加载运行，无需编译或打包。

---

## 项目结构与模块划分

```
.
├── main.py                    # 插件主入口，ShitDetectorPlugin 类，所有指令处理
├── metadata.yaml              # AstrBot 插件元数据（名称、版本、支持平台等）
├── _conf_schema.json          # AstrBot WebUI 配置表单定义
├── requirements.txt           # Python 依赖
├── __init__.py                # 包初始化，导出 ShitDetectorPlugin
├── core/                      # 核心业务逻辑
│   ├── ai_analyzer.py         # 双 LLM 流水线：分析员 + 品鉴师
│   ├── data_store.py          # JSON 数据存储、索引、统计
│   ├── github_searcher.py     # GitHub 项目搜索与数据格式化
│   ├── constants.py           # 常量定义（等级阈值、默认值、限制值）
│   └── network_config.py      # GitHub 网络/代理配置数据类
├── scheduler/                 # 定时调度器（APScheduler）
│   ├── search_scheduler.py    # 定时搜索 + 分析员评分流水线
│   ├── delivery_scheduler.py  # 定时搬运（按分数优先推送）
│   └── cleanup_scheduler.py   # 自动清理过期下载项目
├── utils/                     # 工具模块
│   ├── github_client.py       # GitHub API 异步客户端（aiohttp）
│   ├── repo_downloader.py     # git clone 下载、代码提取、目录扫描
│   └── helpers.py             # 辅助函数（README 截断、格式化、等级转换）
└── commands/                  # 预留目录，指令逻辑目前集中在 main.py
```

### 关键架构说明

- **插件入口**：`ShitDetectorPlugin` 继承自 `astrbot.api.star.Star`，AstrBot 通过 `__init__(self, context, config)` 注入上下文和配置。
- **配置来源**：必须使用传入的 `config` 参数，**不能**使用 `context.get_config()`（那是全局配置）。这是历史 bug 的教训。
- **调度器生命周期**：插件初始化时启动三个 APScheduler 任务；`terminate()` 方法负责安全关闭。
- **去重机制**：内存中的 `_analyzed_projects` 集合 + 数据库持久化，重启时从 JSON 数据文件恢复。
- **防重复推送**：`data_store` 中每个项目维护 `delivered_history` 字典，记录已推送到哪些目标。

---

## 配置系统

配置通过 AstrBot WebUI 管理，由 `_conf_schema.json` 定义表单。关键配置项：

| 配置项 | 类型 | 说明 |
|--------|------|------|
| `llm_provider` | string | LLM 提供商 ID，留空则使用 AstrBot 默认 |
| `github_token` | string | GitHub PAT，用于提高 API 速率限制 |
| `github_search_enabled` | bool | 是否启用定时搜索 |
| `github_search_interval_hours` | int | 搜索间隔（1-168小时） |
| `github_search_count` | int | 每次搜索获取项目数（1-20） |
| `github_search_language` | string | 搜索语言策略：`zh`, `any`, `en`, `ja` 等 |
| `github_min_stars` | int | 最小 Star 数过滤 |
| `analysis_persona` | string | AstrBot 人格 ID，用于品鉴师文案生成 |
| `min_shit_level` | string | 最小推送等级：`特别史`/`大史`/`中史`/`小史`/`不史` |
| `delivery_enabled` | bool | 是否启用自动搬运 |
| `delivery_interval_minutes` | int | 搬运间隔（5-1440分钟） |
| `delivery_count` | int | 每次搬运数量（1-10） |
| `delivery_targets` | list[string] | 推送目标，格式：`适配器:类型:ID:名称`，如 `aiocqhttp:group:123456:测试群` |
| `data_file_path` | string | 数据文件路径，留空使用默认 |
| `github_proxy_url` | string | 显式代理地址（如 `http://127.0.0.1:7890`） |
| `github_use_env_proxy` | bool | 是否读取系统环境变量代理 |
| `github_clone_timeout_seconds` | int | git clone 超时（30-600秒，默认120） |
| `github_request_timeout_seconds` | int | GitHub HTTP 请求超时（10-300秒，默认30） |

> ⚠️ **已知问题**：`_conf_schema.json` 中定义了 `github_proxy_url`、`github_clone_timeout_seconds` 等网络配置字段，且 `core/network_config.py` 和 `utils/github_client.py` / `utils/repo_downloader.py` 中已预留了接收 `GitHubNetworkConfig` 对象的接口，但 **`main.py` 和各调度器目前并未将这些配置实际实例化并传入**。因此当前版本的网络代理和超时配置**未生效**。如需修复，应在 `main.py` 中通过 `GitHubNetworkConfig.from_config(self.config)` 创建配置对象，并传递给 `GitHubClient` 和 `RepoDownloader`。

---

## 评级体系

分析员使用 0-100 分评分。代码中**实际生效**的等级映射定义在 `utils/helpers.py` 的 `score_to_shit_level` 函数中：

| 分数 | 等级 | 说明 |
|------|------|------|
| 90-100 | 特别史 | 传世经典，惊天地泣鬼神 |
| 70-89 | 大史 | 极其离谱，怀疑作者精神状态 |
| 40-69 | 中史 | 相当抽象，有独特笑点 |
| 20-39 | 小史 | 略有奇怪之处 |
| 0-19 | 不史 | 正常项目，直接丢弃 |

**保存阈值**：`search_scheduler.py` 和 `main.py` 中硬编码为 `score >= 50` 才会保存并入库。因此搜索阶段实际保存的是 中史 及以上项目。  
**推送过滤**：`min_shit_level` 配置（默认 `小史`）控制在搬运阶段允许推送的最低等级。  
**分析员权重**：抽象/猎奇程度 50% > 整活/娱乐性 25% > 代码奇怪之处 15% > 技术反人类 10%。

> 注：`core/constants.py` 中也定义了一套阈值（`ShitLevel.SCORE_THRESHOLDS`），但该项目中的 `get_level_by_score` 方法**未被任何代码调用**，实际映射以 `utils/helpers.py` 为准。`core/constants.py` 中的 `ConfigDefaults` 类同样未被使用。

---

## 代码风格与开发约定

### 语言与注释
- 所有注释、文档字符串、用户可见消息必须使用**中文**。
- 代码中使用中文引号（`「」`、`""`）和全角标点增强可读性。

### 类型注解
- 全面使用 Python 类型注解，导入 `from __future__ import annotations` 以支持 `|` 联合类型。
- 函数签名中显式标注 `-> None` 或返回类型。

### 异步编程
- 所有 IO 操作（HTTP 请求、文件读写、git clone）必须异步，使用 `async/await`。
- `RepoDownloader.download()` 使用 `asyncio.create_subprocess_exec` 避免阻塞事件循环。
- `ShitDataStore` 使用 `asyncio.Lock` 保护并发写操作。

### 错误处理
- 使用 `try/except Exception` 包裹所有可能失败的外部调用（GitHub API、LLM、文件操作）。
- 使用 `logger.exception()` 记录异常堆栈，`logger.error()` 记录错误信息。
- 所有失败操作应有降级方案（如品鉴师失败时回退到模板文案）。

### 日志规范
- 日志使用 `astrbot.api.logger`。
- 模块级日志建议加前缀标识来源，如 `[分析员]`、`[品鉴师]`、`[搜索]`。

### 配置读取规范
- **极其重要**：插件配置必须通过 `__init__` 传入的 `config` 参数读取，**禁止**使用 `self.context.get_config()`。
- `/搬史 现在` 等命令需要实时重新加载配置（调用 `self._load_config()`）。

---

## 测试策略

本项目**没有单元测试文件**，也不存在 `pytest`、`unittest` 等测试框架配置。**测试完全依赖手动集成测试**：

1. **环境准备**：确保 AstrBot 运行，插件已加载。
2. **依赖检查**：`aiohttp`, `apscheduler` 已安装；系统 `git` 可用。
3. **核心指令测试**：
   - `/搬史 状态` — 检查调度器状态
   - `/搬史 现在` — 立即执行一次搬运并验证配置热加载
   - `/搜史 5` — 手动搜索并分析项目
   - `/史库 统计` — 查看数据存储和统计
   - `/史评级 https://github.com/torvalds/linux` — 分析指定项目
   - `/搬史测试` — **全流程测试**（搜索 → 下载 → 分析 → 品鉴 → 推送）
4. **配置测试**：在 WebUI 修改 `delivery_targets` 后，执行 `/搬史 现在` 验证实时加载。
5. **推送测试**：`/搬史测试` 会在当前群发送消息，验证 UMO 格式和平台适配器映射是否正确。

> 注意：测试会消耗真实 LLM Token 和 GitHub API 配额，建议在配置好 `github_token` 的私人群进行。

---

## 安全与合规注意事项

### API 密钥与 Token
- `github_token` 存储在 AstrBot 配置文件中，插件代码不处理加密。不要在日志中打印完整 Token。
- LLM 调用通过 AstrBot 的 Provider 抽象层进行，插件不直接处理 API Key。

### 内容安全
- 插件会从互联网下载并分析任意 GitHub 仓库代码。分析 prompt 中包含用户代码片段，**不要**将敏感代码仓库提交给不受信任的 LLM 提供商。
- 品鉴师 prompt 要求生成"赛博老八"风格的幽默文案，但明确要求"不要过度攻击，保持轻松幽默"。

### 磁盘与资源管理
- 下载的项目默认存储在 `data/shit_detector_repos/`，3天未搬运的会自动清理。
- `RepoDownloader` 使用 `--depth 1` 浅克隆以减少磁盘占用。
- git clone 有 120 秒超时保护，防止僵尸进程。

### GitHub API 速率限制
- 未认证请求限制为每小时 60 次。强烈建议用户配置 `github_token`（提升至 5000 次/小时）。
- `GitHubClient` 对 403 响应会解析 `X-RateLimit-Reset` 头部并在日志中提示用户。

---

## 部署流程

本插件是 AstrBot 的**标准插件**，部署方式如下：

1. **通过插件市场安装**（推荐）：
   - 在 AstrBot WebUI → 插件市场搜索 `astrbot_plugin_shit_detector_plus`
   - 点击安装，重启 AstrBot

2. **手动安装**：
   - 将整个项目目录复制到 `AstrBot/data/plugins/astrbot_plugin_shit_detector_plus/`
   - 重启 AstrBot

3. **依赖安装**：
   AstrBot 通常会自动安装 `requirements.txt`，如未安装则手动执行：
   ```bash
   pip install aiohttp>=3.8.0 apscheduler>=3.10.0
   ```

4. **初始化配置**：
   - 访问 AstrBot WebUI (`http://localhost:6185`)
   - 进入插件配置页面，填写 `github_token` 和 `delivery_targets`
   - 建议首次使用先执行 `/搬史测试` 验证全流程

---

## 常见陷阱与历史教训

1. **配置读取错误**：早期版本误用 `context.get_config()` 读取全局配置，导致插件配置不生效。现在必须使用传入的 `config` 参数。
2. **UMO 格式错误**：AstrBot 的 `unified_msg_origin` 格式为 `platform_id:MessageType:session_id`（3段），不是4段。且 `platform_id` 应通过 `platform.meta().id` 获取，而非直接使用适配器名称。
3. **重启后重复推送**：`_analyzed_projects` 仅存在于内存，重启会丢失。现已在 `__init__` 中从数据库恢复。
4. **消息发送平台映射**：`delivery_targets` 中存储的是适配器名称（如 `aiocqhttp`），发送消息时需要遍历 `context.platform_manager.platform_insts` 找到对应的 `platform.meta().id`。
5. **网络配置未生效**：`github_proxy_url` 等网络相关配置项已定义在 `_conf_schema.json` 中，但 `main.py` 未将其装配到 `GitHubClient` 和 `RepoDownloader`。在中国大陆等需要代理访问 GitHub 的环境中，当前版本可能无法正常工作，直到该配置被正确接线。

---

## 扩展指引

- **新增指令**：在 `main.py` 的 `ShitDetectorPlugin` 类中添加方法，使用 `@filter.command("指令名")` 装饰器注册。
- **新增调度策略**：在 `scheduler/` 目录下新建类，继承 `AsyncIOScheduler` 模式，参考现有三个调度器实现。
- **修改评级标准**：编辑 `core/ai_analyzer.py` 中的 `ANALYST_PROMPT` 和 `utils/helpers.py` 中的 `score_to_shit_level` 函数，确保两者逻辑一致。
- **数据迁移**：`ShitDataStore` 使用纯 JSON，数据结构变更时需兼容旧格式（当前版本为 `"1.0.0"`）。
