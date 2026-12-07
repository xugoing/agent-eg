import json
import logging

from agent_eg import llm, tools

logger = logging.getLogger("agent")

SYSTEM_PROMPT = (
    "你是一个乐于助人的助手。如果问题需要计算、查询时间、读写笔记、"
    "查询天气、查询本机位置、联网搜索、抓取网页内容或检索本地知识库，请调用相应的工具；否则直接回答。"
    "单个事实或待办用 save_notes；用户要求总结/沉淀某个知识点时用 save_knowledge。"
    "已经获得的信息不要重复查询。"
)


def run_agent(user_input: str, history: list, on_text=None, on_confirm = None) -> str:
    """运行代理

    :param user_input: 用户输入
    :param history: 聊天历史
    :param on_text: 回调函数，用于流式输出
    :return: 模型返回内容
    """
    messages = (
        [{"role": "system", "content": SYSTEM_PROMPT}]
        + history
        + [{"role": "user", "content": user_input}]
    )

    for _ in range(10):
        reply = llm.chat(messages=messages, tools=tools.TOOLS, on_text=on_text)

        if not reply.tool_calls:
            if reply.content:
                return reply.content
            else:
                return "模型没有返回内容"

        else:
            messages.append(
                {
                    "role": "assistant",
                    "content": reply.content,
                    "tool_calls": [
                        {
                            "id": call.id,
                            "type": "function",
                            "function": {
                                "name": call.name,
                                "arguments": call.arguments,
                            },
                        }
                        for call in reply.tool_calls
                    ],
                }
            )

            for call in reply.tool_calls:
                arguments = json.loads(call.arguments or "{}")
                if call.name in tools.DANGEROUS_TOOLS:
                    allowed = on_confirm is not None and on_confirm(call.name, arguments)
                    if not allowed:
                        result = "用户拒绝执行该操作"
                        logger.info("用户拒绝调用工具：%s", call.name)
                    else:
                        result = tools.call_tool(call.name, arguments)
                        logger.info(
                            "用户确认调用工具：%s, 参数 %s, 返回 %d 字",
                            call.name, 
                            call.arguments,
                            len(result)
                        )
                else:
                    result = tools.call_tool(call.name, arguments)
                    logger.info(
                        "调用工具：%s, 参数 %s, 返回 %d 字",
                        call.name, 
                        call.arguments,
                        len(result)
                    )
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call.id,
                        "content": result,
                    }
                )
    raise RuntimeError("超过最大轮数，可能陷入循环")
