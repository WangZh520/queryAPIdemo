"""实体解析 / 消歧：百科词条 + 大模型 → 结构化实体 + 不确定项。"""
import json

from config import settings
from core.llm import client, templates


def resolve_entities(person: str, company: str, person_baike: dict | None,
                     company_baike: dict | None, industries: str = "") -> dict:
    """实体解析/消歧：百科词条 + 大模型 → 结构化实体 + 行业 + 不确定项。"""
    if not settings.llm.api_key:
        return _mock_resolve(person, company)

    prompt = templates.render(
        "entity_resolve.md",
        person=person,
        company=company,
        person_baike=json.dumps(person_baike, ensure_ascii=False),
        company_baike=json.dumps(company_baike, ensure_ascii=False),
        industries=industries or "（未提供行业词表，industry 固定输出「其他」）",
    )
    try:
        return client.create_llm_client().chat_json(prompt)
    except Exception:
        return _mock_resolve(person, company)


def _mock_resolve(person: str, company: str) -> dict:
    return {
        "person": {"input": person, "canonical": person, "type": "person", "confidence": "low", "note": "未配置 LLM，未做消歧"},
        "company": {"input": company, "canonical": company, "type": "company", "confidence": "low", "note": "未配置 LLM，未做消歧"},
        "relation": "",
        "industry": "其他",
        "uncertainties": [],
    }


def resolve_company_entity(company: str, company_baike: dict | None,
                           industries: str = "") -> dict:
    """查企业模式的企业实体消歧：百科词条 + 大模型 → canonical + 行业 + 不确定项。"""
    if not settings.llm.api_key:
        return _mock_resolve_company(company)

    prompt = templates.render(
        "entity_resolve_company.md",
        company=company,
        company_baike=json.dumps(company_baike, ensure_ascii=False),
        industries=industries or "（未提供行业词表，industry 固定输出「其他」）",
    )
    try:
        return client.create_llm_client().chat_json(prompt)
    except Exception:
        return _mock_resolve_company(company)


def _mock_resolve_company(company: str) -> dict:
    return {
        "company": {"input": company, "canonical": company, "type": "company", "confidence": "low", "note": "未配置 LLM，未做消歧"},
        "industry": "其他",
        "uncertainties": [],
    }
