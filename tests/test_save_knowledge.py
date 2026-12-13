"""save_knowledge 工具的测试。

规则：
- 写到 knowledge/notes/ 下，一个标题一个 .md 文件
- 文件不存在：新建，`# 标题` + 正文
- 同名标题：追加到文件末尾，带时间小标题，不覆盖旧内容
- 标题里的路径字符要清洗，防止写到 notes/ 外面
- 属于危险工具，agent 执行前要用户确认
"""

import pytest

from agent_eg import rag, tools


@pytest.fixture
def knowledge(tmp_path, monkeypatch):
    """把知识库指到临时目录"""
    monkeypatch.setattr(rag, "KNOWLEDGE_DIR", tmp_path)
    return tmp_path


def _save(title, content="内容"):
    return tools.call_tool("save_knowledge", {"title": title, "content": content})


def test_creates_note_file(knowledge):
    msg = _save("Python GIL", "GIL 是 CPython 的全局锁。")

    path = knowledge / "notes" / "Python GIL.md"
    assert path.exists()
    text = path.read_text(encoding="utf-8")
    assert text.startswith("# Python GIL")
    assert "GIL 是 CPython 的全局锁。" in text
    assert "已保存" in msg


def test_appends_when_title_exists(knowledge):
    _save("Python GIL", "第一段：定义。")
    _save("Python GIL", "第二段：影响。")

    text = (knowledge / "notes" / "Python GIL.md").read_text(encoding="utf-8")

    # 一级标题只有一个（注意 "## Python GIL" 里也包含子串 "# Python GIL"，
    # 所以不能直接 count，要按整行比较）
    h1_lines = [line for line in text.splitlines() if line == "# Python GIL"]
    assert len(h1_lines) == 1
    assert "第一段：定义。" in text
    assert "第二段：影响。" in text
    assert text.index("第一段") < text.index("第二段")  # 旧内容在前


def test_sanitizes_path_characters(knowledge):
    _save("../etc/passwd", "恶意路径")

    notes = knowledge / "notes"
    files = list(notes.iterdir())

    assert len(files) == 1
    assert files[0].parent == notes
    assert "/" not in files[0].name and "\\" not in files[0].name
    assert not (knowledge.parent / "etc").exists()


def test_empty_title_falls_back_to_timestamp(knowledge):
    _save("   ", "内容")

    files = list((knowledge / "notes").iterdir())
    assert len(files) == 1
    assert files[0].stem  # 不为空


def test_save_knowledge_is_dangerous():
    assert "save_knowledge" in tools.DANGEROUS_TOOLS


def test_saved_note_makes_index_stale(knowledge, tmp_path):
    """存完笔记后，下次检索应该自动重建索引"""
    state = tmp_path / "state.json"
    rag.mark_index_built(knowledge, state)
    assert rag.index_is_stale(knowledge, state) is False

    _save("新知识", "值得长期保存的结论")

    assert rag.index_is_stale(knowledge, state) is True


def test_tool_schema_has_two_required_params():
    schema = tools.list_tools()["save_knowledge"]["schema"]["function"]

    assert schema["parameters"]["required"] == ["title", "content"]
    assert "知识" in schema["description"]
