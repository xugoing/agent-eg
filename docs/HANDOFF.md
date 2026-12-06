# 会话交接摘要（新会话从这里读）

## 用户与工作方式

- 合肥工业大学大二学生，会 Python 和 LLM API 调用
- 目标：2027 年暑期大厂 AI Agent 开发实习
- **工作方式：用户亲手写代码，Claude 只给规格、review、写测试、讲原理**
  - 不要直接修改实现代码（包括 docstring、小改动）
  - 文档、测试、脚本可以由 Claude 写
- 不提交 git；API Key 只从环境变量 `DEEPSEEK_API_KEY` 读取

## 项目

`agent-eg`：不使用框架、手写每一层的工具调用 Agent，模型为 DeepSeek。
项目根目录：`C:\Users\Lenovo\Desktop\agent eg`。

## 当前状态

- 96 个单元测试全部通过（`uv run pytest -q`）
- 评测 32 个任务，稳定通过 32/32
- 9 个工具：calculator、get_current_time、save_notes、read_notes、
  fetch_webpage、get_weather、get_location、search_web、search_knowledge
- 已完成：流式输出、持久记忆、上下文压缩、`@tool` 自动 schema、
  重试退避、结构化日志、三层配置、联网搜索（360 结果页）
- **RAG 已完成**：bge-large-zh-v1.5 + bge-reranker-v2-m3 + chromadb，
  两段式检索（top20 召回 → 重排 → top3），最低分过滤；知识库在 `knowledge/`
- **Web 已完成**：FastAPI + SSE + 多会话持久化 + 确认机制 + 单文件前端
- **MCP 已完成**：官方 SDK（MCPServer）、stdio、9 个工具，冒烟脚本 `scripts/mcp_smoke.py`
- 文档：README、evals/README（失败分析）、docs/demo.md、docs/PROGRESS.md

## 最近做的事

1. 新增 `search_web`：抓取 360 搜索结果页（Bing RSS 不稳定已弃用）
2. 日志终端级别改为 WARNING，`agent.log` 仍记录 INFO
3. 写了 demo 脚本（`docs/demo.sh`）和全套文档
4. 完成语义 RAG：`rag.py`（切块/embedding/chromadb/重排）+ `search_knowledge` 工具
5. 模型缓存在 `models/`，向量库在 `data/chroma/`（都已 gitignore）

## 已知待办

1. 修入口：`pyproject.toml` 的 `agent-eg = "agent_eg:main"` 指向
   `__init__.py` 的模板函数，应改为 `agent_eg.main:main`
2. 录 3 分钟 demo（脚本和讲解词已就绪）
3. 可选：危险操作确认、FastAPI + SSE、更多评测任务
4. 可选：知识库文档变更后自动重建索引（当前需手动删 `data/chroma`）

## 继续时的第一句话建议

> 先读 README.md、docs/PROGRESS.md、evals/README.md，然后继续做 RAG。
