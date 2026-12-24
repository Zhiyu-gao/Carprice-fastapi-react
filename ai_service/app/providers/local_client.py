from collections.abc import Iterator
from typing import Any

from openai import OpenAI

from app.config import LOCAL_CONFIG, LOCAL_DISABLE_THINKING

ChatMessage = dict[str, str]

_client = OpenAI(
    base_url=LOCAL_CONFIG.base_url,
    api_key=LOCAL_CONFIG.api_key,
    timeout=120.0,
)


def _extra_body() -> dict[str, Any] | None:
    if not LOCAL_DISABLE_THINKING:
        return None
    # mlx_lm server 支持请求级 chat_template_kwargs，其他兼容服务会忽略未知字段
    return {"chat_template_kwargs": {"enable_thinking": False}, "reasoning_effort": "none"}


def _request_kwargs() -> dict[str, Any]:
    extra_body = _extra_body()
    if extra_body is None:
        return {}
    return {"extra_body": extra_body}


def local_chat(messages: list[ChatMessage]) -> str:
    completion = _client.chat.completions.create(
        model=LOCAL_CONFIG.model,
        messages=messages,
        temperature=0.7,
        **_request_kwargs(),
    )
    return completion.choices[0].message.content or ""


def local_chat_stream_messages(messages: list[ChatMessage]) -> Iterator[str]:
    stream = _client.chat.completions.create(
        model=LOCAL_CONFIG.model,
        messages=messages,
        temperature=0.7,
        stream=True,
        **_request_kwargs(),
    )
    for chunk in stream:
        if not chunk.choices:
            continue
        content = getattr(chunk.choices[0].delta, "content", None)
        if content:
            yield content