import os
import tomllib
from pathlib import Path

CONFIG_FILE = Path(__file__).resolve().parents[2] / "config.toml"

_DEFAULTS = {
    "llm": {"base_url": "https://api.deepseek.com", "model": "deepseek-flash"},
    "context": {"max_history_chars": 3000, "keep_recent_messages": 8},
    "logging": {"level": "INFO", "file": "agent.log"},
    "rag": {
        "embedding_model": "BAAI/bge-large-zh-v1.5",
        "reranker_model": "BAAI/bge-reranker-v2-m3",
        "top_k": 3,
        "rerank_top_n": 20,
        "min_score": 0.1,
        "chunk_size": 300,
        "chunk_overlap": 50,
    },
    "shell": {
        "allowed": {
            "git": ["status", "log", "diff", "show"],
            "python": ["-m pytest"],
            "where": [""],
            "findstr": [""],
            "tree": [""],
        }
    },
}


def _load_file(path: Path) -> dict:
    """配置文件不存在时返回空字典，让默认值兜底"""
    if not path.exists():
        return {}
    with open(path, "rb") as f:
        return tomllib.load(f)


def load_settings(path: Path | None = None) -> dict:
    """按 环境变量 > 配置文件 > 默认值 的优先级读出全部配置"""
    path = path or CONFIG_FILE
    file_cfg = _load_file(path)

    def get(section: str, key: str):
        env_name = f"{section.upper()}_{key.upper()}"
        if env_name in os.environ:
            return os.environ[env_name]
        return file_cfg.get(section, {}).get(key, _DEFAULTS[section].get(key))

    return {
        "api_key": os.environ.get("DEEPSEEK_API_KEY"),
        "base_url": get("llm", "base_url"),
        "model": get("llm", "model"),
        "max_history_chars": int(get("context", "max_history_chars")),
        "keep_recent_messages": int(get("context", "keep_recent_messages")),
        "log_level": get("logging", "level"),
        "log_file": get("logging", "file"),
        "embedding_model": get("rag", "embedding_model"),
        "reranker_model": get("rag", "reranker_model"),
        "top_k": int(get("rag", "top_k")),
        "rerank_top_n": int(get("rag", "rerank_top_n")),
        "min_score": float(get("rag", "min_score")),
        "chunk_size": int(get("rag", "chunk_size")),
        "chunk_overlap": int(get("rag", "chunk_overlap")),
        "shell_allowed": get("shell", "allowed"),
    }


_settings = load_settings()

API_KEY = _settings["api_key"]
BASE_URL = _settings["base_url"]
MODEL = _settings["model"]
MAX_HISTORY_CHARS = _settings["max_history_chars"]
KEEP_RECENT_MESSAGES = _settings["keep_recent_messages"]
LOG_LEVEL = _settings["log_level"]
LOG_FILE = _settings["log_file"]
EMBEDDING_MODEL = _settings["embedding_model"]
RERANKER_MODEL = _settings["reranker_model"]
RAG_TOP_K = _settings["top_k"]          # int
RAG_RERANK_TOP_N = _settings["rerank_top_n"]  # int
RAG_MIN_SCORE = _settings["min_score"]
CHUNK_SIZE = _settings["chunk_size"]    # int
CHUNK_OVERLAP = _settings["chunk_overlap"]  # int
SHELL_ALLOWED = _settings["shell_allowed"]
