"""MCP server 的测试：注册全部工具 + 通过 MCP 调用 calculator。"""

import asyncio

from agent_eg import mcp_server, tools


def test_registers_all_tools():
    tools_list = asyncio.run(mcp_server.server.list_tools())
    names = {t.name for t in tools_list}

    assert "calculator" in names
    assert "get_weather" in names
    assert "search_knowledge" in names
    assert "save_knowledge" in names
    assert len(names) == len(tools.list_tools())


def test_tool_has_description():
    tools_list = asyncio.run(mcp_server.server.list_tools())
    by_name = {t.name: t for t in tools_list}

    assert by_name["get_weather"].description


def test_call_calculator_via_mcp():
    result = asyncio.run(
        mcp_server.server.call_tool("calculator", {"expression": "1+1"})
    )

    assert result.is_error is False
    assert "2" in result.content[0].text


def test_call_unknown_tool_raises():
    async def run():
        try:
            await mcp_server.server.call_tool("不存在的工具", {})
            return "no error"
        except Exception as e:
            return type(e).__name__

    assert asyncio.run(run()) != "no error"
