"""sessions.py 的测试。

多会话读写 sessions/<id>.json，接口和 memory.py 类似，只是按会话 id 分开存。
"""

import pytest

from agent_eg import sessions


def test_save_and_load(tmp_path, monkeypatch):
    monkeypatch.setattr(sessions, "SESSIONS_DIR", tmp_path)

    sessions.save_session("abc", [{"role": "user", "content": "你好"}])

    assert sessions.load_session("abc") == [{"role": "user", "content": "你好"}]


def test_load_missing_returns_empty(tmp_path, monkeypatch):
    monkeypatch.setattr(sessions, "SESSIONS_DIR", tmp_path)

    # 用一个合法但从未保存过的 id（中文 id 会被 _safe_id 判为非法）
    assert sessions.load_session("missing-session") == []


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
    assert any(s["id"] == "a" and "回答A" in s["preview"] for s in listed)


def test_rejects_path_traversal(tmp_path, monkeypatch):
    monkeypatch.setattr(sessions, "SESSIONS_DIR", tmp_path)

    with pytest.raises(ValueError):
        sessions.load_session("../etc/passwd")
    with pytest.raises(ValueError):
        sessions.save_session("a/b", [])


# ---------- 会话名字（name 存在同一个 json 文件里）----------


def test_load_session_compatible_with_legacy_list(tmp_path, monkeypatch):
    """旧格式（纯 list）也要能读，且 name 为 None"""
    monkeypatch.setattr(sessions, "SESSIONS_DIR", tmp_path)
    legacy = [{"role": "user", "content": "旧数据"}]
    (tmp_path / "old.json").write_text(
        '[\n  {"role": "user", "content": "旧数据"}\n]', encoding="utf-8"
    )

    assert sessions.load_session("old") == legacy
    assert sessions.load_name("old") is None


def test_save_session_preserves_existing_name(tmp_path, monkeypatch):
    monkeypatch.setattr(sessions, "SESSIONS_DIR", tmp_path)

    sessions.save_name("s1", "我的会话")
    sessions.save_session("s1", [{"role": "user", "content": "hi"}])

    # 保存消息不该冲掉名字
    assert sessions.load_name("s1") == "我的会话"


def test_save_name_preserves_messages(tmp_path, monkeypatch):
    monkeypatch.setattr(sessions, "SESSIONS_DIR", tmp_path)

    sessions.save_session("s1", [{"role": "user", "content": "内容"}])
    sessions.save_name("s1", "新名字")

    assert sessions.load_name("s1") == "新名字"
    assert sessions.load_session("s1") == [{"role": "user", "content": "内容"}]


def test_delete_session_removes_file(tmp_path, monkeypatch):
    monkeypatch.setattr(sessions, "SESSIONS_DIR", tmp_path)

    sessions.save_session("s1", [{"role": "user", "content": "hi"}])
    sessions.delete_session("s1")

    assert sessions.load_session("s1") == []
    assert sessions.load_name("s1") is None


def test_list_sessions_includes_name(tmp_path, monkeypatch):
    monkeypatch.setattr(sessions, "SESSIONS_DIR", tmp_path)

    sessions.save_session("a", [{"role": "assistant", "content": "回答"}])
    sessions.save_name("a", "测试会话")

    a = next(s for s in sessions.list_sessions() if s["id"] == "a")
    assert a["name"] == "测试会话"


def test_list_sessions_name_none_when_unnamed(tmp_path, monkeypatch):
    monkeypatch.setattr(sessions, "SESSIONS_DIR", tmp_path)

    sessions.save_session("a", [{"role": "user", "content": "内容"}])

    a = next(s for s in sessions.list_sessions() if s["id"] == "a")
    assert a["name"] is None
