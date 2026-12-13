# 本地知识库检索（语义 RAG）设计

日期：2026-11-24（修订版：从词汇匹配 V1 改为语义检索 + 重排）

## 目标

给现有 agent 增加语义 RAG 能力：用户提问后，agent 从本地 `knowledge/` 目录检索相关内容，
基于检索片段作答并给出处。

知识库内容：面试准备材料（简历、项目复盘、八股笔记）。

## 技术栈

| 组件 | 选型 | 说明 |
|---|---|---|
| embedding | `sentence-transformers` + `BAAI/bge-large-zh-v1.5` | 中文最强 BGE 纯中文模型，~1.3 GB |
| 重排 | `BAAI/bge-reranker-v2-m3`（cross-encoder） | 多语种顶尖，~2.3 GB |
| 向量库 | `chromadb` | 持久化到本地目录；只做存储+查询，**不用其默认英文 embedding** |
| 推理 | GPU（RTX 5060 Laptop 8GB） | torch CUDA 版 |

依赖：`sentence-transformers`、`chromadb`（torch 是 sentence-transformers 的传递依赖，不单独声明）。

## 范围与不做的

**做：**
- 固定长度切块 + 重叠
- 语义向量检索（两段式：检索 top 20 → 重排 → top 3）
- `search_knowledge` 工具接入现有 agent

**不做（YAGNI）：**
- 运行时增删文档（改了 `knowledge/` 需重建索引）
- 文档预览 / 列出知识库等辅助命令
- 多用户、权限、云存储

## 环境与存储布局（全部在项目文件夹内）

```
agent eg/
  .venv/              ← 所有 Python 包（uv 默认，含 torch ~2.5GB）
  models/             ← 两个模型（cache_folder 指向这）
  data/chroma/        ← 向量库持久化数据
  knowledge/          ← 源文档（.md / .txt）
```

- 模型下载走镜像：`HF_ENDPOINT=https://hf-mirror.com`（shell 设置或代码 `os.environ.setdefault`）
- 模型缓存目录：`SentenceTransformer(..., cache_folder=MODELS_DIR)`
- `.gitignore` 新增：`models/`、`data/`、`.env`

体积合计约 6 GB（torch 2.5 + embedding 1.3 + reranker 2.3 + chromadb 0.15）。

## 架构与边界

```
knowledge/                ← .md/.txt 源文档
   │
src/agent_eg/rag.py       ← 检索器：切块、建库、两段式检索
   │  模型（embedder/reranker）惰性加载，可注入假实现供测试
   ▼
tools.py search_knowledge ← 唯一集成点，一个 @tool
   ▼
agent.py SYSTEM_PROMPT    ← 加「检索本地知识库」
```

**边界原则：** `rag.py` 不 import `tools`/`llm`/`agent`；embedder 和 reranker 是
模块级惰性单例，但 `search` 等函数接受可选的注入参数，使单元测试**不加载 6GB 模型**。

## 数据流（两段式检索）

```
提问 → agent 循环 → 模型决定调 search_knowledge(query)
     → 1. 用 bge-large-zh-v1.5 把 query 编码成向量
     → 2. chromadb 余弦检索 top 20（候选）
     → 3. bge-reranker-v2-m3 对 (query, 候选) 逐个打分
     → 4. 按重排分数取 top 3
     → 工具返回 "[文件名#块号] 文本"
     → 模型基于片段作答，可引用出处
```

## 组件设计（rag.py）

### 1. `split_text(text: str, size: int = 300, overlap: int = 50) -> list[str]`

- 从 0 取 `text[start:start+size]`，下一块起点 `start + size - overlap`
- `overlap >= size` 抛 `ValueError`
- 末尾短块 `strip()` 后非空才保留

### 2. `load_documents(dir: Path) -> list[dict]`

- 遍历 `.md`/`.txt`，每文件切块，产出 `{"source": "文件名#块号", "text": "..."}`

### 3. 模型惰性单例

```python
_embedder = None
_reranker = None

def _get_embedder():      # 首次调用才加载 1.3GB 模型
def _get_reranker():      # 首次调用才加载 2.3GB 模型
```

构造时传 `cache_folder=MODELS_DIR`、`device`（有 GPU 用 cuda）。

**BGE 查询前缀（必须）：** bge 系列要求 query 编码前加指令前缀
`"为这个句子生成表示以用于检索相关文章："`，文档（chunk）不加。漏了这个检索质量会明显下降。

### 4. `build_index(chunks: list[dict], rebuild: bool = False) -> None`

- 对每个 chunk 编码向量，写入 chromadb（PersistentClient，路径 `data/chroma`）
- 元数据存 `source`，正文存 `documents`
- 已存在且非 rebuild 时跳过（幂等）

### 5. `search(query, top_k=3, rerank_top_n=20, embedder=None, reranker=None) -> list[dict]`

- `embedder`/`reranker` 为 `None` 时用单例（生产路径）；测试注入假实现
- 首次调用时若 chromadb 集合为空，先 `build_index(load_documents(...))`（惰性建库）
- 两段式：
  1. query 编码（加 BGE 前缀）→ chromadb 取 top `rerank_top_n`
  2. cross-encoder 对候选逐个打分 → 按分倒序取 top `top_k`
- 返回 `{"source", "text", "score"}` 列表；无结果返回空列表

### 6. 配置

`config.toml` 新增 `[rag]` 段：模型名、`top_k`、`rerank_top_n`、切块参数。
模型路径用项目根目录常量，不写死绝对路径。

## chromadb 集成要点

- 用 `PersistentClient(path=...)` 持久化，索引跨进程复用
- **禁用默认 embedding**：显式把 `SentenceTransformer` 算好的向量传给 chromadb，
  不让它用 all-MiniLM 英文模型
- 换 embedding 模型会令旧向量失效 → 换模型必须删 `data/chroma` 重建（文档写明）

## 错误处理

| 情况 | 行为 |
|---|---|
| `knowledge/` 不存在或为空 | 返回「知识库里没有找到相关内容」 |
| 空查询 | 返回空结果列表 |
| 模型未下载（首次） | 首次 search 触发下载，慢属正常；失败给出含镜像提示的错误 |
| 检索/重排异常 | 工具捕获，返回「检索失败:...」 |
| 改了知识库文档 | 不自动生效，需重建索引 |

## 测试（关键：不加载 6GB 模型）

- `split_text`：重叠、短文本、刚好整除、`overlap >= size` 抛错
- `search` 两段式：注入假 embedder（返回固定向量）和假 reranker（返回固定分数），
  验证「取 rerank_top_n 候选 → 按重排分取 top_k」的顺序正确
- chromadb 用 `EphemeralClient`（内存版）测，不落盘
- 真实模型加载路径不进入单元测试；由一条评测任务和手动验证覆盖

评测新增一条：问知识库里的问题，断言调用 `search_knowledge` 且答案含原文关键词。

## 验收标准

1. `uv run pytest -q` 全绿（rag 测试用假模型，不联网、不下载）
2. 真实运行：首次 search 下载模型到 `models/`、构建索引到 `data/chroma/`，
   问「这个项目有哪些工具」能引用出处作答
3. 评测新增任务通过
4. `rag.py` 不 import `tools`/`llm`/`agent`
5. `models/`、`data/` 已加入 `.gitignore`
