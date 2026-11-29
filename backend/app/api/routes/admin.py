from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from backend.app.core.database import get_session
from backend.app.models.db_models import User
from backend.app.api.dependencies import get_current_user

router = APIRouter(prefix="/admin", tags=["admin"])

@router.post("/upgrade")
async def upgrade_to_pro(
        current_user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_session),
):
    current_user.plan = "pro"
    await db.commit()
    return {"message": f"{current_user.email}已升级为 Pro 用户"}
