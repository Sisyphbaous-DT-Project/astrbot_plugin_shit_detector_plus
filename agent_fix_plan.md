# astrbot_plugin_shit_detector_plus：Issue 处理与修复实施文档

本文档面向执行修复任务的 Agent / 开发者，目标是把当前仓库里关于 GitHub 访问代理支持不足的问题一次性梳理清楚，并给出可执行的落地方案、测试矩阵与验收标准。

## 1. 文档目的

本次修复的核心目标不是“让某一条命令恰好可用”，而是：

1. 为整个插件的 GitHub 网络访问链路提供一致、可配置、可测试的代理支持。
2. 避免只修 `git clone`，却遗漏 GitHub API 或 README 下载请求，造成“半修复”状态。
3. 顺手修掉与本次链路强相关、已在源码中可确认的问题，降低下一轮返工概率。

本文档会覆盖以下内容：

- issue 背景与问题定性
- 代码现状与根因分析
- 需要修复的问题清单
- 推荐的实现方案
- 逐文件改动计划
- 测试计划与验收标准
- 风险点与回归检查项

---

## 2. 背景与结论

仓库当前存在一个 open issue，用户反馈在执行搜索/下载流程时，`git clone` 访问 GitHub 超时，导致项目下载失败，最终分析流程中止或得到无效结果。

从仓库结构和实现逻辑看，这不是单点故障，而是**网络访问配置缺失**导致的系统性兼容性问题。当前插件访问 GitHub 主要有两条链路：

1. **HTTP 请求链路**：通过 `aiohttp` 访问 GitHub API、README 原始内容等。
2. **git clone 链路**：通过子进程调用 `git clone https://github.com/...git` 拉取仓库。

当前代码中，这两条链路都没有形成统一的代理配置能力。因此在需要代理的网络环境下，仓库搜索、README 获取、项目下载、本地分析都会不同程度失败。

### 结论

这个 issue 应当处理，并且建议按“**统一网络访问配置**”的方式修，而不是只在某个局部打补丁。

---

## 3. 当前代码现状

以下内容是对当前仓库结构和关键模块的整理，便于执行修改时快速定位。

### 3.1 主体架构

插件主链路大致为：

- `main.py`
  - 负责加载配置
  - 初始化 `ShitProjectDataStore`
  - 初始化 `RepoDownloader`
  - 初始化 `AICodeAnalyzer`
  - 初始化 `GitHubSearcher`
  - 初始化 `SearchScheduler`
- `search/search_scheduler.py`
  - 负责定时搜索、过滤、README 拉取、下载、分析、入库
- `search/github_searcher.py`
  - 封装 GitHub 搜索逻辑
- `utils/github_client.py`
  - 封装 GitHub API/README 拉取
- `utils/repo_downloader.py`
  - 负责通过 `git clone` 下载仓库
- `core/ai_analyzer.py`
  - 负责代码评分与结构化结果返回

### 3.2 已确认的网络访问问题

#### 问题 A：配置层没有代理配置项

当前 `_conf_schema.json` 和配置读取逻辑中，只暴露了 GitHub Token 等基础项，没有代理地址、是否使用系统环境变量代理、下载超时等可配置项。

这导致：

- 用户无法在插件配置里声明代理
- 用户只能依赖系统级环境变量，而且当前代码也未必读取
- 故障时无法通过配置快速绕过网络限制

#### 问题 B：`aiohttp` 请求未统一支持代理

`GitHubClient` 当前创建 `aiohttp.ClientSession` 时，没有统一启用环境代理，也没有传显式 `proxy` 参数。

这意味着：

- GitHub 搜索接口可能超时
- README 原始内容拉取可能失败
- 即便 `git clone` 修好了，HTTP 访问仍然可能失败

#### 问题 C：`git clone` 未支持代理注入

`RepoDownloader` 当前通过子进程直接执行 `git clone`，但没有：

- 注入 `http_proxy` / `https_proxy`
- 使用 `git -c http.proxy=...`
- 提供 clone 超时时间配置

这意味着在需要代理的环境里，仓库下载高概率失败。

#### 问题 D：代理能力未沿整个调用链打通

即使某个模块支持代理，也必须保证：

- 手动测试命令路径支持代理
- 手动分析命令路径支持代理
- 定时搜索路径支持代理
- README 拉取与 clone 使用相同策略

否则会出现“某些命令成功，某些命令仍失败”的不一致体验。

---

## 4. 根因分析

根因不是 GitHub 不可访问本身，而是**插件没有抽象出统一的网络访问配置层**。

当前代码将 GitHub 访问拆散在不同模块中：

- 一个地方用 `aiohttp`
- 一个地方用 `git clone`
- 多个入口各自实例化客户端和下载器

但没有统一约束这些行为的配置对象或网络策略。因此用户一旦处在特殊网络环境，问题会同时暴露在多个位置。

从工程角度看，这属于：

- 配置设计不完整
- 依赖注入不彻底
- 网络访问策略分散

---

## 5. 本次修复范围

建议分为“必须修复”和“建议顺手修复”两组。

### 5.1 必须修复

#### 5.1.1 为 GitHub HTTP 请求增加代理支持

覆盖范围：

- 仓库搜索 API 请求
- README 获取请求
- 其他复用 `GitHubClient` 的 GitHub 网络请求

要求：

- 支持显式代理地址配置，如 `http://127.0.0.1:7890`
- 支持使用系统环境变量代理
- 无代理配置时行为保持兼容

#### 5.1.2 为 `git clone` 增加代理支持

覆盖范围：

- 自动搜索流程中的 clone
- 手动测试路径中的 clone
- 手动分析路径中的 clone

要求：

- 可通过插件配置显式指定代理
- 可选使用系统环境变量代理
- clone 超时可配置
- 错误日志要清晰区分“超时 / 网络错误 / 仓库不存在 / 分支不存在”

#### 5.1.3 打通配置传递链路

要求所有依赖 GitHub 网络访问的实例化路径都能拿到同一组代理配置，不能出现分叉行为。

#### 5.1.4 更新 README / 配置说明

要求用户能够知道：

- 什么时候需要配置代理
- 代理格式怎么写
- 环境变量代理与显式代理的优先级
- clone 超时如何调整

### 5.2 建议顺手修复

#### 5.2.1 修复 `/史评级` 输出字段与分析器返回字段不一致的问题

当前 `AICodeAnalyzer` 的结构化输出字段与 `main.py` 中评级展示逻辑使用的字段命名不一致，可能导致：

- 消息中显示 `None`
- 部分分析内容丢失
- 用户误判分析失败

建议在本次一并修正，因为它与“下载成功后的分析展示链路”高度相关。

#### 5.2.2 复核 `_analyzed_projects` 的状态同步问题

插件实例与调度器存在各自维护分析集合的迹象。即便数据库层去重能兜底，也可能造成：

- 重复搜索
n- 重复下载
- 重复分析

这个问题不一定在本次必须解决，但至少应在修复时做一次验证，确认不会引入重复处理。

---

## 6. 推荐实现方案

### 6.1 设计原则

本次修复建议遵循以下原则：

1. **统一配置入口**：所有 GitHub 网络相关配置从同一来源读取。
2. **显式优先**：如果用户配置了代理 URL，则优先使用显式代理。
3. **环境变量兜底**：如果未配置显式代理，但启用了环境代理，则允许读取系统环境变量。
4. **保持兼容**：未配置代理时，现有用户行为不应被破坏。
5. **日志可诊断**：错误信息要能指向具体失败阶段。

### 6.2 新增配置项建议

在 `_conf_schema.json` 中新增以下字段：

- `github_proxy_url`
  - 类型：string
  - 默认值：空字符串
  - 含义：显式设置 GitHub 访问代理，例如 `http://127.0.0.1:7890`

- `github_use_env_proxy`
  - 类型：bool
  - 默认值：false
  - 含义：是否读取系统环境变量代理（如 `http_proxy` / `https_proxy`）

- `github_clone_timeout_seconds`
  - 类型：int
  - 默认值：120 或 180
  - 含义：`git clone` 超时时间

可选补充：

- `github_request_timeout_seconds`
  - 类型：int
  - 默认值：30 或 60
  - 含义：HTTP 请求超时时间

### 6.3 建议引入统一网络配置对象

建议新增一个轻量配置结构，例如：

```python
@dataclass
class GitHubNetworkConfig:
    proxy_url: str = ""
    use_env_proxy: bool = False
    clone_timeout_seconds: int = 120
    request_timeout_seconds: int = 30
```

作用：

- 减少构造函数参数碎片化
- 保证 `GitHubClient` 与 `RepoDownloader` 使用一致配置
- 后续扩展更方便

如果不想新增文件，也至少应在 `main.py` 中整理统一的 config dict 并在全链路复用。

---

## 7. 逐模块实施计划

### 7.1 `_conf_schema.json`

#### 修改目标

新增上述代理和超时配置项，并给出清晰说明。

#### 要点

- 说明 `github_proxy_url` 的格式
- 说明 `github_use_env_proxy` 的语义
- 说明在无代理环境下可保持默认

#### 验收

- 配置面板可见新字段
- 默认值不会破坏旧配置

---

### 7.2 `main.py`

#### 修改目标

统一读取并下发 GitHub 网络配置。

#### 建议改法

新增一个集中方法，例如：

```python
def _get_github_network_config(self) -> GitHubNetworkConfig:
    return GitHubNetworkConfig(
        proxy_url=self.config.get("github_proxy_url", "") or "",
        use_env_proxy=self.config.get("github_use_env_proxy", False),
        clone_timeout_seconds=int(self.config.get("github_clone_timeout_seconds", 120)),
        request_timeout_seconds=int(self.config.get("github_request_timeout_seconds", 30)),
    )
```

然后保证以下实例化路径统一使用它：

- 初始化 `RepoDownloader`
- 初始化 `GitHubSearcher`
- 初始化 `SearchScheduler`
- 手动测试命令里创建 `GitHubClient` 的地方
- 手动分析命令里用到 clone / GitHub 访问的地方

#### 验收

- 所有入口打印一致的网络配置摘要（注意不要打印 token）
- 手动路径和定时路径行为一致

---

### 7.3 `utils/github_client.py`

#### 修改目标

为所有 `aiohttp` GitHub 请求统一加入代理与超时支持。

#### 建议接口改造

当前构造函数若为：

```python
GitHubClient(token: str)
```

建议改为：

```python
GitHubClient(
    token: str,
    proxy_url: str = "",
    use_env_proxy: bool = False,
    request_timeout_seconds: int = 30,
)
```

或改为接收统一配置对象。

#### 实现建议

1. `ClientSession` 构造时启用：
   - `trust_env=use_env_proxy`
2. 构造统一 timeout：
   - `aiohttp.ClientTimeout(total=request_timeout_seconds)`
3. 所有 `session.get(...)` 调用统一传：
   - `proxy=proxy_url or None`
4. 对错误做分类日志：
   - 连接超时
   - DNS / 连接失败
   - GitHub 返回 403 / 404 / 5xx

#### 日志建议

记录类似信息：

- `GitHub API request failed: timeout`
- `GitHub README fetch failed: proxy connection error`
- `GitHub API returned 403 (possible rate limit or auth issue)`

不要记录：

- token 原文
- 完整敏感头信息

#### 验收

- 有代理时 API 请求成功
- 无代理时旧行为不变
- README 拉取也走同样代理

---

### 7.4 `utils/repo_downloader.py`

#### 修改目标

为 `git clone` 增加可控的代理注入与超时控制。

#### 建议接口改造

当前若是类似：

```python
RepoDownloader(download_dir: str)
```

建议改为：

```python
RepoDownloader(
    download_dir: str,
    proxy_url: str = "",
    use_env_proxy: bool = False,
    clone_timeout_seconds: int = 120,
)
```

或使用统一配置对象。

#### 推荐实现方式

优先推荐以下策略之一：

##### 方案 1：对子进程注入环境变量

在 `asyncio.create_subprocess_exec` 或类似调用时，传入子进程环境：

- `http_proxy`
- `https_proxy`
- `HTTP_PROXY`
- `HTTPS_PROXY`
- `ALL_PROXY`（可选）

仅当：

- 配置了 `proxy_url`
- 或 `use_env_proxy=True`

##### 方案 2：使用 git 临时配置参数

调用形式类似：

```bash
git -c http.proxy=http://127.0.0.1:7890 -c https.proxy=http://127.0.0.1:7890 clone ...
```

优点：

- 不污染全局 git config
- 作用域仅限当前 clone 命令

建议优先采用该方案；若实现复杂，则至少对子进程注入环境变量。

#### 其他顺手改进

1. `clone_timeout_seconds` 改为配置项。
2. 指定分支 clone 失败后，回退默认分支前应确认：
   - 失败目录被清理
   - 不会因为目录已存在导致二次失败
3. 错误日志中明确区分：
   - 超时
   - 仓库不存在
   - 权限不足
   - 网络/代理错误

#### 验收

- 显式代理可成功 clone
- 环境代理可成功 clone
- 代理不可用时日志可辨识

---

### 7.5 `search/github_searcher.py`

#### 修改目标

确保内部使用的 GitHub 客户端从统一配置获得代理能力。

#### 验收

- 搜索 API 路径与 README 拉取路径一致支持代理

---

### 7.6 `search/search_scheduler.py`

#### 修改目标

确保调度器中的搜索、README 获取、clone、分析全链路使用同一组网络配置。

#### 检查项

- 调度器是否自行创建 `GitHubClient`
- 调度器是否直接持有 `RepoDownloader`
- 调度器是否使用另一套默认参数

#### 验收

- 定时任务环境与手动命令环境行为一致

---

### 7.7 `/史评级` 展示逻辑（建议顺手修）

#### 修改目标

使消息展示字段与 `AICodeAnalyzer` 的返回结果一致。

#### 问题表现

当前分析器结果字段与展示字段名不匹配，可能导致：

- `code_quality_score` 取不到
- `weirdness_score` 取不到
- `summary` 取不到
- `detailed_comment` 取不到

#### 处理方式

两种二选一：

1. **修改展示逻辑** 去适配分析器当前返回字段
2. **在分析器返回时补兼容字段**，保证旧展示代码也能工作

建议优先修改展示逻辑，并在必要时保留兼容映射。

#### 验收

- `/史评级` 的分数字段和文案字段均正常显示
- 不出现明显 `None`

---

## 8. 实施顺序建议

建议按以下顺序执行，降低排查复杂度。

### 阶段 1：配置层与 HTTP 代理层

1. 修改 `_conf_schema.json`
2. 修改 `main.py` 统一读取网络配置
3. 修改 `GitHubClient` 支持代理与超时
4. 验证 GitHub 搜索 / README 拉取

### 阶段 2：clone 代理层

5. 修改 `RepoDownloader`
6. 验证 clone 在显式代理和环境代理下工作
7. 验证错误日志可区分失败原因

### 阶段 3：链路打通

8. 修改 `GitHubSearcher` / `SearchScheduler` / 手动命令入口
9. 验证定时与手动路径一致

### 阶段 4：顺手修复与清理

10. 修复 `/史评级` 展示字段问题
11. 复核 `_analyzed_projects` 的状态同步
12. 更新 README 配置说明

---

## 9. 测试计划

本节为执行修复后的测试矩阵，建议至少覆盖以下场景。

### 9.1 单元级 / 组件级测试

#### GitHubClient 测试

测试场景：

1. 无代理 + 可直连网络
2. 显式代理可用
3. `use_env_proxy=True` 且环境变量可用
4. 显式代理不可用
5. 404 仓库 README
6. 403 / rate limit

验证点：

- 请求是否成功
- 错误日志是否可区分
- timeout 是否生效

#### RepoDownloader 测试

测试场景：

1. 无代理 + 可直连 clone
2. 显式代理 clone
3. 环境变量代理 clone
4. 代理地址错误
5. 仓库不存在
6. 分支不存在且回退默认分支
7. clone 超时

验证点：

- 下载成功与否
- 目录清理是否正确
- 回退逻辑是否生效
- 错误消息是否清晰

### 9.2 集成测试

建议覆盖插件的主要命令路径。

#### 测试 1：手动搜索/测试路径

目标：验证手动命令里的 GitHub 搜索和 clone 都支持代理。

验证点：

- 搜索成功
- README 获取成功
- clone 成功
- 最终分析结果可返回

#### 测试 2：手动评级路径

目标：验证单仓库分析链路完整。

验证点：

- 下载成功
- 分析成功
- 输出字段正常显示

#### 测试 3：定时任务路径

目标：验证 `SearchScheduler` 使用统一代理配置。

验证点：

- 定时搜索成功
- clone 成功
- README 获取成功
- 入库成功

### 9.3 回归测试

必须确认以下旧能力未被破坏：

1. 不配置代理时，在原本可直连环境中仍可正常使用。
2. GitHub Token 鉴权逻辑未被破坏。
3. README 获取失败时，流程是否仍按预期降级。
4. clone 失败时，是否仍能正确跳过并继续其他仓库。
5. 配置缺失新字段时，是否使用默认值并正常启动。

---

## 10. 验收标准

当且仅当满足以下条件，才视为本次修复完成。

### 功能验收

1. 用户可以通过配置项设置 GitHub 代理。
2. 用户可以选择使用系统环境变量代理。
3. GitHub API 请求和 README 下载都能使用统一代理。
4. `git clone` 能使用统一代理。
5. 手动命令与定时任务都支持相同行为。
6. clone 超时时间可配置。
7. README / 配置说明文档同步更新。

### 质量验收

1. 无代理环境下行为兼容旧版本。
2. 错误日志可诊断，不泄漏敏感信息。
3. 新增配置项有默认值，不破坏旧配置。
4. `/史评级` 输出字段正常，不出现明显空值。

---

## 11. 风险点与注意事项

### 风险 1：只修 clone，不修 HTTP 请求

后果：

- clone 成功，但搜索 API 或 README 获取仍失败
- 用户仍会认为“代理支持没修好”

### 风险 2：只修定时调度，不修手动命令

后果：

- 自动流程可用，手动命令不可用
- 体验不一致，后续维护困难

### 风险 3：错误日志不清晰

后果：

- 用户无法判断是代理问题还是仓库问题
- 后续 issue 仍会继续产生

### 风险 4：全局修改 git config

不建议直接写入全局 git 配置。应使用：

- 子进程环境变量
- `git -c` 临时参数

以避免污染用户系统环境。

---

## 12. 建议提交拆分

如果需要拆成多个 commit，建议如下：

### Commit 1

`feat: add configurable github proxy and timeout settings`

内容：

- `_conf_schema.json`
- `main.py` 配置读取
- README 配置说明

### Commit 2

`feat: support proxy for github http requests and git clone`

内容：

- `utils/github_client.py`
- `utils/repo_downloader.py`
- `search/github_searcher.py`
- `search/search_scheduler.py`
- 手动命令入口打通

### Commit 3

`fix: align rating output fields with analyzer result schema`

内容：

- `/史评级` 展示逻辑
- 兼容字段映射（如需要）

---

## 13. 建议执行清单（可直接照做）

下面给出一份适合 Agent 直接执行的 checklist。

### Step 1：新增配置项

- [ ] 修改 `_conf_schema.json`
- [ ] 增加 `github_proxy_url`
- [ ] 增加 `github_use_env_proxy`
- [ ] 增加 `github_clone_timeout_seconds`
- [ ] 可选增加 `github_request_timeout_seconds`

### Step 2：统一配置读取

- [ ] 在 `main.py` 中新增统一读取方法
- [ ] 将网络配置传入 `RepoDownloader`
- [ ] 将网络配置传入 `GitHubSearcher`
- [ ] 将网络配置传入调度器和手动命令路径

### Step 3：改造 HTTP 客户端

- [ ] 修改 `GitHubClient` 构造函数
- [ ] `ClientSession` 增加 `trust_env`
- [ ] 请求增加 `proxy`
- [ ] 请求增加 timeout
- [ ] 错误日志分级

### Step 4：改造 clone 下载器

- [ ] 修改 `RepoDownloader` 构造函数
- [ ] clone 命令支持代理注入
- [ ] clone 超时时间可配置
- [ ] 分支失败回退前清理目录
- [ ] 失败日志区分原因

### Step 5：打通调用链

- [ ] 核查 `SearchScheduler`
- [ ] 核查 `GitHubSearcher`
- [ ] 核查手动测试命令
- [ ] 核查手动评级命令

### Step 6：顺手修复输出字段

- [ ] 修复 `/史评级` 字段映射
- [ ] 验证消息中无明显 `None`

### Step 7：补文档

- [ ] README 增加代理配置示例
- [ ] 说明显式代理与环境代理优先级
- [ ] 说明 timeout 配置含义

### Step 8：执行测试

- [ ] 组件级测试
- [ ] 手动命令测试
- [ ] 定时任务测试
- [ ] 无代理回归测试

---

## 14. 推荐 README 新增说明示例

可在 README 的配置说明中补充如下示例：

```json
{
  "github_token": "ghp_xxx",
  "github_proxy_url": "http://127.0.0.1:7890",
  "github_use_env_proxy": false,
  "github_clone_timeout_seconds": 180,
  "github_request_timeout_seconds": 30
}
```

说明建议：

- `github_proxy_url`：显式设置 GitHub API 与 clone 使用的代理地址。
- `github_use_env_proxy`：为 `true` 时，允许读取系统环境变量代理。
- 若同时设置显式代理和环境代理，建议以显式代理优先。
- 在直连网络环境中，上述代理项可保持默认。

---

## 15. 最终结论

本次 issue 的本质不是“某次 clone 失败”，而是插件缺少统一的 GitHub 网络访问配置能力。

正确的修法应当是：

- 增加配置项
- 改造 HTTP 客户端
- 改造 clone 下载器
- 打通手动与定时两条调用链
- 更新文档
- 补做完整测试

只修某个局部会留下新的行为不一致问题，因此不建议打一次性补丁了事。按本文档执行后，插件在需要代理的环境中应能稳定完成搜索、README 获取、clone、分析与展示全流程。
