import uuid
import logging
from datetime import datetime, timezone
from io import BytesIO
from typing import List, Tuple

import pdfplumber
from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, UploadFile

from backend.app.api.dependencies import check_upload_limit
from backend.app.core.config import settings
from backend.app.models.db_models import User
from backend.app.models.schemas import UploadResponse
from backend.app.services.embedding_service import embed_texts
from backend.app.services.vector_store import add_documents
from backend.app.utils.text_utils import chunk_document

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

router = APIRouter()


def extract_pages(file_content: bytes) -> List[Tuple[int, str]]:
    """
    逐页提取文本，页码一起返回，后面引用要用。
    """
    pages: List[Tuple[int, str]] = []
    with pdfplumber.open(BytesIO(file_content)) as pdf:
        for page_no, page in enumerate(pdf.pages, start=1):
            try:
                text = page.extract_text() or ""
            except Exception as e:
                # 单页失败不影响整篇
                logger.warning(f"第{page_no}页解析失败: {e}")
                text = ""
            pages.append((page_no, text))
    return pages


def process_pdf_and_store(file_content: bytes, filename: str, tenant_id: str, doc_id: str):
    """
    后台任务：解析 PDF -> 分块 -> 向量化 -> 入库
    """
    try:
        pages = extract_pages(file_content)
        if not any(t.strip() for _, t in pages):
            logger.warning(f"文件 {filename} 未提取到任何文本（可能是扫描件/纯图片页）")
            return

        # 按 页 -> 章节 -> 块 切
        items = chunk_document(
            pages,
            chunk_size=settings.CHUNK_SIZE,
            overlap=settings.CHUNK_OVERLAP,
            by_heading=settings.CHUNK_BY_HEADING,
        )
        if not items:
            logger.warning(f"文件 {filename} 分块结果为空")
            return

        logger.info(f"文件 {filename} 共 {len(pages)} 页，切出 {len(items)} 块，开始向量化")

        texts = [it["text"] for it in items]
        embeddings = embed_texts(texts)      # 内部已按 25 条/批处理

        uploaded_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        # id = doc_id + 块序号
        ids = [f"{doc_id}:{idx:04d}" for idx in range(len(items))]

        metadatas = []
        for idx, it in enumerate(items):
            metadatas.append({
                "doc_id": doc_id,
                "source": filename,
                "page": int(it["page"]),
                "chunk_index": idx,
                "section": it.get("section") or "",
                "char_len": len(it["text"]),
                "uploaded_at": uploaded_at,   # chroma 只收字符串，日期转 iso
                "tenant_id": tenant_id,
            })

        add_documents(tenant_id, embeddings, texts, ids, metadatas=metadatas)
        logger.info(f"租户 {tenant_id} 文件 {filename}({doc_id}) 入库完成，共 {len(items)} 块")

    except Exception as e:
        logger.exception(f"处理文件 {filename} 失败: {e}")


@router.post("/upload", response_model=UploadResponse)
async def upload_file(
    file: UploadFile = File(...),
    background_tasks: BackgroundTasks = None,
    current_user: User = Depends(check_upload_limit),
):
    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="只支持 PDF 文件")

    try:
        content = await file.read()
        doc_id = uuid.uuid4().hex[:12]      # 每次上传给个新 id，同名文件不会串
        background_tasks.add_task(
            process_pdf_and_store, content, file.filename, current_user.tenant_id, doc_id
        )
        logger.info(
            f"用户 {current_user.email}(租户 {current_user.tenant_id}) 收到文件 {file.filename}，"
            f"doc_id={doc_id}，周期内已上传 {current_user.documents_uploaded_this_cycle} 个"
        )
        return UploadResponse(
            filename=file.filename,
            doc_id=doc_id,                 # 返回给前端，后面查分块、删文档都用它
            message="文件已接收，正在后台处理中（可用 doc_id 查询处理结果）",
        )
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"文件读取失败：{e}")