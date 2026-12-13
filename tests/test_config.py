"""config.load_settings 的测试。

核心验证「环境变量 > 配置文件 > 默认值」这个优先级。
所有测试都用 tmp_path 里的临时配置，不碰项目真实的 config.toml。
"""

from agent_eg import config

_ENV_NAMES = (
    "LLM_BASE_URL",
    "LLM_MODEL",
    "CONTEXT_MAX_HISTORY_CHARS",
    "CONTEXT_KEEP_RECENT_MESSAGES",
    "LOGGING_LEVEL",
    "LOGGING_FILE",
    "RAG_EMBEDDING_MODEL",
    "RAG_RERANKER_MODEL",
    "RAG_TOP_K",
    "RAG_RERANK_TOP_N",
    "RAG_MIN_SCORE",
    "RAG_CHUNK_SIZE",
    "RAG_CHUNK_OVERLAP",
    "SHELL_ALLOWED",
)


def clear_env(monkeypatch):
    """清掉可能影响结果的环境变量，保证测试可重复"""
    for name in _ENV_NAMES:
        monkeypatch.delenv(name, raising=False)


def write_config(tmp_path, content: str):
    path = tmp_path / "config.toml"
    path.write_text(content, encoding="utf-8")
    return path


def test_defaults_when_file_missing(tmp_path, monkeypatch):
    clear_env(monkeypatch)

    settings = config.load_settings(tmp_path / "missing.toml")

    assert settings["base_url"] == "https://api.deepseek.com"
    assert settings["model"] == "deepseek-flash"
    assert settings["max_history_chars"] == 3000
    assert settings["keep_recent_messages"] == 8
    assert settings["log_level"] == "INFO"
    assert settings["log_file"] == "agent.log"


def test_file_overrides_defaults(tmp_path, monkeypatch):
    clear_env(monkeypatch)
    path = write_config(
        tmp_path,
        """
[llm]
model = "my-model"
""",
    )

    settings = config.load_settings(path)

    # 文件里写了的用文件的值
    assert settings["model"] == "my-model"
    # 文件里没写的回落到默认值
    assert settings["base_url"] == "https://api.deepseek.com"
    assert settings["max_history_chars"] == 3000


def test_env_overrides_file(tmp_path, monkeypatch):
    clear_env(monkeypatch)
    path = write_config(
        tmp_path,
        """
[llm]
model = "from-file"
""",
    )
    monkeypatch.setenv("LLM_MODEL", "from-env")

    settings = config.load_settings(path)

    assert settings["model"] == "from-env"


def test_env_numbers_are_converted_to_int(tmp_path, monkeypatch):
    clear_env(monkeypatch)
    monkeypatch.setenv("CONTEXT_MAX_HISTORY_CHARS", "5000")
    monkeypatch.setenv("CONTEXT_KEEP_RECENT_MESSAGES", "4")

    settings = config.load_settings(tmp_path / "missing.toml")

    assert settings["max_history_chars"] == 5000
    assert settings["keep_recent_messages"] == 4
    assert isinstance(settings["max_history_chars"], int)


def test_api_key_comes_from_env(tmp_path, monkeypatch):
    clear_env(monkeypatch)
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-test-123")

    settings = config.load_settings(tmp_path / "missing.toml")

    assert settings["api_key"] == "sk-test-123"


def test_rag_defaults(tmp_path, monkeypatch):
    clear_env(monkeypatch)

    settings = config.load_settings(tmp_path / "missing.toml")

    assert settings["embedding_model"] == "BAAI/bge-large-zh-v1.5"
    assert settings["reranker_model"] == "BAAI/bge-reranker-v2-m3"
    assert settings["top_k"] == 3
    assert settings["rerank_top_n"] == 20
    assert settings["min_score"] == 0.1
    assert isinstance(settings["min_score"], float)
    assert settings["chunk_size"] == 300
    assert settings["chunk_overlap"] == 50


def test_rag_env_overrides(tmp_path, monkeypatch):
    clear_env(monkeypatch)
    monkeypatch.setenv("RAG_TOP_K", "5")
    monkeypatch.setenv("RAG_MIN_SCORE", "0.25")

    settings = config.load_settings(tmp_path / "missing.toml")

    assert settings["top_k"] == 5
    assert settings["min_score"] == 0.25


def test_shell_allowlist_defaults(tmp_path, monkeypatch):
    clear_env(monkeypatch)

    settings = config.load_settings(tmp_path / "missing.toml")

    allowed = settings["shell_allowed"]
    assert "git" in allowed
    assert "status" in allowed["git"]
    assert allowed["where"] == [""]      # 空字符串 = 任意参数


def test_shell_allowlist_from_file(tmp_path, monkeypatch):
    clear_env(monkeypatch)
    path = write_config(
        tmp_path,
        """
[shell.allowed]
ruff = ["check"]
git = ["status", "diff"]
""",
    )

    settings = config.load_settings(path)

    assert settings["shell_allowed"] == {
        "ruff": ["check"],
        "git": ["status", "diff"],
    }


def test_real_config_path_points_to_project_root():
    """防止 parents[2] 写错导致找不到文件"""
    assert config.CONFIG_FILE.name == "config.toml"
    assert config.CONFIG_FILE.exists()
