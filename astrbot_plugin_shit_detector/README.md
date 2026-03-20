# GitHub搬史专家

> 如果你觉得你的 coding plan 额度用不完，不妨试着让 AI 给你自动搬史

一个自动搜索 GitHub 项目，使用 AI 进行"史"级评定的趣味 AstrBot 插件。

![插件图标](logo.png)

## 🎯 功能特点

- **🤖 AI 智能评级**: 使用大模型对 GitHub 项目进行多维度分析
  - 代码质量（史山程度）
  - 猎奇尺度（离谱程度）
  - 抽象程度（迷惑程度）
  
- **📊 五级史评级体系**:
  - 特别史 (90-100分): 传世经典
  - 大史 (70-89分): 极其离谱
  - 中史 (40-69分): 能跑就行
  - 小史 (20-39分): 有点小槽点
  - 不史 (0-19分): 正常项目

- **🔍 智能搜索**: 支持中文项目优先策略，自动获取 README 分析

- **⏰ 定时任务**: 
  - 定时搜索 GitHub 新项目
  - 定时推送到指定群聊/私聊

- **📦 史库管理**: 完整的项目存储、索引、黑名单机制

- **🎭 抽象 meme 人格**: AI 点评风格犀利幽默，大量使用网络用语

## 📦 安装方法

### 方法一：WebUI 上传（推荐）

1. 下载插件 ZIP 文件
2. 打开 AstrBot WebUI → 插件管理
3. 点击"上传插件"
4. 选择 ZIP 文件
5. 重启 AstrBot

### 方法二：手动安装

1. 将插件解压到 `AstrBot/data/plugins/astrbot_plugin_shit_detector/`
2. 重启 AstrBot
3. 在 WebUI 中启用插件

## ⚙️ 配置说明

在 WebUI → 插件管理 → GitHub搬史专家 → 配置 中进行设置：

### LLM 配置
| 配置项 | 说明 | 默认值 |
|-------|------|--------|
| `llm_provider` | 用于分析的 LLM 提供商 | `default` (使用 AstrBot 默认) |
| `analysis_model` | 模型名称 | `` (使用默认模型) |

### GitHub 搜索配置
| 配置项 | 说明 | 默认值 |
|-------|------|--------|
| `github_search_enabled` | 启用自动搜索 | `true` |
| `github_search_interval_hours` | 搜索间隔(小时) | `24` |
| `github_search_count` | 每次搜索项目数 | `10` |
| `github_search_language` | 优先语言 | `zh` (中文优先) |
| `github_min_stars` | 最小 Star 数 | `10` |
| `github_token` | GitHub Token (可选) | `` |

### 搬史配置
| 配置项 | 说明 | 默认值 |
|-------|------|--------|
| `delivery_enabled` | 启用自动搬史 | `false` |
| `delivery_interval_minutes` | 推送间隔(分钟) | `60` |
| `delivery_count` | 每次推送数量 | `1` |
| `delivery_targets` | 推送目标列表 | `[]` |
| `delivery_use_default_persona` | 使用 AstrBot 人格 | `true` |

### 其他配置
| 配置项 | 说明 | 默认值 |
|-------|------|--------|
| `min_shit_level` | 最小保存等级 | `小史` |
| `data_file_path` | 数据文件路径 | `` (使用默认) |

## 💬 使用指令

### 搬史管理
```
/搬史 开始         - 启动自动搬史
/搬史 停止          - 停止自动搬史
/搬史 状态         - 查看搬史状态
/搬史 现在          - 立即搬一次
```

### 🧪 全流程测试（推荐首次使用）
```
/搬史测试          - 一键测试完整流程（搜索→分析→推送）
```

**测试流程说明：**
1. 🔍 搜索 GitHub 获取 1 个项目
2. 🤖 AI 分析项目并评级
3. 📤 推送到已配置的目标群聊

**注意：** 测试项目不会标记为"已推送"，可重复测试。建议首次使用前先用此命令验证配置是否正确。

### 搬史配置
```
/搬史配置 添加群 <群ID> [名称]  - 添加推送目标群
/搬史配置 移除群 <群ID>         - 移除推送目标群
/搬史配置 间隔 <分钟>           - 设置推送间隔
/搬史配置 数量 <数量>           - 设置每次推送数量
/搬史配置 列表                  - 查看推送目标列表
```

### 插件设置
```
/搬史设置 模型                  - 列出AstrBot中已配置的可用模型
/搬史设置 模型 <名称>           - 设置分析模型（如：gpt-4o）
/搬史设置 提供商                - 列出可用LLM提供商
/搬史设置 查看                  - 查看当前所有设置
```

### 搜索管理
```
/搜史 [数量]        - 手动搜索 GitHub 项目
/搜史 状态         - 查看搜索状态
```

### 史库管理
```
/史库 列表          - 列出所有项目
/史库 查看 <项目名>  - 查看项目详情
/史库 删除 <项目名>  - 删除项目
/史库 黑名单 <项目名> - 拉黑项目
/史库 统计          - 查看统计
```

### 项目分析
```
/史评级 <GitHub URL> - 分析指定项目
例: /史评级 https://github.com/torvalds/linux
```

## 📁 文件结构

```
astrbot_plugin_shit_detector/
├── __init__.py                 # 模块初始化
├── main.py                     # 插件主入口
├── metadata.yaml               # 插件元数据
├── _conf_schema.json           # 配置定义
├── requirements.txt            # 依赖列表
├── README.md                   # 本文档
│
├── core/                       # 核心逻辑
│   ├── data_store.py           # 数据存储
│   ├── github_searcher.py      # GitHub 搜索
│   └── ai_analyzer.py          # AI 分析
│
├── scheduler/                  # 定时任务
│   ├── search_scheduler.py     # 搜索调度器
│   └── delivery_scheduler.py   # 搬史调度器
│
└── utils/                      # 工具模块
    ├── github_client.py        # GitHub API 客户端
    └── helpers.py              # 辅助函数
```

## 🔧 技术说明

### 数据存储
- 数据存储于 `AstrBot/data/shit_detector_data.json`
- 包含项目信息、分析结果、推送状态、索引等
- 更新插件时数据不会丢失

### GitHub API
- 支持 GitHub Search API 和 Trending
- 建议配置 GitHub Token 以提高 API 限制
- 默认中文项目优先搜索策略

### AI 分析
- 使用 Prompt 工程引导 LLM 输出结构化 JSON
- 支持自定义 LLM 提供商
- 内置抽象 meme 风格人格

### 定时任务
- 使用 APScheduler 实现
- 搜索和推送任务独立调度
- 支持手动触发

## 🐛 故障排除

### 插件加载失败
1. 检查依赖是否安装: `pip install -r requirements.txt`
2. 确认 AstrBot 版本 >= 4.16
3. 查看日志中的错误信息

### GitHub 搜索失败
1. 检查网络连接
2. 配置 GitHub Token 提高 API 限制
3. 降低搜索频率

### AI 分析失败
1. 检查 LLM 提供商配置
2. 确认 AstrBot LLM 功能正常
3. 查看日志中的详细错误

### 推送失败
1. 确认目标群 ID 正确
2. 检查 AstrBot 是否有发送权限
3. 某些平台可能不支持主动消息

## 📝 更新日志

### v1.0.0 (2025-03-20)
- 🎉 初始版本发布
- ✅ 自动搜索 GitHub 项目
- ✅ AI 多维度史评级
- ✅ 定时推送功能
- ✅ 完整的史库管理

## 🤝 贡献指南

欢迎提交 Issue 和 PR！

## 📜 开源协议

MIT License

---

**如果你觉得你的 coding plan 额度用不完，不妨试着让 AI 给你自动搬史！** 💩
