import json
import os

HISTORY_FILE = "history.json"


def load_history() -> list:
    """加载历史记录，当文件不存在时返回空列表"""
    if os.path.exists(HISTORY_FILE):
        try:
            with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                history = json.load(f)
                return history
        except (json.JSONDecodeError, OSError):
            return []
    else:
        return []


def save_history(history: list):
    """保存历史记录"""
    with open(HISTORY_FILE, "w", encoding="utf-8") as f:
        json.dump(history, f, ensure_ascii=False, indent=2)
