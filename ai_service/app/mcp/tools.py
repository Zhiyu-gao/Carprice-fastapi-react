import os
import re
from typing import Any
from urllib.parse import quote

import httpx

BACKEND_API_BASE = os.getenv("BACKEND_API_BASE_URL", "http://127.0.0.1:8000")
TIMEOUT_SECONDS = 10
MAX_QUERY_SIZE = 200
SUGGESTION_SIZE = 200

COMMON_BRANDS = [
    "特斯拉",
    "比亚迪",
    "大众",
    "丰田",
    "本田",
    "宝马",
    "奔驰",
    "奥迪",
    "理想",
    "蔚来",
    "小鹏",
    "问界",
    "极氪",
    "福特",
    "日产",
]


def _get(url: str, token: str | None = None) -> Any:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    with httpx.Client(timeout=TIMEOUT_SECONDS, headers=headers) as client:
        resp = client.get(url)
        resp.raise_for_status()
        return resp.json()


def _friendly_error(exc: Exception) -> str:
    if isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code
        if code in (401, 403):
            return "车辆数据库鉴权失败"
        return f"车辆数据库接口返回 HTTP {code}"
    return "车辆数据库暂时不可用"


def _crawl_cars_url(keyword: str | None = None, page_size: int = MAX_QUERY_SIZE) -> str:
    url = f"{BACKEND_API_BASE}/crawl-cars?page=1&page_size={page_size}"
    if keyword:
        url += f"&keyword={quote(keyword)}"
    return url


def _available_brand_hint(token: str | None = None) -> str:
    try:
        data = _get(_crawl_cars_url(page_size=SUGGESTION_SIZE), token=token)
    except httpx.HTTPError:
        return ""

    items = data.get("items") or []
    counts: dict[str, int] = {}
    for car in items:
        title = str(car.get("title") or "").strip()
        if not title:
            continue
        brand = title.split(" ", 1)[0].strip()
        if brand:
            counts[brand] = counts.get(brand, 0) + 1

    if not counts:
        return ""

    examples = sorted(counts.items(), key=lambda item: item[1], reverse=True)[:10]
    example_text = "、".join(f"{brand}({count})" for brand, count in examples)
    total = data.get("total")
    total_text = f"当前 crawl_cars 表约有 {total} 条记录。" if total is not None else ""
    return f"{total_text} 可尝试查询这些品牌/车系：{example_text}。"


def tool_latest_tasks(token: str | None = None) -> str:
    try:
        data = _get(f"{BACKEND_API_BASE}/crawl-tasks", token=token)
    except httpx.HTTPError as exc:
        return f"获取任务失败: {_friendly_error(exc)}"

    if not data:
        return "暂无爬虫任务。"

    lines = [
        f"- {task.get('name')} | {task.get('status')} | {task.get('updated_at')}"
        for task in data[:5]
    ]
    return "最近任务：\n" + "\n".join(lines)


def tool_find_cars(keyword: str, token: str | None = None) -> str:
    api_keyword = _api_query_keyword(keyword)
    try:
        data = _get(_crawl_cars_url(api_keyword), token=token)
    except httpx.HTTPError as exc:
        return f"查询车辆失败: {_friendly_error(exc)}"

    items = data.get("items") or []
    matches = [car for car in items if _title_matches(str(car.get("title") or ""), keyword)]
    if not matches:
        hint = _available_brand_hint(token)
        return f"未找到包含 '{keyword}' 的车辆。" + (f"\n{hint}" if hint else "")

    lines = [
        f"- {car.get('car_id') or car.get('source_car_id')}: {car.get('title')}"
        for car in matches[:80]
    ]
    return f"数据库匹配车辆（关键词: {keyword}）：\n" + "\n".join(lines)


def _parse_price_wan(info: dict[str, Any]) -> float | None:
    raw = info.get("当前售价")
    if raw is None:
        return None
    if isinstance(raw, (int, float)):
        return float(raw)
    text = str(raw).strip()
    match = re.search(r"(\d+(?:\.\d+)?)", text)
    if not match:
        return None
    return float(match.group(1))


def _extract_year(title: str, info: dict[str, Any]) -> str:
    match = re.search(r"((?:19|20)\d{2})\s*年?", title or "")
    if match:
        return match.group(1)
    reg = info.get("上牌时间") or info.get("年份") or info.get("年款")
    match = re.search(r"((?:19|20)\d{2})", str(reg or ""))
    return match.group(1) if match else "未知年款"


def _extract_keyword(question: str) -> str:
    q = (question or "").strip()
    if not q:
        return ""

    generic_tokens = [
        "数据库中",
        "数据库",
        "二手车",
        "这个车",
        "这辆车",
        "这台车",
        "这款车",
        "这车",
        "那个车",
        "那辆车",
        "同款车",
        "价格",
        "售价",
        "报价",
        "均价",
        "多少钱",
        "多少",
        "现在",
        "目前",
        "大概",
        "大约",
        "左右",
        "查询下",
        "查询",
        "查一下",
        "查下",
        "查",
        "搜索",
        "找一下",
        "找",
        "请问",
        "帮我",
        "一下",
        "可以",
        "能",
        "是",
        "的",
        "呢",
        "吗",
        "？",
        "?",
        "，",
        ",",
        "各个年份",
        "每个年份",
        "各年份",
        "年份",
        "年款",
        "各款",
        "每款",
        "车型",
        "品牌",
        "分别",
        "都有",
        "所有",
        "全部",
        "清单",
        "列表",
    ]

    def strip_generic(text: str) -> str:
        cleaned = text
        for token in generic_tokens:
            cleaned = cleaned.replace(token, " ")
        return re.sub(r"\s+", " ", cleaned).strip()

    for brand in COMMON_BRANDS:
        if brand in q:
            tail = q.replace(brand, " ", 1)
            tail = strip_generic(tail)
            return f"{brand} {tail}".strip()

    cleaned = strip_generic(q)
    if not cleaned:
        return ""
    return cleaned


def _api_query_keyword(keyword: str) -> str:
    """接口关键词尽量用宽泛的词（品牌优先），车型等细节在本地过滤。"""
    for brand in COMMON_BRANDS:
        if brand in keyword:
            return brand
    parts = keyword.split()
    first = parts[0] if parts else ""
    # “汉EV”这类中英混排词，用开头中文部分去接口做宽泛召回
    cjk = re.match(r"[\u4e00-\u9fff]+", first)
    if cjk:
        return cjk.group(0)[:2]
    return first


def _normalize_for_match(text: str) -> str:
    return re.sub(r"\s+", "", (text or "").lower())


def _title_matches(title: str, keyword: str) -> bool:
    title_norm = _normalize_for_match(title)
    tokens = [t for t in keyword.split() if t.strip()]
    if not tokens:
        return False
    return all(_normalize_for_match(t) in title_norm for t in tokens)


def _year_sort_key(year: str) -> int:
    return int(year) if year.isdigit() else 0


def _format_priced_car(car: dict[str, Any], price_wan: float) -> tuple[str, str, str, float]:
    info = car.get("info") if isinstance(car.get("info"), dict) else {}
    cid = str(car.get("car_id") or car.get("source_car_id") or "")
    title = str(car.get("title") or "")
    year = _extract_year(title, info)
    return year, cid, title, price_wan


def tool_car_price_summary(keyword: str, token: str | None = None) -> str:
    api_keyword = _api_query_keyword(keyword)
    try:
        data = _get(_crawl_cars_url(api_keyword), token=token)
    except httpx.HTTPError as exc:
        return f"查询车辆价格失败: {_friendly_error(exc)}"

    items = data.get("items") or []
    matches = [car for car in items if _title_matches(str(car.get("title") or ""), keyword)]
    if not matches:
        hint = _available_brand_hint(token)
        return f"未找到包含 '{keyword}' 的车辆。" + (f"\n{hint}" if hint else "")

    priced: list[tuple[str, str, str, float]] = []
    for car in matches:
        info = car.get("info") if isinstance(car.get("info"), dict) else {}
        price_wan = _parse_price_wan(info)
        if price_wan is None:
            continue
        priced.append(_format_priced_car(car, price_wan))

    if not priced:
        return f"找到 {len(matches)} 条 '{keyword}' 车辆，但没有可解析的“当前售价”字段。"

    prices = [p[3] for p in priced]
    avg_price = sum(prices) / len(prices)
    min_price = min(prices)
    max_price = max(prices)

    by_year: dict[str, list[tuple[str, str, str, float]]] = {}
    for row in priced:
        by_year.setdefault(row[0], []).append(row)

    lines: list[str] = []
    for year in sorted(by_year, key=_year_sort_key, reverse=True):
        label = f"{year}款" if year.isdigit() else year
        lines.append(f"{label}：")
        for _, cid, title, price in by_year[year]:
            lines.append(f"- {cid}：{title} | {price:.2f}万")

    shown_note = ""
    if len(priced) > 80:
        shown_note = "（记录较多，仅列出前 80 条）"

    return (
        f"已查询数据库，关键词“{keyword}”共匹配 {len(matches)} 条，"
        f"其中 {len(priced)} 条有价格。{shown_note}\n"
        f"价格统计（单位：万元）：均价 {avg_price:.2f}，最低 {min_price:.2f}，最高 {max_price:.2f}。\n"
        "全部匹配车辆（按年款分组）：\n" + "\n".join(lines[:400])
    )


def tool_all_cars_overview(token: str | None = None) -> str:
    try:
        data = _get(_crawl_cars_url(page_size=MAX_QUERY_SIZE), token=token)
    except httpx.HTTPError as exc:
        return f"查询车辆价格失败: {_friendly_error(exc)}"

    items = data.get("items") or []
    if not items:
        return "数据库暂时没有车辆记录。"

    groups: dict[str, list[tuple[str, str, str, float | None]]] = {}
    for car in items:
        title = str(car.get("title") or "").strip()
        if not title:
            continue
        brand = title.split(" ", 1)[0].strip() or "其他"
        info = car.get("info") if isinstance(car.get("info"), dict) else {}
        cid = str(car.get("car_id") or car.get("source_car_id") or "")
        price = _parse_price_wan(info)
        year = _extract_year(title, info)
        groups.setdefault(brand, []).append((year, cid, title, price))

    lines = [f"数据库共有 {len(items)} 辆车，覆盖 {len(groups)} 个品牌："]
    for brand, rows in groups.items():
        lines.append(f"{brand}（{len(rows)} 辆）：")
        for year, cid, title, price in sorted(rows, key=lambda r: _year_sort_key(r[0]), reverse=True):
            label = f"{year}款" if year.isdigit() else year
            price_text = f"{price:.2f}万" if price is not None else "暂无价格"
            lines.append(f"- {label} | {title} | {price_text}")
    return "\n".join(lines)


def tool_car_detail(source_id: str, token: str | None = None) -> str:
    try:
        data = _get(f"{BACKEND_API_BASE}/crawl-cars/{source_id}", token=token)
    except httpx.HTTPError as exc:
        return f"获取车辆详情失败: {_friendly_error(exc)}"

    title = data.get("title") or ""
    info = data.get("info") or {}
    key_info: list[str] = []
    for key in ["上牌时间", "表显里程", "当前售价", "新车指导价", "比新车省"]:
        if key in info:
            key_info.append(f"{key}:{info[key]}")
    detail = ", ".join(key_info) if key_info else "暂无详细信息"
    return f"车辆 {source_id}：{title}。{detail}"


def run_mcp_tools(question: str, token: str | None = None) -> str:
    q = (question or "").strip()
    if not q:
        return ""

    if "爬虫任务" in q or "任务" in q:
        return tool_latest_tasks(token)

    match = re.search(r"\b\d{6,}\b", q)
    if match:
        return tool_car_detail(match.group(0), token)

    overview_words = ["有哪些品牌", "哪些品牌", "所有品牌", "每个品牌", "各品牌", "全部车型", "所有车型", "都有什么车", "都有哪些车"]
    if any(k in q for k in overview_words) and not any(b in q for b in COMMON_BRANDS):
        return tool_all_cars_overview(token)

    if any(k in q for k in ["价格", "均价", "多少钱", "售价", "报价"]):
        keyword = _extract_keyword(q)
        if keyword:
            return tool_car_price_summary(keyword, token=token)
        return tool_all_cars_overview(token)

    if any(k in q for k in ["查", "搜索", "找", "查询"]):
        keyword = _extract_keyword(q)
        if keyword:
            return tool_find_cars(keyword, token=token)

    return ""
