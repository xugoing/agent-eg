"""agent.py 的日志测试。

用 caplog（pytest 内置）捕获日志，验证：
- 调用工具时产生一条 INFO 日志，包含工具名、参数和返回长度
- 直接回答、不调工具时不产生工具日志
"""

import logging

from agent_eg import agent, llm


def test_logs_tool_call(monkeypatch, caplog):
    replies = [
        llm.Reply(
            content=None,
            tool_calls=[
                llm.ToolCall(
                    id="c1",
                    name="calculator",
                    arguments='{"expression": "1+1"}',
                )
            ],
        ),
        llm.Reply(content="答案是 2", tool_calls=[]),
    ]
    monkeypatch.setattr(
        llm, "chat", lambda messages, tools, on_text=None: replies.pop(0)
    )

    with caplog.at_level(logging.INFO):
        agent.run_agent("1+1 等于几", [])

    assert "调用工具" in caplog.text
    assert "calculator" in caplog.text
    assert "返回 1 字" in caplog.text


def test_log_level_is_info(monkeypatch, caplog):
    replies = [
        llm.Reply(
            content=None,
            tool_calls=[
                llm.ToolCall(
                    id="c1",
                    name="calculator",
                    arguments='{"expression": "1+1"}',
                )
            ],
        ),
        llm.Reply(content="2", tool_calls=[]),
    ]
    monkeypatch.setattr(
        llm, "chat", lambda messages, tools, on_text=None: replies.pop(0)
    )

    with caplog.at_level(logging.INFO):
        agent.run_agent("1+1", [])

    info_records = [r for r in caplog.records if r.levelno == logging.INFO]
    assert len(info_records) == 1


def test_no_tool_log_when_direct_answer(monkeypatch, caplog):
    monkeypatch.setattr(
        llm,
        "chat",
        lambda messages, tools, on_text=None: llm.Reply(content="你好", tool_calls=[]),
    )

    with caplog.at_level(logging.INFO):
        agent.run_agent("你好", [])

    assert "调用工具" not in caplog.text
