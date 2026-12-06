"""MCP stdio 冒烟测试。

真的启动 `python -m agent_eg.mcp_server` 子进程，通过 stdin/stdout 的 JSON-RPC
和它通信 —— 和 Claude Desktop / Claude Code 拉起 MCP server 的方式完全一样。

用法：
    uv run python scripts/mcp_smoke.py
"""

import asyncio
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def main() -> None:
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "agent_eg.mcp_server"],
    )

    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            tools = await session.list_tools()
            names = [t.name for t in tools.tools]
            print(f"工具数：{len(names)}")
            print("工具：" + ", ".join(names))

            result = await session.call_tool("calculator", {"expression": "25*4+10"})
            print(f"calculator(25*4+10) = {result.content[0].text}")

            result = await session.call_tool("get_current_time", {})
            print(f"get_current_time() = {result.content[0].text}")


if __name__ == "__main__":
    asyncio.run(main())
