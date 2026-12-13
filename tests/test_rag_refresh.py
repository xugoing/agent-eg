"""rag.py 的「索引自动同步」测试。

目标：知识库文件变了（改名、改内容、增删），下次检索前能发现并重建索引。
判断依据是一份清单：{相对路径: 文件内容的 sha256}，建库时写盘，查询前比对。

全部用临时目录 + 假 embedding，不加载真模型。
"""

import threading
import time

import chromadb

from agent_eg import rag


class FakeEmbedder:
    def encode(self, texts, **kwargs):
        return [[1.0, 2.0, 3.0] for _ in texts]


def _write(root, rel, text):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


# ---------- 清单与过期判断 ----------


def test_stale_when_state_file_missing(tmp_path):
    _write(tmp_path, "a.md", "内容")
    assert rag.index_is_stale(tmp_path, tmp_path / "state.json") is True


def test_not_stale_after_mark(tmp_path):
    _write(tmp_path, "a.md", "内容")
    state = tmp_path / "state.json"

    rag.mark_index_built(tmp_path, state)

    assert state.exists()
    assert rag.index_is_stale(tmp_path, state) is False


def test_stale_after_content_changed(tmp_path):
    path = _write(tmp_path, "a.md", "旧内容")
    state = tmp_path / "state.json"
    rag.mark_index_built(tmp_path, state)

    path.write_text("新内容", encoding="utf-8")

    assert rag.index_is_stale(tmp_path, state) is True


def test_stale_after_file_added(tmp_path):
    _write(tmp_path, "a.md", "内容")
    state = tmp_path / "state.json"
    rag.mark_index_built(tmp_path, state)

    _write(tmp_path, "b.md", "新增")

    assert rag.index_is_stale(tmp_path, state) is True


def test_stale_after_file_deleted(tmp_path):
    _write(tmp_path, "a.md", "内容")
    _write(tmp_path, "b.md", "内容")
    state = tmp_path / "state.json"
    rag.mark_index_built(tmp_path, state)

    (tmp_path / "b.md").unlink()

    assert rag.index_is_stale(tmp_path, state) is True


def test_same_content_different_mtime_is_not_stale(tmp_path):
    """只 touch 不改内容，不该触发重建（这也是选哈希而不是 mtime 的原因）"""
    path = _write(tmp_path, "a.md", "内容")
    state = tmp_path / "state.json"
    rag.mark_index_built(tmp_path, state)

    path.write_text("内容", encoding="utf-8")  # 内容一样，mtime 变了

    assert rag.index_is_stale(tmp_path, state) is False


def test_state_file_corrupted_counts_as_stale(tmp_path):
    _write(tmp_path, "a.md", "内容")
    state = tmp_path / "state.json"
    state.write_text("{ 坏掉的 json", encoding="utf-8")

    assert rag.index_is_stale(tmp_path, state) is True


# ---------- 文档扫描范围 ----------


def test_load_documents_includes_notes_subdir(tmp_path):
    _write(tmp_path, "a.md", "## 标题\n\n根目录内容")
    _write(tmp_path, "notes/b.md", "## 小节\n\n笔记内容")

    chunks = rag.load_documents(tmp_path, size=100, overlap=0)
    sources = {c["source"] for c in chunks}

    assert "a.md#1" in sources
    assert "notes/b.md#1" in sources  # 子目录要带前缀，避免同名文件冲突


def test_load_documents_ignores_other_subdirs(tmp_path):
    """personal/ 这类目录不参与索引，避免个人隐私文档被检索出来"""
    _write(tmp_path, "a.md", "根目录内容")
    _write(tmp_path, "personal/secret.md", "不该被索引")

    chunks = rag.load_documents(tmp_path, size=100, overlap=0)
    texts = " ".join(c["text"] for c in chunks)

    assert "不该被索引" not in texts


# ---------- 重建索引 ----------


def test_rebuild_index_replaces_old_chunks(tmp_path):
    client = chromadb.EphemeralClient()
    collection = client.create_collection("rebuild")
    rag.build_index(
        [{"source": "old.md#1", "text": "旧内容"}], collection, FakeEmbedder()
    )

    _write(tmp_path, "new.md", "## 新\n\n新内容")
    state = tmp_path / "state.json"

    rag.rebuild_index(collection, FakeEmbedder(), dir=tmp_path, state_file=state)

    ids = collection.get()["ids"]
    assert "old.md#1" not in ids
    assert any(i.startswith("new.md#") for i in ids)
    assert rag.index_is_stale(tmp_path, state) is False


def test_rebuild_index_with_empty_knowledge_dir(tmp_path):
    client = chromadb.EphemeralClient()
    collection = client.create_collection("empty-rebuild")
    rag.build_index(
        [{"source": "old.md#1", "text": "旧内容"}], collection, FakeEmbedder()
    )
    state = tmp_path / "state.json"

    rag.rebuild_index(collection, FakeEmbedder(), dir=tmp_path, state_file=state)

    assert collection.count() == 0
    assert rag.index_is_stale(tmp_path, state) is False


def test_concurrent_rebuild_only_builds_once(tmp_path):
    """多个线程同时发现索引过期，只能真正重建一次。

    只加锁、不在锁内重新对账的话，后来拿到锁的线程会再重建一遍，
    embedding 就被算了多次。这里用慢速 embedder 把并发窗口拉大。
    """
    client = chromadb.EphemeralClient()
    collection = client.create_collection("concurrent")
    _write(tmp_path, "a.md", "## 标题\n\n内容")
    state = tmp_path / "state.json"

    class CountingEmbedder:
        def __init__(self):
            self.calls = 0
            self.lock = threading.Lock()

        def encode(self, texts, **kwargs):
            with self.lock:
                self.calls += 1
            time.sleep(0.3)          # 让后到线程有机会排在锁上
            return [[1.0, 2.0, 3.0] for _ in texts]

    embedder = CountingEmbedder()

    threads = [
        threading.Thread(
            target=rag.rebuild_index,
            args=(collection, embedder),
            kwargs={"dir": tmp_path, "state_file": state},
        )
        for _ in range(4)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=10)

    assert embedder.calls == 1


# ---------- search 自动触发重建 ----------


def test_search_rebuilds_stale_index(tmp_path, monkeypatch):
    client = chromadb.EphemeralClient()
    collection = client.create_collection("auto")
    rag.build_index(
        [{"source": "old.md#1", "text": "旧内容"}], collection, FakeEmbedder()
    )

    _write(tmp_path, "new.md", "## 新\n\n新内容")
    state = tmp_path / "state.json"

    monkeypatch.setattr(rag, "KNOWLEDGE_DIR", tmp_path)
    monkeypatch.setattr(rag, "STATE_FILE", state)
    monkeypatch.setattr(rag, "_get_collection", lambda: collection)
    monkeypatch.setattr(rag, "_get_embedder", lambda: FakeEmbedder())
    monkeypatch.setattr(rag, "_get_reranker", lambda: (lambda q, t: 1.0))

    rag.search("新内容")

    ids = collection.get()["ids"]
    assert "old.md#1" not in ids
    assert any(i.startswith("new.md#") for i in ids)


def test_search_does_not_rebuild_fresh_index(tmp_path, monkeypatch):
    client = chromadb.EphemeralClient()
    collection = client.create_collection("fresh")
    _write(tmp_path, "a.md", "## 标题\n\n内容")
    state = tmp_path / "state.json"
    rag.rebuild_index(collection, FakeEmbedder(), dir=tmp_path, state_file=state)

    calls = []
    original = rag.rebuild_index

    def spy(*args, **kwargs):
        calls.append(1)
        return original(*args, **kwargs)

    monkeypatch.setattr(rag, "KNOWLEDGE_DIR", tmp_path)
    monkeypatch.setattr(rag, "STATE_FILE", state)
    monkeypatch.setattr(rag, "_get_collection", lambda: collection)
    monkeypatch.setattr(rag, "_get_embedder", lambda: FakeEmbedder())
    monkeypatch.setattr(rag, "_get_reranker", lambda: (lambda q, t: 1.0))
    monkeypatch.setattr(rag, "rebuild_index", spy)

    rag.search("内容")

    assert calls == []
