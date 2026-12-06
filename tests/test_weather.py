import requests

from agent_eg import tools


class FakeJsonResponse:
    """只实现 .json()，够 get_weather 用"""

    def __init__(self, data):
        self._data = data

    def json(self):
        return self._data


def make_fake_get(geo_data, forecast_data):
    """根据 URL 返回不同的假数据，模拟 Open-Meteo 的两个接口"""

    def fake_get(url, params=None, timeout=None, **kwargs):
        if url == tools.GEOCODING_URL:
            return FakeJsonResponse(geo_data)
        return FakeJsonResponse(forecast_data)

    return fake_get


BEIJING_GEO = {
    "results": [
        {
            "name": "Beijing",
            "latitude": 39.9075,
            "longitude": 116.39723,
            "country": "China",
        }
    ]
}

CLEAR_WEATHER = {
    "current": {
        "temperature_2m": 10.5,
        "weather_code": 0,
        "wind_speed_10m": 3.9,
    }
}


def test_weather_success(monkeypatch):
    monkeypatch.setattr(
        tools.requests, "get", make_fake_get(BEIJING_GEO, CLEAR_WEATHER)
    )

    result = tools.get_weather("Beijing")

    assert "Beijing" in result
    assert "晴" in result
    assert "10.5" in result
    assert "3.9" in result


def test_weather_unknown_city(monkeypatch):
    monkeypatch.setattr(tools.requests, "get", make_fake_get({}, CLEAR_WEATHER))

    result = tools.get_weather("Atlantis")

    assert "没找到城市" in result


def test_weather_network_failure(monkeypatch):
    def boom(*args, **kwargs):
        raise requests.ConnectionError("连接超时")

    monkeypatch.setattr(tools.requests, "get", boom)

    result = tools.get_weather("Beijing")

    assert result.startswith("查询天气失败")


def test_weather_text_falls_back_for_unknown_code():
    assert tools._weather_text(123) == "天气代码123"
