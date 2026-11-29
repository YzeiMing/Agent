import logging
import time

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.api.dependencies import get_current_user
from backend.app.core.config import settings
from backend.app.core.database import get_session
from backend.app.models.db_models import User
from backend.app.models.schemas import AskRequest, AskResponse, AskSource
from backend.app.services.embedding_service import embed_query
from backend.app.services.llm_service import extract_text, get_llm
from backend.app.services.ops_service import record_qa
from backend.app.services.prompt_service import (
    PROMPT_VERSION,
    build_messages,
    refusal_answer,
)
from backend.app.services.vector_store import query_documents_with_meta

logger = logging.getLogger(__name__)

router = APIRouter()

# 问题长度上限
MAX_QUESTION_CHARS = 2000


def _to_similarity(distance) -> float:
    """l2 距离换成 0~1 的相似度分数"""
    if distance is None:
        return 0.0
    return round(max(0.0, min(1.0, 1 - float(distance) / 2)), 4)


@router.post("/ask", response_model=AskResponse)
async def ask(
    req: AskRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    started = time.perf_counter()

    question = (req.question or "").strip()
    if not question:
        raise HTTPException(status_code=400, detail="问题不能为空")
    if len(question) > MAX_QUESTION_CHARS:
        raise HTTPException(
            status_code=400, detail=f"问题过长，请控制在 {MAX_QUESTION_CHARS} 字以内"
        )

    # 单次可以改召回条数，夹在 1~10 之间
    top_k = req.top_k or settings.RETRIEVAL_TOP_K
    top_k = max(1, min(int(top_k), 10))

    # 1) 检索（带元数据）
    query_embedding = embed_query(question)
    hits = query_documents_with_meta(current_user.tenant_id, query_embedding, n_results=top_k)

    # 2) 按距离过滤，阈值 <= 0 就不过滤
    threshold = settings.RETRIEVAL_DISTANCE_THRESHOLD
    kept = [
        h for h in hits
        if h.get("distance") is not None
        and (threshold <= 0 or float(h["distance"]) <= threshold)
    ]

    # 3) 没检索到就拒答，不调模型
    if not kept:
        answer = refusal_answer()
        latency_ms = int((time.perf_counter() - started) * 1000)
        qa_id = await record_qa(
            db, current_user, question, answer, [],
            refused=True, latency_ms=latency_ms, prompt_version=PROMPT_VERSION,
        )
        return AskResponse(
            answer=answer, qa_id=qa_id, refused=True, hit_count=0, sources=[],
            prompt_version=PROMPT_VERSION, latency_ms=latency_ms,
        )

    # 4) 调模型，ainvoke 不会阻塞事件循环
    messages, used_count = build_messages(kept, question)
    llm = get_llm()

    try:
        resp = await llm.ainvoke(messages)
        answer = extract_text(resp.content) or refusal_answer()
    except Exception as e:
        # 模型挂了也返回拒答，别让前端看到 500
        logger.exception(f"模型调用失败: {e}")
        answer = refusal_answer()
        latency_ms = int((time.perf_counter() - started) * 1000)
        qa_id = await record_qa(
            db, current_user, question, answer, [],
            refused=True, latency_ms=latency_ms, prompt_version=PROMPT_VERSION,
        )
        return AskResponse(
            answer=answer, qa_id=qa_id, refused=True, hit_count=0, sources=[],
            prompt_version=PROMPT_VERSION, latency_ms=latency_ms,
        )

    # 5) 组装来源，只取用到的条数，编号才对得上
    sources = []
    for hit in kept[:used_count]:
        meta = hit.get("metadata") or {}
        sources.append(AskSource(
            source=meta.get("source") or "未标注",
            page=meta.get("page"),
            section=meta.get("section") or None,
            chunk_index=meta.get("chunk_index"),
            distance=round(float(hit["distance"]), 4) if hit.get("distance") is not None else None,
            similarity=_to_similarity(hit.get("distance")),
            preview=(hit.get("text") or "")[:120],
        ))

    latency_ms = int((time.perf_counter() - started) * 1000)
    refused = answer == refusal_answer()

    qa_id = await record_qa(
        db, current_user, question, answer,
        [{"source": s.source, "page": s.page, "section": s.section,
          "similarity": s.similarity, "preview": s.preview} for s in sources],
        refused=refused,
        latency_ms=latency_ms,
        prompt_version=PROMPT_VERSION,
    )

    return AskResponse(
        answer=answer,
        qa_id=qa_id,
        refused=refused,
        hit_count=len(sources),
        sources=sources,
        prompt_version=PROMPT_VERSION,
        latency_ms=latency_ms,
    )
