"""账本共享工具：观点账本（stance）与大事记账本（events）共用的确定性小工具。

只放不涉及 LLM 语义判断的公共逻辑：材料裁剪、日期归一、镜像源合并、提取骨架、稳健 chat。
两边的「抽取 → 归一 → 合成」结构一致，语义清洗各自保留。
"""
import json
import re

from config import settings
from core.llm import client, templates

_DATE_RE = re.compile(r"^(\d{4})(?:[-/.年](\d{1,2}))?")


def slim_item(it: dict) -> dict:
    """只保留识别所需字段，正文截到上限，避免超长正文撑爆上下文。"""
    return {
        "title": (it.get("title") or "")[:200],
        "url": it.get("url") or "",
        "text": (it.get("text") or "")[:3000],
    }


def norm_date(d) -> tuple:
    """把日期归一为 (yyyy-mm, 原始串列表, 注记)；无法解析→(None, [原始] 或 [], None)。"""
    d = str(d or "").strip()
    if not d:
        return None, [], None
    m = _DATE_RE.match(d)
    if not m:
        return None, [d], None
    year = m.group(1)
    month = m.group(2)
    if month and 1 <= int(month) <= 12:
        return f"{year}-{int(month):02d}", [d], None
    return f"{year}-01", [d], "仅年份"


def cap_chrono(records: list, limit: int) -> list:
    """超长账本按时间截取：保留最早 1/4 + 最近 3/4，控制时间线章节生成规模。"""
    if len(records) <= limit:
        return records
    head = max(1, limit // 4)
    return records[:head] + records[-(limit - head):]


def add_source(bucket: dict, url: str, title: str) -> bool:
    """把出处并入 bucket["sources"]（url+title 对去重）；返回是否新增。"""
    url = (url or "").strip()
    title = (title or "").strip()
    if not url and not title:
        return False
    sources = bucket.setdefault("sources", [])
    if any(s.get("url") == url and s.get("title") == title for s in sources):
        return False
    sources.append({"url": url, "title": title})
    return True


def extract_records(prompt_name: str, key: str, check, *,
                    entity_type: str, items: list[dict]) -> list[dict]:
    """通用提取：slim → render → chat_json → 取 key 数组 → 过滤。

    check(v) 判定单条记录是否有效（如「有 claim 或 quote」）；任何异常返回 []。
    """
    if not settings.llm.api_key or not items:
        return []
    slim = [slim_item(it) for it in items]
    prompt = templates.render(
        prompt_name,
        entity_type=entity_type,
        items=json.dumps(slim, ensure_ascii=False, indent=2),
    )
    try:
        data = client.create_llm_client().chat_json(prompt)
    except Exception:
        return []
    recs = (data or {}).get(key) or []
    return [v for v in recs if isinstance(v, dict) and check(v)]


def chat_safe(prompt: str, **kwargs) -> str:
    """一次 LLM 调用；异常返回 ""（供时间线合成等可降级场景）。"""
    try:
        return (client.create_llm_client().chat(prompt, **kwargs) or "").strip()
    except Exception:
        return ""
