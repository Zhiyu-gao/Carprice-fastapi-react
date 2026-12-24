import logging
import re

from app.providers.registry import complete_with_fallback

logger = logging.getLogger(__name__)

PRONOUN_HINTS = (
    "这个",
    "这辆",
    "这台",
    "这车",
    "这款",
    "那辆",
    "那台",
    "那个",
    "那车",
    "它",
    "该车",
    "此车",
    "同款",
    "上面",
    "刚才",
    "前面",
)

FOLLOWUP_HINTS = ("多少钱", "价格", "值得", "哪个", "配置", "参数", "续航", "油耗")


def should_rewrite(question: str, history: list[dict[str, object]]) -> bool:
    """只有存在历史对话，且当前问题带指代词/明显是追问时才改写，避免每轮多花一次调用。"""
    if not history:
        return False
    q = (question or "").strip()
    if not q:
        return False
    if any(k in q for k in PRONOUN_HINTS):
        return True
    if len(q) <= 12 and any(k in q for k in FOLLOWUP_HINTS):
        return True
    return False


def _format_history(history: list[dict[str, object]], max_messages: int = 6, max_chars: int = 350) -> str:
    lines: list[str] = []
    for item in history[-max_messages:]:
        role = "用户" if item.get("role") == "user" else "助手"
        content = str(item.get("content") or "").replace("\n", " ").strip()
        if len(content) > max_chars:
            content = content[:max_chars] + "..."
        lines.append(f"{role}: {content}")
    return "\n".join(lines)


def _clean_rewritten(text: str) -> str:
    content = (text or "").strip()
    if not content:
        return ""
    # 只取第一行，去掉模型可能带出来的前缀和引号
    line = next((ln.strip() for ln in content.splitlines() if ln.strip()), "")
    for prefix in ("改写后的问题：", "改写后的问题:", "改写：", "改写:", "问题：", "问题:"):
        if line.startswith(prefix):
            line = line[len(prefix) :].strip()
    line = line.strip(" \"'“”‘’`")
    if not line or line.startswith(("无法", "抱歉", "对不起")):
        return ""
    return line[:200]


def resolve_question(
    question: str,
    history: list[dict[str, object]],
    provider: str,
) -> str:
    """把“这个车”“它的价格呢”这类依赖上下文的追问改写成独立问题。"""
    q = (question or "").strip()
    if not should_rewrite(q, history):
        return q

    history_text = _format_history(history)
    prompt = (
        "对话历史：\n"
        f"{history_text}\n\n"
        f"最新问题：{q}\n\n"
        "请把最新问题改写成一个不依赖上下文、意思完整的独立问题。\n"
        "要求：\n"
        "1. 只做指代消解和省略补全，把“这个车/它/这辆”等换成历史中的具体品牌、车型、年份或数字；\n"
        "2. 不要回答问题，不要添加历史里没有的信息；\n"
        "3. 如果最新问题本身已经完整，就原样返回；\n"
        "4. 只输出改写后的问题一句话，不要解释。"
    )
    messages = [
        {
            "role": "system",
            "content": "你是对话指代消解助手，只输出改写后的独立问题，不回答用户问题。",
        },
        {"role": "user", "content": prompt},
    ]

    try:
        rewritten, _used = complete_with_fallback(provider, messages)
    except Exception as exc:  # noqa: BLE001
        # 网络/API 问题不应该影响正常聊天，直接退回原问题
        logger.warning("query rewrite failed, fallback to original question: %s", exc)
        return q

    cleaned = _clean_rewritten(rewritten)
    if not cleaned or cleaned == q:
        return q
    if not re.search(r"[\u4e00-\u9fffA-Za-z0-9]", cleaned):
        return q
    return cleaned