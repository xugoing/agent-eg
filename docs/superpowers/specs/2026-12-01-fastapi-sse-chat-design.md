# FastAPI + SSE 聊天服务设计

日期：2026-12-01

## 目标

把命令行 agent 变成一个 HTTP 服务：浏览器里流式对话、多会话持久化、危险工具确认。
核心逻辑复用现有 `agent.run_agent`，不重构 agent 循环。

## 范围与不做的

**做：**
- `POST /chat` 流式返回（SSE）
- `POST /confirm` 确认/拒绝危险工具（human-in-the-loop）
- `GET /sessions` 列出会话、`GET /sessions/{id}` 读历史
- 会话持久化到 `sessions/<id>.json`
- 启动时预热 embedding/reranker 模型
- 单文件前端（原生 JS）

**不做（YAGNI）：**
- 用户认证、登录
- 会话删除/重命名（demo 前手动 `rm -rf sessions/`）
- 前端框架（React/Vue）
- WebSocket

## 传输决策

**SSE + 单独确认接口，不用 WebSocket。**

- 流式输出是单向的（服务器→客户端），SSE 天然匹配 `on_text`
- 确认是控制流（客户端→服务器），用单独 `POST /confirm`
- 前端用 `fetch` + `ReadableStream` 读流，**不用 `EventSource`**（EventSource 只支持 GET）

## 确认机制：暂停等待（block-and-wait）

`on_confirm` 在 HTTP 里不能 `input()`。方案：让 SSE 流暂停，等一个确认请求。

```
客户端                       服务器
  POST /chat {session_id, msg}
  ──────────────────────────────>  后台线程跑 run_agent
  SSE: text 碎片
  <──────────────────────────────
                                   遇到危险工具
  SSE: confirm_required
       {request_id, tool, args}
  <──────────────────────────────  ← 阻塞在 threading.Event
  POST /confirm {request_id,
                 approved}
  ──────────────────────────────>  → 解开 Event，循环继续
  SSE: 剩余 text
  <──────────────────────────────
  SSE: done
  <──────────────────────────────
```

好处：现有同步 `run_agent` 一行不改。`on_confirm` 映射成「存状态 + 等 Event」。

## 架构

```
浏览器（static/index.html）
   fetch POST /chat 读流
   fetch POST /confirm
   GET /sessions
   ▼
server.py（FastAPI）
   on_text   → queue.put → SSE 生成器读队列
   on_confirm → 存 Event + 等待 → /confirm 解开
   ▼
agent.run_agent（不改）
   ▼
sessions.py ↔ sessions/<id>.json
```

## 文件结构

| 文件 | 动作 | 职责 |
|---|---|---|
| `src/agent_eg/server.py` | 新建 | FastAPI 应用、SSE 流、确认端点、模型预热 |
| `src/agent_eg/sessions.py` | 新建 | 多会话读写 `sessions/<id>.json` |
| `static/index.html` | 新建 | 单文件前端 |
| `src/agent_eg/main.py` | 修改 | 保持 CLI 入口不变（或加 `server` 子命令） |

## 组件设计

### 1. `sessions.py`

接口对齐 `memory.py`，只是按会话 id 分开存：

```python
SESSIONS_DIR = Path(__file__).resolve().parents[2] / "sessions"

def list_sessions() -> list[dict]:
    # 遍历 sessions/*.json，返回 [{id, preview, updated_at}]
def load_session(session_id: str) -> list[dict]:
    # 不存在返回 []
def save_session(session_id: str, history: list[dict]) -> None:
    # 写 sessions/<id>.json（ensure_ascii=False, indent=2）
```

session_id 由客户端生成（uuid），服务端不校验格式，只做文件名安全（防 `../` 路径穿越）。

### 2. `server.py`

#### 会话状态对象

每个进行中的聊天请求一个：

```python
class ChatSession:
    def __init__(self):
        self.queue = queue.Queue()          # on_text 塞文字，SSE 读
        self.confirm_event = threading.Event()
        self.confirm_result = {"approved": False}
```

全局 `PENDING: dict[str, ChatSession]`，key 是 `request_id`（uuid）。

#### `on_text` / `on_confirm` 适配

```python
def make_on_text(q):
    def on_text(text):
        q.put(("text", text))
    return on_text

def make_on_confirm(q, session, request_id):
    def on_confirm(name, args):
        q.put(("confirm", {"request_id": request_id, "tool": name, "args": args}))
        session.confirm_event.wait()          # 阻塞直到 /confirm 解开
        return session.confirm_result["approved"]
    return on_confirm
```

#### 端点

| 端点 | 行为 |
|---|---|
| `POST /chat` | body `{session_id, message}`；生成 request_id；创建 ChatSession 放进 `PENDING[request_id]`；起线程跑 `run_agent`；返回 `StreamingResponse`（`text/event-stream`），生成器从 queue 读事件转成 `event: text` / `event: confirm` / `event: done` |
| `POST /confirm` | body `{request_id, approved}`；从 `PENDING` 取会话，写 `confirm_result`，`confirm_event.set()` |
| `GET /sessions` | 调 `sessions.list_sessions()` |
| `GET /sessions/{id}` | 调 `sessions.load_session(id)` |

#### /chat 里的历史读写

1. `history = sessions.load_session(session_id)`
2. `answer = run_agent(message, history, on_text=..., on_confirm=...)`（后台线程）
3. 返回后：`history.append(user)`、`history.append(assistant)`，`sessions.save_session(...)`
4. SSE 发 `event: done`

#### SSE 事件格式

```
event: text
data: {"text": "合肥"}

event: confirm
data: {"request_id": "...", "tool": "save_notes", "args": {...}}

event: done
data: {}
```

#### 模型预热

```python
@app.on_event("startup")
def warmup():
    rag._get_embedder()
    rag._get_reranker()
```

### 3. `static/index.html`

- 左侧会话列表（`GET /sessions`）
- 右侧聊天区，`fetch POST /chat` 后读 `ReadableStream`，逐行解析 SSE 事件
- 收到 `confirm` 事件时，在当前消息下方弹出「允许 / 拒绝」按钮，点击后 `POST /confirm`
- 新会话按钮生成 uuid 作为 session_id

### 4. 入口

`pyproject.toml` 加 `[project.scripts]`：

```toml
agent-server = "agent_eg.server:main"
```

`main()` 里 `uvicorn.run(app, host="127.0.0.1", port=8000)`。顺带把现有 `agent-eg = "agent_eg:main"` 修正为 `agent_eg.main:main`。

## 错误处理

| 情况 | 行为 |
|---|---|
| `session_id` 含路径穿越字符 | 400 |
| `request_id` 不存在或已处理 | 404 |
| `run_agent` 抛异常 | SSE 发 `event: error`，前端显示错误 |
| 客户端在 confirm 时断开 | 后台线程会一直等 Event（v1 接受此局限，后续可加超时清理） |
| 模型未加载完（启动后立刻请求） | 预热已处理；仍可能首次慢，前端显示 loading |

## 测试

- `tests/test_sessions.py`：list/load/save、空目录、非法 session_id 拒绝
- `tests/test_server.py`：用 `httpx` + `TestClient`
  - `/chat` 流式返回 text 事件（假 `llm.chat`）
  - 危险工具触发 confirm 事件，`POST /confirm` approved=true 后继续
  - approved=false 时工具不执行
  - `/sessions` 列表、`/sessions/{id}` 读历史
- 测试里不加载真模型（`run_agent` 的模型走假 `llm.chat`；预热函数测试时跳过）

## 验收标准

1. `uv run pytest -q` 全绿
2. `uv run agent-server` 启动，浏览器打开 `http://127.0.0.1:8000`，能流式对话
3. 记笔记时弹出确认按钮，允许则保存、拒绝则不保存
4. 刷新页面，会话历史还在（持久化）
5. 多会话切换互不干扰
