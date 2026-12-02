"""Lab 3 - TRAE IDE 开发 RAG Agent 实验主程序。

提供 3 个子命令：
  python main.py build             构建 / 重建 Chroma 向量库
  python main.py query "你的问题"   单次问答（显示检索片段与来源）
  python main.py chat              交互式多轮问答（输入 exit 退出）
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

import chromadb
from openai import APIConnectionError, OpenAI
from pypdf import PdfReader

try:
    import pymupdf
except ImportError:
    pymupdf = None

# 确保 Windows 终端输出中文不乱码
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

# ==================== 可调核心参数（与实验文档第六章对应） ====================
CHUNK_SIZE = 500        # 文本分块大小（字符数，推荐 300~800）
CHUNK_OVERLAP = 80      # 相邻分块重叠（字符数，推荐块长 10%~20%）
TOP_K = 3               # 语义检索召回片段数（推荐 3~5）
TEMPERATURE = 0.1       # 生成温度（RAG 忠实性优先，推荐 0.1~0.3）
MAX_TOKENS = 1024       # 单次回答最大生成 token 数（推荐 512~1024）

LLM_BASE_URL = os.getenv("LLM_BASE_URL", "http://localhost:8080/v1")
MODEL_NAME = os.getenv("LLM_MODEL", "qwen3.5-2b")
COLLECTION_NAME = "rag_kb"

# ==================== 路径配置 ====================
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
PROMPT_PATH = BASE_DIR / "prompts" / "rag_prompt.txt"
DB_DIR = BASE_DIR / "chroma_db"


def load_documents(data_dir: Path = DATA_DIR) -> list[tuple[str, str]]:
    """读取 data 目录下所有 TXT 与 PDF 文档，返回 [(文件名, 文本内容), ...]。"""
    if not data_dir.exists():
        raise FileNotFoundError(f"知识库目录不存在: {data_dir}")

    docs: list[tuple[str, str]] = []
    for file_path in sorted(data_dir.iterdir()):
        if not file_path.is_file():
            continue
        suffix = file_path.suffix.lower()
        if suffix in {".txt", ".md"}:
            text = file_path.read_text(encoding="utf-8", errors="ignore").strip()
            if text:
                docs.append((file_path.name, text))
        elif suffix == ".pdf":
            if pymupdf is not None:
                with pymupdf.open(str(file_path)) as doc:
                    pages = [(page.get_text() or "").strip() for page in doc]
            else:
                reader = PdfReader(str(file_path))
                pages = [(page.extract_text() or "").strip() for page in reader.pages]
            text = "\n".join(p for p in pages if p).strip()
            if text:
                docs.append((file_path.name, text))
    return docs


def split_text(
    text: str,
    size: int = CHUNK_SIZE,
    overlap: int = CHUNK_OVERLAP,
) -> list[str]:
    """滑动窗口文本分块，优先在换行段落边界处切断以保持语义完整。"""
    chunks: list[str] = []
    start = 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):  # 尝试回退到最近的段落边界
            boundary = text.rfind("\n", start + size // 2, end)
            if boundary > start:
                end = boundary + 1
        chunk = text[start:end].strip()
        if chunk:
            chunks.append(chunk)
        start = end - overlap if end < len(text) else end
    return chunks


def build_vector_db() -> None:
    """加载文档、分块并写入 Chroma 持久化向量数据库。"""
    t0 = time.perf_counter()
    docs = load_documents(DATA_DIR)
    if not docs:
        print(f"[警告] {DATA_DIR} 中未找到有效的 TXT / PDF 文档，请放入文档后重试。")
        sys.exit(1)

    file_names = [name for name, _ in docs]
    print(f"[文档] 共加载 {len(docs)} 个文件: {file_names}")

    ids: list[str] = []
    documents: list[str] = []
    metadatas: list[dict[str, str | int]] = []

    for filename, text in docs:
        chunks = split_text(text, size=CHUNK_SIZE, overlap=CHUNK_OVERLAP)
        for idx, chunk in enumerate(chunks):
            ids.append(f"{filename}::chunk_{idx}")
            documents.append(chunk)
            metadatas.append({"source": filename, "chunk_index": idx})

    DB_DIR.mkdir(parents=True, exist_ok=True)
    client = chromadb.PersistentClient(path=str(DB_DIR))

    # 重建集合，避免替换文档后残留旧分块
    existing = [c.name for c in client.list_collections()]
    if COLLECTION_NAME in existing:
        client.delete_collection(COLLECTION_NAME)

    collection = client.get_or_create_collection(COLLECTION_NAME)
    collection.add(ids=ids, documents=documents, metadatas=metadatas)

    elapsed = time.perf_counter() - t0
    print(f"[入库] 共 {len(documents)} 个文本块已写入向量库 → {DB_DIR} (耗时 {elapsed:.2f}s)")


def retrieve(query: str, top_k: int = TOP_K) -> list[dict]:
    """从 Chroma 向量库中语义检索最相似的 top_k 个片段。"""
    if not DB_DIR.exists():
        raise RuntimeError("向量库不存在，请先运行: python main.py build")

    client = chromadb.PersistentClient(path=str(DB_DIR))
    existing = [c.name for c in client.list_collections()]
    if COLLECTION_NAME not in existing:
        raise RuntimeError("向量库集合未初始化，请先运行: python main.py build")

    collection = client.get_or_create_collection(COLLECTION_NAME)
    total = collection.count()
    if total == 0:
        raise RuntimeError("向量库为空，请先放入文档并运行: python main.py build")

    n_results = min(top_k, total)
    hits = collection.query(query_texts=[query], n_results=n_results)

    docs = hits.get("documents", [[]])[0]
    metas = hits.get("metadatas", [[]])[0]
    dists = hits.get("distances", [[]])[0] if hits.get("distances") else [None] * len(docs)

    results: list[dict] = []
    for doc, meta, dist in zip(docs, metas, dists):
        results.append(
            {
                "text": doc,
                "source": (meta or {}).get("source", "unknown"),
                "chunk_index": (meta or {}).get("chunk_index", -1),
                "distance": dist,
            }
        )
    return results


def render_prompt(context: str, query: str) -> str:
    """读取外置提示模板并注入检索上下文与用户问题。"""
    if not PROMPT_PATH.exists():
        raise FileNotFoundError(f"提示模板不存在: {PROMPT_PATH}")
    template = PROMPT_PATH.read_text(encoding="utf-8")
    return template.replace("{context}", context).replace("{query}", query)


def generate(prompt: str) -> str:
    """通过 OpenAI 兼容接口调用本地 llama-server 生成回答。"""
    client = OpenAI(
        base_url=LLM_BASE_URL,
        api_key="not-needed",
        timeout=1800,  # CPU 推理较慢，显式放宽超时（默认仅 600s）
    )
    resp = client.chat.completions.create(
        model=MODEL_NAME,
        messages=[{"role": "user", "content": prompt}],
        temperature=TEMPERATURE,
        max_tokens=MAX_TOKENS,
    )
    return (resp.choices[0].message.content or "").strip()


def answer(query: str, show_context: bool = True) -> str:
    """端到端 RAG 问答：检索 → 组装提示词 → 大模型生成。"""
    t0 = time.perf_counter()
    hits = retrieve(query, top_k=TOP_K)

    if show_context:
        print(f"\n[检索] 命中 {len(hits)} 个片段 (top_k={TOP_K}):")
        for i, h in enumerate(hits, 1):
            dist_str = f", distance={h['distance']:.4f}" if h["distance"] is not None else ""
            preview = h["text"].replace("\n", " ")
            if len(preview) > 100:
                preview = preview[:100] + "..."
            print(f"  {i}. [{h['source']}#chunk{h['chunk_index']}{dist_str}] {preview}")

    context_blocks = [
        f"[片段 {i} | 来源: {h['source']}]\n{h['text']}"
        for i, h in enumerate(hits, 1)
    ]
    context = "\n---\n".join(context_blocks)
    prompt = render_prompt(context, query)

    try:
        reply = generate(prompt)
    except APIConnectionError as exc:
        raise ConnectionError(
            f"连接 llama-server 失败 ({LLM_BASE_URL})。"
            "请确认已运行 start-rag-server.bat 且 8080 端口正常监听。"
        ) from exc

    elapsed = time.perf_counter() - t0
    print(f"\n[回答] (耗时 {elapsed:.1f}s)\n{reply}\n")
    return reply


def interactive_chat() -> None:
    """交互式问答循环，输入 exit / quit 退出。"""
    print("已进入 RAG 交互问答模式（输入 exit 或 quit 退出）。")
    while True:
        try:
            query = input("问题> ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n已退出。")
            break
        if not query:
            continue
        if query.lower() in {"exit", "quit", "q"}:
            print("已退出。")
            break
        try:
            answer(query, show_context=True)
        except Exception as exc:
            print(f"[错误] {exc}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Lab 3 - 本地 RAG Agent (Chroma + llama-server)")
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("build", help="加载 data/ 文档并构建 Chroma 向量库")

    query_parser = subparsers.add_parser("query", help="单次 RAG 问答")
    query_parser.add_argument("question", type=str, help="要提问的问题")

    subparsers.add_parser("chat", help="交互式多轮问答")

    args = parser.parse_args()

    try:
        if args.command == "build":
            build_vector_db()
        elif args.command == "query":
            print(f"问题> {args.question}")
            answer(args.question, show_context=True)
        elif args.command == "chat":
            interactive_chat()
    except Exception as exc:
        print(f"[错误] {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
