"""实体解析：拆分输入 → 百科查询 → AI 消歧。

产物是「确定的实体锚点 + 不确定项」，供界面逐项向用户确认。
**此阶段只调用百度百科 + AI，不调用企查查**（数据源费用高，须待用户确认后再查），
企业候选选项由 AI 从百科数据给出，缺省时由界面让用户手动输入。
"""
import re

from core import baike, industry, llm

_SPLIT_RE = re.compile(r"[\s,，、;；]+")


def split_input(text: str) -> tuple[str, str] | None:
    """把「人名 企业名」拆成 (人名, 企业名)。

    默认按「人名在前、企业在后」拆（企业名通常是最后一个词）；若百科类型判断
    发现顺序反了，由 resolve() 内部交换。
    """
    parts = [p for p in _SPLIT_RE.split(text.strip()) if p]
    if len(parts) < 2:
        return None
    return "".join(parts[:-1]), parts[-1]


def resolve(text: str) -> dict:
    """完整实体解析流程。

    返回：
    {
        "person_input", "company_input",          # 拆分结果
        "person_baike", "company_baike",          # 百科词条（None 表示未查到）
        "result",                                  # AI 解析结果（含 uncertainties）
    }
    """
    pair = split_input(text)
    if not pair:
        return {"error": "请按「人名 企业名」格式输入，如：马化腾 腾讯"}
    person, company = pair

    person_baike = baike.query(person)
    company_baike = baike.query(company)

    # 顺序自纠：若「企业段」查到的是人物词条、「人名段」是企业词条，则交换
    if person_baike and company_baike:
        if person_baike.get("type") == "company" and company_baike.get("type") == "person":
            person, company = company, person
            person_baike, company_baike = company_baike, person_baike

    result = llm.resolve_entities(person, company, person_baike, company_baike,
                                  industries=industry.vocab_text())

    return {
        "person_input": person,
        "company_input": company,
        "person_baike": person_baike,
        "company_baike": company_baike,
        "result": result,
    }


def resolve_company_keyword(keyword: str) -> dict:
    """查企业模式：百科查企业 → AI 消歧 canonical。不调用企查查。

    返回 ``{"company_input", "company_baike", "result": {"company", "uncertainties"}}``。
    """
    company_baike = baike.query(keyword)
    result = llm.resolve_company_entity(keyword, company_baike, industries=industry.vocab_text())
    return {
        "company_input": keyword,
        "company_baike": company_baike,
        "result": result,
    }
