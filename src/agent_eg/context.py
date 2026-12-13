import json

from agent_eg import config, llm

MAX_HISTORY_CHARS = config.MAX_HISTORY_CHARS
KEEP_RECENT_MESSAGES = config.KEEP_RECENT_MESSAGES

SUMMARY_PROMPT = (
    "请把下面这段对话压缩成一段简洁的摘要，保留："
    "用户的身份和偏好、已经完成的事、还没完成的事。"
    "不要编造对话里没有的信息。"
)


def _size(history):
    return len(json.dumps(history, ensure_ascii=False))


def _summarize(messages):
    reply = llm.chat(
        messages=[
            {"role": "system", "content": SUMMARY_PROMPT},
            {"role": "user", "content": json.dumps(messages, ensure_ascii=False)},
        ],
        tools=None,
    )
    return reply.content or "(摘要返回失败)"


def compact(history):
    if _size(history) <= MAX_HISTORY_CHARS:
        return history
    if len(history) <= KEEP_RECENT_MESSAGES:
        return history

    old = history[:-KEEP_RECENT_MESSAGES]
    recent = history[-KEEP_RECENT_MESSAGES:]
    summary = _summarize(old)
    return [{"role": "system", "content": f"【更早的对话】{summary}"}] + recent
