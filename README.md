# agent-eg

一个**从零手写**的工具调用 Agent，不使用 LangChain 等框架。

同一套核心（Agent 循环 + 工具注册表），提供三种使用形态：

- **CLI**：命令行对话，支持流式输出与跨会话记忆
- **Web**：FastAPI + SSE，浏览器聊天、多会话持久化、AI 自动起名、重命名与删除、危险操作确认
- **MCP**：把 11 个工具通过 Model Context Protocol 暴露给 Claude Desktop / Claude Code

写这个项目的目的是搞懂 Agent 的每一层：模型怎样请求工具、结果怎样回传、流式碎片怎样拼接、
上下文怎样压缩、检索怎样做出引用、确认机制怎样跨 HTTP 实现。

---

## 功能

| 能力 | 说明 |
|---|---|
| 手写 Agent 循环 | 模型 → 工具 → 模型，最多 10 轮，含工具结果回传 |
| 流式输出 | 文字逐段回调；工具调用碎片按 `index` 累积还原 |
| 持久记忆 | `history.json` 跨进程保存 |
| 上下文压缩 | 超阈值时旧对话摘要 + 最近 8 条原文 |
| 工具自动注册 | `@tool` 从签名和 docstring 生成 JSON Schema，参数支持 `Annotated` 说明 |
| 本地知识库 RAG | bge-large-zh 向量检索 + cross-encoder 重排，答案可引用出处 |
| 知识库自维护 | 内容哈希对账：文档增删改后自动重建索引；AI 可把对话蒸馏成笔记写入知识库 |
| 联网能力 | 网页抓取、360 搜索、Open-Meteo 天气、IP 定位 |
| 危险操作确认 | 写类工具执行前询问；无确认通道时默认拒绝（fail-closed） |
| 受限命令执行 | `run_command` 只跑 config 白名单内的只读命令，无 shell、cwd 锁定、超时、环境变量脱敏 |
| Web 服务 | FastAPI + SSE 流式、多会话持久化、确认卡片、单文件前端 |
| 会话管理 | 首轮对话异步生成标题、内联重命名、删除，按修改时间排序 |
| MCP server | 官方 SDK、stdio transport、11 个工具复用同一注册表 |
| 工程化 | 三层配置、指数退避重试、结构化日志、160 个单元测试、32 个评测任务 |

## 架构

三种入口，共用同一个 Agent 核心和工具注册表：

```
  CLI (main.py)          Web (server.py)           MCP (mcp_server.py)
       │                       │                          │
       │                 FastAPI + SSE                MCPServer (stdio)
       │                       │                          │
       └───────────────────────┼──────────────────────────┘
                               ▼
                    ┌─────────────────────┐
                    │ agent.py            │
                    │ 循环：模型 → 工具 → 模型 │
                    └──────────┬──────────┘
                               │
              ┌────────────────┼────────────────┐
              ▼                ▼                ▼
        llm.py            tools.py           rag.py
      流式 + 碎片拼接   11 个工具 + 注册表  检索 + 重排 + chromadb
              │                │                │
              ▼                ▼                ▼
          DeepSeek        外部 API/本地       bge 模型 + 向量库
```

### 模块职责

| 文件 | 职责 |
|---|---|
| `agent.py` | Agent 核心循环、工具执行、确认机制 |
| `llm.py` | DeepSeek 调用封装、流式输出与工具调用碎片拼接 |
| `tools.py` | 工具实现、`@tool` 注册、schema 自动生成、`list_tools()` |
| `rag.py` | 文档切分（LangChain 标准组件）、embedding、chromadb、两段式检索 |
| `context.py` | 历史过长时压缩成摘要 |
| `memory.py` | 读写 `history.json` |
| `sessions.py` | Web 版多会话读写 `sessions/<id>.json` |
| `server.py` | FastAPI + SSE + 确认接口 + 模型预热 |
| `mcp_server.py` | MCP server，复用工具注册表 |
| `retry.py` | 临时网络错误的指数退避重试 |
| `log.py` | 终端 WARNING / 文件 INFO 的日志配置 |
| `config.py` | 三层配置：环境变量 > `config.toml` > 默认值 |
| `main.py` | CLI 入口 |

## 快速开始

要求：Python 3.13、[uv](https://docs.astral.sh/uv/)、`DEEPSEEK_API_KEY` 环境变量。

```bash
uv sync
export DEEPSEEK_API_KEY="sk-..."        # Windows PowerShell: $env:DEEPSEEK_API_KEY="..."
```

### CLI

```bash
uv run python -m agent_eg.main
# 或
uv run agent-eg
```

### Web

```bash
uv run agent-server
# 浏览器打开 http://127.0.0.1:8000
```

更省事的方式（自动等模型预热完再打开浏览器）：

```bash
uv run python scripts/open_web.py
```

Windows 下也可以直接双击项目根目录的 `start_web.bat`。

首次启动会加载 embedding / reranker 模型（约 20 秒），之后请求不用等。

### MCP

```bash
uv run agent-mcp        # stdio 通信，不占端口
```

Claude Desktop 配置（`claude_desktop_config.json`）：

```json
{
  "mcpServers": {
    "agent-eg": {
      "command": "uv",
      "args": ["run", "--directory", "C:/Users/Lenovo/Desktop/agent eg",
               "python", "-m", "agent_eg.mcp_server"]
    }
  }
}
```

冒烟测试（真正启动子进程、走 stdio JSON-RPC）：

```bash
uv run python scripts/mcp_smoke.py
```

## 配置

修改 `config.toml` 即可，无需改代码：

```toml
[llm]
base_url = "https://api.deepseek.com"
model = "deepseek-flash"

[context]
max_history_chars = 3000
keep_recent_messages = 8

[logging]
level = "INFO"
file = "agent.log"

[rag]
embedding_model = "BAAI/bge-large-zh-v1.5"
reranker_model = "BAAI/bge-reranker-v2-m3"
top_k = 3
rerank_top_n = 20
min_score = 0.1
chunk_size = 300
chunk_overlap = 50

# run_command 的只读命令白名单；"" 表示该程序允许任意参数
[shell.allowed]
git = ["status", "log", "diff", "show"]
python = ["-m pytest"]
where = [""]
findstr = [""]
tree = [""]
```

优先级：**环境变量 > `config.toml` > 代码默认值**。例如临时换模型：

```bash
LLM_MODEL=deepseek-v4-pro uv run agent-eg
```

## 内置工具（11 个）

| 工具 | 说明 | 数据来源 |
|---|---|---|
| `calculator` | 安全表达式计算（禁用 builtins） | 本地 |
| `get_current_time` | 当前时间 | 本地 |
| `save_notes` / `read_notes` | 笔记追加 / 读取 | 本地文件 |
| `fetch_webpage` | 抓取网页正文（Markdown，截断 4000 字） | DeepSeek Fetch API |
| `get_weather` | 城市五日天气（温度区间、风速、降水） | Open-Meteo（免 key） |
| `get_location` | 公网 IP 估算所在城市 | ipinfo.io |
| `search_web` | 网页搜索（前 5 条标题 + 链接 + 摘要） | DeepSeek Search API |
| `search_knowledge` | 本地知识库语义检索，带出处 | bge + chromadb |
| `save_knowledge` | 把对话蒸馏成笔记写入知识库（需确认） | `knowledge/notes/` |
| `run_command` | 只读命令白名单执行（可配置；暂不要求确认） | 本地 subprocess |

新增工具只需写一个带 `@tool` 的函数，schema 与两个入口自动同步。

## 本地知识库（RAG）

1. 把 `.md` / `.txt` 放进 `knowledge/`（`knowledge/notes/` 放 AI 蒸馏的笔记）
2. 首次检索时自动建索引（惰性加载模型、惰性建库）
3. 以后改了文档**不用手动重建**：建库时会记下每个文件内容的 SHA-256 清单，
   每次检索前对账，增删改都会触发自动重建

流程：Markdown 标题分节 → 递归字符切分 → bge-large-zh 向量化 → chromadb 存储 →
查询时「向量召回 top 20 → cross-encoder 重排 → top 3」→ 最低分阈值过滤。

模型缓存在 `models/`，向量库在 `data/chroma/`，均已 gitignore（合计约 6 GB）。

## 测试与评测

```bash
# 单元测试（不联网、不花钱；RAG 测试用假模型）
uv run pytest -q                 # 160 passed

# 评测（真实调用模型和工具）
uv run python -m evals.run_eval --repeat 3
```

评测覆盖 32 个任务：单工具、多工具串联、多轮记忆、工具失败、歧义输入、RAG 检索。
详细设计与失败分析见 [evals/README.md](evals/README.md)。

## 关键设计决策

**1. 为什么手写，不用框架**

框架省代码，但会藏掉「模型怎样请求工具、结果怎样回传、流式碎片怎样拼」这些关键细节。
手写一遍后，再看任何 Agent 框架都能对上号。

**2. 流式工具调用为什么按 `index` 累积**

`id` 和函数名只在第一块出现，`arguments` 是被任意切开的 JSON 字符串。必须按 `index` 分槽、
逐块拼接，才能还原成可解析的 JSON。

**3. 工具描述就是 Prompt**

给 `save_notes` 补上「不需要先查询时间」后，相关评测任务从 3 轮降到 2 轮。
写清楚工具描述比在代码里加判断更有效。

**4. RAG 为什么两段式**

向量检索快但粗（召回 20 条），cross-encoder 准但慢（精排取 3 条）。两级配合兼顾速度与准确率，
再用最低分阈值过滤无关片段。

**5. 危险操作为什么默认拒绝**

`on_confirm` 没有传入时拒绝执行（fail-closed），而不是放行。安全机制里「没有明确允许就是拒绝」。
CLI 传入 `input()`，Web 传入「暂停 SSE + POST /confirm」，评测传自动批准。

**6. SSE 而不是 WebSocket**

流式输出是单向的（服务器 → 客户端），SSE 天然匹配；确认是控制流，用单独的 `POST /confirm`。
`on_confirm` 用 `threading.Event` 阻塞后台线程，现有同步 Agent 循环一行不用改。

**7. MCP 复用同一注册表**

`tools.list_tools()` 同时服务自己的 Agent 和 MCP server。加新工具时两个入口自动都有，
参数说明用 `Annotated` 一份写法同时流向 JSON Schema 和 MCP 的 Pydantic schema。

## 项目结构

```
agent-eg/
├── src/agent_eg/        # 核心包（agent/llm/tools/rag/server/mcp_server...）
├── tests/               # 160 个单元测试
├── evals/               # 32 个评测任务 + 执行器 + 失败分析
├── knowledge/           # 本地知识库（md/txt）
├── static/              # Web 前端（单文件 HTML）
├── scripts/             # mcp_smoke.py 等
├── docs/                # 设计文档、进度、演示脚本
├── config.toml          # 配置
└── pyproject.toml
```

## 安全设计

### `run_command` 的多层防御

| 层 | 做法 |
|---|---|
| 白名单 | `config.toml` 的 `[shell.allowed]`，默认只有只读命令（git status/log/diff/show、python -m pytest、where、findstr、tree）；不在名单直接拒绝 |
| 参数约束 | 拒绝 `--output`、`--ext-diff`、`--textconv` 等能写文件或调用外部程序的参数 |
| 执行约束 | `shell=False` + 已解析的 argv、cwd 锁在项目目录内、10 秒超时、`stdin=DEVNULL`、环境变量脱敏（移除 `DEEPSEEK_API_KEY`）、输出截断 |
| 人工确认 | `save_notes` / `save_knowledge` 归入 `DANGEROUS_TOOLS`；`run_command` 暂不要求确认，仅靠前两层约束 |

**明确边界**：白名单只降低误触发，**不是安全边界**。当前 `run_command` 暂不要求人工确认，
等接入 Docker 沙箱后再把它加回 `DANGEROUS_TOOLS`。

### 业界怎么做

| | Claude Code | DeepSeek Harness |
|---|---|---|
| macOS | Seatbelt | Seatbelt |
| Linux | bubblewrap + socat | bwrap / Landlock |
| Windows 原生 | **不支持**，命令无沙箱；要在 WSL2 里运行 | **ACL 受限令牌**（restricted token + Low 完整性级别） |
| 策略层 | 权限规则 `deny → ask → allow`，匹配命令文本 | 沙箱模式 `read-only` / `workspace-write` / `danger-full-access` + 审批层 |

两者也都被证明过不是银弹：DSH 出过 PATH 劫持逃逸和 `run_code` 绕过，Claude Code 的文档也明确权限规则「匹配命令文本，不是安全边界」。

### 为什么本项目没有 OS 级沙箱

- Windows 11 家庭版没有 Windows Sandbox（仅 Pro/Enterprise/Education 提供）
- ACL 受限令牌（`CreateRestrictedToken` + Low IL + Job Object）技术上可行，但要正确处理令牌、ACL、进程树，约 1–2 周且难以证明抗绕过
- WSL2 + bubblewrap 需要额外环境；Docker 需要 Docker Desktop

### 未来计划：Docker 命令沙箱（未实现）

思路：把 `run_command` 的每条命令放进一次性容器，固定 argv、由代码拼接 docker 参数：

```bash
docker run --rm --network none --read-only --tmpfs /tmp:size=64m \
  --cap-drop=ALL --security-opt no-new-privileges \
  --pids-limit 64 --memory 512m --cpus 1 \
  -v "<项目目录>:/workspace" -w /workspace --user 1000:1000 \
  agent-eg-runner:latest <argv>
```

| 参数 | 作用 |
|---|---|
| `--network none` | 容器内无网络 |
| `--read-only` + `--tmpfs /tmp` | 根文件系统只读，仅临时目录可写 |
| `--cap-drop=ALL` / `no-new-privileges` | 去能力、禁止提权 |
| `--pids-limit` / `--memory` / `--cpus` | 防 fork 炸弹与资源耗尽 |
| `-v <项目>:/workspace` | 唯一可见的主机目录 |

约束：模型**不能**控制任何 docker 参数（否则 `-v C:/:/host` 可挂载整个磁盘）；`docker` 本身绝不能进白名单（daemon 等价 root）；该方案只隔离 `run_command`，`save_notes`、`search_web` 等工具不经过容器。

之所以先不实现：对作品集而言，**讲清边界和取舍**比一个未经对抗测试的半成品沙箱更有价值。

## 已知限制

- IP 定位只能到城市级，使用 VPN 时不准
- 天气、搜索、网页抓取依赖公网服务，可能被限流或拒绝
- 搜索与网页抓取走 DeepSeek Search / Fetch API，依赖服务可用性并按成功请求计费
- RAG 需要约 6 GB 模型和 GPU；重建索引会重新向量化全部文档，知识库很大时较慢
- 评测只覆盖 32 个任务，未覆盖超长对话与复杂多步规划
- MCP 的 `save_notes`/`read_notes` 使用子进程当前目录，CWD 由客户端决定
- `run_command` 没有 OS 级沙箱，目前只有白名单 + 参数黑名单 + 执行约束，且**暂不要求人工确认**；
  详见「安全设计」一节，接入 Docker 沙箱后再加回确认

## 文档

- [评测设计与失败分析](evals/README.md)
- [演示脚本与讲解词](docs/demo.md)
- [项目进度纪要](docs/PROGRESS.md)
- [RAG 设计](docs/superpowers/specs/2026-11-23-rag-knowledge-search-design.md)
- [FastAPI + SSE 设计](docs/superpowers/specs/2026-12-01-fastapi-sse-chat-design.md)
- [MCP server 设计](docs/superpowers/specs/2026-12-02-mcp-server-design.md)

## Roadmap

- [ ] 精确 token 计数（替换字符数估算）
- [ ] 增量重建索引（目前是全量重建）
- [ ] **Docker 命令沙箱**（隔离 `run_command`，设计见「安全设计」）
- [ ] 更多评测任务：超长对话、复杂多步规划
- [ ] 录屏 demo 与技术博客
