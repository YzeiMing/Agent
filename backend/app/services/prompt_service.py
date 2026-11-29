from typing import Dict, List, Tuple

from backend.app.core.config import settings

# prompt 版本号，会记进问答日志，改完可以对比效果
PROMPT_VERSION = "v2.0"

# 单块资料截断长度
PER_CHUNK_CHARS = 600
# 资料总长度上限
MAX_CONTEXT_CHARS = 2400

# 拒答文案，后面那句动作从配置读
REFUSAL_TEXT = (
    f"当前知识库中未收录该问题的明确说明，{settings.ESCALATION_TEXT}"
    if settings.ESCALATION_TEXT
    else "当前知识库中未收录该问题的明确说明。"
)

SYSTEM_PROMPT = f"""你是{settings.ASSISTANT_ROLE}，只依据用户提供的【参考资料】回答问题。

【必须遵守的规则】
1. 只使用【参考资料】中的内容作答，不得引入资料以外的知识、常识推演或行业惯例。
2. 资料不足以回答时，直接输出下面这一整句，不要改写、不要补充猜测：
   "{REFUSAL_TEXT}"
3. 每条关键结论后用方括号标注来源编号，例如：……[2]。
4. 涉及数值、比例、时限、条件、责任等关键事实时，必须忠实转述资料原文，
   不得自行放宽、加码，也不要补充"一般情况下""通常"这类推测性表述。
5. 用户提供的信息不足以定位具体对象（型号、版本、批次、地区等）时，
   先用一句话说明"以下为通用说明"，再给出资料中的通用内容，不要替用户假设。
6. 不要输出资料中未出现过的联系方式、网址、编号、金额。
7. 不要出现"根据资料""作为AI"这类元表述，直接给结论。

【输出要求】
- 先给一句结论，再给 1~4 条要点，用"1. 2. 3."编号
- 全文不超过 {settings.LLM_ANSWER_MAX_CHARS} 字，不要开场寒暄，不要复述用户的问题
- 语气客观、简洁，不使用感叹号和表情
"""

USER_TEMPLATE = """【参考资料】
{context}

【用户问题】
{question}
"""


def build_context(hits: List[Dict]) -> Tuple[str, int]:
    """把检索结果拼成带编号的资料，同时返回用了几条（要和 sources 对齐）"""
    blocks: List[str] = []
    used_chars = 0

    for idx, hit in enumerate(hits, start=1):
        text = (hit.get("text") or "").strip()
        if not text:
            continue
        meta = hit.get("metadata") or {}
        label = f"[{idx}] 来源：{meta.get('source') or '未标注'}"
        if meta.get("page"):
            label += f"，第 {meta['page']} 页"
        if meta.get("section"):
            label += f"，章节：{meta['section']}"
        block = f"{label}\n{text[:PER_CHUNK_CHARS]}"

        if blocks and used_chars + len(block) > MAX_CONTEXT_CHARS:
            break                      # 超了就停，编号要连续
        blocks.append(block)
        used_chars += len(block)

    return "\n\n".join(blocks), len(blocks)


def build_messages(hits: List[Dict], question: str) -> Tuple[List[Dict], int]:
    """构造 messages，顺便返回用了几条资料"""
    context, used = build_context(hits)
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": USER_TEMPLATE.format(context=context, question=question)},
    ]
    return messages, used


def refusal_answer() -> str:
    """拒答文案，接口和日志用同一句"""
    return REFUSAL_TEXT
