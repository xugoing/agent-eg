"""fetch_webpage 的测试：调用 DeepSeek Fetch API。

接口约定：
- POST {base_url}/v1/tools/fetch，Bearer 鉴权，请求体 {"url": ...}
- 响应 {"title": ..., "content": Markdown 正文}
- 404 表示页面没有可提取正文；403 表示被安全策略拒绝
"""

import requests

from agent_eg import config, tools


class FakeResponse:
    def __init__(self, payload, status_code=200):
        self._payload = payload
        self.status_code = status_code
        self.text = str(payload)

    def json(self):
        return self._payload


def install_fake_post(monkeypatch, *responses):
    calls = []

    def fake_post(url, json=None, headers=None, timeout=None, **kwargs):
        calls.append(
            {"url": url, "json": json, "headers": headers, "timeout": timeout}
        )
        return responses[min(len(calls) - 1, len(responses) - 1)]

    monkeypatch.setattr(tools.requests, "post", fake_post)
    return calls


PAGE = {"title": "示例文章", "content": "# 示例文章\n\n正文内容。"}


def test_sends_url_to_fetch_api(monkeypatch):
    calls = install_fake_post(monkeypatch, FakeResponse(PAGE))

    tools.fetch_webpage("https://example.com/article")

    call = calls[0]
    assert call["url"].endswith("/v1/tools/fetch")
    assert call["json"] == {"url": "https://example.com/article"}
    assert call["headers"]["Authorization"].startswith("Bearer ")
    assert call["timeout"] >= 10


def test_returns_markdown_content(monkeypatch):
    install_fake_post(monkeypatch, FakeResponse(PAGE))

    result = tools.fetch_webpage("https://example.com/article")

    assert "正文内容。" in result


def test_truncates_long_content_to_4000_chars(monkeypatch):
    install_fake_post(
        monkeypatch, FakeResponse({"title": "长", "content": "啊" * 5000})
    )

    result = tools.fetch_webpage("https://example.com/long")

    assert len(result) == 4000


def test_rejects_non_http_url_without_calling_api(monkeypatch):
    calls = install_fake_post(monkeypatch, FakeResponse(PAGE))

    result = tools.fetch_webpage("file:///C:/Windows/win.ini")

    assert result.startswith("抓取失败")
    assert calls == []


def test_rejects_too_long_url(monkeypatch):
    calls = install_fake_post(monkeypatch, FakeResponse(PAGE))

    result = tools.fetch_webpage("https://example.com/" + "a" * 9000)

    assert result.startswith("抓取失败")
    assert calls == []


def test_404_becomes_error_string(monkeypatch):
    install_fake_post(
        monkeypatch,
        FakeResponse({"error": {"message": "no content"}}, status_code=404),
    )

    result = tools.fetch_webpage("https://example.com/missing")

    assert result.startswith("抓取失败")
    assert "404" in result


def test_empty_content_becomes_error_string(monkeypatch):
    install_fake_post(monkeypatch, FakeResponse({"title": "", "content": ""}))

    result = tools.fetch_webpage("https://example.com/empty")

    assert result.startswith("抓取失败")


def test_network_failure_becomes_error_string(monkeypatch):
    from agent_eg import retry

    monkeypatch.setattr(retry.time, "sleep", lambda seconds: None)

    def boom(*args, **kwargs):
        raise requests.ConnectionError("连接超时")

    monkeypatch.setattr(tools.requests, "post", boom)

    result = tools.fetch_webpage("https://example.com")

    assert result.startswith("抓取失败")


def test_uses_api_key_from_config_at_call_time(monkeypatch):
    monkeypatch.setattr(config, "API_KEY", "sk-fetch-key")
    calls = install_fake_post(monkeypatch, FakeResponse(PAGE))

    tools.fetch_webpage("https://example.com")

    assert calls[0]["headers"]["Authorization"] == "Bearer sk-fetch-key"
