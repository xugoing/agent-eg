"""search_knowledge 工具的测试。

不加载真模型：把 rag.search 换成假实现，只测工具本身的格式化逻辑。
"""

from agent_eg import tools


def test_search_knowledge_returns_chunks_with_source(monkeypatch):
    monkeypatch.setattr(
        tools.rag,
        "search",
        lambda query: [
            {"source": "项目FAQ.md#3", "text": "本项目的核心是手写 agent 循环", "score": 0.9}
        ],
    )

    result = tools.search_knowledge("这个项目的核心是什么")

    assert "项目FAQ.md#3" in result
    assert "手写 agent 循环" in result


def test_search_knowledge_empty_result(monkeypatch):
    monkeypatch.setattr(tools.rag, "search", lambda query: [])

    result = tools.search_knowledge("不存在的内容")

    assert "没有找到" in result
