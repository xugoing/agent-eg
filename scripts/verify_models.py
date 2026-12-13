"""验证 RAG 依赖与模型能否从镜像下载、加载、推理。

用法：
    uv run python scripts/verify_models.py

首次运行会下载约 3.6 GB 模型到项目 models/ 目录，请耐心等待。
下载源：HF_ENDPOINT=https://hf-mirror.com（脚本内已自动设置，也可在 shell 先 export）。

会依次做：
1. 打印 torch 版本与 CUDA 是否可用（RTX 5060 是 Blackwell，需要 torch cu128 才能用 GPU）
2. 下载并加载 embedding 模型 BAAI/bge-large-zh-v1.5，编码一句话
3. 下载并加载 reranker 模型 BAAI/bge-reranker-v2-m3，给一对句子打分
"""

import os
import sys
import time
from pathlib import Path

# 必须在 import huggingface 相关库之前设置，否则走官方源
os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")

PROJECT_ROOT = Path(__file__).resolve().parents[1]
MODELS_DIR = PROJECT_ROOT / "models"

EMBED_MODEL = "BAAI/bge-large-zh-v1.5"
RERANK_MODEL = "BAAI/bge-reranker-v2-m3"


def _device() -> str:
    import torch

    print(f"torch {torch.__version__}  (cuda 编译版本: {torch.version.cuda or 'N/A'})")
    if torch.cuda.is_available():
        name = torch.cuda.get_device_name(0)
        print(f"CUDA 可用：{name}")
        try:
            torch.zeros(1, device="cuda")  # 真跑一个张量，确认驱动认这张卡
            print("GPU 张量运算 OK")
            return "cuda"
        except Exception as e:
            print(f"!! GPU 张量运算失败：{e}")
            return "cpu"
    print("!! CUDA 不可用，将退回 CPU。")
    print("   若本机有 NVIDIA 显卡，多半是 torch 装成了 CPU 版或 CUDA 版本太旧。")
    print('   参考修复：uv add "torch" --index https://download.pytorch.org/whl/cu128')
    return "cpu"


def _check_embedder(device: str) -> None:
    from sentence_transformers import SentenceTransformer

    print(f"\n[1/2] 下载/加载 embedding 模型：{EMBED_MODEL} ...")
    t0 = time.perf_counter()
    model = SentenceTransformer(EMBED_MODEL, cache_folder=str(MODELS_DIR), device=device)
    vec = model.encode("为这个句子生成表示以用于检索相关文章：这个项目有哪些工具")
    print(f"      OK，向量维度 {len(vec)}，耗时 {time.perf_counter() - t0:.1f}s")


def _check_reranker(device: str) -> None:
    from sentence_transformers import CrossEncoder

    print(f"\n[2/2] 下载/加载 reranker 模型：{RERANK_MODEL} ...")
    t0 = time.perf_counter()
    model = CrossEncoder(RERANK_MODEL, cache_folder=str(MODELS_DIR), device=device)
    score = model.predict([("这个项目有哪些工具", "项目内置了 calculator 等 7 个工具")])[0]
    print(f"      OK，样例分数 {score:.4f}，耗时 {time.perf_counter() - t0:.1f}s")


def main() -> None:
    device = _device()
    _check_embedder(device)
    _check_reranker(device)
    print(f"\n全部通过：依赖和模型都就绪（模型缓存在 {MODELS_DIR}）。")
    print("接下来可以写 rag.py 的 search / build_index，或者先跑 T1-T3 的纯函数测试。")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"\n失败：{type(e).__name__}: {e}")
        print("排查建议：")
        print("  - 检查网络能否访问 https://hf-mirror.com")
        print("  - 检查 models/ 目录是否可写")
        print("  - 若报 cache_folder 参数错误，说明 sentence-transformers 6.x 改了参数名，")
        print("    试试把 cache_folder 换成 cache_dir，或改用 HF_HOME 环境变量指向 models/")
        sys.exit(1)
