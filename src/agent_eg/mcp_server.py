"""把 tools.py 的工具暴露成 MCP server（stdio transport）。

外部客户端（Claude Desktop / Claude Code）通过 stdio 调用本进程。
工具来自 tools.list_tools()。
"""

from mcp.server.mcpserver import MCPServer

from agent_eg import tools

server = MCPServer("agent-eg")


def register_tools() -> None:
    for name, entry in tools.list_tools().items():
        server.add_tool(
            entry["func"],
            name = name,
            description = entry["schema"]["function"]["description"],
        )


register_tools()


def main() -> None:
    server.run(transport = "stdio")


if __name__ == "__main__":
    main()