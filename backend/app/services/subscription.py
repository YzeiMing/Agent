from datetime import date, timedelta
from backend.app.models.db_models import User
from sqlalchemy.ext.asyncio import AsyncSession


FREE_PLAN_UPLOAD_LIMIT = 5
BILLING_CYCLE_DAYS = 30

def get_current_cycle_start(user: User) -> date:
    if user.subscription_start_date is None:
        return date.today()

    today = date.today()
    start = user.subscription_start_date
    delta = (today - start).days
    cycles_passed = delta // BILLING_CYCLE_DAYS
    current_start = start +timedelta(days=cycles_passed * BILLING_CYCLE_DAYS)
    return current_start

def should_reset_cycle(user: User) -> bool:
    if user.subscription_start_date is None:
        return False
    current_start = get_current_cycle_start(user)
    last_known_start = user.subscription_start_date
    return current_start > last_known_start

async def check_and_update_quota(user: User, db: AsyncSession):
    if user.plan == "pro":
        return
    current_cycle_start = get_current_cycle_start(user)

    if user.subscription_start_date is None or user.subscription_start_date > current_cycle_start:
        user.subscription_start_date = current_cycle_start
        user.documents_uploaded_this_cycle = 0
        await db.commit()
        await db.refresh(user)

    if user.documents_uploaded_this_cycle >= FREE_PLAN_UPLOAD_LIMIT:
        raise UploadLimitExceeded(FREE_PLAN_UPLOAD_LIMIT, current_cycle_start, BILLING_CYCLE_DAYS)

    user.documents_uploaded_this_cycle += 1
    await db.commit()
    await db.refresh(user)

class UploadLimitExceeded(Exception):
    def __init__(self, limit, cycle_start, cycle_days):
        self.limit = limit
        self.cycle_start = cycle_start
        self.cycle_end = cycle_start + timedelta(days=cycle_days)
        super().__init__(f"已达本月上传上限({limit}个文档),下次重置时间:{self.cycle_end}")
