# MCP Server 设计

日期：2026-12-02

## 目标

把 agent 的 9 个工具暴露成 MCP server（stdio transport），让 Claude Desktop / Claude Code
等 MCP 客户端能发现并调用。工具复用现有 `tools.py`，不重新实现。

## 范围与不做的

**做：**
- stdio transport 的 MCP server（官方 `mcp` SDK，FastMCP）
- 暴露全部 9 个工具，复用 `_TOOL_REGISTRY`
- 测试（SDK 自带测试工具 + Claude Code `claude mcp add` 手动验证）

**不做（YAGNI）：**
- HTTP transport（已会 FastAPI，再做一个 transport 无新东西）
- MCP resources / prompts（只做 tools）
- 认证、多 server、多客户端状态

## 技术决策

### 消费方：Claude Desktop / Claude Code

- 用户没装 Claude Desktop，但有 Claude Code —— 用 `claude mcp add` 验证
- Claude Desktop 配置（`claude_desktop_config.json`）写进文档，用户以后装了可直接用

### transport：stdio

MCP server 作为子进程，JSON-RPC 消息走 stdin/stdout，不开端口。
客户端（Claude Desktop / Code）负责拉起进程。

### 实现：官方 `mcp` SDK（FastMCP）

- FastMCP 的 `@mcp.tool()` 装饰器模式与项目已有 `@tool` 同构，理解成本低
- 底层 JSON-RPC 分帧、请求响应配对是样板代码，用 SDK 省掉，重点放在协议理解

## 架构

```
Claude Desktop / Claude Code（MCP 客户端）
    │ stdio（JSON-RPC over stdin/stdout）
    ▼
src/agent_eg/mcp_server.py（FastMCP server）
    │ 遍历 tools._TOOL_REGISTRY，逐个注册
    ▼
tools.py（9 个工具 + @tool 自动 schema，原样不动）
```

## 工具复用：一个来源

`tools.py` 里 `_TOOL_REGISTRY` 已存 `{name: {"func": 函数, "schema": {...}}}`。
加一个公开访问函数 `tools.list_tools()`（返回注册表内容），
`mcp_server.py` 通过它遍历注册，不碰私有 `_TOOL_REGISTRY`：

```
# tools.py
def list_tools() -> dict:
    """返回所有已注册工具 {name: {"func", "schema"}}，供外部（如 MCP）使用"""
    return dict(_TOOL_REGISTRY)

# mcp_server.py
for name, entry in tools.list_tools().items():
    mcp.add_tool(entry["func"], name=name, description=...)
```

好处：

- 一个注册表同时服务「自己的 agent」和「外部 MCP 客户端」
- 加新工具时，两个入口自动都有了
- MCP 不碰 tools.py 的私有数据（下划线开头 = 内部实现，可随时改）

注意：FastMCP 从函数签名（Pydantic）生成 schema，`func` 需要类型标注（现有工具都有）。
确切的 `add_tool` API 在 Task 0 装包后验证。

## 参数说明（Annotated）—— 随本次一起做

当前 `_build_parameters` 只生成 `{"type": "string"}`，参数没有 description。
本次引入 `Annotated[str, "说明"]`，让参数描述同时流入两个消费方：

```
def get_weather(city: Annotated[str, "城市名，英文，如 Beijing"]) -> str:
```

1. **自己的 agent**：`_build_parameters` 用 `get_type_hints(func, include_extras=True)`
   读出 `Annotated` 元数据，把说明写进 schema 的 `description` 字段 → 模型传参更准
2. **MCP**：FastMCP 底层是 Pydantic，`Annotated[str, "..."]` 自动变成 `Field(description="...")`
   → Claude Desktop 拿到带说明的参数 schema

要给哪些参数加说明：所有「参数值有格式/约束」的工具，例如
`get_weather.city`（英文城市名）、`calculator.expression`（数学表达式）、
`fetch_webpage.url`（完整 http 网址）、`search_web.query`/`search_knowledge.query`（关键词）。

## 暴露全部 9 个工具

| 工具 | 说明 |
|---|---|
| calculator / get_current_time | 纯计算，无外部依赖 |
| save_notes / read_notes | 写当前目录 notes.txt（CWD 由客户端决定，v1 接受） |
| fetch_webpage / search_web | 联网 |
| get_weather / get_location | 联网 |
| search_knowledge | 惰性加载 6GB 模型；server 启动时不加载，调用时才加载 |

## 入口与配置

`pyproject.toml` 加：

```toml
[project.scripts]
agent-mcp = "agent_eg.mcp_server:main"
```

Claude Desktop 配置（用户以后装了用；现在用 Claude Code `claude mcp add`）：

```json
{
  "mcpServers": {
    "agent-eg": {
      "command": "uv",
      "args": ["run", "python", "-m", "agent_eg.mcp_server"]
    }
  }
}
```

## 错误处理

| 情况 | 行为 |
|---|---|
| 工具抛异常 | FastMCP 返回错误给客户端；工具函数内部已 try/except 兜底 |
| 未知工具 | MCP 协议层面客户端不会请求未注册工具；注册表遍历保证一致 |
| server 启动时 `search_knowledge` 模型未加载 | 惰性加载，首次调用慢 |

## 测试

- `tests/test_mcp_server.py`：
  - 用 MCP SDK 的测试工具（in-memory transport 或官方测试 client）发起「列出工具」「调用工具」
  - 验证工具列表包含 9 个名字
  - 验证 `calculator("1+1")` 返回 `"2"`（走真实 tools.py）
  - `search_knowledge` 不测真模型（假 `rag.search` 或只测工具在列表里）
- 手动验证：`claude mcp add` 后，在 Claude Code 里调一次 `get_weather`

## 验收标准

1. `uv run pytest -q` 全绿
2. `uv run agent-mcp` 能启动（stdio 等待输入）
3. 测试能列出 9 个工具、调用 `calculator` 返回正确结果
4. `claude mcp add` 手动验证一次真实调用（weather 或 time）
5. 参数说明：`get_weather` 的 schema 里 `city` 带 description（自己 agent 和 MCP 两侧都能看到）
6. `tools.py` 除「加 Annotated 参数说明」外不改其他逻辑
