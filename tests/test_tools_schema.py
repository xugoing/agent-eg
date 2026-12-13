"""tools.py 的 list_tools 和 Annotated 参数说明测试。"""

from agent_eg import tools


def test_list_tools_returns_all_tools():
    registered = tools.list_tools()
    assert len(registered) == 11
    assert "calculator" in registered
    assert "search_knowledge" in registered
    assert "save_knowledge" in registered
    assert "run_command" in registered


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
    """普通类型（没加 Annotated）的参数不该有 description"""
    def f(x: str) -> str:
        """测试函数"""
        return x

    schema = tools._build_parameters(f)

    assert schema["properties"]["x"] == {"type": "string"}
