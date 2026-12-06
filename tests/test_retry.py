"""retry.retry 的测试。

不真的等待：把 time.sleep 换成假函数，记录它被调用的时长。
不真的联网：用会抛 requests 异常的假函数代替 requests.get。
"""

import requests

from agent_eg import retry


def test_succeeds_after_two_failures(monkeypatch):
    """前两次抛临时错误，第三次成功 -> 返回结果，且睡了两次"""
    sleeps = []
    monkeypatch.setattr(retry.time, "sleep", sleeps.append)

    calls = {"n": 0}

    def flaky():
        calls["n"] += 1
        if calls["n"] < 3:
            raise requests.ConnectionError("连接失败")
        return "成功"

    result = retry.retry(flaky)

    assert result == "成功"
    assert calls["n"] == 3
    # 指数退避：第 1 次失败等 1 秒，第 2 次等 2 秒
    assert sleeps == [1, 2]


def test_raises_after_all_attempts_fail(monkeypatch):
    monkeypatch.setattr(retry.time, "sleep", lambda s: None)

    def always_fail():
        raise requests.Timeout("超时")

    import pytest

    with pytest.raises(requests.Timeout):
        retry.retry(always_fail, attempts=3)


def test_no_sleep_when_first_try_succeeds(monkeypatch):
    sleeps = []
    monkeypatch.setattr(retry.time, "sleep", sleeps.append)

    result = retry.retry(lambda: "立刻成功")

    assert result == "立刻成功"
    assert sleeps == []


def test_does_not_retry_permanent_errors(monkeypatch):
    """HTTPError（如 404/401）是永久错误，不该重试、不该 sleep"""
    sleeps = []
    monkeypatch.setattr(retry.time, "sleep", sleeps.append)

    def forbidden():
        raise requests.HTTPError("403 Forbidden")

    import pytest

    with pytest.raises(requests.HTTPError):
        retry.retry(forbidden)

    assert sleeps == []


def test_passes_arguments_through(monkeypatch):
    monkeypatch.setattr(retry.time, "sleep", lambda s: None)
    received = {}

    def fake_get(url, timeout=None, headers=None):
        received["url"] = url
        received["timeout"] = timeout
        received["headers"] = headers
        return "ok"

    result = retry.retry(
        fake_get, "https://example.com", timeout=10, headers={"UA": "x"}
    )

    assert result == "ok"
    assert received["url"] == "https://example.com"
    assert received["timeout"] == 10
    assert received["headers"] == {"UA": "x"}
