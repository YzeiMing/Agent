from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from jose import jwt, JWTError
from sqlalchemy.ext.asyncio import AsyncSession
from backend.app.core.config import settings
from backend.app.core.database import get_session
from backend.app.services.auth import get_user_by_email
from backend.app.models.db_models import User
from backend.app.services.subscription import check_and_update_quota, UploadLimitExceeded

oauth2_schema = HTTPBearer()

async def get_current_user(
        credentials: HTTPAuthorizationCredentials = Depends(oauth2_schema),
        db: AsyncSession = Depends(get_session)
):
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="无法验证凭据",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        token = credentials.credentials
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        email: str = payload.get("sub")
        if email is None:
            raise credentials_exception
    except JWTError:
        raise credentials_exception

    user = await get_user_by_email(db, email=email)
    if user is None:
        raise credentials_exception
    return user

async def check_upload_limit(
        current_user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_session)
)-> User:
    try:
        await check_and_update_quota(current_user, db)
    except UploadLimitExceeded as e:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(e),
            headers={"X-Reset-Time": str(e.cycle_end)}
        )
    return current_user
