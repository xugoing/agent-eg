# 项目进度纪要

> 这是一份压缩后的项目记录：做了什么、为什么这么做、踩过哪些坑、下一步去哪。

## 一、项目目标

合肥工业大学大二学生（小明）的 AI Agent 学习项目，目标 2027 年暑期拿到大厂
AI Agent 开发方向实习。

原则：**不使用 LangChain 等框架，手写 Agent 的每一层**，理解每个细节；
用户亲手写代码，Claude 负责规格、review、测试和讲解。

## 二、当前状态

- 核心功能全部跑通，真实调用 DeepSeek API 正常
- 单元测试：**96 个，全部通过**（不联网、不花钱）
- 评测：**32 个任务，稳定通过 32/32**
- RAG：bge-large-zh-v1.5 + bge-reranker-v2-m3 + chromadb，两段式检索
- Web：FastAPI + SSE（流式、多会话持久化、危险工具确认）+ 单文件前端
- MCP：官方 SDK（MCPServer）、stdio transport、9 个工具
- 文档：README、架构图、评测说明、演示脚本齐全

## 三、模块结构

| 文件 | 职责 |
|---|---|
| `agent.py` | Agent 核心循环：发消息 → 执行工具 → 回传 → 再问，最多 10 轮 |
| `llm.py` | 封装 DeepSeek；流式输出与工具调用碎片拼接 |
| `tools.py` | 8 个工具 + `@tool` 注册 + schema 自动生成 |
| `context.py` | 历史超阈值时压缩成摘要（保留最近 8 条原文） |
| `memory.py` | 读写 `history.json` |
| `retry.py` | 临时网络错误重试 + 指数退避 |
| `log.py` | 终端只显示 WARNING，文件记录 INFO/DEBUG |
| `config.py` | 三层配置：环境变量 > `config.toml` > 默认值 |
| `main.py` | 命令行入口 |

## 四、内置工具（8 个）

| 工具 | 数据来源 | 备注 |
|---|---|---|
| `calculator` | 本地 `eval`（禁用 builtins） | 安全版表达式计算 |
| `get_current_time` | 本地 | 24 小时制 |
| `save_notes` / `read_notes` | 本地 `notes.txt` | 追加写入 |
| `fetch_webpage` | 指定 URL | 去脚本/样式，截断 4000 字 |
| `get_weather` | Open-Meteo | 免 key，城市名转英文后查询 |
| `get_location` | ipinfo.io | 公网 IP 估算，城市级 |
| `search_web` | 360 搜索结果页 | 免 key，返回前 5 条标题+链接+摘要 |

## 五、已完成的功能与设计决策

1. **工具注册装饰器**：`@tool` 从函数签名和 docstring 自动生成 JSON Schema，
   新增工具只写一个函数，不再手改三处。
2. **流式输出**：`stream=True` 后文字按碎片回调打印；工具调用碎片按 `index`
   分槽、`arguments` 逐块拼接，还原成完整 `ToolCall`。
3. **持久记忆**：`history.json` 跨进程保存，启动时加载。
4. **上下文压缩**：超过 3000 字符时，旧消息交给 LLM 摘要，保留最近 8 条原文；
   摘要作为 system 消息写回历史。
5. **重试**：LLM 侧由 openai SDK 自带（`max_retries=2`）；网络工具用自写
   `retry()`，只重试超时/断连，不重试 404/401/403。
6. **日志**：`caplog` 可测；终端 WARNING、文件 INFO。
7. **配置**：环境变量可临时覆盖，例如 `LLM_MODEL=deepseek-v4-pro`。

## 六、评测（evals/）

- 30 个任务：单工具、多工具串联、多轮记忆、工具失败、歧义输入
- 指标：稳定通过率、单次通过率、平均轮数、耗时、工具调用数、多余调用
- 支持 `--repeat 3` 测稳定性、`--only a,b` 选任务
- 基线：30/30，平均 2.8 轮 / 4.3 秒，多余调用 1 次
- 详见 `evals/README.md`（含 7 类失败分析）

### 评测踩过的坑（面试可讲）

1. **输入 ground truth 错误**：用 `Atlantis` 当不存在的城市，但南非真有这个镇
2. **正则漏措辞**：「没有找到」没被 `没找到` 匹配
3. **空历史测记忆**：任务从空历史开始，问「我是谁」必然失败
4. **让模型自述工具使用**：不可靠，应使用埋点观测
5. **非确定性**：同一任务不同次运行工具选择不同 → `--repeat` + 明确指令
6. **歧义输入是产品决策**：没说城市时查当前位置 vs 追问，先定策略再写断言
7. **断言过松掩盖真 bug**：天气工具完全坏掉，任务仍通过

## 七、踩过的实现坑

| 问题 | 原因 | 教训 |
|---|---|---|
| 工具参数对不上 | 手写 schema 复制粘贴未改 | 用 `@tool` 自动生成，从根上消除 |
| `'dict' object is not callable` | 注册表取值少一层 `["func"]` | 看清楚数据结构层级 |
| 上下文压缩边界不生效 | `<` 应为 `<=` | 边界值要单独测 |
| 日志重复/文件句柄泄漏 | 重复 `addHandler` | `if not logger.handlers` 保证幂等 |
| 导入 `logger` 失败 | 文件里只有 `get_logger` 函数 | 函数 vs 函数返回值要分清 |
| `'WindowsPath' not subscriptable` | `.parent` 写成 `.parents` 的用法 | `parent` 单个，`parents` 可下标 |
| `UnboundLocalError: time` | `time = time.strftime(...)` 使 `time` 变为局部变量 | 变量名避开模块名 |
| 语法错误 | 在列表推导式里写语句 | 推导式只放表达式，语句放 for 循环 |
| `uv run agent-eg` 打印 Hello | `__init__.py` 模板函数未清理 | 待修复：入口指向 `agent_eg.main:main` |

## 八、关键洞察

- **工具描述就是 Prompt**：给 `save_notes` 补上「不需要先查询时间」后，
  相关任务从 3 轮降到 2 轮。写清楚工具描述比在代码里加判断更有效。
- **评测的价值在失败分析**：大多数失败是任务写错，不是 agent 写错。
- **测试是回归保护**：重构 `get_location` 时丢了 `.json()`，
  三个月前的测试立刻抓住了它。

## 九、下一步

1. **录屏 demo**：按 `docs/demo.md` 录 3 分钟（多工具、流式、跨会话记忆、搜索）
2. **RAG**：本地文档问答（embedding + 向量库）—— 简历加成最大
3. **危险操作确认**：写文件/执行命令前询问用户
4. **FastAPI + SSE**：网页版
5. **继续加评测任务**：超长对话触发上下文压缩、`max_tool_calls` 约束
6. **修入口**：`pyproject.toml` 改成 `agent-eg = "agent_eg.main:main"`
