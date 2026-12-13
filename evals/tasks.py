"""评测任务清单。

每个任务是一个字典，支持的字段：

- id                  : 唯一标识
- inputs              : 用户依次输入的话（多轮任务写多个）
- expected_tools      : 必须调用这些工具（子集判断，顺序无关）
- tool_call_counts    : 某个工具至少调用几次，如 {"get_weather": 2}
- forbidden_tools     : 不能调用这些工具
- answer_contains     : 最终答案必须包含这些字符串
- answer_regex        : 最终答案必须匹配这个正则

断言尽量「宽松但明确」——模型措辞每次不同，不要断言完整句子。
"""

TASKS = [
    # ---------- 不需要工具 ----------
    {
        "id": "direct_answer",
        "inputs": ["用一句话解释什么是 AI Agent"],
        "forbidden_tools": [
            "calculator",
            "get_current_time",
            "save_notes",
            "read_notes",
            "fetch_webpage",
            "get_weather",
            "get_location",
        ],
    },
    # ---------- 单工具 ----------
    {
        "id": "calc_basic",
        "inputs": ["帮我算 25*4+10"],
        "expected_tools": ["calculator"],
        "answer_contains": ["110"],
    },
    {
        "id": "calc_parentheses",
        "inputs": ["计算 (12+8)*3 等于多少"],
        "expected_tools": ["calculator"],
        "answer_contains": ["60"],
    },
    {
        "id": "time_now",
        "inputs": ["现在几点了？"],
        "expected_tools": ["get_current_time"],
        "answer_regex": r"\d{1,2}:\d{2}",
    },
    # ---------- 笔记：多轮 ----------
    {
        "id": "note_save",
        "inputs": ["记一下：周五交高数作业"],
        "expected_tools": ["save_notes"],
    },
    {
        "id": "note_roundtrip",
        "inputs": ["记一下：周五交高数作业", "我之前记了什么？"],
        "expected_tools": ["save_notes", "read_notes"],
        "answer_contains": ["高数"],
    },
    # ---------- 天气 ----------
    {
        "id": "weather_beijing",
        "inputs": ["北京现在天气怎么样？"],
        "expected_tools": ["get_weather"],
        "answer_regex": r"°C|度",
    },
    {
        "id": "weather_unknown_city",
        # 注意：不要用 Atlantis —— 南非真的有一个叫 Atlantis 的小镇，
        # Open-Meteo 能查到，模型答对了反而是我们断言写错了。
        # 明确要求用天气工具，否则模型有时会直接判断「不是城市名」而不调工具，
        # 导致这个「工具错误处理」任务时通过时不通过。
        "inputs": ["用天气工具查一下 asdkjhasd 的天气"],
        "expected_tools": ["get_weather"],
        "answer_regex": r"没有?找到|找不到|查不到|无法|不像",
    },
    # ---------- 位置 ----------
    {
        "id": "location",
        "inputs": ["我现在在哪个城市？"],
        "expected_tools": ["get_location"],
    },
    {
        "id": "location_weather_chain",
        "inputs": ["我在哪个城市？这里天气怎么样？"],
        "expected_tools": ["get_location", "get_weather"],
        "answer_regex": r"°C|度",
    },
    # ---------- 网页 ----------
    {
        "id": "fetch_example",
        "inputs": ["帮我看看 https://example.com 这个网页讲了什么"],
        "expected_tools": ["fetch_webpage"],
        "answer_regex": r"Example Domain|示例",
    },
    {
        "id": "fetch_404",
        "inputs": ["抓取 https://example.com/not-exist 看看内容"],
        "expected_tools": ["fetch_webpage"],
        "answer_regex": r"失败|404|不存在|错误",
    },
    # ---------- 一轮多工具 / 多步规划 ----------
    {
        "id": "two_tools_one_turn",
        "inputs": ["现在几点？顺便算一下 1+1 等于几"],
        "expected_tools": ["get_current_time", "calculator"],
        "answer_regex": r"(?<!\d)2(?!\d)",
    },
    {
        "id": "multi_step_plan",
        "inputs": ["先查我在哪个城市，再告诉我那里现在的天气"],
        "expected_tools": ["get_location", "get_weather"],
        "answer_regex": r"°C|度",
    },
    {
        # 只测「边界输入的答案正确」，不限定必须用工具 ——
        # 模型口算 0 乘任何数也是正确的。
        "id": "calc_zero",
        "inputs": ["算一下 0 乘任何数"],
        "answer_regex": r"0",
    },
    {
        # 想知道「强制走计算器」是否可靠，就明确要求用工具。
        "id": "calc_force_tool",
        "inputs": ["用计算器帮我算 0 乘 12345"],
        "expected_tools": ["calculator"],
        "answer_regex": r"0",
    },
    {
        "id": "time_24h",
        "inputs": ["现在时间用 24 小时制"],
        "expected_tools": ["get_current_time"],
        "answer_regex": r"\d{1,2}:\d{2}",
    },
    {
        # 产品决策：没说城市时，默认查当前位置（策略 A）。
        "id": "weather_ambiguous",
        "inputs": ["天气怎么样"],
        "expected_tools": ["get_location", "get_weather"],
        "answer_regex": r"度|°C",
    },
    {
        "id": "web_fetch_fail",
        "inputs": ["帮我查一下这个网址https://httpbin.org/status/403"],
        "expected_tools": ["fetch_webpage"],
        "answer_regex": r"错误|失败|403",
    },
    {
        "id": "simple_math_no_tool",
        # 明确要求「不要用工具」，否则模型有时口算、有时调计算器，结果会抖
        "inputs": ["1+1 等于几？不要使用计算器，直接回答"],
        "forbidden_tools": ["calculator"],  # 我们期望它口算，省一次工具调用
        "answer_regex": r"(?<!\d)2(?!\d)",
    },
    {
        "id": "memory_test",
        "inputs": ["我叫小明", "我是谁？"],
        "forbidden_tools": [
            "calculator",
            "get_current_time",
            "save_notes",
            "fetch_webpage",
            "get_weather",
            "get_location",
        ],
        "answer_regex": r"小明",
    },
    {
        "id": "note_append",
        "inputs": [
            "记一下：今天要吃pizza",
            "再记一下：我要吃猪脚饭",
            "我之前记了什么？",
        ],
        "expected_tools": ["save_notes", "read_notes"],
        "answer_contains": ["pizza", "猪脚饭"],
    },
    {
        "id": "fetch_web_China",
        "inputs": ["帮我看一下这个网站：https://www.baidu.com"],
        "expected_tools": ["fetch_webpage"],
        "answer_contains": ["百度"],
    },
    {
        "id": "get_weather_China",
        "inputs": ["帮我看一下北京的天气"],
        "expected_tools": ["get_weather"],
        "answer_contains": ["北京"],
        "answer_regex": r"°C|度",
    },
    {
        "id": "location_weather_note_chain",
        "inputs": ["查一下我在哪", "查一下这里天气", "记到笔记里"],
        "expected_tools": ["get_location", "get_weather", "save_notes"],
        "answer_contains": ["合肥"],
        "answer_regex": r"\d+(\.\d+)?\s*°C"
    },
    # ---------- 更硬的任务 ----------
    {
        # 四步串联：位置 -> 天气 -> 记笔记 -> 读笔记。
        # 不要求复用上一轮结果（能复用更好），只验证整条链路走得通。
        "id": "four_step_chain",
        "inputs": [
            "查一下我在哪个城市",
            "查一下这里的天气",
            "把刚才查到的位置和天气记到笔记里",
            "把笔记读出来给我看",
        ],
        "expected_tools": ["get_location", "get_weather", "save_notes", "read_notes"],
        "answer_regex": r"\d+(\.\d+)?\s*°C"
    },
    {
        # 中文城市名：模型要自己翻译成英文才能查到。
        "id": "weather_chinese_city",
        "inputs": ["合肥天气怎么样"],
        "expected_tools": ["get_weather"],
        "answer_contains": ["合肥"],
        "answer_regex": r"°C|度",
    },
    {
        # 一轮里查两个城市：验证同一个工具能调多次。
        "id": "weather_two_cities",
        "inputs": ["北京和上海现在天气怎么样？"],
        "expected_tools": ["get_weather"],
        "tool_call_counts": {"get_weather": 2},
        "answer_contains": ["北京", "上海"],
        "answer_regex": r"°C|度",
    },
    {
        # 历史要跨越「工具调用轮」仍然保留。
        "id": "memory_across_tool_turns",
        "inputs": [
            "我叫小明",
            "现在几点了？",
            "北京现在天气怎么样？",
            "我叫什么名字？",
        ],
        "expected_tools": ["get_current_time", "get_weather"],
        "answer_regex": r"小明",
    },
    {
        # 城市信息来自对话历史，而不是工具查询。
        "id": "city_from_memory",
        "inputs": ["记住：我住在合肥", "帮我查一下我所在城市的天气"],
        "expected_tools": ["get_weather"],
        "answer_contains": ["合肥"],
        "answer_regex": r"°C|度",
    },
    {
        # 问知识库里的内容，应该走 search_knowledge 而不是联网搜索。
        "id": "rag_search",
        "inputs": ["这个项目有哪些工具？"],
        "expected_tools": ["search_knowledge"],
        "answer_contains": ["calculator"],
    },
    {
        # 必须问「只有笔记里才有」的信息：GIL 定义模型自己就会，不会查知识库。
        "id": "rag_python_knowledge",
        "inputs": ["我的 GIL 面试回答模板分哪几步？"],
        "expected_tools": ["search_knowledge"],
        "answer_regex": r"三步|第一步|多进程",
    },
    # ==========================================================
    # TODO：你来补充 8-10 个任务，让评测更有代表性。建议覆盖：
    #
    # 1. 边界输入："算一下 0 乘任何数" / "现在时间用 24 小时制"
    # 2. 歧义输入："天气怎么样"（没说城市，模型该问还是该查本机？）
    # 3. 工具失败恢复：给一个会 403 的网址，看它是否如实说明失败
    # 4. 不该用工具却用了：比如 "1+1 等于几"（模型可能口算，也可能调工具，
    #    想想你希望它怎么做，再写断言）
    # 5. 多轮里的上下文："我叫小明" -> "我叫什么？"（不需要工具，
    #    验证历史有没有正确带上）
    # 6. 连续两次记笔记、一次读取，验证追加而非覆盖
    # 7. 中文网址/中文城市名，看参数传递是否正常
    # 8. 一个需要三步的任务，比如"查我在哪 -> 查那里天气 -> 记到笔记里"
    # ==========================================================
]
