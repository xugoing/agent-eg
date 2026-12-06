"""tools.py 的测试。

每个 test_ 开头的函数就是一个独立测试；assert 后面的条件为真才算通过。
运行方式：uv run pytest -v
"""

from agent_eg import tools


def test_calculator_basic():
    assert tools.calculator("25*4+10") == "110"


def test_calculator_invalid():
    # 非法表达式不抛异常，而是返回提示
    assert "无法计算" in tools.calculator("2 +")


def test_calculator_blocks_builtins():
    # 不允许表达式里调用内置函数，防止乱来
    assert "无法计算" in tools.calculator("__import__('os')")


def test_call_tool_unknown_name():
    assert "不存在" in tools.call_tool("不存在的工具", {})


def test_call_tool_wrong_arguments():
    assert "参数不对" in tools.call_tool("calculator", {"wrong": 1})


def test_save_and_read_note(monkeypatch, tmp_path):
    # monkeypatch 把 NOTES_FILE 临时指向临时目录，
    # 这样测试不会污染你真正的 notes.txt（tmp_path 是 pytest 提供的临时文件夹）
    monkeypatch.setattr(tools, "NOTES_FILE", str(tmp_path / "notes.txt"))

    assert "保存成功" in tools.save_notes("明天交高数作业")
    assert "明天交高数作业" in tools.read_notes()


def test_read_notes_when_file_missing(monkeypatch, tmp_path):
    monkeypatch.setattr(tools, "NOTES_FILE", str(tmp_path / "不存在.txt"))
    assert "还没有" in tools.read_notes()


def test_read_notes_when_file_blank(monkeypatch, tmp_path):
    # 文件存在但只有空白字符，也应该算「没有笔记」
    path = tmp_path / "blank.txt"
    path.write_text("\n\n   \n", encoding="utf-8")
    monkeypatch.setattr(tools, "NOTES_FILE", str(path))
    assert "没有笔记" in tools.read_notes()
