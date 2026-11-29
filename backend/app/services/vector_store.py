import chromadb
from functools import lru_cache
from typing import Dict, List, Optional

# 默认召回条数。少了没上下文，多了会互相干扰
DEFAULT_N_RESULTS = 3
# 一次最多拉这么多块
_SCAN_LIMIT = 50000


@lru_cache(maxsize=1)
def get_chroma_client():
    """懒加载 ChromaDB HTTP 客户端（全进程只创建一次连接池）"""
    return chromadb.HttpClient(host="localhost", port=8001)


def get_collection(tenant_id: str):
    """每个租户一个独立集合，实现数据隔离"""
    client = get_chroma_client()
    collection_name = f"tenant_{tenant_id}"
    return client.get_or_create_collection(collection_name)


# --- 写入 ---

def add_documents(
    tenant_id: str,
    embeddings,
    documents,
    ids,
    metadatas: Optional[List[Dict]] = None,
):
    """写入向量。metadatas 可选，长度必须和 ids 对上"""
    collection = get_collection(tenant_id)
    kwargs = {}
    if metadatas is not None:
        if len(metadatas) != len(ids):
            raise ValueError("metadatas 与 ids 长度不一致")
        kwargs["metadatas"] = metadatas
    collection.add(embeddings=embeddings, documents=documents, ids=ids, **kwargs)


# --- 读取 ---

def query_documents(tenant_id: str, query_embedding, n_results: int = DEFAULT_N_RESULTS):
    """返回纯文本列表，ask.py 用的就是这个"""
    collection = get_collection(tenant_id)
    results = collection.query(
        query_embeddings=[query_embedding],
        n_results=n_results,
    )
    return results.get("documents", [[]])[0]


def query_documents_with_meta(
    tenant_id: str, query_embedding, n_results: int = DEFAULT_N_RESULTS
) -> List[Dict]:
    """返回带元数据的检索结果，distance 后面做阈值要用"""
    collection = get_collection(tenant_id)
    results = collection.query(
        query_embeddings=[query_embedding],
        n_results=n_results,
        include=["documents", "metadatas", "distances"],
    )

    docs = (results.get("documents") or [[]])[0]
    metas = (results.get("metadatas") or [[]])[0]
    dists = (results.get("distances") or [[]])[0]
    ids = (results.get("ids") or [[]])[0]

    hits: List[Dict] = []
    for i, text in enumerate(docs):
        hits.append({
            "text": text,
            "metadata": metas[i] if i < len(metas) and metas[i] else {},
            "distance": dists[i] if i < len(dists) else None,
            "id": ids[i] if i < len(ids) else None,
        })
    return hits


# --- 知识库管理 ---

def list_documents(tenant_id: str) -> List[Dict]:
    """按 doc_id 聚合，列出每个文档的块数、页码、上传时间"""
    collection = get_collection(tenant_id)
    data = collection.get(include=["metadatas"], limit=_SCAN_LIMIT)
    metas = data.get("metadatas") or []

    groups: Dict[str, Dict] = {}
    legacy_count = 0      # 老数据（没有元数据的块）单独计，不让它们凭空消失

    for meta in metas:
        if not meta:
            legacy_count += 1
            continue
        doc_id = meta.get("doc_id") or "unknown"
        g = groups.setdefault(doc_id, {
            "doc_id": doc_id,
            "source": meta.get("source") or "未标注",
            "chunks": 0,
            "pages": set(),
            "uploaded_at": meta.get("uploaded_at") or "",
            "tenant_id": meta.get("tenant_id") or tenant_id,
        })
        g["chunks"] += 1
        page = meta.get("page")
        if isinstance(page, int):
            g["pages"].add(page)

    result = []
    for g in groups.values():
        g["pages"] = sorted(g["pages"])
        g["page_count"] = len(g["pages"])
        result.append(g)

    result.sort(key=lambda x: x.get("uploaded_at", ""), reverse=True)

    if legacy_count:
        # 把老数据挂成一个伪文档条目，保证总数对得上
        result.append({
            "doc_id": "legacy",
            "source": "历史数据（无元数据）",
            "chunks": legacy_count,
            "pages": [],
            "page_count": 0,
            "uploaded_at": "",
            "tenant_id": tenant_id,
        })
    return result


def get_document_chunks(tenant_id: str, doc_id: str, limit: int = 100) -> List[Dict]:
    """按 doc_id 取出该文档的所有块，用于分块预览（验证切得好不好）"""
    collection = get_collection(tenant_id)
    data = collection.get(
        where={"doc_id": doc_id},
        include=["documents", "metadatas"],
        limit=_SCAN_LIMIT,
    )

    docs = data.get("documents") or []
    metas = data.get("metadatas") or []
    ids = data.get("ids") or []

    rows = []
    for i, text in enumerate(docs):
        meta = metas[i] if i < len(metas) and metas[i] else {}
        rows.append({
            "id": ids[i] if i < len(ids) else None,
            "chunk_index": meta.get("chunk_index", i),
            "page": meta.get("page"),
            "section": meta.get("section") or "",
            "char_len": meta.get("char_len") or len(text or ""),
            "text": text,
        })

    rows.sort(key=lambda x: (x.get("page") or 0, x.get("chunk_index") or 0))
    return rows[:limit]


def delete_document(tenant_id: str, doc_id: str) -> int:
    """按 doc_id 整篇删除，返回删掉的块数"""
    collection = get_collection(tenant_id)
    existing = collection.get(where={"doc_id": doc_id}, include=["metadatas"], limit=_SCAN_LIMIT)
    count = len(existing.get("ids") or [])
    if count:
        collection.delete(where={"doc_id": doc_id})
    return count


def collection_stats(tenant_id: str) -> Dict:
    """知识库概览：总块数、文档数、总字数、平均块长、无元数据的历史块数"""
    collection = get_collection(tenant_id)
    total_chunks = collection.count()
    data = collection.get(include=["metadatas", "documents"], limit=_SCAN_LIMIT)
    metas = data.get("metadatas") or []
    docs = data.get("documents") or []

    doc_ids = {m.get("doc_id") for m in metas if m and m.get("doc_id")}
    legacy = sum(1 for m in metas if not m)
    total_chars = sum(len(d or "") for d in docs)
    avg_len = round(total_chars / len(docs), 1) if docs else 0

    return {
        "tenant_id": tenant_id,
        "collection": f"tenant_{tenant_id}",
        "total_chunks": total_chunks,
        "document_count": len(doc_ids),
        "legacy_chunks": legacy,
        "total_chars": total_chars,
        "avg_chunk_chars": avg_len,
    }
