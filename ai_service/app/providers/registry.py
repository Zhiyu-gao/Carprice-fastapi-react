import logging
from collections.abc import Iterator

from app.config import DEFAULT_PROVIDER, FALLBACK_PROVIDER
from app.providers.deepseek_client import deepseek_chat, deepseek_chat_stream_messages
from app.providers.kimi_client import kimi_chat, kimi_chat_stream_messages
from app.providers.local_client import local_chat, local_chat_stream_messages
from app.providers.qwen_client import qwen_chat_messages, qwen_chat_stream_messages

logger = logging.getLogger(__name__)

ChatMessage = dict[str, str]
PROVIDER_NAMES = ("qwen", "kimi", "deepseek", "local")


def normalize_provider(raw: object) -> str:
    """兼容 Enum、AiProvider.xxx 和普通字符串，非法值回落到默认模型。"""
    if hasattr(raw, "value"):
        value = getattr(raw, "value")
        if isinstance(value, str):
            raw = value
    text = str(raw or "").strip().lower()
    if text.startswith("aiprovider."):
        text = text.split(".", 1)[1]
    if text in PROVIDER_NAMES:
        return text
    if DEFAULT_PROVIDER in PROVIDER_NAMES:
        return DEFAULT_PROVIDER
    return "deepseek"


def candidate_providers(primary: str) -> list[str]:
    primary = normalize_provider(primary)
    candidates = [primary]
    # FALLBACK_PROVIDER 支持逗号分隔的多级兜底，例如 "qwen,local"
    for fallback in (FALLBACK_PROVIDER or "").replace(" ", "").split(","):
        fallback = fallback.strip().lower()
        if fallback in PROVIDER_NAMES and fallback not in candidates:
            candidates.append(fallback)
    return candidates


def complete_chat(provider: str, messages: list[ChatMessage]) -> str:
    if provider == "qwen":
        return qwen_chat_messages(messages)
    if provider == "kimi":
        return kimi_chat(messages)
    if provider == "deepseek":
        return deepseek_chat(messages)
    if provider == "local":
        return local_chat(messages)
    raise ValueError(f"unsupported provider: {provider}")


def stream_chat(provider: str, messages: list[ChatMessage]) -> Iterator[str]:
    if provider == "qwen":
        yield from qwen_chat_stream_messages(messages)
        return
    if provider == "kimi":
        yield from kimi_chat_stream_messages(messages)
        return
    if provider == "deepseek":
        yield from deepseek_chat_stream_messages(messages)
        return
    if provider == "local":
        yield from local_chat_stream_messages(messages)
        return
    raise ValueError(f"unsupported provider: {provider}")


def complete_with_fallback(primary: str, messages: list[ChatMessage]) -> tuple[str, str]:
    """非流式调用：主模型失败时自动切到兜底模型，返回 (结果, 实际使用的模型)。"""
    last_exc: Exception | None = None
    for idx, provider in enumerate(candidate_providers(primary)):
        try:
            return complete_chat(provider, messages), provider
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
            if idx == 0:
                logger.warning("provider=%s 调用失败，准备尝试兜底模型: %s", provider, exc)
    if last_exc is not None:
        raise last_exc
    raise RuntimeError("没有可用的模型")