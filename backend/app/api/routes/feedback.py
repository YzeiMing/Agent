from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.api.dependencies import get_current_user
from backend.app.core.database import get_session
from backend.app.models.db_models import User
from backend.app.models.schemas import FeedbackOut, FeedbackRequest
from backend.app.services import ops_service

router = APIRouter(tags=["运营反馈"])


@router.post("/feedback", response_model=FeedbackOut)
async def create_feedback(
    req: FeedbackRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    """对一次回答点赞/点踩。rating 只能是 1 或 -1"""
    if req.rating not in (1, -1):
        raise HTTPException(status_code=400, detail="rating 只能是 1（有帮助）或 -1（没帮助）")
    fb = await ops_service.save_feedback(db, current_user, req)
    return FeedbackOut(feedback_id=fb.id, qa_id=fb.qa_id, rating=fb.rating)


@router.get("/ops/stats")
async def ops_stats(
    days: int = Query(7, ge=1, le=90),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    """
    运营周报数据源：问答量、反馈覆盖率、好评率、拒答率、覆盖度、延迟、提示词版本分布。
    覆盖度会自动在 scene（配了场景规则）和 document（没配）两种模式间切换。
    """
    return await ops_service.build_ops_stats(db, current_user.tenant_id, days=days)


@router.get("/ops/badcases")
async def ops_badcases(
    days: int = Query(30, ge=1, le=180),
    limit: int = Query(20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_session),
):
    """点踩清单 = badcase 池，带当时的引用来源，可复现"""
    rows = await ops_service.list_badcases(db, current_user.tenant_id, days=days, limit=limit)
    return {"count": len(rows), "badcases": rows}
