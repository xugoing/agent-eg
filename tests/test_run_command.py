"""run_command 的测试：只读白名单 + 人工确认 + 执行约束。

设计参考 Claude Code / DeepSeek Harness：
- 白名单匹配「程序 + 子命令前缀」，不在名单内一律拒绝
- 禁止 shell 元字符，argv 直接交给 subprocess（shell=False）
- cwd 必须落在项目目录内
- 超时、输出截断、退出码、环境变量脱敏
- 属于危险工具，agent 执行前要用户确认
"""

import os
import subprocess

import pytest

from agent_eg import tools


class FakeCompleted:
    def __init__(self, stdout=b"", stderr=b"", returncode=0):
        self.stdout = stdout
        self.stderr = stderr
        self.returncode = returncode


def install_fake_run(monkeypatch, result=None):
    calls = []

    def fake_run(argv, **kwargs):
        calls.append({"argv": argv, **kwargs})
        return result or FakeCompleted()

    monkeypatch.setattr(tools.subprocess, "run", fake_run)
    return calls


# ---------- 白名单 ----------


def test_rejects_unknown_program(monkeypatch):
    calls = install_fake_run(monkeypatch)

    result = tools.run_command("rm -rf .")

    assert result.startswith("拒绝执行")
    assert calls == []          # 根本没走到 subprocess


def test_rejects_shell_metacharacters(monkeypatch):
    calls = install_fake_run(monkeypatch)

    for command in [
        "git status && rm -rf .",
        "git status; whoami",
        "git log | findstr x",
        "git diff > out.txt",
        "git show $(whoami)",
    ]:
        assert tools.run_command(command).startswith("拒绝执行")
    assert calls == []


def test_rejects_disallowed_subcommand(monkeypatch):
    calls = install_fake_run(monkeypatch)

    for command in ["git push origin main", "git commit -m x", "git branch -D main"]:
        assert tools.run_command(command).startswith("拒绝执行")
    assert calls == []


def test_rejects_arbitrary_python_module(monkeypatch):
    calls = install_fake_run(monkeypatch)

    assert tools.run_command("python -m http.server").startswith("拒绝执行")
    assert tools.run_command("python -c print(1)").startswith("拒绝执行")
    assert calls == []


def test_rejects_empty_command(monkeypatch):
    install_fake_run(monkeypatch)

    assert tools.run_command("   ").startswith("拒绝执行")


def test_allows_whitelisted_commands(monkeypatch):
    calls = install_fake_run(monkeypatch)

    tools.run_command("git status", cwd="src")
    tools.run_command("git diff --stat")
    tools.run_command("python -m pytest --collect-only")
    tools.run_command("where python")

    assert calls[0]["argv"] == ["git", "status"]
    assert calls[1]["argv"] == ["git", "diff", "--stat"]
    assert calls[2]["argv"] == ["python", "-m", "pytest", "--collect-only"]
    assert calls[3]["argv"] == ["where", "python"]


# ---------- cwd 约束 ----------


def test_rejects_cwd_outside_project(monkeypatch):
    calls = install_fake_run(monkeypatch)

    assert tools.run_command("git status", cwd="../..").startswith("拒绝执行")
    assert tools.run_command("git status", cwd="C:/Windows").startswith("拒绝执行")
    assert calls == []


def test_rejects_missing_cwd(monkeypatch):
    calls = install_fake_run(monkeypatch)

    assert tools.run_command("git status", cwd="no-such-dir").startswith("拒绝执行")
    assert calls == []


def test_default_cwd_is_project_root(monkeypatch):
    calls = install_fake_run(monkeypatch)

    tools.run_command("git status")

    assert calls[0]["cwd"] == str(tools.PROJECT_ROOT)


# ---------- 执行约束 ----------


def test_runs_without_shell_and_with_devnull(monkeypatch):
    calls = install_fake_run(monkeypatch)

    tools.run_command("git status")

    kwargs = calls[0]
    assert kwargs["shell"] is False
    assert kwargs["stdin"] == subprocess.DEVNULL
    assert kwargs["timeout"] == tools.COMMAND_TIMEOUT
    assert kwargs["capture_output"] is True


def test_includes_exit_code_and_stderr(monkeypatch):
    install_fake_run(
        monkeypatch, FakeCompleted(stdout=b"", stderr=b"fatal: not a repo", returncode=128)
    )

    result = tools.run_command("git status")

    assert "exit_code: 128" in result
    assert "fatal: not a repo" in result


def test_returns_stdout(monkeypatch):
    install_fake_run(monkeypatch, FakeCompleted(stdout=b"On branch main"))

    result = tools.run_command("git status")

    assert "exit_code: 0" in result
    assert "On branch main" in result


def test_timeout_becomes_error_string(monkeypatch):
    def fake_run(argv, **kwargs):
        raise subprocess.TimeoutExpired(argv, kwargs.get("timeout", 10))

    monkeypatch.setattr(tools.subprocess, "run", fake_run)

    result = tools.run_command("git status")

    assert "超时" in result


def test_truncates_long_output(monkeypatch):
    install_fake_run(
        monkeypatch,
        FakeCompleted(stdout=b"a" * (tools.MAX_COMMAND_OUTPUT + 1000)),
    )

    result = tools.run_command("git status")

    assert "输出已截断" in result
    assert len(result) < tools.MAX_COMMAND_OUTPUT + 200


def test_scrubs_secrets_from_child_env(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-should-not-leak")
    calls = install_fake_run(monkeypatch)

    tools.run_command("git status")

    env = calls[0]["env"]
    assert "DEEPSEEK_API_KEY" not in env
    assert "PATH" in env      # 正常变量还要留着，命令才能跑


# ---------- 工具注册与确认 ----------


def test_run_command_is_not_dangerous_for_now():
    """暂不要求确认：白名单 + 参数黑名单先兜底，后续接沙箱再加回 DANGEROUS_TOOLS"""
    assert "run_command" not in tools.DANGEROUS_TOOLS
    assert "save_notes" in tools.DANGEROUS_TOOLS


def test_rejects_file_writing_flags(monkeypatch):
    calls = install_fake_run(monkeypatch)

    for command in [
        "git diff --output=../leak.txt",
        "git log --output C:/temp/x.txt",
        "git show --ext-diff",
        "git diff --textconv",
    ]:
        assert tools.run_command(command).startswith("拒绝执行")
    assert calls == []


# ---------- 白名单来自 config.toml ----------


def test_allowlist_comes_from_config(monkeypatch):
    monkeypatch.setattr(tools.config, "SHELL_ALLOWED", {"ruff": ["check"]})
    calls = install_fake_run(monkeypatch)

    tools.run_command("ruff check")

    assert calls[0]["argv"] == ["ruff", "check"]
    # 不在配置里的命令要拒绝
    assert tools.run_command("git status").startswith("拒绝执行")


def test_empty_prefix_in_config_allows_any_args(monkeypatch):
    monkeypatch.setattr(tools.config, "SHELL_ALLOWED", {"where": [""]})
    calls = install_fake_run(monkeypatch)

    tools.run_command("where python")

    assert calls[0]["argv"] == ["where", "python"]


def test_invalid_allowlist_config_denies_everything(monkeypatch):
    """配置写坏了就全拒绝（fail-closed），不能因为解析失败就放开"""
    monkeypatch.setattr(tools.config, "SHELL_ALLOWED", "not-a-dict")
    calls = install_fake_run(monkeypatch)

    assert tools.run_command("git status").startswith("拒绝执行")
    assert calls == []


def test_invalid_prefix_entry_is_skipped(monkeypatch):
    monkeypatch.setattr(
        tools.config, "SHELL_ALLOWED", {"git": ["status", 123], "ruff": "check"}
    )
    calls = install_fake_run(monkeypatch)

    # 非法条目被跳过，但合法的 "status" 仍然生效
    tools.run_command("git status")
    assert calls[0]["argv"] == ["git", "status"]

    # ruff 的值不是 list，整个程序不生效
    assert tools.run_command("ruff check").startswith("拒绝执行")


def test_schema_only_requires_command():
    schema = tools.list_tools()["run_command"]["schema"]["function"]["parameters"]

    assert schema["required"] == ["command"]
    assert "cwd" in schema["properties"]
