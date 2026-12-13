"""llm.chat 的流式解析测试。

用假的 client 喂一串 chunk，验证碎片能否正确拼回 Reply。
不联网、不花钱。
"""

from agent_eg import llm


class FakeFunction:
    def __init__(self, name=None, arguments=None):
        self.name = name
        self.arguments = arguments


class FakeToolCallDelta:
    def __init__(self, index, id=None, name=None, arguments=None):
        self.index = index
        self.id = id
        # 只带 id 的碎片没有 function，模拟真实 SDK 的行为
        if name is None and arguments is None:
            self.function = None
        else:
            self.function = FakeFunction(name, arguments)


class FakeDelta:
    def __init__(self, content=None, tool_calls=None):
        self.content = content
        self.tool_calls = tool_calls


class FakeChoice:
    def __init__(self, delta):
        self.delta = delta


class FakeChunk:
    def __init__(self, delta=None):
        # delta 为 None 时模拟「空 choices」的 chunk
        self.choices = [FakeChoice(delta)] if delta is not None else []


def install_fake_stream(monkeypatch, chunks):
    """把 _make_client 换成假 client，create() 返回 chunks 的迭代器"""
    captured = {}

    class FakeCompletions:
        def create(self, **kwargs):
            captured.update(kwargs)
            return iter(chunks)

    class FakeChat:
        completions = FakeCompletions()

    class FakeClient:
        chat = FakeChat()

    monkeypatch.setattr(llm, "_make_client", lambda: FakeClient())
    return captured


def test_streams_text_fragments_and_joins_them(monkeypatch):
    chunks = [
        FakeChunk(FakeDelta(content="你好")),
        FakeChunk(FakeDelta(content="，世界")),
        FakeChunk(),  # 空 choices 应被跳过
    ]
    captured = install_fake_stream(monkeypatch, chunks)

    seen = []
    reply = llm.chat([], [], on_text=seen.append)

    assert seen == ["你好", "，世界"]
    assert reply.content == "你好，世界"
    assert reply.tool_calls == []
    assert captured["stream"] is True


def test_accumulates_tool_call_fragments(monkeypatch):
    chunks = [
        FakeChunk(
            FakeDelta(
                tool_calls=[FakeToolCallDelta(0, id="call_1", name="get_weather")]
            )
        ),
        FakeChunk(FakeDelta(tool_calls=[FakeToolCallDelta(0, arguments='{"ci')])),
        FakeChunk(FakeDelta(tool_calls=[FakeToolCallDelta(0, arguments='ty": "Bei')])),
        FakeChunk(FakeDelta(tool_calls=[FakeToolCallDelta(0, arguments='jing"}')])),
    ]
    install_fake_stream(monkeypatch, chunks)

    reply = llm.chat([], [], on_text=None)

    assert len(reply.tool_calls) == 1
    call = reply.tool_calls[0]
    assert call.id == "call_1"
    assert call.name == "get_weather"
    assert call.arguments == '{"city": "Beijing"}'
    # 只调工具没有说话时，content 应该是 None
    assert reply.content is None


def test_handles_multiple_tool_calls_by_index(monkeypatch):
    chunks = [
        FakeChunk(
            FakeDelta(
                tool_calls=[
                    FakeToolCallDelta(0, id="c0", name="calculator"),
                    FakeToolCallDelta(1, id="c1", name="get_weather"),
                ]
            )
        ),
        FakeChunk(
            FakeDelta(
                tool_calls=[
                    FakeToolCallDelta(1, arguments='{"city": "Hefei"}'),
                    FakeToolCallDelta(0, arguments='{"expression": "1+1"}'),
                ]
            )
        ),
    ]
    install_fake_stream(monkeypatch, chunks)

    reply = llm.chat([], [], on_text=None)

    assert [c.id for c in reply.tool_calls] == ["c0", "c1"]
    assert reply.tool_calls[0].arguments == '{"expression": "1+1"}'
    assert reply.tool_calls[1].arguments == '{"city": "Hefei"}'


def test_does_not_call_on_text_when_no_text(monkeypatch):
    chunks = [
        FakeChunk(FakeDelta(tool_calls=[FakeToolCallDelta(0, id="c0", name="x")])),
        FakeChunk(),
    ]
    install_fake_stream(monkeypatch, chunks)

    seen = []
    llm.chat([], [], on_text=seen.append)

    assert seen == []
