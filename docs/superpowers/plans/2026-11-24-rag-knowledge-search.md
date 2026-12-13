# 语义 RAG 实现计划

**Goal:** 给 agent 增加语义检索能力：从本地 `knowledge/` 检索并引用出处作答。

**Architecture:** `rag.py` 是独立检索模块（切块 → 建库 → 两段式检索），`tools.py` 的
`search_knowledge` 是唯一集成点。模型惰性加载、接口可注入，单元测试用假模型。

**Tech Stack:** sentence-transformers + BAAI/bge-large-zh-v1.5（embedding）、
BAAI/bge-reranker-v2-m3（重排）、chromadb（向量存储）、GPU（RTX 5060）。

**约定（我写你陪）：**
- 测试代码由 Claude 完整给出；实现代码只给签名/规格/提示，用户亲手写
- 不提交 git（用户明确约定）

**设计文档：** `docs/superpowers/specs/2026-11-23-rag-knowledge-search-design.md`

---

## 文件结构

| 文件 | 动作 | 职责 |
|---|---|---|
| `src/agent_eg/rag.py` | 新建 | 切块、读文档、重排、建库、两段式检索 |
| `tests/test_rag.py` | 新建 | 上述纯逻辑的测试（假模型） |
| `knowledge/项目FAQ.md` | 新建 | 示例文档 1（用户写，或 Claude 写） |
| `knowledge/python八股.md` | 新建 | 示例文档 2 |
| `src/agent_eg/tools.py` | 修改 | 加 `search_knowledge` 工具 |
| `src/agent_eg/agent.py` | 修改 | SYSTEM_PROMPT 加「检索本地知识库」 |
| `config.toml` + `src/agent_eg/config.py` | 修改 | 加 `[rag]` 配置段 |
| `evals/tasks.py` | 修改 | 加一条 RAG 评测任务 |
| `.gitignore` | 修改 | 加 `models/`、`data/`、`.env` |

## rag.py 对外接口（先定死，后面任务都按这个来）

```python
QUERY_INSTRUCTION = "为这个句子生成表示以用于检索相关文章："  # BGE 查询前缀

def split_text(text: str, size: int = 300, overlap: int = 50) -> list[str]: ...
def load_documents(dir: Path, size: int = 300, overlap: int = 50) -> list[dict]: ...
    # 返回 [{"source": "文件名#块号", "text": "..."}]
def rerank(query: str, candidates: list[dict], reranker, top_k: int) -> list[dict]: ...
    # reranker 是 callable(query, text) -> float，分数越高越相关
def build_index(chunks: list[dict], collection, embedder) -> None: ...
    # embedder 是对象，有 encode(list[str]) -> list[list[float]] 方法
def search(query: str, top_k: int = 3, rerank_top_n: int = 20,
           embedder=None, reranker=None, collection=None) -> list[dict]: ...
    # 三个参数为 None 时用惰性单例；测试注入假实现
    # 返回 [{"source", "text", "score"}]
```

---

## Task 0：装依赖 + 验证模型能下载

**Files:** 修改 `pyproject.toml`（由 `uv add` 完成）

- [ ] **Step 1: 安装依赖**

```bash
cd "c:/Users/Lenovo/Desktop/agent eg"
uv add sentence-transformers chromadb
```

说明：torch 是 sentence-transformers 的传递依赖，会自动装上。这一步下载 ~3GB，耐心等。

- [ ] **Step 2: 验证 embedding 模型能从镜像下载并加载**

```bash
HF_ENDPOINT=https://hf-mirror.com PYTHONIOENCODING=utf-8 uv run python -c "
from sentence_transformers import SentenceTransformer
m = SentenceTransformer('BAAI/bge-large-zh-v1.5', cache_folder='models', device='cuda')
v = m.encode('为这个句子生成表示以用于检索相关文章：合肥天气怎么样')
print('维度:', v.shape)
"
```

预期：打印 `维度: (1024,)`。这一步下载 ~1.3GB 模型到 `models/`，较慢。

- [ ] **Step 3: 验证重排模型能下载并加载**

```bash
HF_ENDPOINT=https://hf-mirror.com PYTHONIOENCODING=utf-8 uv run python -c "
from sentence_transformers import CrossEncoder
m = CrossEncoder('BAAI/bge-reranker-v2-m3', cache_folder='models', device='cuda')
s = m.predict([('合肥有什么大学', '中国科学技术大学位于合肥')])
print('重排分:', float(s[0]))
"
```

预期：打印 `重排分: <某个浮点数>`。下载 ~2.3GB。

> 两个模型都跑通后，`models/` 里应该有模型文件。这一步是整个计划最大的风险点，先过了再往下。

---

## Task 1: split_text

**Files:**
- Create: `tests/test_rag.py`
- Create: `src/agent_eg/rag.py`（先只放 `QUERY_INSTRUCTION` 和 `split_text`）

- [ ] **Step 1: 写测试（Claude 已写，直接创建文件）**

```python
import pytest

from agent_eg import rag


def test_split_text_no_overlap():
    assert rag.split_text("abcdef", size=3, overlap=0) == ["abc", "def"]


def test_split_text_with_overlap():
    assert rag.split_text("abcdef", size=3, overlap=1) == ["abc", "cde", "ef"]


def test_split_text_shorter_than_size():
    assert rag.split_text("hi", size=10, overlap=2) == ["hi"]


def test_split_text_overlap_too_large_raises():
    with pytest.raises(ValueError):
        rag.split_text("x" * 10, size=3, overlap=3)


def test_split_text_drops_blank_tail():
    assert rag.split_text("abc\n\n\n", size=3, overlap=0) == ["abc"]
```

- [ ] **Step 2: 运行，确认失败**

```bash
uv run pytest tests/test_rag.py -q
```

预期：`ImportError`（`rag` 模块还没建）。

- [ ] **Step 3: 写实现（你写）**

规格：
- 从 `start=0` 开始，每次取 `text[start:start+size]`
- 下一块起点 `start + size - overlap`
- 起点超过 `len(text)` 时停止
- `overlap >= size` 抛 `ValueError`（否则死循环）
- 每块 `strip()` 后非空才保留

- [ ] **Step 4: 运行，确认通过**

```bash
uv run pytest tests/test_rag.py -q
```

预期：`5 passed`。

---

## Task 2: load_documents

**Files:** 修改 `src/agent_eg/rag.py`、`tests/test_rag.py`

- [ ] **Step 1: 加测试**

```python
def test_load_documents(tmp_path):
    (tmp_path / "a.md").write_text("一二三四五六七八九十" * 2, encoding="utf-8")
    (tmp_path / "b.txt").write_text("第二篇内容", encoding="utf-8")
    (tmp_path / "skip.pdf").write_text("忽略", encoding="utf-8")

    chunks = rag.load_documents(tmp_path, size=10, overlap=0)

    assert {c["source"] for c in chunks} == {"a.md#1", "a.md#2", "b.txt#1"}
    assert all(c["text"].strip() for c in chunks)
```

- [ ] **Step 2: 运行确认失败**（`load_documents` 未定义）

- [ ] **Step 3: 写实现（你写）**

规格：
- 参数 `dir: Path, size: int, overlap: int`
- 遍历目录下的 `.md` 和 `.txt`（跳过其他后缀）
- 每文件 `read_text(encoding="utf-8")`，用 `split_text` 切块
- `source` 格式 `f"{文件名}#{块号}"`，块号从 1 开始
- 空文件自然产生 0 块

- [ ] **Step 4: 运行确认通过**（`6 passed`）

---

## Task 3: rerank（纯函数，不碰模型）

**Files:** 修改 `src/agent_eg/rag.py`、`tests/test_rag.py`

- [ ] **Step 1: 加测试**

```python
def test_rerank_sorts_and_takes_top_k():
    def fake_reranker(query, text):
        return {"a": 0.1, "b": 0.9, "c": 0.5}[text]

    candidates = [
        {"source": "x#1", "text": "a"},
        {"source": "x#2", "text": "b"},
        {"source": "x#3", "text": "c"},
    ]

    result = rag.rerank("q", candidates, fake_reranker, top_k=2)

    assert [c["text"] for c in result] == ["b", "c"]
```

- [ ] **Step 2: 运行确认失败**

- [ ] **Step 3: 写实现（你写）**

规格：
- 对每个 candidate 算 `reranker(query, c["text"])`，得到 (分数, candidate) 列表
- 按分数降序排列
- 取前 `top_k` 个，返回 candidate（不要求带 score）

- [ ] **Step 4: 运行确认通过**（`7 passed`）

---

## Task 4: search 两段式（用假 collection / 假模型）

**Files:** 修改 `src/agent_eg/rag.py`、`tests/test_rag.py`

- [ ] **Step 1: 加测试**

```python
class FakeCollection:
    """模仿 chromadb Collection 的最小接口"""
    def __init__(self, candidates):
        self.candidates = candidates

    def query(self, query_embeddings, n_results):
        picked = self.candidates[:n_results]
        return {
            "documents": [[c["text"] for c in picked]],
            "metadatas": [[{"source": c["source"]} for c in picked]],
            "distances": [[0.0] * len(picked)],
        }


class FakeEmbedder:
    def encode(self, texts, **kwargs):
        return [[1.0, 2.0, 3.0]]  # 假向量，维度无所谓


def test_search_reranks_candidates_from_collection():
    candidates = [
        {"source": f"x#{i}", "text": f"文本{i}"} for i in range(5)
    ]
    collection = FakeCollection(candidates)
    embedder = FakeEmbedder()

    def fake_reranker(query, text):
        return int(text[-1])  # "文本0"->0 ... "文本4"->4

    result = rag.search(
        "查一下", top_k=2, rerank_top_n=5,
        embedder=embedder, reranker=fake_reranker, collection=collection,
    )

    assert [r["source"] for r in result] == ["x#4", "x#3"]
```

- [ ] **Step 2: 运行确认失败**

- [ ] **Step 3: 写实现（你写）**

规格（关键步骤顺序）：
1. `query_vector = embedder.encode([QUERY_INSTRUCTION + query])[0]`（注意加 BGE 前缀）
2. `result = collection.query(query_embeddings=[query_vector], n_results=rerank_top_n)`
3. 从 `result["documents"][0]` 和 `result["metadatas"][0]` 拼回 candidates 列表
4. 调 `rerank(query, candidates, reranker, top_k)` 得到最终结果
5. 给每个结果附上 `score`（用 reranker 再算一次，或让 rerank 返回分数 —— 二选一，接口要一致）
6. 返回 list[dict]

- [ ] **Step 4: 运行确认通过**（`8 passed`）

> 注意 Step 3 第 5 点：`rerank` 目前返回不带 score 的 candidate。你要么改成带 score，要么在 search 里补算。建议：`rerank` 返回 `[{"source","text","score"}]`，Task 3 的测试同步调整断言。

---

## Task 5: build_index + chromadb 真实接口

**Files:** 修改 `src/agent_eg/rag.py`、`tests/test_rag.py`

- [ ] **Step 1: 加测试**

```python
import chromadb


def test_build_index_roundtrip():
    client = chromadb.EphemeralClient()  # 内存版，不落盘
    collection = client.create_collection("test")

    chunks = [
        {"source": "a#1", "text": "你好世界"},
        {"source": "a#2", "text": "第二块"},
    ]
    rag.build_index(chunks, collection, FakeEmbedder())

    assert collection.count() == 2
    # 取回的内容和元数据对得上
    got = collection.get()
    assert got["metadatas"] == [{"source": "a#1"}, {"source": "a#2"}]
```

- [ ] **Step 2: 运行确认失败**

- [ ] **Step 3: 写实现（你写）**

规格：
- 用 `collection.upsert(ids=..., documents=..., metadatas=..., embeddings=...)`
- `ids` 用 source（唯一）；`documents` 是 text；`metadatas` 是 `[{"source": s}]`
- `embeddings = embedder.encode([c["text"] for c in chunks])`，若是 numpy 数组需 `.tolist()`
- 空 chunks 直接返回

- [ ] **Step 4: 运行确认通过**（`9 passed`）

---

## Task 6: search_knowledge 工具 + SYSTEM_PROMPT

**Files:**
- Modify: `src/agent_eg/tools.py`（加工具）
- Modify: `src/agent_eg/agent.py`（SYSTEM_PROMPT）
- Create: `tests/test_tools.py` 里追加测试（或新建 test_rag_tool.py）

- [ ] **Step 1: 写测试**

```python
def test_search_knowledge_returns_chunks(monkeypatch):
    monkeypatch.setattr(
        tools.rag, "search",
        lambda query, **kw: [
            {"source": "项目FAQ.md#3", "text": "本项目的核心是手写 agent 循环", "score": 0.9}
        ],
    )

    result = tools.search_knowledge("这个项目的核心是什么")

    assert "项目FAQ.md#3" in result
    assert "手写 agent 循环" in result


def test_search_knowledge_empty_result(monkeypatch):
    monkeypatch.setattr(tools.rag, "search", lambda query, **kw: [])

    assert "没有找到" in tools.search_knowledge("不存在的内容")
```

（`tools.py` 需先 `from agent_eg import rag`）

- [ ] **Step 2: 运行确认失败**

- [ ] **Step 3: 写实现（你写）**

`tools.py` 加：

```python
@tool
def search_knowledge(query: str) -> str:
    """在本地知识库中检索资料。当用户询问项目文档、学习笔记或知识库内容时使用。"""
    # try/except 结构同 get_weather
    # results = rag.search(query)
    # 空结果 -> "知识库里没有找到相关内容"
    # 非空 -> "\n\n".join(f"[{r['source']}]\n{r['text']}" for r in results)
```

`agent.py` SYSTEM_PROMPT 加「检索本地知识库」。

- [ ] **Step 4: 运行确认通过**

---

## Task 7: 示例文档 + 评测任务

**Files:**
- Create: `knowledge/项目FAQ.md`、`knowledge/python八股.md`（Claude 写）
- Modify: `evals/tasks.py`（加一条任务）

- [ ] **Step 1: 写示例文档**

`项目FAQ.md` 内容包含：项目是手写 agent、有 8 个工具、模型是 DeepSeek 等事实（供检索命中）。

`python八股.md` 内容包含：GIL、装饰器、生成器等知识点。

- [ ] **Step 2: 加评测任务**

```python
{
    "id": "rag_search",
    "inputs": ["这个项目有哪些工具？"],
    "expected_tools": ["search_knowledge"],
    "answer_contains": ["calculator"],  # 知识库里写的工具名之一
},
```

- [ ] **Step 3: 真实端到端验证**

```bash
HF_ENDPOINT=https://hf-mirror.com PYTHONIOENCODING=utf-8 uv run python -c "
from agent_eg.agent import run_agent
print(run_agent('这个项目有哪些工具？', []))
"
```

预期：agent 调 `search_knowledge`，答案里能引用知识库内容。（首次会构建索引，慢属正常）

---

## Task 8: 配置 + .gitignore

**Files:**
- Modify: `config.toml`（加 `[rag]` 段）
- Modify: `src/agent_eg/config.py`（读新段并暴露常量）
- Modify: `.gitignore`

- [ ] **Step 1: config.toml 加段**

```toml
[rag]
embedding_model = "BAAI/bge-large-zh-v1.5"
reranker_model = "BAAI/bge-reranker-v2-m3"
top_k = 3
rerank_top_n = 20
chunk_size = 300
chunk_overlap = 50
```

- [ ] **Step 2: config.py 暴露常量**

在 `load_settings` 的返回 dict 和模块级常量里，加入 `EMBEDDING_MODEL`、`RERANKER_MODEL`、
`RAG_TOP_K`、`RAG_RERANK_TOP_N`、`CHUNK_SIZE`、`CHUNK_OVERLAP`（数字项 `int()` 转换）。

- [ ] **Step 3: rag.py 改用 config 常量**（把 Task 1-5 里写死的模型名/参数换成 `config.*`）

- [ ] **Step 4: .gitignore 加**

```
models/
data/
.env
```

- [ ] **Step 5: 全量回归**

```bash
uv run pytest -q
```

预期：全绿（原 54 + 新增 ~10 个 rag 测试）。

---

## 自检记录

- **Spec 覆盖**：切块(T1)、读文档(T2)、重排(T3)、两段式检索(T4)、建库/chromadb(T5)、
  工具+prompt(T6)、示例文档+评测(T7)、配置+忽略(T8)；惰性单例和 BGE 前缀在 T4 实现提示里；
  模型下载验证在 T0。
- **占位符**：无 TBD/TODO。
- **类型一致性**：`rerank` 返回带 score 的 dict（T4 提示里明确），`search` 依赖它；
  embedder 接口统一为 `encode(list[str]) -> list[list[float]]`（T4/T5 一致）。
