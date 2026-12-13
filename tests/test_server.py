"""server.py 的测试。

用 FastAPI TestClient 测 HTTP 层；agent 的 LLM 用假实现，不联网。
会话目录指到 tmp_path，不污染项目的 sessions/。
"""

import queue
import threading
import time

import pytest
from fastapi.testclient import TestClient

from agent_eg import agent, llm, sessions, server


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    """每个测试：独立会话目录 + 跳过模型预热"""
    monkeypatch.setattr(sessions, "SESSIONS_DIR", tmp_path)
    monkeypatch.setenv("SKIP_WARMUP", "1")
    return tmp_path


def test_chat_streams_text_and_done(monkeypatch):
    def fake_chat(messages, tools, on_text=None):
        if on_text:
            on_text("你好")
            on_text("世界")
        return llm.Reply(content="你好世界", tool_calls=[])

    monkeypatch.setattr(agent.llm, "chat", fake_chat)

    client = TestClient(server.app)
    with client.stream(
        "POST", "/chat", json={"session_id": "abc", "message": "hi"}
    ) as resp:
        body = "".join(resp.iter_text())

    assert resp.status_code == 200
    assert "event: text" in body
    assert "你好" in body
    assert "世界" in body
    assert "event: done" in body


def test_on_confirm_blocks_until_resolved():
    """on_confirm 会阻塞线程，直到 confirm_event 被 set"""
    cs = server.ChatSession()
    q = queue.Queue()
    confirm = server.make_on_confirm(q, cs, "req-1")

    results = []

    def call():
        results.append(confirm("save_notes", {"content": "x"}))

    t = threading.Thread(target=call)
    t.start()
    time.sleep(0.2)

    assert results == []  # 还在阻塞

    cs.confirm_result["approved"] = True
    cs.confirm_event.set()
    t.join(timeout=2)

    assert results == [True]

    kind, payload = q.get_nowait()
    assert kind == "confirm"
    assert payload["tool"] == "save_notes"
    assert payload["request_id"] == "req-1"


def test_on_confirm_can_be_called_twice_in_one_request():
    """同一次 /chat 里第二次确认必须重新等待，不能沿用上一次的结果"""
    cs = server.ChatSession()
    q = queue.Queue()
    confirm = server.make_on_confirm(q, cs, "req-1")

    # 第一次：批准
    first = []
    t1 = threading.Thread(target=lambda: first.append(confirm("save_notes", {"content": "a"})))
    t1.start()
    time.sleep(0.2)
    cs.confirm_result["approved"] = True
    cs.confirm_event.set()
    t1.join(timeout=2)
    assert first == [True]

    # 第二次：必须重新阻塞等待，而不是立刻返回上一次的 True
    second = []
    t2 = threading.Thread(target=lambda: second.append(confirm("save_notes", {"content": "b"})))
    t2.start()
    time.sleep(0.2)
    assert second == []          # 如果这里不是空，说明沿用了上一次的结果

    cs.confirm_result["approved"] = False
    cs.confirm_event.set()
    t2.join(timeout=2)
    assert second == [False]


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
    r = client.post("/confirm", json={"request_id": "no-such", "approved": True})

    assert r.status_code == 404


def test_index_page_served():
    client = TestClient(server.app)
    r = client.get("/")

    assert r.status_code == 200
    assert "agent-eg" in r.text
    assert "新会话" in r.text


def test_list_sessions_endpoint():
    sessions.save_session("a", [{"role": "assistant", "content": "答案A"}])

    client = TestClient(server.app)
    r = client.get("/sessions")

    assert r.status_code == 200
    listed = r.json()
    assert any(s["id"] == "a" for s in listed)


def test_get_session_history():
    sessions.save_session("a", [{"role": "user", "content": "hi"}])

    client = TestClient(server.app)
    r = client.get("/sessions/a")

    assert r.status_code == 200
    assert r.json() == [{"role": "user", "content": "hi"}]


def test_get_session_invalid_id():
    client = TestClient(server.app)
    r = client.get("/sessions/不存在")

    assert r.status_code == 400


def test_chat_emits_error_event_when_agent_raises(monkeypatch):
    def broken_chat(messages, tools, on_text=None):
        raise RuntimeError("模型炸了")

    monkeypatch.setattr(agent.llm, "chat", broken_chat)

    client = TestClient(server.app)
    with client.stream(
        "POST", "/chat", json={"session_id": "abc", "message": "hi"}
    ) as resp:
        body = "".join(resp.iter_text())

    assert "event: error" in body
    assert "模型炸了" in body


def test_chat_saves_history(monkeypatch):
    def fake_chat(messages, tools, on_text=None):
        return llm.Reply(content="回答", tool_calls=[])

    monkeypatch.setattr(agent.llm, "chat", fake_chat)

    client = TestClient(server.app)
    with client.stream(
        "POST", "/chat", json={"session_id": "abc", "message": "问题"}
    ) as resp:
        "".join(resp.iter_text())

    history = sessions.load_session("abc")
    assert len(history) == 2
    assert history[0] == {"role": "user", "content": "问题"}
    assert history[1] == {"role": "assistant", "content": "回答"}


# ---------- 会话删除 / 重命名 / AI 起名 ----------


def test_delete_session_endpoint():
    sessions.save_session("a", [{"role": "user", "content": "hi"}])

    client = TestClient(server.app)
    r = client.delete("/sessions/a")

    assert r.status_code == 200
    assert sessions.load_session("a") == []


def test_rename_session_endpoint():
    sessions.save_session("a", [{"role": "user", "content": "hi"}])

    client = TestClient(server.app)
    r = client.patch("/sessions/a", json={"name": "新名字"})

    assert r.status_code == 200
    assert sessions.load_name("a") == "新名字"


def test_chat_generates_title_on_first_message(monkeypatch):
    def fake_chat(messages, tools, on_text=None):
        return llm.Reply(content="回答", tool_calls=[])

    monkeypatch.setattr(agent.llm, "chat", fake_chat)
    # 起名是异步的，用假实现避免真调 LLM
    monkeypatch.setattr(server, "generate_title", lambda user, ans: "AI 起的标题")

    client = TestClient(server.app)
    with client.stream(
        "POST", "/chat", json={"session_id": "abc", "message": "问题"}
    ) as resp:
        "".join(resp.iter_text())

    # 异步起名，轮询等待名字出现
    deadline = time.time() + 2
    while sessions.load_name("abc") is None and time.time() < deadline:
        time.sleep(0.05)

    assert sessions.load_name("abc") == "AI 起的标题"


def test_chat_does_not_regen_title_when_not_first(monkeypatch):
    def fake_chat(messages, tools, on_text=None):
        return llm.Reply(content="回答", tool_calls=[])

    monkeypatch.setattr(agent.llm, "chat", fake_chat)
    called = []
    monkeypatch.setattr(
        server, "generate_title", lambda user, ans: called.append(1) or "不该被调"
    )

    sessions.save_session(
        "abc",
        [{"role": "user", "content": "旧问题"}, {"role": "assistant", "content": "旧回答"}],
    )
    sessions.save_name("abc", "旧名字")

    client = TestClient(server.app)
    with client.stream(
        "POST", "/chat", json={"session_id": "abc", "message": "新问题"}
    ) as resp:
        "".join(resp.iter_text())

    time.sleep(0.3)
    assert called == []
    assert sessions.load_name("abc") == "旧名字"
