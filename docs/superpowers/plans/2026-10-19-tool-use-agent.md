# 工具调用型对话 Agent 实现计划

> **给学习者：** 这个计划采用「先写测试 → 再写实现」的 TDD 方式，每一步都很小。每完成一步就跑一下测试，看到绿色就是对了。本项目**不使用 git 提交**（按你的要求），重点是把每一步看懂、自己也能写。

**目标：** 用纯 Python 从零写一个工具调用型对话 agent，能调用 DeepSeek 回答真实问题。

**架构：** 5 个小文件，各干一件事。核心是一个循环：把用户输入发给 DeepSeek，如果它要调用工具就执行工具并把结果喂回去，否则输出最终答案。

**技术栈：** Python 3、DeepSeek API（`deepseek-flash` 模型，OpenAI 兼容接口）、`openai` SDK、`pytest`。

---

## 文件结构（最终长这样）

```
agent eg/
├── config.py      # 配置：API key（读环境变量）、模型名、base_url
├── llm.py         # 只负责调用 DeepSeek，返回回复内容 + 工具调用请求
├── tools.py       # 工具定义（schema）+ 真正干活的函数 + 分发器
├── agent.py       # ★核心：agent 循环
├── main.py        # 命令行入口
├── notes.txt      # save_note 写入的笔记文件（运行时自动生成）
└── tests/
    ├── test_tools.py   # tools.py 的测试
    └── test_agent.py   # agent.py 的测试（用假 LLM，不花钱）
```

---

## Task 1：项目准备 + config.py

**文件：**
- Create: `config.py`
- Create: `tests/` 目录

- [ ] **Step 1：创建 config.py**

```python
import os

# DeepSeek 的接口地址（兼容 OpenAI 格式）
BASE_URL = "https://api.deepseek.com"

# 使用的模型名：
#   deepseek-flash —— 便宜、快，适合学习和日常使用（默认）
#   deepseek-v4-pro —— 更强，价格更高
MODEL = "deepseek-flash"

# 从环境变量读取 API key（不要写死在代码里，避免泄露）
API_KEY = os.environ.get("DEEPSEEK_API_KEY")
```

- [ ] **Step 2：确认能读取到 key**

在项目目录下运行（Git Bash）：

```bash
python -c "import config; print('有 key' if config.API_KEY else '没读到 key，请先设置 DEEPSEEK_API_KEY 环境变量')"
```

预期：输出 `有 key`。如果输出「没读到 key」，说明环境变量没设置对，先解决这个再往下走。

- [ ] **Step 3：安装 pytest**（测试要用，`openai` 你已经有了）

```bash
pip install pytest
```

预期：安装成功，没有报错。

---

## Task 2：tools.py（先写测试再实现）

这是最独立、最容易测的一个文件，先把它做对。

**文件：**
- Create: `tests/test_tools.py`
- Create: `tools.py`

- [ ] **Step 1：写失败的测试**

```python
# tests/test_tools.py
import tools


def test_calculator_basic():
    assert tools.calculator("25*4+10") == "110"


def test_calculator_invalid():
    assert "无法计算" in tools.calculator("2 +")


def test_calculator_blocks_builtins():
    # 不允许访问任何内置函数，防止乱来
    assert "无法计算" in tools.calculator("__import__('os')")


def test_call_tool_unknown_name():
    assert "不存在" in tools.call_tool("不存在的工具", {})


def test_call_tool_wrong_arguments():
    assert "参数不对" in tools.call_tool("calculator", {"wrong": 1})


def test_save_and_read_note(monkeypatch, tmp_path):
    # 把笔记文件指到临时目录，避免污染项目
    monkeypatch.setattr(tools, "NOTES_FILE", str(tmp_path / "notes.txt"))
    assert "已保存" in tools.save_note("明天交高数作业")
    assert "明天交高数作业" in tools.read_notes()


def test_read_notes_when_empty(monkeypatch, tmp_path):
    monkeypatch.setattr(tools, "NOTES_FILE", str(tmp_path / "没有.txt"))
    assert "还没有" in tools.read_notes()
```

- [ ] **Step 2：运行测试，确认失败**

```bash
pytest tests/test_tools.py -v
```

预期：全部 FAIL，报错 `ModuleNotFoundError: No module named 'tools'`（因为 tools.py 还不存在）。

- [ ] **Step 3：实现 tools.py**

```python
import datetime
import os

# 笔记保存到哪个文件（测试时会临时改掉它）
NOTES_FILE = "notes.txt"


def calculator(expression: str) -> str:
    """计算一个数学表达式，返回结果的字符串。算不了就返回错误提示。"""
    try:
        # 用空的内置函数表，防止表达式里调用危险函数
        result = eval(expression, {"__builtins__": {}}, {})
        return str(result)
    except Exception:
        return f"无法计算表达式：{expression}"


def get_current_time() -> str:
    """返回当前日期和时间。"""
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def save_note(content: str) -> str:
    """把内容追加保存为一条笔记。"""
    with open(NOTES_FILE, "a", encoding="utf-8") as f:
        f.write(content + "\n")
    return "已保存笔记"


def read_notes() -> str:
    """读取之前保存的所有笔记。"""
    if not os.path.exists(NOTES_FILE):
        return "还没有任何笔记"
    with open(NOTES_FILE, "r", encoding="utf-8") as f:
        text = f.read()
    return text if text.strip() else "还没有任何笔记"


# ===== 下面告诉模型：有哪些工具、参数长什么样（JSON Schema）=====

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "calculator",
            "description": "计算一个数学表达式，例如 12*3+5",
            "parameters": {
                "type": "object",
                "properties": {
                    "expression": {
                        "type": "string",
                        "description": "要计算的数学表达式",
                    }
                },
                "required": ["expression"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_current_time",
            "description": "获取当前日期和时间",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "save_note",
            "description": "把一段内容保存为一条笔记",
            "parameters": {
                "type": "object",
                "properties": {
                    "content": {"type": "string", "description": "要保存的笔记内容"}
                },
                "required": ["content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_notes",
            "description": "读取之前保存的所有笔记",
            "parameters": {"type": "object", "properties": {}},
        },
    },
]


# 工具名 -> 真正干活的函数
_FUNCTIONS = {
    "calculator": calculator,
    "get_current_time": get_current_time,
    "save_note": save_note,
    "read_notes": read_notes,
}


def call_tool(name: str, arguments: dict) -> str:
    """根据工具名和参数，找到对应函数执行，返回结果字符串。出错时返回错误信息。"""
    func = _FUNCTIONS.get(name)
    if func is None:
        return f"错误：不存在名为 {name} 的工具"
    try:
        return func(**arguments)
    except TypeError as e:
        return f"错误：参数不对 —— {e}"
    except Exception as e:
        return f"错误：{e}"
```

- [ ] **Step 4：运行测试，确认通过**

```bash
pytest tests/test_tools.py -v
```

预期：7 个测试全部 PASS。

---

## Task 3：llm.py（发请求给 DeepSeek）

**文件：**
- Create: `llm.py`

- [ ] **Step 1：实现 llm.py**

```python
from openai import OpenAI

import config


class ToolCall:
    """模型请求调用一次工具时，包含的信息。"""

    def __init__(self, id, name, arguments):
        self.id = id                 # 这次调用的唯一编号（回话时要用）
        self.name = name             # 工具名，如 "calculator"
        self.arguments = arguments   # 参数，注意是 JSON 字符串


class Reply:
    """DeepSeek 的一次回复。要么是最终答案，要么是要调用工具。"""

    def __init__(self, content, tool_calls):
        self.content = content          # 最终答案文本（可能为 None）
        self.tool_calls = tool_calls    # 工具调用列表，没有则为 []


def _make_client():
    if not config.API_KEY:
        raise RuntimeError(
            "没读到 DEEPSEEK_API_KEY 环境变量。请先设置它再运行。"
        )
    return OpenAI(api_key=config.API_KEY, base_url=config.BASE_URL)


def chat(messages, tools):
    """把 messages 发给 DeepSeek，返回一个 Reply。

    messages 是 OpenAI 格式的消息列表，例如：
        [{"role": "system", "content": "..."},
         {"role": "user", "content": "帮我算 1+1"}]
    """
    client = _make_client()
    response = client.chat.completions.create(
        model=config.MODEL,
        messages=messages,
        tools=tools,
    )
    message = response.choices[0].message

    tool_calls = []
    if message.tool_calls:
        for tc in message.tool_calls:
            tool_calls.append(
                ToolCall(
                    id=tc.id,
                    name=tc.function.name,
                    arguments=tc.function.arguments,  # 这是 JSON 字符串
                )
            )
    return Reply(content=message.content, tool_calls=tool_calls)
```

- [ ] **Step 2：快速冒烟测试（真调一次 DeepSeek，确认能通）**

```bash
python -c "import llm; r = llm.chat([{'role':'user','content':'说一个字'}], tools=[]); print('回复：', r.content)"
```

预期：打印出模型的一个字回复（比如「好」或别的）。如果报网络错误或 key 错误，先排查 key 和网络。

---

## Task 4：agent.py（核心循环，先写测试）

**文件：**
- Create: `tests/test_agent.py`
- Create: `agent.py`

- [ ] **Step 1：写失败的测试（用假 LLM，不花钱）**

```python
# tests/test_agent.py
import agent
import llm


class FakeCall:
    def __init__(self, name, arguments):
        self.id = "call_1"
        self.name = name
        self.arguments = arguments


class FakeReply:
    def __init__(self, content=None, tool_calls=None):
        self.content = content
        self.tool_calls = tool_calls or []


def test_direct_answer(monkeypatch):
    # 模型直接回答，不调工具
    monkeypatch.setattr(llm, "chat", lambda msgs, tools: FakeReply(content="你好！"))
    assert agent.run_agent("你好", []) == "你好！"


def test_uses_calculator_tool(monkeypatch):
    # 模型第一轮要调工具，第二轮给出最终答案
    replies = [
        FakeReply(tool_calls=[FakeCall("calculator", '{"expression": "25*4+10"}')]),
        FakeReply(content="答案是 110"),
    ]
    monkeypatch.setattr(llm, "chat", lambda msgs, tools: replies.pop(0))

    result = agent.run_agent("帮我算 25*4+10", [])
    assert result == "答案是 110"


def test_unknown_tool_error_is_fed_back(monkeypatch):
    # 模型调了不存在的工具 -> 应该把错误信息喂回给模型再问一次
    calls = []

    def fake_chat(messages, tools):
        calls.append(messages)
        if len(calls) == 1:
            return FakeReply(tool_calls=[FakeCall("ghost", "{}")])
        return FakeReply(content="我不知道这个工具")

    monkeypatch.setattr(llm, "chat", fake_chat)

    result = agent.run_agent("用不存在的工具", [])
    assert result == "我不知道这个工具"
    # 第二轮消息里应该有一条 role=tool，且内容是报错信息
    tool_msgs = [m for m in calls[1] if m["role"] == "tool"]
    assert tool_msgs and "不存在" in tool_msgs[0]["content"]
```

- [ ] **Step 2：运行测试，确认失败**

```bash
pytest tests/test_agent.py -v
```

预期：FAIL，报 `ModuleNotFoundError: No module named 'agent'`。

- [ ] **Step 3：实现 agent.py（核心！慢慢读）**

```python
import json

import llm
import tools

# 系统提示：告诉模型它的身份和什么时候该用工具
SYSTEM_PROMPT = (
    "你是一个乐于助人的助手。"
    "如果问题需要计算、查询时间、或读写笔记，请调用相应的工具；"
    "否则直接回答。"
)


def run_agent(user_input: str, history: list) -> str:
    """把用户的一句话交给 agent 循环，返回最终回答文本。

    history 是 OpenAI 格式的历史消息列表（可能为空）。
    """
    # 组装本轮要发给模型的完整消息：系统提示 + 历史 + 本次输入
    messages = [{"role": "system", "content": SYSTEM_PROMPT}] + history + [
        {"role": "user", "content": user_input}
    ]

    # 核心循环
    while True:
        reply = llm.chat(messages, tools=tools.TOOLS)

        if reply.tool_calls:
            # 模型想调用工具：逐个执行，把结果塞回对话，再问一次
            for call in reply.tool_calls:
                # 参数是 JSON 字符串，先解析成 dict
                arguments = json.loads(call.arguments or "{}")
                result = tools.call_tool(call.name, arguments)

                # 记录「助手说要调工具」这条消息（格式要和 OpenAI 一致）
                messages.append(
                    {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [
                            {
                                "id": call.id,
                                "type": "function",
                                "function": {
                                    "name": call.name,
                                    "arguments": call.arguments,
                                },
                            }
                        ],
                    }
                )
                # 记录「工具返回的结果」这条消息
                messages.append(
                    {"role": "tool", "tool_call_id": call.id, "content": result}
                )
            # 循环回到顶部，把工具结果告诉模型，让它继续
        else:
            # 模型直接给出最终答案
            return reply.content or "（模型没有返回内容）"
```

- [ ] **Step 4：运行测试，确认通过**

```bash
pytest tests/test_agent.py -v
```

预期：3 个测试全部 PASS。

---

## Task 5：main.py（命令行入口）

**文件：**
- Create: `main.py`

- [ ] **Step 1：实现 main.py**

```python
from agent import run_agent


def main():
    print("=== 我的第一个 agent ===")
    print("输入问题，agent 会自己决定是否调用工具。")
    print("输入 exit 或 quit 退出。\n")

    history = []  # 保存对话历史，让 agent 记得上下文

    while True:
        try:
            user_input = input("你：").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n再见！")
            break

        if user_input.lower() in ("exit", "quit", "退出"):
            print("再见！")
            break
        if not user_input:
            continue

        try:
            answer = run_agent(user_input, history)
        except Exception as e:
            print(f"出错了：{e}")
            continue

        # 把这一问一答记进历史
        history.append({"role": "user", "content": user_input})
        history.append({"role": "assistant", "content": answer})

        print(f"agent：{answer}\n")


if __name__ == "__main__":
    main()
```

- [ ] **Step 2：启动，跑一遍冒烟测试**

```bash
python main.py
```

预期：打印欢迎语，等待你输入。输入 `exit` 能正常退出。

---

## Task 6：端到端手动验证（用真实 DeepSeek）

- [ ] **Step 1：运行全部测试，确认全绿**

```bash
pytest -v
```

预期：`test_tools.py` 7 个 + `test_agent.py` 3 个，共 10 个测试全部 PASS。

- [ ] **Step 2：启动 agent，逐个试这些真实问题**

```bash
python main.py
```

| 输入 | 预期行为 |
|------|----------|
| 帮我算 25*4+10 | 调 calculator，回答 110 |
| 现在几点 | 调 get_current_time，回答时间 |
| 记一下：明天要交高数作业 | 调 save_note，回答已保存 |
| 我之前记了什么 | 调 read_notes，回答笔记内容 |
| 今天天气怎么样 | 直接回答（没有天气工具，模型会说自己不知道/不会调） |

- [ ] **Step 3：检查 notes.txt 真的写进去了**

```bash
cat notes.txt
```

预期：看到「明天要交高数作业」这一行。

---

## 完成后你可以自己扩展的方向

1. 给 `tools.py` 加新工具（比如查天气、联网搜索），体验「加一个工具」有多简单。
2. 把 `eval` 换成更安全的 `ast` 模块解析，练习写健壮的计算器。
3. 给 `main.py` 加上流式输出，让回答一个字一个字蹦出来。
4. 把历史对话存进文件，重启后还能接着聊。
