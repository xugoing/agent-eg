"""危险工具确认机制的测试。

危险工具（tools.DANGEROUS_TOOLS）执行前要经过 on_confirm 回调：
- 回调返回 True  -> 执行
- 回调返回 False -> 拒绝，不执行
- 没传回调       -> 默认拒绝（fail-closed）

安全工具不该触发确认。
"""

from agent_eg import agent, llm, tools


def make_fake_chat(tool_name, arguments):
    """第一轮请求工具，第二轮给最终答案。返回 (fake_chat, 记录的 messages)"""
    rounds = []

    def fake_chat(messages, tools, on_text=None):
        rounds.append([dict(m) for m in messages])
        if len(rounds) == 1:
            return llm.Reply(
                content=None,
                tool_calls=[
                    llm.ToolCall(id="call_1", name=tool_name, arguments=arguments)
                ],
            )
        return llm.Reply(content="处理完了", tool_calls=[])

    return fake_chat, rounds


def install_tool_spy(monkeypatch):
    """替换 tools.call_tool，记录调用并返回固定结果"""
    executed = []

    def spy(name, arguments):
        executed.append((name, arguments))
        return "工具执行结果"

    monkeypatch.setattr(tools, "call_tool", spy)
    return executed


def test_dangerous_tool_executes_when_confirmed(monkeypatch):
    fake_chat, _ = make_fake_chat("save_notes", '{"content": "周五交作业"}')
    monkeypatch.setattr(llm, "chat", fake_chat)
    executed = install_tool_spy(monkeypatch)

    answer = agent.run_agent(
        "记一下", [], on_confirm=lambda name, args: True
    )

    assert answer == "处理完了"
    assert executed == [("save_notes", {"content": "周五交作业"})]


def test_dangerous_tool_is_skipped_when_rejected(monkeypatch):
    fake_chat, _ = make_fake_chat("save_notes", '{"content": "周五交作业"}')
    monkeypatch.setattr(llm, "chat", fake_chat)
    executed = install_tool_spy(monkeypatch)

    agent.run_agent("记一下", [], on_confirm=lambda name, args: False)

    assert executed == []  # 工具一次都没执行


def test_dangerous_tool_is_skipped_without_callback(monkeypatch):
    """fail-closed：没提供确认回调时，危险工具默认拒绝"""
    fake_chat, _ = make_fake_chat("save_notes", '{"content": "x"}')
    monkeypatch.setattr(llm, "chat", fake_chat)
    executed = install_tool_spy(monkeypatch)

    agent.run_agent("记一下", [])

    assert executed == []


def test_rejection_message_is_sent_back_to_model(monkeypatch):
    fake_chat, rounds = make_fake_chat("save_notes", '{"content": "x"}')
    monkeypatch.setattr(llm, "chat", fake_chat)
    install_tool_spy(monkeypatch)

    agent.run_agent("记一下", [], on_confirm=lambda name, args: False)

    second_round = rounds[1]
    tool_messages = [m for m in second_round if m.get("role") == "tool"]
    assert tool_messages
    assert "拒绝" in tool_messages[0]["content"]


def test_safe_tool_does_not_ask_for_confirmation(monkeypatch):
    calls = []
    fake_chat, _ = make_fake_chat("get_current_time", "{}")
    monkeypatch.setattr(llm, "chat", fake_chat)
    executed = install_tool_spy(monkeypatch)

    def on_confirm(name, args):
        calls.append(name)
        return False  # 如果安全工具错误地来问，就会被拒绝，测试能看出来

    agent.run_agent("现在几点", [], on_confirm=on_confirm)

    assert calls == []                     # 压根没问
    assert executed == [("get_current_time", {})]  # 安全工具正常执行
