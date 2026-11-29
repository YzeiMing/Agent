from functools import lru_cache

from langchain_openai import ChatOpenAI

from backend.app.core.config import settings


@lru_cache(maxsize=1)
def get_llm() -> ChatOpenAI:
    """
    全局唯一的 LLM 客户端（懒加载 + 进程内缓存）。
    这几个参数都是调优过的：
    - temperature：抽取式问答要确定性，0.15 保留自然措辞但不发散
    - max_tokens：限制输出长度，知识库答复不需要长篇
    - timeout / max_retries：上游偶发超时，重试 2 次比直接报错体验好
    """
    return ChatOpenAI(
        model=settings.LLM_MODEL_NAME,
        temperature=settings.LLM_TEMPERATURE,
        max_tokens=settings.LLM_MAX_TOKENS,
        timeout=60,
        max_retries=2,
        api_key=settings.DEEPSEEK_API_KEY,
        base_url=settings.DEEPSEEK_BASE_URL,
    )


def extract_text(content) -> str:
    """
    统一从模型返回里取纯文本。
    ChatOpenAI 的 content 偶尔是 list（多模态分片），直接 str() 会得到 "[...]"，
    所以这里做一次结构归一，保证永远不会把 JSON 塞给用户。
    """
    if content is None:
        return ""
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict) and item.get("type") == "text":
                parts.append(item.get("text", ""))
        return "\n".join(parts).strip()
    return str(content).strip()
