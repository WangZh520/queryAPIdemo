"""LLM 门面：对外 re-export，保持 `from core import llm; llm.xxx()` 不变。"""
from core.llm.client import read_image
from core.llm.integrator import integrate, integrate_deep, verify
from core.llm.planner import plan_more, plan_next_round, plan_search_deep, plan_searches, supervise
from core.llm.resolver import resolve_company_entity, resolve_entities

__all__ = [
    "plan_searches",
    "plan_search_deep",
    "plan_next_round",
    "plan_more",
    "supervise",
    "integrate",
    "integrate_deep",
    "verify",
    "resolve_entities",
    "resolve_company_entity",
    "read_image",
]
