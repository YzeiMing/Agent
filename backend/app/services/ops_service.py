import asyncio
import json
import logging
import os
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.config import settings
from backend.app.models.db_models import Feedback, QaLog, User
from backend.app.services import vector_store

logger = logging.getLogger(__name__)

# 场景规则默认不启用，避免和业务绑死
_SCENE_CACHE: Optional[Dict[str, tuple]] = None


def load_scene_rules() -> Dict[str, tuple]:
    """读 SCENE_RULES_FILE 指向的 json，读不到就返回空，不影响启动"""
    path = getattr(settings, "SCENE_RULES_FILE", "") or ""
    if not path or not os.path.exists(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        rules: Dict[str, tuple] = {}
        for scene, keywords in raw.items():
            if isinstance(keywords, list) and keywords:
                rules[str(scene)] = tuple(str(k) for k in keywords)
        return rules
    except Exception:
        logger.exception("读取场景规则失败，已降级为按文档统计覆盖度")
        return {}


def get_scene_rules() -> Dict[str, tuple]:
    """懒加载 + 进程内缓存，避免每个请求都读一次文件"""
    global _SCENE_CACHE
    if _SCENE_CACHE is None:
        _SCENE_CACHE = load_scene_rules()
    return _SCENE_CACHE


def classify_scene(question: str) -> Optional[str]:
    """按关键词归场景，没配规则时返回 None"""
    rules = get_scene_rules()
    if not rules:
        return None
    q = (question or "").lower()
    for scene, keywords in rules.items():
        if any(k.lower() in q for k in keywords):
            return scene
    return "其他"


def _json_dumps(data) -> str:
    return json.dumps(data, ensure_ascii=False)


def _json_loads(raw: Optional[str]) -> List[Dict]:
    """容错解析：脏数据、空值、非列表，一律返回 []，不让统计接口 500"""
    if not raw:
        return []
    try:
        value = json.loads(raw)
        return value if isinstance(value, list) else []
    except (TypeError, ValueError):
        return []


def _ratio(numerator: int, denominator: int) -> float:
    return round(numerator / denominator, 4) if denominator else 0.0


async def record_qa(
    db: AsyncSession,
    user: User,
    question: str,
    answer: str,
    sources: List[Dict],
    refused: bool,
    latency_ms: int,
    prompt_version: str,
) -> Optional[int]:
    """写一条问答日志，失败也不影响 /ask 返回"""
    try:
        log = QaLog(
            user_id=user.id,
            tenant_id=user.tenant_id,
            question=question[:2000],
            answer=answer[:8000],
            sources=_json_dumps(sources),
            hit_count=len(sources),
            is_refusal=refused,
            prompt_version=prompt_version,
            latency_ms=latency_ms,
        )
        db.add(log)
        await db.commit()
        await db.refresh(log)
        return log.id
    except Exception:
        logger.exception("写入问答日志失败（不影响本次回答）")
        await db.rollback()
        return None


async def save_feedback(db: AsyncSession, user: User, req) -> Feedback:
    """同一个 qa_id 再评一次就覆盖，避免好评率重复计数"""
    existing = None
    if req.qa_id:
        result = await db.execute(
            select(Feedback).where(
                Feedback.qa_id == req.qa_id, Feedback.tenant_id == user.tenant_id
            )
        )
        existing = result.scalars().first()

    question, answer = req.question, req.answer
    if req.qa_id and question is None:
        qa = await db.execute(select(QaLog).where(QaLog.id == req.qa_id))
        qa_row = qa.scalars().first()
        if qa_row:
            question, answer = qa_row.question, qa_row.answer

    if existing:
        existing.rating = req.rating
        existing.reason = req.reason
        existing.comment = req.comment
        existing.question = question or existing.question
        existing.answer = answer or existing.answer
        fb = existing
    else:
        fb = Feedback(
            qa_id=req.qa_id,
            user_id=user.id,
            tenant_id=user.tenant_id,
            rating=req.rating,
            reason=req.reason,
            comment=req.comment,
            question=question,
            answer=answer,
        )
        db.add(fb)

    await db.commit()
    await db.refresh(fb)
    return fb


async def build_ops_stats(db: AsyncSession, tenant_id: str, days: int = 7) -> Dict:
    """运营统计，数据量小，直接拉内存算"""
    since = datetime.now(timezone.utc) - timedelta(days=days)
    qa_rows = (
        await db.execute(
            select(QaLog).where(QaLog.tenant_id == tenant_id, QaLog.created_at >= since)
        )
    ).scalars().all()
    fb_rows = (
        await db.execute(
            select(Feedback).where(Feedback.tenant_id == tenant_id, Feedback.created_at >= since)
        )
    ).scalars().all()

    total = len(qa_rows)
    thumbs_up = sum(1 for f in fb_rows if f.rating == 1)
    thumbs_down = sum(1 for f in fb_rows if f.rating == -1)
    refusals = sum(1 for q in qa_rows if q.is_refusal)
    latencies = [q.latency_ms for q in qa_rows if q.latency_ms]

    versions: Dict[str, int] = {}
    questions: Dict[str, int] = {}
    for q in qa_rows:
        questions[q.question] = questions.get(q.question, 0) + 1
        versions[q.prompt_version or "unknown"] = versions.get(q.prompt_version or "unknown", 0) + 1

    # --- 覆盖度 ---
    rules = get_scene_rules()
    if rules:
        scenes: Dict[str, int] = {}
        for q in qa_rows:
            label = classify_scene(q.question) or "其他"
            scenes[label] = scenes.get(label, 0) + 1
        covered = len([s for s in rules if scenes.get(s, 0) > 0])
        coverage = {
            "mode": "scene",
            "covered": covered,
            "total": len(rules),
            "rate": _ratio(covered, len(rules)),
            "distribution": scenes,
        }
    else:
        # 没配场景规则就按文档算；chroma 是同步调用，放到线程池
        docs = await asyncio.to_thread(vector_store.list_documents, tenant_id)
        known_sources = {d["source"] for d in docs if d.get("doc_id") != "legacy"}
        cited = set()
        for q in qa_rows:
            for src in _json_loads(q.sources):
                if src.get("source"):
                    cited.add(src["source"])
        hit = len(known_sources & cited)
        coverage = {
            "mode": "document",
            "covered": hit,
            "total": len(known_sources),
            "rate": _ratio(hit, len(known_sources)),
            "distribution": {},
        }

    return {
        "domain": settings.DOMAIN_NAME,
        "window_days": days,
        "total_questions": total,
        "feedback_count": len(fb_rows),
        "feedback_rate": _ratio(len(fb_rows), total),
        "thumbs_up": thumbs_up,
        "thumbs_down": thumbs_down,
        "positive_rate": _ratio(thumbs_up, thumbs_up + thumbs_down),
        "refusal_count": refusals,
        "refusal_rate": _ratio(refusals, total),
        "avg_latency_ms": round(sum(latencies) / len(latencies)) if latencies else 0,
        "coverage": coverage,
        "prompt_versions": versions,
        "top_questions": [
            {"question": k, "count": v}
            for k, v in sorted(questions.items(), key=lambda x: x[1], reverse=True)[:5]
        ],
    }


async def list_badcases(
    db: AsyncSession, tenant_id: str, days: int = 30, limit: int = 20
) -> List[Dict]:
    """点踩的问答列表，带着当时的引用来源"""
    since = datetime.now(timezone.utc) - timedelta(days=days)
    rows = (
        await db.execute(
            select(Feedback)
            .where(
                Feedback.tenant_id == tenant_id,
                Feedback.rating == -1,
                Feedback.created_at >= since,
            )
            .order_by(Feedback.created_at.desc())
            .limit(limit)
        )
    ).scalars().all()

    qa_ids = [r.qa_id for r in rows if r.qa_id]
    qa_map = {}
    if qa_ids:
        qa_rows = (await db.execute(select(QaLog).where(QaLog.id.in_(qa_ids)))).scalars().all()
        qa_map = {q.id: q for q in qa_rows}

    result = []
    for r in rows:
        qa = qa_map.get(r.qa_id)
        result.append({
            "feedback_id": r.id,
            "qa_id": r.qa_id,
            "question": r.question,
            "answer": r.answer,
            "reason": r.reason,
            "comment": r.comment,
            "scene": classify_scene(r.question or ""),
            "sources": _json_loads(qa.sources if qa else None),
            "created_at": r.created_at.isoformat() if r.created_at else None,
        })
    return result
