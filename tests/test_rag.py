"""rag.py 的测试。

切分用 LangChain 的标准组件（MarkdownHeaderTextSplitter +
RecursiveCharacterTextSplitter），所以这里不测切分内部逻辑，
只测「集成后的行为」：标题路径、块大小、来源编号。

不加载任何模型、不联网、不碰 chromadb。
"""

from agent_eg import rag


# ---------- load_documents（标题感知 + 大小控制）----------


def test_load_documents(tmp_path):
    (tmp_path / "a.md").write_text("一二三四五六七八九十" * 2, encoding="utf-8")
    (tmp_path / "b.txt").write_text("第二篇内容", encoding="utf-8")
    (tmp_path / "skip.pdf").write_text("忽略", encoding="utf-8")

    chunks = rag.load_documents(tmp_path, size=10, overlap=0)

    assert {c["source"] for c in chunks} == {"a.md#1", "a.md#2", "b.txt#1"}
    assert all(c["text"].strip() for c in chunks)


def test_load_documents_prepends_heading_path(tmp_path):
    (tmp_path / "doc.md").write_text(
        "# 项目\n\n## 核心架构\n\n核心循环在 agent.py。\n\n## 工具\n\n一共有九个工具。",
        encoding="utf-8",
    )

    chunks = rag.load_documents(tmp_path, size=100, overlap=0)

    texts = [c["text"] for c in chunks]
    assert any("核心架构" in t and "核心循环" in t for t in texts)
    assert any("工具" in t and "九个工具" in t for t in texts)


def test_load_documents_respects_chunk_size(tmp_path):
    body = "第一句话。" * 30
    (tmp_path / "doc.md").write_text("## 标题\n\n" + body, encoding="utf-8")

    chunks = rag.load_documents(tmp_path, size=40, overlap=0)

    for c in chunks:
        # 去掉「标题：」前缀后的正文长度不应超过 size
        body_part = c["text"].split("：", 1)[1] if "：" in c["text"] else c["text"]
        assert len(body_part) <= 40


def test_load_documents_keeps_punctuation_at_chunk_end(tmp_path):
    (tmp_path / "doc.md").write_text(
        "第一句话。第二句话。第三句话。第四句话。", encoding="utf-8"
    )

    chunks = rag.load_documents(tmp_path, size=7, overlap=0)

    # keep_separator="end"：块应以句号结尾，而不是以句号开头
    assert all(not c["text"].startswith("。") for c in chunks)
    assert all(c["text"].endswith("。") for c in chunks)


def test_load_documents_skips_empty_files(tmp_path):
    (tmp_path / "empty.md").write_text("   \n\n  ", encoding="utf-8")

    assert rag.load_documents(tmp_path, size=100, overlap=0) == []


def test_load_documents_prepends_heading_path(tmp_path):
    (tmp_path / "doc.md").write_text(
        "# 项目\n\n## 核心架构\n\n核心循环在 agent.py。\n\n## 工具\n\n一共有九个工具。",
        encoding="utf-8",
    )

    chunks = rag.load_documents(tmp_path, size=100, overlap=0)

    texts = [c["text"] for c in chunks]
    assert any("核心架构" in t and "核心循环" in t for t in texts)
    assert any("工具" in t and "九个工具" in t for t in texts)


# ---------- Task 3: rerank ----------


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
    assert result[0]["score"] == 0.9
    assert result[1]["score"] == 0.5


# ---------- Task 4: search（两段式，假 collection / 假模型）----------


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
        # 和真实 embedder 一样：给几个文本就返回几个向量
        return [[1.0, 2.0, 3.0] for _ in texts]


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


# ---------- Task 5: build_index（chromadb 真接口，内存版）----------


def test_build_index_roundtrip():
    import chromadb

    client = chromadb.EphemeralClient()  # 内存版，不落盘
    collection = client.create_collection("test")

    chunks = [
        {"source": "a#1", "text": "你好世界"},
        {"source": "a#2", "text": "第二块"},
    ]
    rag.build_index(chunks, collection, FakeEmbedder())

    assert collection.count() == 2
    got = collection.get()
    assert got["metadatas"] == [{"source": "a#1"}, {"source": "a#2"}]
    assert got["documents"] == ["你好世界", "第二块"]


def test_build_index_empty_chunks():
    import chromadb

    client = chromadb.EphemeralClient()
    collection = client.create_collection("empty")

    rag.build_index([], collection, FakeEmbedder())

    assert collection.count() == 0
