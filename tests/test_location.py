import requests

from agent_eg import tools


class FakeJsonResponse:
    def __init__(self, data):
        self._data = data

    def json(self):
        return self._data


def test_location_success(monkeypatch):
    data = {
        "ip": "120.209.180.207",
        "city": "Hefei",
        "region": "Anhui",
        "country": "CN",
        "loc": "31.8639,117.2808",
    }
    monkeypatch.setattr(tools.requests, "get", lambda *a, **k: FakeJsonResponse(data))

    result = tools.get_location()

    assert "Hefei" in result
    assert "Anhui" in result
    assert "CN" in result
    assert "31.8639,117.2808" in result


def test_location_without_coordinates(monkeypatch):
    data = {"city": "Hefei", "region": "Anhui", "country": "CN"}
    monkeypatch.setattr(tools.requests, "get", lambda *a, **k: FakeJsonResponse(data))

    result = tools.get_location()

    assert "Hefei" in result
    assert "经纬度" not in result


def test_location_missing_city(monkeypatch):
    monkeypatch.setattr(tools.requests, "get", lambda *a, **k: FakeJsonResponse({}))

    result = tools.get_location()

    assert "未知城市" in result


def test_location_network_failure(monkeypatch):
    def boom(*args, **kwargs):
        raise requests.ConnectionError("连接超时")

    monkeypatch.setattr(tools.requests, "get", boom)

    result = tools.get_location()

    assert result.startswith("获取位置失败")
