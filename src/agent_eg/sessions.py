from pathlib import Path
import json
import re
import time

SESSIONS_DIR = Path(__file__).resolve().parents[2] / "sessions"

def _safe_id(session_id: str) -> bool:
    return bool(re.fullmatch(r"[A-Za-z0-9_-]+", session_id))


def _read_file(session_id: str) -> dict | list:
    """读原始 JSON；不存在返回 {}；非法 id 抛 ValueError"""
    if not _safe_id(session_id):
        raise ValueError(f"invalid session_id: {session_id!r}")
    path = SESSIONS_DIR / f"{session_id}.json"
    if not path.exists():
        return {}
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _write_file(session_id: str, data: dict) -> None:
    """写入 JSON; 创建文件"""
    if not _safe_id(session_id):
        raise ValueError(f"invalid session_id: {session_id!r}")
    path = SESSIONS_DIR / f"{session_id}.json"
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def load_name(session_id: str) -> str | None:
    """
    获取session_id的会话名称
    session_id: 会话ID
    返回：会话名称    
    """
    data = _read_file(session_id)
    return data.get("name") if isinstance(data, dict) else None


def save_name(session_id: str, name: str) -> None:
    """
    保存session_id的会话名称
    session_id: 会话ID
    name: 会话名称
    无返回
    """
    data = _read_file(session_id)
    if isinstance(data, dict):
        data["name"] = name
    else:
        data = {"name": name, "messages": data}
    _write_file(session_id, data)


def list_sessions() -> list[dict]:
    """
    列出所有会话信息

    返回：[{"id": "会话ID", "preview": "会话预览", "updated_at": "更新时间"}, ...]
    """
    sessions = []
    for file in SESSIONS_DIR.glob("*.json"):
        try:
            with open(file, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, json.JSONDecodeError):
            continue

        if isinstance(data, list):
            messages = data
            name = None
        else:
            messages = data.get("messages", [])
            name = data.get("name")
            
        preview = (messages[-1].get("content") or "")[:50] if messages else ""
        mtime = file.stat().st_mtime
        sessions.append(
            {
                "id": file.stem,
                "preview": preview,
                "updated_at": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(mtime)),
                "name": name,
            }
        )
    return sessions


def load_session(session_id: str) -> list[dict]:
    """
    加载会话信息
    session_id: 会话ID
    返回：[{"role": "user" | "assistant", "content": "消息内容"}, ...]
    """
    data = _read_file(session_id)
    if isinstance(data, list):
        return data
    return data.get("messages", [])


def save_session(session_id: str, history: list[dict]) -> None:
    """
    保存会话信息
    session_id: 会话ID
    history: 全部会话记录
    无返回
    """
    data = _read_file(session_id)
    name = data.get("name") if isinstance(data, dict) else None
    _write_file(session_id, {"name": name, "messages": history})


def delete_session(session_id: str) -> None:
    if not _safe_id(session_id):
        raise ValueError(f"invalid session_id: {session_id!r}")
    path = SESSIONS_DIR / f"{session_id}.json"
    if path.exists():
        path.unlink()