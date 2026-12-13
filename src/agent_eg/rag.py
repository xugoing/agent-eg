"""本地知识库检索模块（RAG 的 R）。

整个模块只做「检索」这一件事，不碰网络、不碰 LLM、不 import tools。
数据流：文档 → 切块 → 向量化 → 存进 chromadb → 查询时「粗筛 + 精排」。

设计上，embedder / reranker / collection 都是「可注入的参数」：
生产环境传真模型，单元测试传假实现，这样测试不用加载 6GB 的模型。
"""
import os
import hashlib
import json
import threading
os.environ.setdefault("TRANSFORMERS_VERBOSITY", "error")

from pathlib import Path
from agent_eg import config

import chromadb
from sentence_transformers import CrossEncoder, SentenceTransformer
from transformers.utils import logging as hf_logging
hf_logging.disable_progress_bar()

from langchain_text_splitters import (
    MarkdownHeaderTextSplitter,
    RecursiveCharacterTextSplitter,
)

QUERY_INSTRUCTION = "为这个句子生成表示以用于检索相关文章："
MODELS_DIR = Path(__file__).resolve().parents[2] / "models"
DATA_DIR = Path(__file__).resolve().parents[2] / "data" / "chroma"
KNOWLEDGE_DIR = Path(__file__).resolve().parents[2] / "knowledge"
_HEADERS_TO_SPLIT_ON = [("#", "h1"), ("##", "h2"), ("###", "h3")]
_SEPARATORS = ["\n\n", "\n", "。", "！", "？", "；", "，", " ", ""]
STATE_FILE = DATA_DIR.parent / "index_state.json"

_rebuild_lock = threading.Lock()
_embedder = None
_reranker = None
_collection = None


def _iter_docs(dir: Path) -> list[Path]:
    res: list[Path] = []
    for path in list(dir.glob("*.md")) + list(dir.glob("*.txt")):
        res.append(path)
    notes = dir / "notes"
    if notes.exists():
        for path in list(notes.glob("*.md")) + list(notes.glob("*.txt")):
            res.append(path)
    return sorted(res)


def _manifest(dir: Path):
    """建立知识库的hash"""
    result = {}
    for file in _iter_docs(dir):
        rel = file.relative_to(dir).as_posix()
        result[rel] = hashlib.sha256(file.read_bytes()).hexdigest()
    return result


def index_is_stale(dir = None, state_file = None) -> bool:
    """判断索引是否需要重建"""
    dir = dir or KNOWLEDGE_DIR
    state_file = state_file or STATE_FILE
    try:
        saved = json.loads(state_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return True
    return _manifest(dir) != saved


def mark_index_built(dir = None, state_file = None) -> None:
    dir = dir or KNOWLEDGE_DIR
    state_file = state_file or STATE_FILE
    state_file.parent.mkdir(parents=True, exist_ok=True)
    state_file.write_text(
        json.dumps(_manifest(dir), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _get_embedder():
    global _embedder
    if _embedder is None:
        _embedder = SentenceTransformer(
            config.EMBEDDING_MODEL,
            cache_folder=str(MODELS_DIR), 
            device="cuda",
            local_files_only = True,
        )
    return _embedder


def _get_reranker():
    global _reranker
    if _reranker is None:
        model = CrossEncoder(
            config.RERANKER_MODEL,
            cache_folder=str(MODELS_DIR), 
            device="cuda",
            local_files_only = True,
        )

        def score(query: str, text: str) -> float:
            return float(model.predict([(query, text)])[0])

        _reranker = score
    return _reranker


def _get_collection():
    global _collection
    if _collection is None:
        client = chromadb.PersistentClient(path=str(DATA_DIR))
        _collection = client.get_or_create_collection("knowledge")
    return _collection


def _make_splitter(size: int, overlap: int) -> RecursiveCharacterTextSplitter:
    return RecursiveCharacterTextSplitter(
        chunk_size = size,
        chunk_overlap = overlap,
        keep_separator = "end",      # 标点留在块尾，不要跑到下一块开头
        separators = _SEPARATORS,
    )


def load_documents(dir: Path, size: int = config.CHUNK_SIZE, overlap: int = config.CHUNK_OVERLAP) -> list[dict]:
    md_splitter = MarkdownHeaderTextSplitter(
        headers_to_split_on=_HEADERS_TO_SPLIT_ON
    )
    splitter = _make_splitter(size, overlap)
    candidates = []

    for file in _iter_docs(dir):
        text = file.read_text(encoding="utf-8")
        if not text.strip():
            continue

        pieces = []

        for section in md_splitter.split_text(text):
            path = " > ".join(section.metadata.values())

            for piece in splitter.split_text(section.page_content):
                pieces.append(f"{path}：{piece}" if path else piece)

        for i, content in enumerate(pieces, start=1):
            rel = file.relative_to(dir).as_posix()
            candidates.append({"source": f"{rel}#{i}", "text": content})

    return candidates


def rerank(query: str, candidates: list[dict], reranker, top_k: int) -> list[dict]:
    """用 cross-encoder 对候选精确打分，返回分数最高的 top_k 个。

    reranker 是一个可调用对象：reranker(query, text) -> float，分数越高越相关。
    为什么需要它：向量检索「快但粗」，cross-encoder「慢但准」，
    所以先向量粗筛出一批候选，再用它精挑。
    """
    scored = []
    for c in candidates:
        score = reranker(query, c["text"])
        scored.append((score, c))  # (分数, 候选) 成对存放，方便排序

    scored.sort(key=lambda x: x[0], reverse=True)  # 按分数降序

    return [
        {**c, "score": score}  # 展开原 dict，补一个 score 键
        for score, c in scored[:top_k]  # 只取前 top_k 个
    ]


def search(
    query: str,
    top_k: int = config.RAG_TOP_K,
    rerank_top_n: int = config.RAG_RERANK_TOP_N,
    embedder=None,
    reranker=None,
    collection=None,
):
    """两段式检索：向量召回 top rerank_top_n，再重排取 top_k。

    三个参数 embedder / reranker / collection 为 None 时用单例
    （惰性单例加载在后面的任务里补）。测试里显式传假实现。
    """

    if embedder is None:
        embedder = _get_embedder()
    if reranker is None:
        reranker = _get_reranker() 
    if collection is None:
        collection = _get_collection()
        if collection.count() == 0 or index_is_stale():
            rebuild_index(collection, embedder)

    # 1. 召回：把查询编码成向量（注意加 BGE 前缀），交给向量库找最相似的一批
    query_embedding = embedder.encode([QUERY_INSTRUCTION + query])[0]

    result = collection.query(
        query_embeddings=[query_embedding],
        n_results=rerank_top_n,
    )
    # chromadb 的返回是「列表套列表」，[0] 取第一层
    documents = result["documents"][0]  # ["块1内容", "块2内容", ...]
    metadatas = result["metadatas"][0]  # [{"source": "..."}, ...]

    # 把文本和来源拼回候选列表，交给下一步重排
    candidates = []
    for doc, meta in zip(documents, metadatas):
        candidates.append({"source": meta["source"], "text": doc})

    # 2. 精排：用 cross-encoder 精确打分，取前 top_k
    results = rerank(query, candidates, reranker, top_k)
    return [r for r in results if r["score"] >= config.RAG_MIN_SCORE]


def build_index(chunks, collection, embedder):
    """把切好的块编码成向量，写进 chromadb 集合（建索引）。

    只在集合为空、需要建库时调用一次；之后查询直接用已存好的向量。
    """
    if not chunks:
        return  # 空列表直接返回，否则 upsert 空数据会报错

    # 一批文本一次编码，得到一批向量（给几个文本就回几个向量）
    embeddings = embedder.encode([c["text"] for c in chunks])

    collection.upsert(
        ids=[c["source"] for c in chunks],  # 唯一主键，用「文件名#块号」
        documents=[c["text"] for c in chunks],  # 原文，检索命中后返回给模型看
        metadatas=[{"source": c["source"]} for c in chunks],  # 附带信息（这里只存来源）
        # numpy 数组要转成纯 Python list，chromadb 才认
        embeddings=embeddings.tolist() if hasattr(embeddings, "tolist") else embeddings,
    )

    return collection


def rebuild_index(collection, embedder, dir = None, state_file = None) -> None:
    """重新创建索引。"""
    dir = dir or KNOWLEDGE_DIR
    state_file = state_file or STATE_FILE

    with _rebuild_lock:
        if collection.count() > 0 and not index_is_stale(dir, state_file):
            return

        ids = collection.get()["ids"]
        if ids:
            collection.delete(ids=ids)

        chunks = load_documents(dir)
        build_index(chunks, collection, embedder)

        mark_index_built(dir, state_file)