import os

from dotenv import load_dotenv

load_dotenv()


def _env_int(key: str, default: int) -> int:
    """取整数环境变量；缺失或格式非法时回退默认值，避免启动即崩"""
    raw = os.getenv(key)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw.strip())
    except ValueError:
        return default


def _env_float(key: str, default: float) -> float:
    """取浮点环境变量；同上"""
    raw = os.getenv(key)
    if raw is None or not raw.strip():
        return default
    try:
        return float(raw.strip())
    except ValueError:
        return default


def _env_bool(key: str, default: bool) -> bool:
    """取布尔环境变量；支持 1/true/yes/on"""
    raw = os.getenv(key)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


class Settings:
    # ---------- 模型 ----------
    LLM_MODEL_NAME: str = os.getenv("LLM_MODEL_NAME")
    DEEPSEEK_API_KEY: str = os.getenv("DEEPSEEK_API_KEY", "")
    DEEPSEEK_BASE_URL: str = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com")

    # ---------- 嵌入 ----------
    EMBEDDING_MODEL_NAME: str = os.getenv("EMBEDDING_MODEL_NAME")
    DASHSCOPE_API_KEY: str = os.getenv("DASHSCOPE_API_KEY", "")

    # ---------- 关系库 ----------
    DATABASE_URL: str = os.getenv("DATABASE_URL")

    # ---------- JWT ----------
    SECRET_KEY: str = os.getenv("SECRET_KEY")
    ALGORITHM: str = os.getenv("ALGORITHM")
    ACCESS_TOKEN_EXPIRE_MINUTES: int = _env_int("ACCESS_TOKEN_EXPIRE_MINUTES", 30)

    # ---------- 分块 ----------
    # 每块字数。太短信息不够，太长会稀释检索
    CHUNK_SIZE: int = _env_int("CHUNK_SIZE", 500)
    # 块之间重叠多少，不能大于等于 CHUNK_SIZE
    CHUNK_OVERLAP: int = _env_int("CHUNK_OVERLAP", 50)
    # 先按章节标题切段，文档没有标题层级就关掉
    CHUNK_BY_HEADING: bool = _env_bool("CHUNK_BY_HEADING", True)

    # ---------- 生成 ----------
    # 问答不需要发散，压低声点，不然同一个问题每次答得都不一样
    LLM_TEMPERATURE: float = _env_float("LLM_TEMPERATURE", 0.15)
    # 输出 token 上限
    LLM_MAX_TOKENS: int = _env_int("LLM_MAX_TOKENS", 800)
    # 提示词里要求的字数上限
    LLM_ANSWER_MAX_CHARS: int = _env_int("LLM_ANSWER_MAX_CHARS", 300)

    # ---------- 检索 ----------
    # 召回几条。3 容易漏，5 太吵，取 4
    RETRIEVAL_TOP_K: int = _env_int("RETRIEVAL_TOP_K", 4)
    # 距离阈值，超过就当库里没有，直接拒答。<=0 表示不启用
    RETRIEVAL_DISTANCE_THRESHOLD: float = _env_float("RETRIEVAL_DISTANCE_THRESHOLD", 1.1)

    # ---------- 助手身份 ----------
    # 写进 system prompt 的第一句
    ASSISTANT_ROLE: str = os.getenv("ASSISTANT_ROLE", "企业知识库问答助手")
    # 只用来展示和打日志
    DOMAIN_NAME: str = os.getenv("DOMAIN_NAME", "通用知识库")
    # 拒答时附带的建议，留空就不带
    ESCALATION_TEXT: str = os.getenv("ESCALATION_TEXT", "建议联系相关同事进一步确认。")
    # 场景规则 json 的路径，留空就不用场景分类
    SCENE_RULES_FILE: str = os.getenv("SCENE_RULES_FILE", "")


settings = Settings()
