import re
from typing import Dict, List, Tuple

# 连续的空格/制表符/全角空格压成一个空格（PDF 抽出来经常有大量空白）
_WS_RE = re.compile(r"[ \t\u3000]+")
# 三个以上连续空行压成两个（保留段落感，去掉页面噪声）
_MULTI_NL_RE = re.compile(r"\n{3,}")

# 章节标题识别：必须"行首编号 + 分隔符"，并且整行较短、不以句号结尾
_HEADING_RE = re.compile(
    r"^\s*(第[一二三四五六七八九十百千]+[章节篇部]"      # 第一章 / 第三节 / 第五篇
    r"|[一二三四五六七八九十]+[、.]"                    # 一、 / 二.
    r"|\d+(?:\.\d+){0,3}[、.．]?"                      # 1. / 1.1. / 2.3.4
    r"|(?:附录|附件)[A-Z一二三四五六七八九十]?"          # 附录A
    r"|Chapter\s+\d+)"
)

# 优先在这些字符之后断开（越靠前优先级越高）
_SEPARATORS = ("\n\n", "\n", "。", "！", "？", "；", ".", "!", "?", ";")

# 标题行的长度上限，超过这个长度基本是正文而不是标题
_MAX_HEADING_LEN = 40
# 章节名写进元数据时的截断长度（避免元数据过长）
_MAX_SECTION_LEN = 80


def normalize_text(text: str) -> str:
    """把 PDF 抽出来的脏文本规整一下，减少无意义空白对向量化的干扰"""
    if not text:
        return ""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _WS_RE.sub(" ", text)
    text = _MULTI_NL_RE.sub("\n\n", text)
    return text.strip()


def _looks_like_heading(line: str) -> bool:
    """判断一行是不是章节标题，三重条件降低误判"""
    s = line.strip()
    if not s or len(s) > _MAX_HEADING_LEN:
        return False
    # 以句读结尾的，几乎都是正文
    if s.endswith(("。", "；", "，", ",", ".", "；")):
        return False
    return bool(_HEADING_RE.match(s))


def split_sections(text: str) -> List[Tuple[str, str]]:
    """
    把一页文本按标题行切成分段，返回 [(标题, 正文)]。
    没有识别到任何标题时，返回 [("", 整页文本)]，保证调用方永远拿到非空列表。
    """
    sections: List[Tuple[str, str]] = []
    current_title = ""
    buffer: List[str] = []

    for line in text.split("\n"):
        if _looks_like_heading(line):
            body = "\n".join(buffer).strip()
            if body:
                sections.append((current_title, body))
            current_title = line.strip()[:_MAX_SECTION_LEN]
            buffer = []
        else:
            buffer.append(line)

    body = "\n".join(buffer).strip()
    if body:
        sections.append((current_title, body))

    return sections or [("", text)]


def _find_cut(text: str, start: int, limit: int) -> int:
    """
    在 [start, start+limit] 里找一个"体面"的断点：
    先看后 40% 区间内有没有段落/换行/句号，找到就在标点后断；找不到才硬切。
    这样能保证 90% 以上的块以完整句子结尾。
    """
    hard_end = min(start + limit, len(text))
    if hard_end >= len(text):
        return len(text)

    soft_floor = start + int(limit * 0.6)   # 太靠前断会浪费块容量，所以只在后 40% 找
    for sep in _SEPARATORS:
        idx = text.rfind(sep, soft_floor, hard_end)
        if idx != -1:
            return idx + len(sep)           # 断点包含标点本身
    return hard_end


def chunk_text(text: str, chunk_size: int = 500, overlap: int = 50) -> List[str]:
    """
    把一段文本切成若干块，相邻块有 overlap 个字符的重叠。
    """
    if chunk_size <= 0:
        raise ValueError(f"chunk_size 必须为正数，当前={chunk_size}")
    if overlap < 0:
        raise ValueError(f"overlap 不能为负数，当前={overlap}")
    if overlap >= chunk_size:
        # overlap 不能大于等于 chunk_size，不然 start 不动会死循环
        raise ValueError(f"overlap({overlap}) 必须小于 chunk_size({chunk_size})")

    text = normalize_text(text)
    if not text:
        return []

    chunks: List[str] = []
    start = 0
    total = len(text)

    while start < total:
        end = _find_cut(text, start, chunk_size)
        piece = text[start:end].strip()
        if piece:
            chunks.append(piece)
        if end >= total:
            break
        # 兜底，保证 start 一定会往前走
        start = max(end - overlap, start + 1)

    return chunks


def chunk_document(
    pages: List[Tuple[int, str]],
    chunk_size: int = 500,
    overlap: int = 50,
    by_heading: bool = True,
) -> List[Dict]:
    """
    结构化沉淀：把"页列表"变成"带来源的块列表"。

    入参 pages: [(页码, 该页文本)]，页码从 1 开始
    出参: [{"text": 块内容, "page": 页码, "section": 所属章节标题}]

    层级是 页 -> 章节 -> 块，页用来溯源，章节避免跨节拼块。
    """
    result: List[Dict] = []
    for page_no, page_text in pages:
        page_text = normalize_text(page_text)
        if not page_text:
            continue                    # 空页（扫描件/纯图片页）直接跳过

        sections = split_sections(page_text) if by_heading else [("", page_text)]
        for title, body in sections:
            for piece in chunk_text(body, chunk_size=chunk_size, overlap=overlap):
                result.append({
                    "text": piece,
                    "page": page_no,
                    "section": title,   # 没有标题时是空串，写元数据时不能是 None
                })
    return result
