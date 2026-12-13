import json
import os
import queue
import threading
import uuid

from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from contextlib import asynccontextmanager
from fastapi.staticfiles import StaticFiles
from pathlib import Path

from agent_eg import agent, sessions, llm

STATIC_DIR = Path(__file__).resolve().parents[2] / "static"
PENDING: dict[str, "ChatSession"] = {}


@asynccontextmanager
async def lifespan(app):
    if os.environ.get("SKIP_WARMUP") != "1":
        from agent_eg import rag
        rag._get_embedder()
        rag._get_reranker()
    yield


app = FastAPI(lifespan = lifespan)


class ChatSession:
    def __init__(self):
        self.queue = queue.Queue()
        self.confirm_event = threading.Event()
        self.confirm_result = {"approved": False}


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def make_on_text(q):
    def on_text(text):
        q.put(("text", text))

    return on_text


def make_on_confirm(q, cs, request_id):
    def on_confirm(name, arguments):
        cs.confirm_event.clear()
        cs.confirm_result["approved"] = False
        q.put(("confirm", {"request_id": request_id, "tool": name, "args": arguments}))
        cs.confirm_event.wait()  # 阻塞，直到 /confirm 解开
        return cs.confirm_result["approved"]

    return on_confirm


def generate_title(user_message: str, assistant_message: str) -> str:
    """根据第一轮对话起一个简短标题"""
    reply = llm.chat(
        messages = [
            {"role": "system", "content": "给这段对话起一个不超过 10 字的标题"},
            {"role": "user", "content": f"用户: {user_message} \n 助手: {assistant_message}"},
        ],
        tools = None,
    )
    return (reply.content or "").strip() or "新对话"


@app.post("/confirm")
def confirm(body: dict):
    request_id = body["request_id"]
    approved = bool(body.get("approved", False))

    cs = PENDING.get(request_id)
    if cs is None:
        raise HTTPException(status_code=404, detail="request not found")

    cs.confirm_result["approved"] = approved
    cs.confirm_event.set()
    return {"ok": True}


@app.post("/chat")
def chat(body: dict):
    session_id = body["session_id"]
    message = body["message"]
    request_id = str(uuid.uuid4())

    cs = ChatSession()
    PENDING[request_id] = cs
    history = sessions.load_session(session_id)

    def worker():
        is_first = len(history) == 0
        try:
            answer = agent.run_agent(
                message,
                history,
                on_text=make_on_text(cs.queue),
                on_confirm=make_on_confirm(cs.queue, cs, request_id),
            )
            history.append({"role": "user", "content": message})
            history.append({"role": "assistant", "content": answer})
            sessions.save_session(session_id, history)
            cs.queue.put(("done", {}))

            if is_first:
                def title_worker():
                    try:
                        name = generate_title(message, answer)
                        sessions.save_name(session_id, name)
                    except Exception:
                        pass

                threading.Thread(target=title_worker, daemon=True).start()
        except Exception as e:
            cs.queue.put(("error", {"message": str(e)}))
        finally:
            PENDING.pop(request_id, None)

    threading.Thread(target=worker, daemon=True).start()

    def generate():
        while True:
            kind, payload = cs.queue.get()
            if kind == "text":
                yield _sse("text", {"text": payload})
            elif kind == "done":
                yield _sse("done", {})
                break
            elif kind == "error":
                yield _sse("error", payload)
                break
            elif kind == "confirm":
                yield _sse("confirm", payload)

    return StreamingResponse(generate(), media_type="text/event-stream")


@app.get("/sessions")
def list_sessions_endpoint():
    return sessions.list_sessions()


@app.get("/sessions/{session_id}")
def get_session(session_id: str):
    try:
        return sessions.load_session(session_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="illegal session_id")


@app.delete("/sessions/{session_id}")
def delete_session(session_id: str):
    try:
        sessions.delete_session(session_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="illegal session_id")
    return {"ok": True}


@app.patch("/sessions/{session_id}")
def rename_session(session_id: str, body: dict):
    name = (body.get("name") or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="name cannot be empty")
    try:
        sessions.save_name(session_id, name)
    except ValueError:
        raise HTTPException(status_code=400, detail="illegal session_id")
    return {"ok": True}


app.mount("/", StaticFiles(directory=str(STATIC_DIR), html=True), name="static")


def main():
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000)


if __name__ == "__main__":
    main()