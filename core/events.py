"""大事记（事件时间线）：把抓到的公开正文增量提取成「带日期的事实事件」，再合成为时间线。

与观点账本（`core/stance.py`）平行的第二条账本：
- ``extract`` 对每条抓到正文的材料跑一次事件识别，只收**有明确日期、可溯源**的公开事实事件；
  观点/评价/推测/传闻不收（观点由 stance 处理）。
- ``clean`` 做代码层确定性归一（日期 yyyy-mm、精确去重、镜像源合并），不做 LLM 去重（省钱）。
- ``timeline`` 一次 LLM 调用合成「## 大事记」章节（按时间段分节、逐条带出处）。

识别失败只是暂时跳过（正文仍在材料里，checkpoint 续跑时不会丢），不影响主流程。
"""
import json
import re

from config import settings
from core import ledger
from core.llm import templates

_YEAR_RE = re.compile(r"\s*(\d{4})")


def extract(items: list[dict], entity_type: str = "person") -> list[dict]:
    """对材料逐条识别带日期的事实事件；无 api_key / 材料为空返回 []。"""
    return ledger.extract_records(
        "events_extract.md", "events",
        lambda v: bool(v.get("event") or v.get("detail")),
        entity_type=entity_type, items=items,
    )


def clean(events: list[dict]) -> list[dict]:
    """确定性归一 + 精确去重（event|date|url），镜像源同文合并出处，按时间升序。"""
    buckets: dict[tuple, dict] = {}
    order: list[tuple] = []
    for e in events:
        event = str(e.get("event") or e.get("detail") or "").strip()
        if not event:
            continue
        url = str(e.get("source_url") or "").strip()
        date, _, note = ledger.norm_date(e.get("date"))
        key = (event[:300], date or "", url)
        if key not in buckets:
            buckets[key] = {
                "date": date,
                "date_note": note,
                "event": event[:300],
                "detail": str(e.get("detail") or "").strip()[:1000],
                "sources": [],
            }
            order.append(key)
        ledger.add_source(buckets[key], e.get("source_url"), e.get("source_title"))
    out = [buckets[k] for k in order]
    out.sort(key=lambda x: x.get("date") or "9999-99")
    return out


def timeline(events: list[dict], entity_type: str = "person", entity_name: str = "") -> str:
    """把事件账本合成为「## 大事记」章节 Markdown；无 api_key / 无事件返回 ""。"""
    if not settings.llm.api_key or not events:
        return ""
    cleaned = clean(events)
    if not cleaned:
        return ""
    # 长跑账本可能数百条：限长后再合成，避免章节输出撑爆 reduce 的输出预算
    picked = ledger.cap_chrono(cleaned, 200)
    prompt = templates.render(
        "events_timeline.md",
        entity_type=entity_type,
        entity_name=entity_name,
        events=json.dumps(picked, ensure_ascii=False, indent=2),
    )
    return ledger.chat_safe(prompt)


def years(events: list[dict]) -> set[int]:
    """事件覆盖年份集合（缺口补挖用）；无法解析日期的记录忽略。"""
    ys: set[int] = set()
    for e in events:
        m = _YEAR_RE.match(str(e.get("date") or ""))
        if m:
            ys.add(int(m.group(1)))
    return ys
