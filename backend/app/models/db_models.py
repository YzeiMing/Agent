from sqlalchemy import Boolean, Column, Date, DateTime, Integer, String, Text
from sqlalchemy.sql import func

from backend.app.core.database import Base


class User(Base):
    """用户和订阅"""
    __tablename__ = "user"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String, unique=True, index=True, nullable=False)
    hashed_password = Column(String, nullable=False)
    tenant_id = Column(String, index=True, nullable=False)
    plan = Column(String, default="free")
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    subscription_start_date = Column(Date, nullable=True)
    documents_uploaded_this_cycle = Column(Integer, default=0)


class QaLog(Base):
    """每次问答一条记录，运营指标都从这张表算"""
    __tablename__ = "qa_log"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, index=True, nullable=True)
    tenant_id = Column(String, index=True, nullable=False)
    question = Column(Text, nullable=False)
    answer = Column(Text, nullable=False)
    # 用 Text 存 json 字符串，避开 asyncpg 的 JSON 编解码问题
    sources = Column(Text, nullable=True)
    hit_count = Column(Integer, default=0)
    is_refusal = Column(Boolean, default=False)
    prompt_version = Column(String, nullable=True)  # 记下当时的 prompt 版本
    latency_ms = Column(Integer, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)


class Feedback(Base):
    """用户对某次回答的评价，qa_id 关联问答记录"""
    __tablename__ = "feedback"

    id = Column(Integer, primary_key=True, index=True)
    qa_id = Column(Integer, index=True, nullable=True)
    user_id = Column(Integer, index=True, nullable=True)
    tenant_id = Column(String, index=True, nullable=False)
    rating = Column(Integer, nullable=False)        # 1=有帮助，-1=没帮助
    reason = Column(String, nullable=True)
    comment = Column(Text, nullable=True)
    question = Column(Text, nullable=True)
    answer = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)
