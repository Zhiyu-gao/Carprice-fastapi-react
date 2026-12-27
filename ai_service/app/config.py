import os
from dataclasses import dataclass


@dataclass(frozen=True)
class ProviderConfig:
    base_url: str
    api_key: str
    model: str


def _get_env(name: str, default: str | None = None) -> str:
    value = os.environ.get(name, default)
    if value is None:
        raise RuntimeError(f"环境变量 {name} 未配置")
    return value


KIMI_CONFIG = ProviderConfig(
    base_url=_get_env("KIMI_BASE_URL", "https://api.moonshot.cn/v1"),
    api_key=_get_env("KIMI_API_KEY", "dummy-kimi-key"),
    model=_get_env("KIMI_MODEL", "kimi-k2-turbo-preview"),
)

QWEN_CONFIG = ProviderConfig(
    base_url=_get_env("QWEN_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1"),
    api_key=_get_env("QWEN_API_KEY", "dummy-qwen-key"),
    model=_get_env("QWEN_MODEL", "qwen-plus"),
)

DEEPSEEK_CONFIG = ProviderConfig(
    base_url=_get_env("DEEPSEEK_BASE_URL", "https://api.deepseek.com/v1"),
    api_key=_get_env("DEEPSEEK_API_KEY", "dummy-deepseek-key"),
    model=_get_env("DEEPSEEK_MODEL", "deepseek-chat"),
)

# 本地 OpenAI 兼容服务（mlx_lm server / Ollama / vLLM / llama.cpp 均可）
LOCAL_CONFIG = ProviderConfig(
    base_url=_get_env("LOCAL_MODEL_BASE_URL", "http://127.0.0.1:8083/v1"),
    api_key=_get_env("LOCAL_MODEL_API_KEY", "local-no-key"),
    model=_get_env("LOCAL_MODEL_MODEL", "mlx-community/Qwen3.5-4B-MLX-4bit"),
)

# 主模型和兜底模型：主模型调用失败（Key 无效、余额不足、网络异常等）自动切到兜底
DEFAULT_PROVIDER = _get_env("DEFAULT_PROVIDER", "deepseek").strip().lower()
FALLBACK_PROVIDER = _get_env("FALLBACK_PROVIDER", "local").strip().lower()

# 本地 Qwen3.5 这类推理模型默认会先输出一大段思考内容，聊天场景默认关闭
LOCAL_DISABLE_THINKING = _get_env("LOCAL_MODEL_DISABLE_THINKING", "true").strip().lower() in {
    "1",
    "true",
    "yes",
    "on",
}

# Must match backend JWT settings.
SECRET_KEY = _get_env("SECRET_KEY")
if len(SECRET_KEY) < 32:
    raise RuntimeError("SECRET_KEY must be set to a random value of at least 32 characters")
ALGORITHM = _get_env("ALGORITHM", "HS256")
