from datetime import date
from typing import List, Optional

from pydantic import BaseModel


class AskRequest(BaseModel):
    question: str
    # 可选：单次覆盖默认召回条数（1~10），方便做检索实验
    top_k: Optional[int] = None


class AskSource(BaseModel):
    """一条引用来源，前端可渲染成脚注"""
    source: str = "未标注"
    page: Optional[int] = None
    section: Optional[str] = None
    chunk_index: Optional[int] = None
    distance: Optional[float] = None
    similarity: Optional[float] = None
    preview: str = ""


class AskResponse(BaseModel):
    answer: str
    qa_id: Optional[int] = None
    refused: bool = False
    hit_count: int = 0
    sources: List[AskSource] = []
    prompt_version: Optional[str] = None
    latency_ms: Optional[int] = None


class UploadResponse(BaseModel):
    filename: str
    doc_id: Optional[str] = None
    message: str
    total_chunks: Optional[int] = None


class UserRegister(BaseModel):
    email: str
    password: str
    tenant_id: str


class Token(BaseModel):
    access_token: str
    token_type: str


class UserOut(BaseModel):
    id: int
    email: str
    tenant_id: str
    plan: str
    subscription_start_date: Optional[date] = None
    documents_uploaded_this_cycle: Optional[int] = None


class FeedbackRequest(BaseModel):
    qa_id: Optional[int] = None
    question: Optional[str] = None
    answer: Optional[str] = None
    rating: int                           # 1=有帮助，-1=没帮助
    reason: Optional[str] = None
    comment: Optional[str] = None


class FeedbackOut(BaseModel):
    feedback_id: int
    qa_id: Optional[int] = None
    rating: int
