"""search_web 的测试：调用 DeepSeek Search API。

接口约定（来自官方文档）：
- POST {base_url}/v1/tools/search
- Bearer 鉴权，JSON 请求体 {query, count, need_content}
- 响应 {"results": [{title, url, snippet, summary, ...}]}
- 408 / 429 / 5xx 可重试；其它 4xx 不重试
"""

import requests

from agent_eg import config, retry, tools


class FakeResponse:
    def __init__(self, payload, status_code=200):
        self._payload = payload
        self.status_code = status_code
        self.text = str(payload)

    def json(self):
        return self._payload


def install_fake_post(monkeypatch, *responses):
    """按顺序返回假响应，calls 记录每次请求"""
    calls = []

    def fake_post(url, json=None, headers=None, timeout=None, **kwargs):
        calls.append(
            {"url": url, "json": json, "headers": headers, "timeout": timeout}
        )
        return responses[min(len(calls) - 1, len(responses) - 1)]

    monkeypatch.setattr(tools.requests, "post", fake_post)
    return calls


RESULTS = {
    "results": [
        {
            "title": "标题A",
            "url": "https://a.example.com",
            "snippet": "短摘要A",
            "summary": "长摘要A",
            "rerank_score": 2.4,
        },
        {
            "title": "标题B",
            "url": "https://b.example.com",
            "snippet": "短摘要B",
            "summary": "",
        },
    ]
}


def test_sends_query_to_search_api(monkeypatch):
    calls = install_fake_post(monkeypatch, FakeResponse(RESULTS))

    tools.search_web("合肥天气")

    call = calls[0]
    assert call["url"].endswith("/v1/tools/search")
    assert call["json"] == {"query": "合肥天气", "count": 5, "need_content": False}
    assert call["headers"]["Authorization"].startswith("Bearer ")
    assert call["timeout"] >= 10


def test_uses_api_key_from_config_at_call_time(monkeypatch):
    monkeypatch.setattr(config, "API_KEY", "sk-test-123")
    calls = install_fake_post(monkeypatch, FakeResponse(RESULTS))

    tools.search_web("test")

    assert calls[0]["headers"]["Authorization"] == "Bearer sk-test-123"


def test_formats_results(monkeypatch):
    install_fake_post(monkeypatch, FakeResponse(RESULTS))

    result = tools.search_web("test")

    assert "1. 标题A" in result
    assert "https://a.example.com" in result
    assert "长摘要A" in result
    # summary 为空时退回 snippet
    assert "2. 标题B" in result
    assert "短摘要B" in result


def test_truncates_long_summary(monkeypatch):
    payload = {
        "results": [
            {"title": "长", "url": "https://x.example.com", "summary": "啊" * 500}
        ]
    }
    install_fake_post(monkeypatch, FakeResponse(payload))

    result = tools.search_web("test")

    assert "啊" * 500 not in result
    assert "啊" * 200 in result


def test_empty_results(monkeypatch):
    install_fake_post(monkeypatch, FakeResponse({"results": []}))

    result = tools.search_web("不存在的关键词")

    assert result.startswith("没有搜索到")


def test_http_error_includes_api_message(monkeypatch):
    payload = {"error": {"message": "Invalid API key", "type": "invalid_request_error"}}
    install_fake_post(monkeypatch, FakeResponse(payload, status_code=401))

    result = tools.search_web("test")

    assert result.startswith("搜索失败")
    assert "Invalid API key" in result
    assert "401" in result


def test_retries_on_429_then_succeeds(monkeypatch):
    monkeypatch.setattr(tools.time, "sleep", lambda seconds: None)
    calls = install_fake_post(
        monkeypatch,
        FakeResponse({"error": {"message": "rate limited"}}, status_code=429),
        FakeResponse(RESULTS),
    )

    result = tools.search_web("test")

    assert len(calls) == 2
    assert "标题A" in result


def test_gives_up_after_three_attempts_on_5xx(monkeypatch):
    monkeypatch.setattr(tools.time, "sleep", lambda seconds: None)
    calls = install_fake_post(
        monkeypatch, FakeResponse({"error": {"message": "boom"}}, status_code=500)
    )

    result = tools.search_web("test")

    assert len(calls) == 3
    assert result.startswith("搜索失败")


def test_does_not_retry_on_400(monkeypatch):
    monkeypatch.setattr(tools.time, "sleep", lambda seconds: None)
    calls = install_fake_post(
        monkeypatch, FakeResponse({"error": {"message": "bad"}}, status_code=400)
    )

    tools.search_web("test")

    assert len(calls) == 1


def test_network_failure_becomes_error_string(monkeypatch):
    monkeypatch.setattr(retry.time, "sleep", lambda seconds: None)

    def boom(*args, **kwargs):
        raise requests.ConnectionError("连接失败")

    monkeypatch.setattr(tools.requests, "post", boom)

    result = tools.search_web("test")

    assert result.startswith("搜索失败")
