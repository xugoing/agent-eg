# FastAPI + SSE 聊天服务 实现计划

**Goal:** 把命令行 agent 变成 HTTP 服务：浏览器流式对话、多会话持久化、危险工具确认。

**Architecture:** `server.py` 用 `StreamingResponse` + `queue.Queue` 把 `on_text` 桥接成 SSE 流；
`on_confirm` 用 `threading.Event` 暂停线程、由 `POST /confirm` 解开。会话存 `sessions/<id>.json`。

**Tech Stack:** FastAPI、uvicorn、httpx（测试）、原生 HTML/JS（前端）。

**分工约定：** 测试和前端由 Claude 写；后端实现（`sessions.py`、`server.py`）由用户写。
不提交 git。

**设计文档：** `docs/superpowers/specs/2026-12-01-fastapi-sse-chat-design.md`

---

## 文件结构

| 文件 | 动作 | 职责 |
|---|---|---|
| `src/agent_eg/sessions.py` | 新建 | 多会话读写 `sessions/<id>.json` |
| `src/agent_eg/server.py` | 新建 | FastAPI 应用、SSE、确认、预热 |
| `static/index.html` | 新建 | 单文件前端（Claude 写） |
| `tests/test_sessions.py` | 新建 | sessions 测试 |
| `tests/test_server.py` | 新建 | server 测试 |
| `pyproject.toml` | 修改 | 加 `agent-server`，修 `agent-eg` 入口 |
| `src/agent_eg/__init__.py` | 修改 | 删模板 `main()` |

---

## Task 0: 装依赖

- [ ] **Step 1**

```bash
cd "c:/Users/Lenovo/Desktop/agent eg"
uv add fastapi uvicorn
uv add --dev httpx
```

（`httpx` 是 FastAPI TestClient 的底层依赖。）

---

## Task 1: sessions.py

**Files:** Create `src/agent_eg/sessions.py`、`tests/test_sessions.py`

- [ ] **Step 1: 写测试（Claude）**

```python
import json
import pytest

from agent_eg import sessions


def test_save_and_load(tmp_path, monkeypatch):
    monkeypatch.setattr(sessions, "SESSIONS_DIR", tmp_path)

    sessions.save_session("abc", [{"role": "user", "content": "你好"}])
    assert sessions.load_session("abc") == [{"role": "user", "content": "你好"}]


def test_load_missing_returns_empty(tmp_path, monkeypatch):
    monkeypatch.setattr(sessions, "SESSIONS_DIR", tmp_path)
    assert sessions.load_session("不存在") == []


def test_save_overwrites(tmp_path, monkeypatch):
    monkeypatch.setattr(sessions, "SESSIONS_DIR", tmp_path)
    sessions.save_session("s1", [{"role": "user", "content": "旧"}])
    sessions.save_session("s1", [{"role": "user", "content": "新"}])
    assert sessions.load_session("s1") == [{"role": "user", "content": "新"}]


def test_list_sessions(tmp_path, monkeypatch):
    monkeypatch.setattr(sessions, "SESSIONS_DIR", tmp_path)
    sessions.save_session("a", [{"role": "assistant", "content": "回答A"}])
    sessions.save_session("b", [{"role": "assistant", "content": "回答B"}])

    listed = sessions.list_sessions()
    ids = {s["id"] for s in listed}
    assert ids == {"a", "b"}
    # preview 应是最后一条消息的截断
    assert any(s["id"] == "a" and "回答A" in s["preview"] for s in listed)


def test_rejects_path_traversal(tmp_path, monkeypatch):
    monkeypatch.setattr(sessions, "SESSIONS_DIR", tmp_path)
    with pytest.raises(ValueError):
        sessions.load_session("../etc/passwd")
    with pytest.raises(ValueError):
        sessions.save_session("a/b", [])
```

- [ ] **Step 2: 运行确认失败**

```bash
uv run pytest tests/test_sessions.py -q
```

预期：`ImportError`（模块不存在）。

- [ ] **Step 3: 写实现（你写）**

规格：

```python
SESSIONS_DIR = Path(__file__).resolve().parents[2] / "sessions"

def _safe_id(session_id: str) -> bool:
    # 只允许字母数字、下划线、连字符；防止 "../" 路径穿越
    return bool(re.fullmatch(r"[A-Za-z0-9_-]+", session_id))

def list_sessions() -> list[dict]:
    # 遍历 SESSIONS_DIR/*.json，返回 [{"id", "preview", "updated_at"}]
    # preview = 最后一条消息 content 的前 50 字
    # updated_at = 文件修改时间（time.strftime 或 mtime 都行，测试只查 id/preview）

def load_session(session_id: str) -> list[dict]:
    # 非法 id 抛 ValueError；文件不存在返回 []

def save_session(session_id: str, history: list[dict]) -> None:
    # 非法 id 抛 ValueError；先 mkdir(parents=True, exist_ok=True)
    # json.dump(ensure_ascii=False, indent=2)
```

关键提示：
- 复用 `memory.py` 的读写风格，只是路径带 `session_id`
- `_safe_id` 用 `re`，非法时抛 `ValueError`（不是静默返回）—— 因为非法 id 说明有 bug 或被攻击，要暴露

- [ ] **Step 4: 运行确认通过**

```bash
uv run pytest tests/test_sessions.py -q   # 5 passed
```

---

## Task 2: server.py —— /chat SSE 流式（先不做确认）

**Files:** Create `src/agent_eg/server.py`、`tests/test_server.py`

- [ ] **Step 1: 写测试（Claude）**

```python
from fastapi.testclient import TestClient

from agent_eg import agent, llm
from agent_eg import server


def test_chat_streams_text_and_done(monkeypatch):
    def fake_chat(messages, tools, on_text=None):
        if on_text:
            on_text("你好")
            on_text("世界")
        return llm.Reply(content="你好世界", tool_calls=[])

    monkeypatch.setattr(agent.llm, "chat", fake_chat)
    monkeypatch.setattr(server.sessions, "SESSIONS_DIR", ...)  # 用 tmp_path

    client = TestClient(server.app)
    with client.stream("POST", "/chat", json={"session_id": "abc", "message": "hi"}) as resp:
        body = "".join(resp.iter_text())

    assert "event: text" in body
    assert "你好" in body
    assert "世界" in body
    assert "event: done" in body
```

（`tmp_path` 用 fixture 传进来，`monkeypatch.setattr(server.sessions, "SESSIONS_DIR", tmp_path)`。）

- [ ] **Step 2: 运行确认失败**

- [ ] **Step 3: 写实现（你写）**

分四块：

**① ChatSession 对象**

```python
class ChatSession:
    def __init__(self):
        self.queue = queue.Queue()   # on_text 塞文字，SSE 生成器往外读
        self.confirm_event = threading.Event()
        self.confirm_result = {"approved": False}

PENDING: dict[str, ChatSession] = {}
```

**② SSE 格式化**

```python
def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"
```

**③ on_text 适配**

```python
def make_on_text(q):
    def on_text(text):
        q.put(("text", text))
    return on_text
```

**④ /chat 端点**

```python
@app.post("/chat")
def chat(body: dict):
    session_id = body["session_id"]
    message = body["message"]
    request_id = str(uuid.uuid4())
    cs = ChatSession()
    PENDING[request_id] = cs
    history = sessions.load_session(session_id)

    def worker():
        try:
            answer = agent.run_agent(message, history, on_text=make_on_text(cs.queue))
            history.append({"role": "user", "content": message})
            history.append({"role": "assistant", "content": answer})
            sessions.save_session(session_id, history)
            cs.queue.put(("done", {}))
        except Exception as e:
            cs.queue.put(("error", {"message": str(e)}))
        finally:
            PENDING.pop(request_id, None)

    threading.Thread(target=worker, daemon=True).start()

    def generate():
        while True:
            kind, payload = cs.queue.get()
            if kind == "text":
                yield _sse("text", {"text": payload})
            elif kind == "done":
                yield _sse("done", {})
                break
            elif kind == "error":
                yield _sse("error", payload)
                break

    return StreamingResponse(generate(), media_type="text/event-stream")
```

关键提示：
- `run_agent` 是**阻塞的**，所以放 `threading.Thread` 里跑，主线程立刻返回 `StreamingResponse` 开始流
- `queue.Queue` 是「生产者-消费者」的桥：worker 线程 `put`，生成器 `get`。`get()` 在队列空时会阻塞等待，这正是我们要的
- `history` 的 append/save 在 worker 里做（run_agent 返回之后），因为只有那时才知道最终答案
- `finally` 里 `PENDING.pop` 保证异常时也清理

- [ ] **Step 4: 运行确认通过**

```bash
uv run pytest tests/test_server.py -q   # 1 passed
```

---

## Task 3: 确认机制（/confirm + on_confirm）

**Files:** Modify `src/agent_eg/server.py`、`tests/test_server.py`

- [ ] **Step 1: 写测试（Claude）—— 分两层，避免 TestClient 并发坑**

```python
import queue
import threading
import time


def test_on_confirm_blocks_until_resolved():
    cs = server.ChatSession()
    q = queue.Queue()
    confirm = server.make_on_confirm(q, cs, "req-1")

    results = []

    def call():
        results.append(confirm("save_notes", {"content": "x"}))

    t = threading.Thread(target=call)
    t.start()
    time.sleep(0.2)
    assert results == []                      # 还在阻塞

    cs.confirm_result["approved"] = True
    cs.confirm_event.set()
    t.join(timeout=2)
    assert results == [True]                  # 解开了，返回 True

    kind, payload = q.get_nowait()
    assert kind == "confirm"
    assert payload["tool"] == "save_notes"
    assert payload["request_id"] == "req-1"


def test_confirm_endpoint_resolves_pending():
    cs = server.ChatSession()
    server.PENDING["req-1"] = cs

    client = TestClient(server.app)
    r = client.post("/confirm", json={"request_id": "req-1", "approved": True})

    assert r.status_code == 200
    assert cs.confirm_result["approved"] is True
    assert cs.confirm_event.is_set()


def test_confirm_endpoint_unknown_request():
    client = TestClient(server.app)
    r = client.post("/confirm", json={"request_id": "不存在", "approved": True})
    assert r.status_code == 404
```

- [ ] **Step 2: 运行确认失败**

- [ ] **Step 3: 写实现（你写）**

**① make_on_confirm**

```python
def make_on_confirm(q, cs, request_id):
    def on_confirm(name, arguments):
        q.put(("confirm", {"request_id": request_id, "tool": name, "args": arguments}))
        cs.confirm_event.wait()          # 阻塞，直到 /confirm 解开
        return cs.confirm_result["approved"]
    return on_confirm
```

**② /confirm 端点**

```python
@app.post("/confirm")
def confirm(body: dict):
    request_id = body["request_id"]
    approved = bool(body.get("approved", False))
    cs = PENDING.get(request_id)
    if cs is None:
        raise HTTPException(status_code=404, detail="request not found")
    cs.confirm_result["approved"] = approved
    cs.confirm_event.set()
    return {"ok": True}
```

**③ /chat 里接上 on_confirm**

在 worker 里调 `run_agent` 时传：

```python
answer = agent.run_agent(
    message, history,
    on_text=make_on_text(cs.queue),
    on_confirm=make_on_confirm(cs.queue, cs, request_id),
)
```

**④ generate() 里加 confirm 事件分支**

```python
elif kind == "confirm":
    yield _sse("confirm", payload)
```

关键提示：
- `confirm_event.wait()` 无超时，会一直等（v1 接受此局限）
- `/confirm` 里 `PENDING.get` 返回 None 就是「request 不存在或已结束」，用 `HTTPException(404)`（需要 `from fastapi import HTTPException`）

- [ ] **Step 4: 运行确认通过**（3 passed）

---

## Task 4: /sessions 列表和读取端点

**Files:** Modify `src/agent_eg/server.py`、`tests/test_server.py`

- [ ] **Step 1: 写测试（Claude）**

```python
def test_list_sessions_endpoint(monkeypatch, tmp_path):
    monkeypatch.setattr(server.sessions, "SESSIONS_DIR", tmp_path)
    server.sessions.save_session("a", [{"role": "assistant", "content": "答案A"}])

    client = TestClient(server.app)
    r = client.get("/sessions")

    assert r.status_code == 200
    assert any(s["id"] == "a" for s in r.json())


def test_get_session_history(monkeypatch, tmp_path):
    monkeypatch.setattr(server.sessions, "SESSIONS_DIR", tmp_path)
    server.sessions.save_session("a", [{"role": "user", "content": "hi"}])

    client = TestClient(server.app)
    r = client.get("/sessions/a")

    assert r.status_code == 200
    assert r.json() == [{"role": "user", "content": "hi"}]
```

- [ ] **Step 2: 运行确认失败**

- [ ] **Step 3: 写实现（你写）**

```python
@app.get("/sessions")
def list_sessions_endpoint():
    return sessions.list_sessions()

@app.get("/sessions/{session_id}")
def get_session(session_id: str):
    try:
        return sessions.load_session(session_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="非法 session_id")
```

- [ ] **Step 4: 运行确认通过**（2 passed）

---

## Task 5: 模型预热 + 入口修正

**Files:** Modify `src/agent_eg/server.py`、`src/agent_eg/__init__.py`、`pyproject.toml`

- [ ] **Step 1: 预热（带跳过开关，测试不加载模型）**

```python
@app.on_event("startup")
def warmup():
    if os.environ.get("SKIP_WARMUP") == "1":
        return
    rag._get_embedder()
    rag._get_reranker()
```

（`from agent_eg import rag`，顶部 `import os`。）

- [ ] **Step 2: server.py 加入口**

```python
def main():
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8000)

if __name__ == "__main__":
    main()
```

- [ ] **Step 3: 修 pyproject.toml 两个脚本**

```toml
[project.scripts]
agent-eg = "agent_eg.main:main"          # 原来是 agent_eg:main，指向模板函数
agent-server = "agent_eg.server:main"
```

- [ ] **Step 4: 删 __init__.py 里的模板函数**（整个文件清空，或只留注释）

- [ ] **Step 5: 验证**

```bash
uv run pytest -q                    # 全绿
uv run agent-eg --help 2>&1 | head -1   # 不再打印 Hello
SKIP_WARMUP=1 uv run agent-server --help  # 能启动（--help 不真跑）
```

> 注意：所有 `test_server.py` 里建 `TestClient(server.app)` 会触发 startup 事件，所以测试文件顶部要 `monkeypatch.setenv("SKIP_WARMUP", "1")`（或 fixture）。Claude 会在写测试时处理。

---

## Task 6: 前端（Claude 写）

**Files:** Create `static/index.html`

Claude 写一个单文件前端，包含：
- 左侧会话列表（`GET /sessions`）
- 右侧聊天区
- `fetch POST /chat` + `ReadableStream` 逐行解析 SSE（`event:`/`data:`）
- 收到 `confirm` 事件时在当前消息下方渲染「允许/拒绝」按钮，点击 `POST /confirm`
- 新会话按钮生成 `crypto.randomUUID()` 作为 session_id
- 无框架、无构建步骤，`uvicorn` 直接挂载静态文件

**挂载静态文件**（`server.py` 加）：

```python
from fastapi.staticfiles import StaticFiles
app.mount("/", StaticFiles(directory="static", html=True), name="static")
```

注意：`/` 挂载要放在所有 API 路由**之后**，否则会吞掉 `/chat`、`/sessions`。

**Step:** Claude 写完后，`uv run agent-server` 启动，浏览器开 `http://127.0.0.1:8000` 手动验证。

---

## Task 7: 端到端手动验证（记录在 demo）

- [ ] **Step 1: 启动**

```bash
uv run agent-server
```

- [ ] **Step 2: 验证清单**

- [ ] 浏览器打开，左侧会话列表为空
- [ ] 发「你好」，流式逐字输出
- [ ] 发「记一下：明天交报告」，弹出「允许/拒绝」
- [ ] 点「允许」→ 保存成功；点「拒绝」→ 不保存
- [ ] 刷新页面，历史还在（持久化）
- [ ] 新会话，两个会话历史互不干扰
- [ ] 问「这个项目有哪些工具」，RAG 检索并引用出处（验证模型预热生效，不卡 20 秒）

---

## 自检记录

- **Spec 覆盖**：SSE 流(T2)、确认(T3)、会话读写(T1)、列表/读取端点(T4)、预热+入口(T5)、
  前端(T6)、端到端(T7)。
- **占位符**：无 TBD/TODO。
- **一致性**：`ChatSession` 的字段（queue/confirm_event/confirm_result）在 T2 定义、
  T3 使用；`make_on_confirm(q, cs, request_id)` 签名在 T3 测试和实现一致；
  SSE 事件名 text/confirm/done/error 在前后端一致。
