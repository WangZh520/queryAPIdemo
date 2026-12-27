"""百度百科客户端：BaikeLemmaCardApi（免费、无需 key，返回词条卡片）。

用于实体解析/消歧：输入关键词 → 返回规范化词条标题（title）、一句话描述（desc）、
结构化字段（card）。单结果接口（返回最相关词条），多候选搜索被百度反爬限制，
故多候选选项由企查查 get_company_by_query 或 AI 判断补齐。
"""
import re

import httpx

from config import settings

_TAG_RE = re.compile(r"<[^>]+>")
_CITE_RE = re.compile(r"\d+\s*$")  # 去掉百度引用编号（如「…有限公司7」的尾随 7）


def _clean(text: str) -> str:
    return _CITE_RE.sub("", _TAG_RE.sub("", text)).strip()


def query(keyword: str) -> dict | None:
    """查询词条卡片。

    返回 ``{"title", "desc", "type", "fields": [{"name", "value"}]}``；无结果或出错返回 None。
    ``type`` 依据词条字段 key 前缀粗判：m172_ → person，m16_ → company，其余 unknown。
    """
    try:
        r = httpx.get(
            settings.baike.url,
            params={
                "scope": "103",
                "format": "json",
                "appid": settings.baike.appid,
                "bk_key": keyword,
                "bk_length": "600",
            },
            headers=settings.baike.headers,
            timeout=15,
        )
        r.raise_for_status()
        data = r.json()
    except Exception:
        return None

    if not data.get("title"):
        return None

    card = data.get("card", [])
    fields = []
    for item in card:
        name = _clean(item.get("name", ""))
        parts = [_clean(v) for v in item.get("value", [])]
        value = " / ".join(p for p in parts if p)
        if name and value:
            fields.append({"name": name, "value": value[:150]})

    first_key = card[0].get("key", "") if card else ""
    if first_key.startswith("m172"):
        etype = "person"
    elif first_key.startswith("m16"):
        etype = "company"
    else:
        etype = "unknown"

    return {
        "title": _clean(data["title"]),
        "desc": _clean(data.get("desc", "")),
        "type": etype,
        "fields": fields,
    }
