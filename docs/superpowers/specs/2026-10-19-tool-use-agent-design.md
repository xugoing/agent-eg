# 工具调用型对话 Agent —— 设计文档

- 日期：2026-10-19
- 作者：一个想看懂 agent 原理的计算机大二学生
- 目标：用纯 Python、从零写一个"能看懂原理"的工具调用型对话 agent

## 1. 目标与非目标

### 目标
1. 完整理解 agent 的核心原理：**循环 + 让模型自己决定调用工具**。
2. 代码从零写，不用 LangChain 等框架，每个文件只干一件事，随时能读懂。
3. 能用一个真实的 LLM（DeepSeek）跑起来，回答真实问题。

### 非目标（本期不做）
- 不做网页界面（用命令行就够了）。
- 不做多 agent、记忆向量库、RAG、流式输出等进阶功能。
- 不做复杂的任务规划/自动拆解。

## 2. 技术选型

| 项 | 选择 | 说明 |
|----|------|------|
| 语言 | Python 3 | 用户已会 |
| 模型 | DeepSeek `deepseek-flash` | 国内易注册、便宜、OpenAI 兼容（更强可用 `deepseek-v4-pro`） |
| 接口地址 | `https://api.deepseek.com` | DeepSeek 官方 |
| SDK | `openai`（仅用于发 HTTP 请求） | 用户已安装 |
| agent 循环 | 自己手写 | 这是要学的核心，不藏进 SDK |
| 框架 | 无 | 刻意不用 LangChain |

## 3. 项目结构

```
agent eg/
├── config.py      # 配置：API key（读环境变量）、模型名、base_url
├── llm.py         # 只负责调用 DeepSeek，返回回复内容 + 工具调用请求
├── tools.py       # 工具的定义（schema）+ 真正干活的 Python 函数 + 分发器
├── agent.py       # ★核心：agent 循环（整个项目最值得看懂的文件）
└── main.py        # 命令行入口：读输入、维护历史、打印回答
```

每个文件职责单一，可独立理解、独立测试。

## 4. 核心：agent 循环（数据流）

```
用户输入
   │
   ▼
【系统提示 + 历史对话 + 用户输入】──打包──▶  DeepSeek
   ▲                                            │
   │                                            ▼
   │                                    DeepSeek 回复：
   │                                     a. 直接回答  ──▶ 打印，结束
   │                                     b. 请求调用工具（工具名 + 参数）
   │                                            │
   │                                            ▼ (b)
   │                               tools.py 分发器找到对应 Python 函数
   │                                            │
   │                                            ▼
   └──────────── 把工具执行结果作为一条 tool 消息塞回对话 ──┘
                （回到顶部，再次询问 DeepSeek）
```

伪代码：

```python
def run_agent(user_input, history):
    messages = [system_prompt] + history + [user_message]
    while True:
        reply = llm.chat(messages)          # 问 DeepSeek
        if reply.tool_calls:                # 它想调工具？
            for call in reply.tool_calls:
                result = tools.call_tool(call.name, call.arguments)
                messages.append(tool_result_message(result))
            # 循环回去，把结果告诉 DeepSeek
        else:
            return reply.content            # 拿到最终答案
```

## 5. 四个示例工具（免费、无需额外 key）

| 工具 | 参数 | 返回 | 教学点 |
|------|------|------|--------|
| `calculator` | `expression: str` | 计算结果 | 模型决定调工具 + 传参 |
| `get_current_time` | 无 | 当前时间 | 模型选择调哪个工具 |
| `save_note` | `content: str` | 确认信息 | 工具的副作用（写文件）|
| `read_notes` | 无 | 笔记内容 | 多轮、组合使用工具 |

工具以 JSON Schema 形式描述给模型（DeepSeek 的 function-calling 机制）。

## 6. 错误处理

- **未配 API key**：启动时友好提示应从哪个环境变量读取。
- **网络 / 接口报错**：捕获并提示，允许重试，不闪退。
- **模型调用不存在的工具 / 传错参数**：把错误信息作为工具结果回给模型，让它自我纠正。
- **计算器遇到非法表达式**：返回"算不了"的字符串，不抛异常崩溃。

## 7. 配置与密钥

- API key 从环境变量读取，**不写死在代码里**。
- 默认环境变量名：`DEEPSEEK_API_KEY`（可在 config.py 中改成实际使用的变量名）。
- 模型名 `deepseek-flash`（便宜、适合学习；更强可用 `deepseek-v4-pro`），base_url `https://api.deepseek.com`。
- 注意：旧的 `deepseek-chat` / `deepseek-reasoner` 模型名已于 2026-07-24 弃用，请用新名字。

## 8. 验证方式

先手动跑通以下固定问题，确认行为正确：

| 输入 | 预期行为 |
|------|----------|
| 帮我算 25*4+10 | 调 calculator，答 110 |
| 现在几点 | 调 get_current_time |
| 记一下：明天要交高数作业 | 调 save_note |
| 我之前记了什么 | 调 read_notes |

手动验证通过后，再补一个最小自动化测试。
