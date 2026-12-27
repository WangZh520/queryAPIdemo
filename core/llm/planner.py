"""搜索规划：让 AI 规划搜索关键词（正常版 / 深度版 / 迭代扩词）。"""
import json

from config import settings
from core.llm import client, templates


def plan_searches(entity: str, entity_type: str = "person") -> list[str]:
    """让 AI 规划一组搜索关键词，覆盖实体生平的各个维度。

    entity_type: "person"（人物生平简历）| "company"（企业全貌）。
    """
    if not settings.llm.api_key:
        return _mock_plan_searches(entity, entity_type)

    prompt = templates.render("plan_search.md", entity=entity, entity_type=entity_type)
    try:
        data = client.create_llm_client().chat_json(prompt)
        queries = data.get("queries") or data.get("search_queries") or []
        queries = [q for q in queries if isinstance(q, str) and q.strip()]
        return queries[:6] or _mock_plan_searches(entity, entity_type)
    except Exception:
        return _mock_plan_searches(entity, entity_type)


def _mock_plan_searches(entity: str, entity_type: str) -> list[str]:
    if entity_type == "company":
        return [f"{entity} 公司简介", f"{entity} 发展历程", f"{entity} 荣誉资质", f"{entity} 产品业务",
                f"{entity} 战略 方向", f"{entity} 社会责任 ESG"]
    return [f"{entity} 生平", f"{entity} 人物经历", f"{entity} 获奖", f"{entity} 任职",
            f"{entity} 演讲", f"{entity} 主要事迹", f"{entity} 观点 立场", f"{entity} 当前 工作方向"]


def plan_search_deep(entity: str, entity_type: str = "person") -> list[dict]:
    """深度版搜索规划：AI 输出分轮计划 [{dimension, queries:[…]}]，覆盖更多维度。"""
    if not settings.llm.api_key:
        return _mock_plan_search_deep(entity, entity_type)

    prompt = templates.render("plan_search_deep.md", entity=entity, entity_type=entity_type)
    try:
        data = client.create_llm_client().chat_json(prompt)
        rounds = [r for r in (data.get("rounds") or [])
                  if isinstance(r, dict) and r.get("queries")]
        return rounds if rounds else _mock_plan_search_deep(entity, entity_type)
    except Exception:
        return _mock_plan_search_deep(entity, entity_type)


def _mock_plan_search_deep(entity: str, entity_type: str) -> list[dict]:
    if entity_type == "company":
        dims = [
            ("公司简介", [f"{entity} 公司简介"]),
            ("发展历程", [f"{entity} 发展历程", f"{entity} 成立 历史"]),
            ("荣誉资质", [f"{entity} 荣誉 资质"]),
            ("产品业务", [f"{entity} 产品 业务"]),
            ("战略方向与立场", [f"{entity} 战略 方向", f"{entity} 行业 观点", f"{entity} 社会责任 ESG"]),
        ]
    else:
        dims = [
            ("生平履历", [f"{entity} 生平 履历"]),
            ("获奖荣誉", [f"{entity} 获奖 荣誉"]),
            ("任职职务", [f"{entity} 任职 职务"]),
            ("演讲活动", [f"{entity} 演讲 活动"]),
            ("主要事迹", [f"{entity} 事迹 经历"]),
            ("观点与立场", [f"{entity} 政治 观点", f"{entity} 经济 观点", f"{entity} 社会 观点"]),
            ("当前工作方向", [f"{entity} 当前 工作 方向"]),
            ("人物评价", [f"{entity} 评价 影响力"]),
        ]
    return [{"dimension": d, "queries": qs} for d, qs in dims]


def _remaining_text(remaining_seconds: float | None) -> str:
    """把剩余时长预算转成给 AI 看的一句话（用于控制扩词数量与深度）。"""
    if remaining_seconds is None:
        return "不限（未设置时长上限）"
    if remaining_seconds <= 0:
        return "即将用完（请收口，最多补 1 个最必要的词）"
    m = remaining_seconds / 60
    if m < 1:
        return f"约 {int(remaining_seconds)} 秒（请收口，只补最必要的词）"
    if m < 60:
        return f"约 {m:.0f} 分钟（可适度补充，不必铺开）"
    return f"约 {m / 60:.1f} 小时（可充分挖掘）"


def plan_next_round(entity: str, entity_type: str = "person", recent: list | None = None,
                    used: list | None = None, remaining_seconds: float | None = None) -> list[dict]:
    """深度版迭代扩词：AI 读上一轮结果 + 已搜关键词 + 剩余时长，生成下一轮新关键词。"""
    if not settings.llm.api_key or not recent:
        return []

    recent_json = json.dumps(
        [{"title": (r.get("title") or "")[:150], "url": r.get("url") or "",
          "snippet": (r.get("snippet") or "")[:200]} for r in recent[:30]],
        ensure_ascii=False,
        indent=2,
    )
    prompt = templates.render(
        "plan_next_round.md",
        entity=entity,
        entity_type=entity_type,
        recent=recent_json,
        used=json.dumps(sorted(used or []), ensure_ascii=False),
        remaining=_remaining_text(remaining_seconds),
    )
    try:
        data = client.create_llm_client().chat_json(prompt)
        queries = [q for q in (data.get("queries") or []) if isinstance(q, str) and q.strip()]
        return [{"dimension": "补充", "queries": queries[:10]}] if queries else []
    except Exception:
        return []


def supervise(stats: dict) -> dict:
    """「管理 AI」：读一轮抓取统计，输出放慢 / 避域名 / 收手等指令；失败返回空 dict。"""
    if not settings.llm.api_key:
        return {}
    prompt = templates.render("supervise.md", stats=json.dumps(stats, ensure_ascii=False, indent=2))
    try:
        data = client.create_llm_client().chat_json(prompt)
        return {
            "slowdown": float(data.get("slowdown") or 0),
            "avoid_domains": [d for d in (data.get("avoid_domains") or []) if isinstance(d, str)],
            "stop": bool(data.get("stop")),
        }
    except Exception:
        return {}


def plan_more(entity: str, entity_type: str = "person", used: list | None = None,
              remaining_seconds: float | None = None) -> list[dict]:
    """扩词耗尽时的兜底扩词：让 AI 避开已搜关键词 + 据剩余时长，再挖未覆盖的子话题。"""
    if not settings.llm.api_key:
        return []
    prompt = templates.render(
        "plan_more.md",
        entity=entity,
        entity_type=entity_type,
        used=json.dumps(sorted(used or []), ensure_ascii=False),
        remaining=_remaining_text(remaining_seconds),
    )
    try:
        data = client.create_llm_client().chat_json(prompt)
        rounds = [r for r in (data.get("rounds") or [])
                  if isinstance(r, dict) and r.get("queries")]
        return rounds if rounds else []
    except Exception:
        return []
