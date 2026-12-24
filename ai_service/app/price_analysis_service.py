from app.prompts.price_analysis import SYSTEM_PROMPT, build_price_analysis_user_prompt
from app.providers.registry import complete_with_fallback, normalize_provider
from app.schemas import AiProvider, VehicleFeatures


def analyze_price_with_ai(
    provider: AiProvider,
    features: VehicleFeatures,
    predicted_price: float,
) -> tuple[str, str]:
    """返回 (Markdown 分析文本, 实际使用的模型名)。主模型失败会自动切兜底模型。"""
    primary = normalize_provider(provider)

    user_prompt = build_price_analysis_user_prompt(
        features={
            "brand": features.brand,
            "age_years": features.age_years,
            "engine": features.engine,
            "gearbox": features.gearbox,
            "transfer_cnt": features.transfer_cnt,
            "price_new": features.price_new,
        },
        predicted_price=predicted_price,
    )

    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_prompt},
    ]
    analysis, used_provider = complete_with_fallback(primary, messages)
    return analysis.strip(), used_provider