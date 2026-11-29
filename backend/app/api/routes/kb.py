from fastapi import APIRouter, Depends, HTTPException, Query

from backend.app.models.db_models import User
from backend.app.api.dependencies import get_current_user
from backend.app.services import vector_store

router = APIRouter(prefix="/kb", tags=["知识库管理"])


@router.get("/documents")
async def api_list_documents(current_user: User = Depends(get_current_user)):
    """列出当前租户的全部文档：块数、页码覆盖、上传时间"""
    return {
        "tenant_id": current_user.tenant_id,
        "documents": vector_store.list_documents(current_user.tenant_id),
    }


@router.get("/documents/{doc_id}/chunks")
async def api_document_chunks(
    doc_id: str,
    limit: int = Query(100, ge=1, le=500),
    current_user: User = Depends(get_current_user),
):
    """分块预览：调 chunk_size 之后，靠它判断切得好不好（有没有碎句、有没有跨章节）"""
    rows = vector_store.get_document_chunks(current_user.tenant_id, doc_id, limit=limit)
    if not rows:
        raise HTTPException(status_code=404, detail="未找到该文档或该文档没有元数据")
    return {"doc_id": doc_id, "count": len(rows), "chunks": rows}


@router.delete("/documents/{doc_id}")
async def api_delete_document(doc_id: str, current_user: User = Depends(get_current_user)):
    """整篇删除：知识库要能下线过期条款，不然会一直答错"""
    deleted = vector_store.delete_document(current_user.tenant_id, doc_id)
    if deleted == 0:
        raise HTTPException(status_code=404, detail="未找到该文档")
    return {"doc_id": doc_id, "deleted_chunks": deleted}


@router.get("/stats")
async def api_stats(current_user: User = Depends(get_current_user)):
    """知识库体检：总块数、文档数、平均块长。运营周报里第一张表就是它"""
    return vector_store.collection_stats(current_user.tenant_id)
