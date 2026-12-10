import inspect
import re
import os
import time
from typing import Annotated, get_args, get_origin, get_type_hints

import requests
from bs4 import BeautifulSoup

from agent_eg.retry import retry
from agent_eg import rag, config 

import xml.etree.ElementTree as ET

_TYPE_MAP = {str: "string", int: "integer", float: "number", bool: "boolean"}

_TOOL_REGISTRY = {}

NOTES_FILE = "notes.txt"

GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
LOCATION_URL = "https://ipinfo.io/json"
SEARCH_URL = "https://www.so.com/s"
DANGEROUS_TOOLS = {"save_notes", "save_knowledge"} 
_DEEPSEEK_BASE = config.BASE_URL.rstrip("/")
SEARCH_API_URL = f"{_DEEPSEEK_BASE}/v1/tools/search"
FETCH_API_URL = f"{_DEEPSEEK_BASE}/v1/tools/fetch"

SEARCH_COUNT = 5
SEARCH_TIMEOUT = 15
FETCH_TIMEOUT = 20
MAX_FETCH_CHARS = 4000
RETRYABLE_STATUS = {408, 429, 500, 502, 503, 504}

# Open-Meteo 返回的 weather_code 是 WMO 天气代码，这里翻成中文
_WEATHER_CODES = {
    0: "晴",
    1: "基本晴朗",
    2: "局部多云",
    3: "阴天",
    45: "雾",
    48: "雾凇",
    51: "小毛毛雨",
    53: "毛毛雨",
    55: "强毛毛雨",
    61: "小雨",
    63: "中雨",
    65: "大雨",
    71: "小雪",
    73: "中雪",
    75: "大雪",
    80: "阵雨",
    81: "强阵雨",
    82: "暴雨",
    95: "雷暴",
    96: "雷暴伴小冰雹",
    99: "强雷暴伴大冰雹",
}


def _deepseek_headers() -> dict:
    return {"Authorization": f"Bearer {config.API_KEY}"}


def _api_error(resp) -> str:
    try:
        msg = resp.json()["error"]["message"]
    except Exception:
        msg = (resp.text or "")[:200]
    return f"HTTP {resp.status_code} {msg}".strip()


def _post_deepseek(url, payload, timeout):
    for n in range(3):
        resp = retry(
            requests.post,
            url,
            json=payload,
            timeout=timeout,
            headers=_deepseek_headers(),
        )
        if resp.status_code not in RETRYABLE_STATUS:
            return resp
        if n < 2:
            time.sleep(2 ** n)
    return resp


def _build_parameters(func) -> dict:
    """从函数签名生成 JSON Schema 的 parameters 部分"""
    sig = inspect.signature(func)  ## 获取函数签名
    hints = get_type_hints(func, include_extras=True)

    properties = {}
    required = []

    for name, param in sig.parameters.items():
        annotation = hints.get(name, str)
        description = None
        if get_origin(annotation) is Annotated:
            base_type, description = get_args(annotation)
            annotation = base_type

        properties[name] = {"type": _TYPE_MAP.get(annotation, "string")}
        if description:
            properties[name]["description"] = description

        if param.default is inspect.Parameter.empty:
            required.append(name)

    return {"type": "object", "properties": properties, "required": required}


def _weather_text(code: int) -> str:
    """把天气代码翻译成中文，没收录的代码也能兜住"""
    return _WEATHER_CODES.get(code, f"天气代码{code}")


def _safe_filename(title: str) -> str:
    """把标题转换成安全的文件名"""
    name = re.sub(r'[\\/:*?"<>|\r\n\t]', "_", title)
    name = name.strip().strip(".")
    name = name[:50]
    return name or f"note-{int(time.time())}"


def tool(func):
    _TOOL_REGISTRY[func.__name__] = {
        "func": func,
        "schema": {
            "type": "function",
            "function": {
                "name": func.__name__,
                "description": (func.__doc__ or "").strip(),
                "parameters": _build_parameters(func),
            },
        },
    }
    return func


@tool
def calculator(expression: Annotated[str, "表达式，如 1+1"]) -> str:
    """
    计算表达式，失败时返回错误信息；
    表达式过于简单时不要使用。
    """
    try:
        res = eval(expression, {"__builtins__": {}}, {})
        return str(res)
    except Exception:
        return f"无法计算表达式：{expression}"


@tool
def get_current_time() -> str:
    """获取当前时间，格式为%Y-%m-%d %H:%M:%S。只在用户询问时间时使用。"""
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())


@tool
def save_notes(content: Annotated[str, "需要追加的笔记内容"]) -> str:
    """
    把内容直接追加到笔记文件并返回保存结果。不需要事先查询时间，也不需要先读取旧笔记。
    记一句话、一个待办，短内容。
    """
    with open(NOTES_FILE, "a", encoding="utf-8") as f:
        f.write(f"{content}\n")
    return "保存成功"


@tool
def read_notes() -> str:
    """读取笔记文件内容。只在用户想查看已有笔记时使用。"""
    if os.path.exists(NOTES_FILE):
        with open(NOTES_FILE, "r", encoding="utf-8") as f:
            content = f.read()
            if content.strip():
                return content
            else:
                return "没有笔记"
    else:
        return "还没有任何笔记"


@tool
def fetch_webpage(url: Annotated[str, "网页地址，当地址以 http:// 或 https:// 开头时使用"]) -> str:
    """抓取指定网页的正文文字。"""
    if not url.startswith(("http://", "https://")) or len(url) > 8192:
        return "抓取失败:URL 必须以 http:// 或 https:// 开头，且不超过 8192 字符"
    
    try:
        resp = _post_deepseek(FETCH_API_URL, {"url": url}, FETCH_TIMEOUT)
        if resp.status_code != 200:
            return f"抓取失败:{_api_error(resp)}"

        content = (resp.json().get("content" or "") or "").strip()
        if not content:
            return "抓取失败：页面无可提取的正文"

        return content[:MAX_FETCH_CHARS]
    except Exception as e:
        return f"抓取失败:{e}"


@tool
def get_weather(city: Annotated[str, "城市名，英文写法，例如Beijing"]) -> str:
    """查询指定城市当前时间的当前天气，用户说中文城市名时请自行翻译成英文再查询。"""
    try:
        # 1. 城市名 -> 经纬度
        geo = retry(
            requests.get,
            GEOCODING_URL,
            params={"name": city, "count": 1, "language": "en"},
            timeout=10,
        ).json()

        # 2. 没有 results 说明没查到，返回友好提示而不是报错
        results = geo.get("results")
        if not results:
            return f"没找到城市「{city}」，请用英文名试试（比如 Beijing）"

        # 3. 取最匹配的第一个结果
        place = results[0]
        lat = place["latitude"]
        lon = place["longitude"]
        name = place["name"]
        country = place.get("country", "")

        # 4. 经纬度 -> 当前天气
        weather = retry(
            requests.get,
            FORECAST_URL,
            params={
                "latitude": lat,
                "longitude": lon,
                "daily": "weather_code,temperature_2m_max,temperature_2m_min,"
                         "wind_speed_10m_max,precipitation_sum",
                "forecast_days": 5,
                "timezone": "auto",   
            },
            timeout=10,
        ).json()

        # 5. 取出三个值
        daily = weather["daily"]
        dates = daily["time"]
        code = daily["weather_code"]
        t_max = daily["temperature_2m_max"]
        t_min = daily["temperature_2m_min"]
        wind = daily["wind_speed_10m_max"]
        rain = daily["precipitation_sum"]

        lines = [f"{name}, {country} — 今天及未来四天天气："]
        for i, d in enumerate(dates):
            lines.append(
                f"{d}: {_weather_text(code[i])}, "
                f"{t_min[i]}~{t_max[i]}°C, "
                f"风速 {wind[i]} km/h, 降水 {rain[i]} mm"
            )
            
        return "\n".join(lines)
    except Exception as e:
        return f"查询天气失败:{e}"


@tool
def get_location() -> str:
    """通过公网 IP 估算本机所在地，精度只到城市级"""
    try:
        data = retry(requests.get, LOCATION_URL, timeout=10).json()

        city = data.get("city") or "未知城市"
        region = data.get("region") or ""
        country = data.get("country") or ""
        loc = data.get("loc") or ""  # ipinfo 返回形如 "31.8639,117.2808"

        place = ", ".join(part for part in (city, region, country) if part)
        if loc:
            return f"{place}（经纬度 {loc}）"
        return place

    except Exception as e:
        return f"获取位置失败:{e}"


@tool
def search_web(query: Annotated[str, "需要搜索的信息，输入应尽量整洁"]) -> str:
    """
    在互联网上搜索信息。当需要最新信息、用户明确要求搜索、或你不确定答案时使用。
    当一次搜索足够时不要重复搜索。
    当使用该工具回答用户问题时，请附上引用内容的参考网址。
    """
    try:
        resp = _post_deepseek(
            SEARCH_API_URL,
            {"query": query, "count": SEARCH_COUNT, "need_content": False},
            SEARCH_TIMEOUT
        )
        if resp.status_code != 200:
            return f"搜索失败:{_api_error(resp)}"

        res = resp.json().get("results") or []
        if not res:
            return f"没有搜索到\"{query}\"的结果"

        lines = []
        for i, r in enumerate(res, start=1):
            summary = (r.get("summary") or r.get("snippet") or "").strip()[:200]
            lines.append(
                f"{i}. {r.get('title', '')}\n   {r.get('url', '')}\n   {summary}"
            )
        return "\n".join(lines)
    except Exception as e:
        return f"搜索失败:{e}"


@tool
def search_knowledge(query: Annotated[str, "需要检索的内容"]) -> str:
    """检索本地知识库。当用户询问项目文档、学习笔记或知识库里的内容、你不确定答案时使用。"""
    try:
        results = rag.search(query)
        if not results:
            return "知识库里没有找到相关内容"
        return "\n\n".join(
            f"[{r['source']}]\n{r['text']}" for r in results
        )
    except Exception as e:
        return f"查询知识库失败:{e}"


@tool
def save_knowledge(
    title: Annotated[str, "知识点标题，简洁明确，将作为文件名，例如 「Python GIL」"],
    content: Annotated[str, "蒸馏后的 Markdown 知识内容，精炼、可独立阅读，不要客套话"],
) -> str:
    """
    把对话中值得长期保留的知识蒸馏成结构化笔记，写入本地知识库 knowledge/notes/。
    仅在用户明确要求「记住/沉淀/总结成知识」，或对话得出了值得长期复用的结论时使用。
    单个事实、待办事项用 save_notes，不要用这个。
    """
    notes_dir = rag.KNOWLEDGE_DIR / "notes"
    notes_dir.mkdir(parents=True, exist_ok=True)
    path = notes_dir / f"{_safe_filename(title)}.md" 

    if path.exists(): 
        with open(path, "a", encoding="utf-8") as f:
            f.write(f"\n\n## {title}（{time.strftime('%Y-%m-%d %H:%M')}）\n\n{content.strip()}\n")
    else:
        path.write_text(f"# {title}\n\n{content.strip()}\n", encoding="utf-8")

    return f"已保存到 knowledge / notes / {path.name}"


TOOLS = [entry["schema"] for entry in _TOOL_REGISTRY.values()]


def call_tool(name: str, arguments: dict) -> str:
    if name not in _TOOL_REGISTRY:
        return f"错误:不存在名为{name}的工具。"

    func = _TOOL_REGISTRY[name]["func"]

    try:
        result = func(**arguments)
        return result
    except TypeError as e:
        return f"错误：参数不对 —— {e}"
    except Exception as e:
        return f"错误:{e}"


def list_tools() -> dict:
    """返回所有已注册工具 {name: {"func", "schema"}}，供外部（如 MCP）使用"""
    return dict(_TOOL_REGISTRY)