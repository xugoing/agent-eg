# agent-eg 项目 FAQ

## 这个项目是什么

agent-eg 是一个不使用 LangChain 等框架、完全手写每一层的工具调用型 Agent。
目标是搞懂 Agent 的每个细节：模型怎么请求工具、工具结果怎么回传、流式输出怎么拼。

## 用的是什么模型

模型是 DeepSeek 的 deepseek-flash，通过 OpenAI 兼容接口调用，地址是
https://api.deepseek.com。API Key 从环境变量 DEEPSEEK_API_KEY 读取，绝不写进代码。

## 有哪些工具

一共 9 个工具：

1. calculator：安全计算数学表达式，禁用了 Python 内置函数
2. get_current_time：获取当前时间
3. save_notes：把内容追加到笔记文件
4. read_notes：读取笔记文件内容
5. fetch_webpage：抓取指定网址的正文文字
6. get_weather：查询某个城市的当前天气，用 Open-Meteo 免费接口
7. get_location：通过公网 IP 估算本机所在城市
8. search_web：搜索网页，抓取 360 搜索结果页
9. search_knowledge：检索本地知识库（knowledge 目录下的文档）

## 核心架构

核心循环在 agent.py：发送消息给模型，模型如果要调用工具，就执行工具、
把结果以 role=tool 的消息回传，再问一次，直到模型给出最终答案。

llm.py 负责封装 DeepSeek 调用和流式解析；tools.py 用 @tool 装饰器自动生成
工具 schema；context.py 在历史太长时把旧对话压缩成摘要；memory.py 读写
history.json 实现跨会话记忆。

## 有什么特色功能

支持流式输出、跨会话持久记忆、上下文压缩、工具自动注册、网络重试、
结构化日志、三层配置（环境变量 > config.toml > 默认值）。

还实现了语义检索（RAG）：用 bge-large-zh-v1.5 做 embedding、bge-reranker-v2-m3
做重排，向量存在 chromadb 里。
