from openai import OpenAI

from agent_eg import config


class ToolCall:
    def __init__(self, id, name, arguments):
        self.id = id
        self.name = name
        self.arguments = arguments


class Reply:
    def __init__(self, content, tool_calls):
        self.content = content
        self.tool_calls = tool_calls


def _make_client():
    if not config.API_KEY:
        raise RuntimeError("没读取到您的DEEPSEEK_API_KEY环境变量，请先设置")
    return OpenAI(api_key=config.API_KEY, base_url=config.BASE_URL)


def chat(messages, tools, on_text=None):
    """进行一次对话，返回信息和要调用的工具。

    on_text 不为 None 时，每收到一段文字就调用 on_text(文字片段)，
    用来实现流式输出；为 None 时只在最后把完整内容放进 Reply。
    """
    client = _make_client()
    response = client.chat.completions.create(
        model=config.MODEL,
        messages=messages,
        tools=tools,
        stream=True,
    )

    content_parts = []
    slots = {}

    for chunk in response:
        # 有些 chunk 的 choices 是空的（比如统计用量的 chunk），跳过
        if not chunk.choices:
            continue
        delta = chunk.choices[0].delta

        # 文字是碎片，边收边回调
        if delta.content:
            content_parts.append(delta.content)
            if on_text:
                on_text(delta.content)

        # 工具调用也是碎片，按 index 攒进各自的槽里
        if delta.tool_calls:
            for tc in delta.tool_calls:
                slot = slots.setdefault(
                    tc.index, {"id": "", "name": "", "arguments": ""}
                )
                if tc.id:
                    slot["id"] = tc.id
                if tc.function:
                    if tc.function.name:
                        slot["name"] = tc.function.name
                    if tc.function.arguments:
                        slot["arguments"] += tc.function.arguments

    # 收尾：按 index 顺序还原成 ToolCall 列表
    tool_calls = []
    for index in sorted(slots):
        slot = slots[index]
        tool_calls.append(
            ToolCall(id=slot["id"], name=slot["name"], arguments=slot["arguments"])
        )

    content = "".join(content_parts)
    return Reply(content=content or None, tool_calls=tool_calls)
