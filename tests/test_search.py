"""search_web 的测试。

用假 HTML 代替真实搜索页，验证：
- 两种摘要布局都能解析
- 没有标题的卡片会被跳过
- 结果最多 5 条
- 空结果、网络错误、HTTP 错误都返回字符串而不是崩溃
"""

import requests

from agent_eg import retry, tools


class FakeResponse:
    def __init__(self, text, status_code=200):
        self.text = text
        self.status_code = status_code

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code} Client Error")


SAMPLE_HTML = """
<html><body><ul>
  <li class="res-list">
    <h3><a href="https://a.example.com">标题A</a></h3>
    <p class="res-desc">摘要A</p>
  </li>
  <li class="res-list">
    <h3><a href="https://b.example.com">标题B</a></h3>
    <div class="res-rich">摘要B</div>
  </li>
  <li class="res-list">
    <div class="weather-card">没有标题的卡片</div>
  </li>
</ul></body></html>
"""


def install_fake_get(monkeypatch, response):
    captured = {}

    def fake_get(url, **kwargs):
        captured["url"] = url
        captured.update(kwargs)
        return response

    monkeypatch.setattr(tools.requests, "get", fake_get)
    return captured


def test_parses_both_description_layouts(monkeypatch):
    install_fake_get(monkeypatch, FakeResponse(SAMPLE_HTML))

    result = tools.search_web("合肥天气")

    assert "标题A" in result
    assert "摘要A" in result
    assert "标题B" in result
    assert "摘要B" in result
    # 没有 h3 的卡片要跳过
    assert "没有标题的卡片" not in result


def test_returns_at_most_five_results(monkeypatch):
    items = "".join(
        f'<li class="res-list"><h3><a href="https://{i}.example.com">标题{i}</a></h3>'
        f'<p class="res-desc">摘要{i}</p></li>'
        for i in range(7)
    )
    install_fake_get(monkeypatch, FakeResponse(f"<html><ul>{items}</ul></html>"))

    result = tools.search_web("test")

    assert "标题4" in result
    assert "标题5" not in result


def test_no_results(monkeypatch):
    install_fake_get(monkeypatch, FakeResponse("<html><body>什么都没有</body></html>"))

    result = tools.search_web("不存在的关键词")

    assert result.startswith("没有搜索到")


def test_http_error_becomes_error_string(monkeypatch):
    install_fake_get(monkeypatch, FakeResponse("", status_code=403))

    result = tools.search_web("test")

    assert result.startswith("搜索失败")


def test_network_failure_becomes_error_string(monkeypatch):
    # 不真的 sleep，否则三次重试要等 3 秒
    monkeypatch.setattr(retry.time, "sleep", lambda seconds: None)

    def boom(*args, **kwargs):
        raise requests.ConnectionError("连接失败")

    monkeypatch.setattr(tools.requests, "get", boom)

    result = tools.search_web("test")

    assert result.startswith("搜索失败")


def test_sends_query_and_user_agent(monkeypatch):
    captured = install_fake_get(monkeypatch, FakeResponse(SAMPLE_HTML))

    tools.search_web("合肥天气")

    assert captured["params"]["q"] == "合肥天气"
    assert captured["timeout"] == 10
    assert "User-Agent" in captured["headers"]
