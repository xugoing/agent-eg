import requests

from agent_eg import tools


class FakeResponse:
    """假装成 requests 的响应对象，避免测试真的去联网"""

    def __init__(self, text, status_code=200):
        self.text = text
        self.status_code = status_code
        self.encoding = None
        self.apparent_encoding = "utf-8"

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code} Client Error")


def test_extracts_text_and_drops_scripts_and_styles(monkeypatch):
    html = """
    <html>
      <head><style>body { color: red; }</style></head>
      <body>
        <h1>标题</h1>
        <p>正文内容</p>
        <script>var x = 1;</script>
      </body>
    </html>
    """
    monkeypatch.setattr(tools.requests, "get", lambda *a, **k: FakeResponse(html))

    result = tools.fetch_webpage("https://example.com")

    assert "标题" in result
    assert "正文内容" in result
    assert "var x = 1" not in result
    assert "color: red" not in result


def test_truncates_long_pages_to_4000_chars(monkeypatch):
    html = "<p>" + "啊" * 5000 + "</p>"
    monkeypatch.setattr(tools.requests, "get", lambda *a, **k: FakeResponse(html))

    result = tools.fetch_webpage("https://example.com")

    assert len(result) == 4000


def test_http_error_becomes_error_string(monkeypatch):
    monkeypatch.setattr(
        tools.requests, "get", lambda *a, **k: FakeResponse("", status_code=404)
    )

    result = tools.fetch_webpage("https://example.com/missing")

    assert result.startswith("抓取失败")


def test_network_failure_becomes_error_string(monkeypatch):
    def boom(*args, **kwargs):
        raise requests.ConnectionError("连接超时")

    monkeypatch.setattr(tools.requests, "get", boom)

    result = tools.fetch_webpage("https://example.com")

    assert result.startswith("抓取失败")


def test_sends_user_agent_and_timeout(monkeypatch):
    captured = {}

    def fake_get(url, **kwargs):
        captured["url"] = url
        captured.update(kwargs)
        return FakeResponse("<p>hi</p>")

    monkeypatch.setattr(tools.requests, "get", fake_get)

    tools.fetch_webpage("https://example.com")

    assert captured["url"] == "https://example.com"
    assert captured["timeout"] == 10
    assert "User-Agent" in captured["headers"]
