# GitHub搬史专家 - 快速启动指南

## 测试状态

✅ 所有模块导入测试通过
✅ 数据存储功能正常
✅ GitHub客户端初始化正常
✅ 配置文件格式正确

## 启动步骤

### 1. 启动AstrBot

在AstrBot目录下运行：

```bash
# 使用启动脚本
.\start.bat

# 或手动启动
.venv\Scripts\uv sync
.venv\Scripts\uv run main.py
```

### 2. 启用插件

1. 打开浏览器访问 http://localhost:6185
2. 登录WebUI (默认账号密码: astrbot/astrbot)
3. 进入"插件管理"
4. 找到 "GitHub搬史专家" 插件
5. 点击启用

### 3. 配置插件

在插件配置页面设置：

**必需配置：**
- `github_token`: GitHub Personal Access Token（建议配置，提高API限制）
- `delivery_targets`: 推送目标群/私聊列表

**可选配置：**
- `github_search_interval_hours`: 搜索间隔（默认24小时）
- `delivery_interval_minutes`: 推送间隔（默认60分钟）
- `llm_provider`: LLM提供商（默认使用AstrBot默认）

### 4. 测试插件

在群聊中发送以下指令测试：

```
/搬史 状态         - 查看搬史状态
/搜史 5             - 手动搜索5个项目
/史库 统计          - 查看史库统计
/史评级 https://github.com/torvalds/linux  - 分析指定项目
```

### 5. 启动自动功能

```
/搬史配置 添加群 本群    - 添加当前群为推送目标
/搬史 开始             - 启动自动搬史
/搜史 现在              - 立即搜索一次
```

## 文件位置

- 插件目录: `AstrBot/data/plugins/astrbot_plugin_shit_detector`
- 数据文件: `AstrBot/data/shit_detector_data.json`

## 注意事项

1. 首次使用建议先手动测试 `/搜史 5` 确保功能正常
2. GitHub API有速率限制，建议配置GitHub Token
3. AI分析会消耗LLM Token，请合理设置搜索频率
4. 数据文件会自动创建在data目录下

## 故障排除

**插件无法加载：**
- 检查依赖是否安装: `.venv\Scripts\pip install aiohttp apscheduler`
- 查看AstrBot日志获取详细错误

**GitHub搜索失败：**
- 检查网络连接
- 配置GitHub Token提高API限制

**AI分析失败：**
- 确认AstrBot LLM配置正确
- 检查LLM提供商是否正常
