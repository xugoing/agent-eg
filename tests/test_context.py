"""context.compact 的测试。

用假 LLM 代替真实摘要，重点验证：
- 历史短的时候不动
- 历史长的时候，旧消息变成摘要、最近 8 条保留
- 边界情况（消息数刚好等于保留数）不会拿空列表去摘要
"""

from agent_eg import context, llm


def make_history(pairs: int, filler: int = 200) -> list:
    """生成 pairs 轮对话，每条消息都很长，保证超过字符阈值"""
    history = []
    for i in range(pairs):
        history.append({"role": "user", "content": f"第{i}个问题" + "内容" * filler})
        history.append(
            {"role": "assistant", "content": f"第{i}个回答" + "内容" * filler}
        )
    return history


def install_fake_chat(monkeypatch, reply_text="摘要内容"):
    calls = []

    def fake_chat(messages, tools, on_text=None):
        calls.append({"messages": messages, "tools": tools})
        return llm.Reply(content=reply_text, tool_calls=[])

    monkeypatch.setattr(llm, "chat", fake_chat)
    return calls


def test_short_history_is_returned_unchanged(monkeypatch):
    calls = install_fake_chat(monkeypatch)
    history = [{"role": "user", "content": "你好"}]

    result = context.compact(history)

    assert result == history
    assert calls == []


def test_long_history_is_compacted(monkeypatch):
    calls = install_fake_chat(monkeypatch, reply_text="用户叫小徐，喜欢简洁回答")
    history = make_history(10)  # 20 条消息，肯定超过 3000 字符

    result = context.compact(history)

    # 1 条摘要 + 最近 8 条
    assert len(result) == 9
    assert result[0]["role"] == "system"
    assert "用户叫小徐" in result[0]["content"]
    assert result[1:] == history[-8:]

    # 只调用了一次摘要
    assert len(calls) == 1


def test_summary_prompt_contains_old_messages(monkeypatch):
    calls = install_fake_chat(monkeypatch)
    history = make_history(10)

    context.compact(history)

    summarization_messages = calls[0]["messages"]
    # 摘要请求本身不带工具
    assert calls[0]["tools"] is None
    # 被压缩的旧消息内容确实交给了模型
    assert "第0个问题" in summarization_messages[1]["content"]
    # 最近 8 条不应该出现在摘要请求里
    assert "第9个问题" not in summarization_messages[1]["content"]


def test_too_few_messages_are_not_summarized_even_if_long(monkeypatch):
    calls = install_fake_chat(monkeypatch)
    history = make_history(4)  # 正好 8 条，但每条都很长

    result = context.compact(history)

    assert result == history
    assert calls == []
