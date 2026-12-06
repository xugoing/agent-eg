"""agent.py 的测试。

用「假 LLM」代替真实 DeepSeek：不联网、不花钱、结果稳定。
关键：monkeypatch 替换的是 llm.chat，所以 agent.py 里必须写成
    llm.chat(...)
而不是
    from agent_eg.llm import chat
否则替换不到。
"""

from agent_eg import agent, llm


def test_direct_answer(monkeypatch):
    """模型直接回答，不调工具。"""
    monkeypatch.setattr(
        llm,
        "chat",
        lambda messages, tools, on_text=None: llm.Reply(
            content="你好！", tool_calls=[]
        ),
    )
    assert agent.run_agent("你好", []) == "你好！"


def test_uses_calculator_tool(monkeypatch):
    """第一轮要调 calculator，第二轮给出最终答案。"""
    replies = [
        llm.Reply(
            content=None,
            tool_calls=[
                llm.ToolCall(
                    id="call_1",
                    name="calculator",
                    arguments='{"expression": "25*4+10"}',
                )
            ],
        ),
        llm.Reply(content="答案是 110", tool_calls=[]),
    ]
    monkeypatch.setattr(
        llm, "chat", lambda messages, tools, on_text=None: replies.pop(0)
    )

    assert agent.run_agent("帮我算 25*4+10", []) == "答案是 110"


def test_tool_result_is_sent_back(monkeypatch):
    """工具执行结果必须作为 role=tool 的消息塞回对话，模型下一轮才看得到。"""
    seen_messages = []

    def fake_chat(messages, tools, on_text=None):
        seen_messages.append(messages)
        if len(seen_messages) == 1:
            return llm.Reply(
                content=None,
                tool_calls=[
                    llm.ToolCall(
                        id="call_1",
                        name="calculator",
                        arguments='{"expression": "1+1"}',
                    )
                ],
            )
        return llm.Reply(content="2", tool_calls=[])

    monkeypatch.setattr(llm, "chat", fake_chat)

    agent.run_agent("1+1 等于几", [])

    second_round = seen_messages[1]
    tool_messages = [m for m in second_round if m["role"] == "tool"]
    assert len(tool_messages) == 1
    assert tool_messages[0]["content"] == "2"
    assert tool_messages[0]["tool_call_id"] == "call_1"

    # 还要有一条 assistant 消息，带着 tool_calls（原样回传给模型）
    assistant_with_calls = [
        m for m in second_round if m["role"] == "assistant" and m.get("tool_calls")
    ]
    assert len(assistant_with_calls) == 1
    assert assistant_with_calls[0]["tool_calls"][0]["id"] == "call_1"


def test_unknown_tool_error_is_fed_back(monkeypatch):
    """模型调了不存在的工具 -> 错误信息也要喂回去，让它自己纠正。"""
    rounds = []

    def fake_chat(messages, tools, on_text=None):
        rounds.append(messages)
        if len(rounds) == 1:
            return llm.Reply(
                content=None,
                tool_calls=[llm.ToolCall(id="c1", name="ghost", arguments="{}")],
            )
        return llm.Reply(content="我不知道这个工具", tool_calls=[])

    monkeypatch.setattr(llm, "chat", fake_chat)

    result = agent.run_agent("用不存在的工具", [])
    assert result == "我不知道这个工具"

    tool_messages = [m for m in rounds[1] if m["role"] == "tool"]
    assert tool_messages and "不存在" in tool_messages[0]["content"]


def test_multiple_tool_calls_in_one_reply(monkeypatch):
    """一轮回复里有两个工具调用时，两个结果都要回传。"""
    rounds = []

    def fake_chat(messages, tools, on_text=None):
        rounds.append(messages)
        if len(rounds) == 1:
            return llm.Reply(
                content=None,
                tool_calls=[
                    llm.ToolCall(id="c1", name="get_current_time", arguments="{}"),
                    llm.ToolCall(
                        id="c2", name="calculator", arguments='{"expression": "1+1"}'
                    ),
                ],
            )
        return llm.Reply(content="都好了", tool_calls=[])

    monkeypatch.setattr(llm, "chat", fake_chat)

    assert agent.run_agent("现在几点？顺便算下 1+1", []) == "都好了"

    tool_messages = [m for m in rounds[1] if m["role"] == "tool"]
    assert len(tool_messages) == 2
    assert {m["tool_call_id"] for m in tool_messages} == {"c1", "c2"}
