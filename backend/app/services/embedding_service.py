from typing import List
from dashscope import TextEmbedding
from backend.app.core.config import settings
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

def embed_texts(texts: List[str])->List[List[float]]:
    all_embeddings = []
    for i in range(0, len(texts), 25):
        batch = texts[i:i + 25]
        resp = TextEmbedding.call(
            model=settings.EMBEDDING_MODEL_NAME,
            api_key=settings.DASHSCOPE_API_KEY,
            input=batch
        )
        if resp.status_code != 200:
            logger.error(f"Embedding失败: {resp.status_code} - {resp.message}")
            raise RuntimeError(f"Embedding请求失败: {resp.message}")
        all_embeddings.extend(item["embedding"] for item in resp.output["embeddings"])
    return all_embeddings



def embed_query(text: str)->List[float]:
    """单条查询向量化"""
    return embed_texts([text])[0]
