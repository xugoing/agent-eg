# MCP Server 实现计划

**Goal:** 把 agent 的 9 个工具暴露成 MCP server（stdio），复用 `tools.list_tools()`，并给工具参数补上 `Annotated` 说明。

**Architecture:** `mcp_server.py` 用官方 SDK 的 `MCPServer` 遍历 `tools.list_tools()` 逐个 `add_tool`；
`tools.py` 的 `_build_parameters` 改为读取 `Annotated` 元数据生成参数 description。

**Tech Stack:** `mcp`（v2，**FastMCP 已改名为 MCPServer**）、Python 3.13 `typing.Annotated`。

**分工约定：** 测试和前端由 Claude 写；`tools.py`、`mcp_server.py` 由用户写。不提交 git。

**设计文档：** `docs/superpowers/specs/2026-12-02-mcp-server-design.md`

**已探明的 API（mcp 2.x，写计划时用真包验证过）：**

```python
from mcp.server.mcpserver import MCPServer   # 不是 FastMCP！mcp 2.x 改名了

server = MCPServer("agent-eg")               # name 可选
server.add_tool(fn, name=..., description=...)  # 程序化注册
server.list_tools()                          # -> list[MCPTool]，同步
server.call_tool(name, arguments)            # -> coroutine，要 await
server.run(transport="stdio")                # stdio 是默认
```

`call_tool` 返回 `CallToolResult`，文本在 `result.content[0].text`，是否出错看 `result.is_error`。

---

## 文件结构

| 文件 | 动作 | 职责 |
|---|---|---|
| `src/agent_eg/tools.py` | 修改 | `list_tools()` + `_build_parameters` 读 Annotated + 工具参数加 `Annotated` |
| `src/agent_eg/mcp_server.py` | 新建 | MCPServer，注册工具，入口 |
| `tests/test_tools_schema.py` | 新建 | list_tools / Annotated schema 测试 |
| `tests/test_mcp_server.py` | 新建 | MCP 注册与调用测试 |
| `pyproject.toml` | 修改 | 加 `agent-mcp` 脚本 |

---

## Task 0: 装依赖（已完成）

```bash
uv add mcp
```

已确认：`mcp` 2.x 里 `FastMCP` 改名 `MCPServer`（`from mcp.server.mcpserver import MCPServer`），
其他 API 见上方「已探明」。

---

## Task 1: tools.py —— list_tools() + Annotated 参数说明

**Files:** Modify `src/agent_eg/tools.py`；Create `tests/test_tools_schema.py`

- [ ] **Step 1: 写测试（Claude）**

```python
"""tools.py 的 list_tools 和 Annotated 参数说明测试。"""

from agent_eg import tools


def test_list_tools_returns_nine_tools():
    registered = tools.list_tools()
    assert len(registered) == 9
    assert "calculator" in registered
    assert "search_knowledge" in registered


def test_list_tools_returns_copy():
    registered = tools.list_tools()
    registered["fake"] = {}          # 改返回结果不该污染注册表
    assert "fake" not in tools._TOOL_REGISTRY


def test_annotated_parameter_flows_into_schema():
    schema = tools.list_tools()["get_weather"]["schema"]
    city = schema["function"]["parameters"]["properties"]["city"]

    assert city["type"] == "string"
    assert "城市" in city.get("description", "")


def test_plain_parameter_has_no_description():
    schema = tools.list_tools()["save_notes"]["schema"]
    content = schema["function"]["parameters"]["properties"]["content"]
    assert content["type"] == "string"
    # save_notes.content 没加 Annotated，就不该有 description
    assert "description" not in content
```

- [ ] **Step 2: 运行确认失败**（`list_tools` 未定义 / 无 description）

```bash
uv run pytest tests/test_tools_schema.py -q
```

- [ ] **Step 3: 写实现（你写）**

**① 顶部 import 改**

```python
from typing import Annotated, get_args, get_origin, get_type_hints
```

（原来只有 `get_type_hints`，补上 `Annotated`、`get_args`、`get_origin`。）

**② `_build_parameters` 改成读 Annotated**

```python
def _build_parameters(func) -> dict:
    sig = inspect.signature(func)
    hints = get_type_hints(func, include_extras=True)   # 关键：保留 Annotated 元数据
    properties = {}
    required = []
    for name, param in sig.parameters.items():
        annotation = hints.get(name, str)
        description = None
        if get_origin(annotation) is Annotated:
            base_type, description = get_args(annotation)
            annotation = base_type
        properties[name] = {"type": _TYPE_MAP.get(annotation, "string")}
        if description:
            properties[name]["description"] = description
        if param.default is inspect.Parameter.empty:
            required.append(name)
    return {"type": "object", "properties": properties, "required": required}
```

关键点（已验证）：
- `get_origin(Annotated[str, "x"])` 返回 `typing.Annotated`
- `get_args(Annotated[str, "x"])` 返回 `(str, "x")`
- `get_args(str)` 返回 `()`（普通类型没有 args，用来区分）

**③ 加 `list_tools()`**

```python
def list_tools() -> dict:
    """返回所有已注册工具 {name: {"func", "schema"}}，供外部（如 MCP）使用"""
    return dict(_TOOL_REGISTRY)
```

**④ 给工具参数加 Annotated**（改函数签名，不改函数体）：

```python
def calculator(expression: Annotated[str, "要计算的数学表达式，例如 1 + 2 * 3"]) -> str:
def get_weather(city: Annotated[str, "城市名，英文写法，例如 Beijing"]) -> str:
def fetch_webpage(url: Annotated[str, "要抓取的完整网址，例如 https://example.com"]) -> str:
def search_web(query: Annotated[str, "搜索关键词"]) -> str:
def search_knowledge(query: Annotated[str, "要在本地知识库中检索的问题或关键词"]) -> str:
```

`save_notes` 的 `content` **不加**（测试里断言它没有 description）。

- [ ] **Step 4: 运行确认通过**

```bash
uv run pytest tests/test_tools_schema.py -q   # 4 passed
uv run pytest -q                             # 全量仍绿（原测试只断言 type，不关心 description）
```

---

## Task 2: mcp_server.py

**Files:** Create `src/agent_eg/mcp_server.py`、`tests/test_mcp_server.py`

- [ ] **Step 1: 写测试（Claude）**

```python
"""MCP server 的测试：注册 9 个工具 + 通过 MCP 调用 calculator。"""

import asyncio

from agent_eg import mcp_server


def test_registers_nine_tools():
    names = {t.name for t in mcp_server.server.list_tools()}
    assert "calculator" in names
    assert "get_weather" in names
    assert "search_knowledge" in names
    assert len(names) == 9


def test_tool_has_description():
    by_name = {t.name: t for t in mcp_server.server.list_tools()}
    assert by_name["get_weather"].description


def test_call_calculator_via_mcp():
    result = asyncio.run(
        mcp_server.server.call_tool("calculator", {"expression": "1+1"})
    )
    assert result.is_error is False
    assert "2" in result.content[0].text


def test_call_unknown_tool_is_error():
    async def run():
        try:
            await mcp_server.server.call_tool("不存在的工具", {})
            return "no error"
        except Exception as e:
            return type(e).__name__
    assert asyncio.run(run()) != "no error"
```

- [ ] **Step 2: 运行确认失败**（`mcp_server` 模块不存在）

- [ ] **Step 3: 写实现（你写）**

```python
"""把 tools.py 的工具暴露成 MCP server（stdio transport）。

外部客户端（Claude Desktop / Claude Code）通过 stdio 调用本进程。
工具来自 tools.list_tools()，不重新实现、不碰私有 _TOOL_REGISTRY。
"""

from mcp.server.mcpserver import MCPServer

from agent_eg import tools

server = MCPServer("agent-eg")


def register_tools() -> None:
    """把 tools.py 里所有已注册工具挂到 MCP server 上"""
    for name, entry in tools.list_tools().items():
        server.add_tool(
            entry["func"],
            name=name,
            description=entry["schema"]["function"]["description"],
        )


register_tools()


def main() -> None:
    server.run(transport="stdio")


if __name__ == "__main__":
    main()
```

关键点：
- `MCPServer` 不是 `FastMCP`（mcp 2.x 改名了）
- `description` 直接取 `entry["schema"]["function"]["description"]`（就是 docstring）
- 参数 schema 由 MCPServer 底层 Pydantic 从函数签名生成，`Annotated` 的说明会自动带过去
- `register_tools()` 在模块 import 时执行一次

- [ ] **Step 4: 运行确认通过**

```bash
uv run pytest tests/test_mcp_server.py -q   # 4 passed
```

---

## Task 3: 入口 + pyproject

**Files:** Modify `pyproject.toml`

- [ ] **Step 1**

```toml
[project.scripts]
agent-eg = "agent_eg.main:main"
agent-server = "agent_eg.server:main"
agent-mcp = "agent_eg.mcp_server:main"
```

- [ ] **Step 2: 验证**

```bash
uv run pytest -q
PYTHONIOENCODING=utf-8 uv run python -c "from agent_eg.mcp_server import server; print(len(server.list_tools()), 'tools')"
```

预期：全绿 + `9 tools`。

---

## Task 4: 手动验证（Claude Code 当 MCP 客户端）

- [ ] **Step 1: 注册 server 到 Claude Code**

```bash
claude mcp add agent-eg -- uv run --directory "c:/Users/Lenovo/Desktop/agent eg" python -m agent_eg.mcp_server
```

（确切参数以 `claude mcp add --help` 为准。）

- [ ] **Step 2: 验证清单**

- [ ] `claude mcp list` 能看到 `agent-eg` 及其 9 个工具
- [ ] 在 Claude Code 里说「用 get_weather 查一下北京天气」，能调起工具并返回天气
- [ ] 说「用 calculator 算 25*4+10」，返回 110
- [ ] （可选）`search_knowledge` 调用时会惰性加载模型，第一次较慢

---

## 自检记录

- **Spec 覆盖**：list_tools(T1)、Annotated(T1)、MCPServer 注册(T2)、调用测试(T2)、
  入口(T3)、Claude Code 验证(T4)。
- **占位符**：无。
- **一致性**：`list_tools()` 返回 `{name: {"func", "schema"}}` 在 T1 定义、T2 使用；
  `schema["function"]["description"]` 路径在 T2 与 `_TOOL_REGISTRY` 结构一致（`tool` 装饰器写入）。
- **API 已用真包验证**：`MCPServer`（非 FastMCP）、`add_tool`、`list_tools`、
  `call_tool`（返回 coroutine）、`run(transport="stdio")`。
