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

# get_weather 现在取的是五日预报（daily），不是当前天气（current）
CLEAR_WEATHER = {
    "daily": {
        "time": [
            "2026-12-06",
            "2026-12-07",
            "2026-12-08",
            "2026-12-09",
            "2026-12-10",
        ],
        "weather_code": [0, 1, 2, 61, 0],
        "temperature_2m_max": [12.5, 13.0, 11.0, 9.5, 10.0],
        "temperature_2m_min": [2.0, 3.5, 1.0, 0.5, -1.0],
        "wind_speed_10m_max": [3.9, 5.0, 4.2, 6.1, 2.0],
        "precipitation_sum": [0.0, 0.0, 0.0, 2.5, 0.0],
    }
}


def test_weather_success(monkeypatch):
    monkeypatch.setattr(
        tools.requests, "get", make_fake_get(BEIJING_GEO, CLEAR_WEATHER)
    )

    result = tools.get_weather("Beijing")

    assert "Beijing" in result
    assert "晴" in result
    assert "12.5" in result   # 最高温
    assert "2.0" in result    # 最低温
    assert "3.9" in result    # 风速
    assert "2026-12-10" in result  # 五天都列出来了


def test_weather_reports_precipitation(monkeypatch):
    monkeypatch.setattr(
        tools.requests, "get", make_fake_get(BEIJING_GEO, CLEAR_WEATHER)
    )

    result = tools.get_weather("Beijing")

    assert "2.5 mm" in result   # 第四天有降水
    assert "小雨" in result     # weather_code 61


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
