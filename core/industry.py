"""行业专业检索：行业识别 + 行业库（官网/论文库定向 + 通用关键词）生成检索方向。

- 行业识别：查人/查企业消歧时由 LLM 顺带输出（见 `prompts/entity_resolve*.md`）；
  无消歧入口（如 `run_deep.py`）用 `detect_industry` 独立识别（百科 + LLM）。
- 行业库：项目根 `industry_sources.json`，每行业配 hint + 人物/企业两套检索模板，
  `{name}` 填充实体名；模板内可带 `site:官网/论文库` 定向。
- 生成的检索方向与普通关键词走同一检索/抓取/合规管线：robots.txt、垃圾页过滤、
  域名失败退避、全局限速全部生效；论文库付费墙拿不到全文只保留标题/摘要，绝不绕过。
"""
import json
from pathlib import Path

from config import settings
from core import baike
from core.llm import client, templates

FALLBACK = "其他"
AUTHORITY_KEY = "通用权威"  # 保留键：不参与行业识别，始终并入定向检索
_registry: dict | None = None
_fixed_domains: set[str] | None = None

# 常见行业别称 → 行业库键（LLM 偶尔输出同义词，代码层兜底归一）
_ALIASES = {
    "医疗": "医疗健康", "医院": "医疗健康", "卫生": "医疗健康", "健康": "医疗健康",
    "医药": "医药生物", "制药": "医药生物", "生物医药": "医药生物", "生物科技": "医药生物",
    "器械": "医疗器械", "医疗设备": "医疗器械",
    "教育": "教育", "培训": "教育", "高校": "教育",
    "银行": "金融", "保险": "金融", "证券": "金融", "基金": "金融", "期货": "金融",
    "信托": "金融", "支付": "金融", "金融科技": "金融",
    "律师": "法律司法", "法务": "法律司法", "司法": "法律司法", "法学": "法律司法",
    "会计": "财税审计", "审计": "财税审计", "财务": "财税审计", "税务": "财税审计",
    "专利": "知识产权", "商标": "知识产权", "版权": "知识产权",
    "互联网": "科技互联网", "科技": "科技互联网", "计算机": "科技互联网",
    "AI": "人工智能", "大模型": "人工智能", "机器学习": "人工智能", "智能": "人工智能",
    "芯片": "半导体电子", "集成电路": "半导体电子", "半导体": "半导体电子", "电子": "半导体电子",
    "通信": "通信", "电信": "通信",
    "软件": "软件服务", "IT": "软件服务", "信息服务": "软件服务",
    "制造": "制造业工业", "工业": "制造业工业", "机械": "制造业工业", "装备": "制造业工业",
    "汽车": "汽车", "整车": "汽车", "零部件": "汽车",
    "新能源车": "新能源汽车", "电动车": "新能源汽车", "动力电池": "新能源汽车",
    "能源": "能源环保", "环保": "能源环保", "光伏": "能源环保", "风电": "能源环保",
    "储能": "能源环保", "氢能": "能源环保", "电力": "电力", "电网": "电力",
    "化工": "石油化工", "石化": "石油化工", "石油": "石油化工", "天然气": "石油化工",
    "新材料": "化工新材料", "材料": "化工新材料",
    "钢铁": "钢铁有色", "冶金": "钢铁有色", "有色": "钢铁有色", "金属": "钢铁有色",
    "建筑": "建筑房地产", "房地产": "建筑房地产", "地产": "建筑房地产", "施工": "建筑房地产",
    "建材": "建材家居", "家居": "建材家居", "家具": "建材家居",
    "农业": "农业食品", "种植": "农业食品",
    "种业": "种业养殖", "养殖": "种业养殖", "育种": "种业养殖", "渔业": "种业养殖",
    "食品": "食品饮料", "饮料": "食品饮料", "酒": "食品饮料", "茶": "食品饮料", "烟草": "食品饮料",
    "物流": "交通物流", "快递": "交通物流", "运输": "交通物流", "供应链": "交通物流",
    "港口": "航运港口", "航运": "航运港口", "海运": "航运港口", "海事": "航运港口",
    "传媒": "文化传媒", "媒体": "文化传媒", "出版": "文化传媒", "新闻": "文化传媒",
    "影视": "影视娱乐", "电影": "影视娱乐", "娱乐": "影视娱乐",
    "游戏": "游戏电竞", "电竞": "游戏电竞",
    "体育": "体育", "运动": "体育",
    "旅游": "旅游酒店", "酒店": "旅游酒店", "民宿": "旅游酒店",
    "零售": "零售电商", "电商": "零售电商", "商贸": "零售电商",
    "餐饮": "餐饮", "饭店": "餐饮",
    "广告": "广告营销", "营销": "广告营销", "公关": "广告营销",
    "人力资源": "人力资源", "招聘": "人力资源", "劳务": "人力资源",
    "政府": "政府公共", "政务": "政府公共", "公共": "政府公共",
    "公益": "社会组织公益", "慈善": "社会组织公益", "社会组织": "社会组织公益",
    "水利": "水利气象", "水务": "水利气象", "气象": "水利气象",
    "应急": "应急安全", "消防": "应急安全", "安全": "应急安全",
    "海洋": "海洋海事",
    "航天": "航空航天船舶", "航空": "航空航天船舶", "船舶": "航空航天船舶",
    "家政": "生活服务", "养老": "生活服务", "美容": "生活服务", "宠物": "生活服务",
}


def load_registry() -> dict:
    """读取行业库（缓存）；文件缺失/损坏返回空 dict（功能静默关闭）。"""
    global _registry
    if _registry is not None:
        return _registry
    try:
        _registry = json.loads(Path(settings.paths.industry_sources).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        _registry = {}
    return _registry


def fixed_domains() -> set[str]:
    """行业库中登记的权威域名集合（官方/行业组织/学术/通用权威）。

    这些是「固定域名」：抓取时可按域名独立限速、不同域名可并行；
    动态第三方域名仍走全局单通道。结果缓存，JSON 改动需重启进程生效。
    """
    global _fixed_domains
    if _fixed_domains is None:
        out: set[str] = set()
        for entry in load_registry().values():
            if not isinstance(entry, dict):
                continue
            for d in entry.get("domains") or []:
                name = d.get("domain") if isinstance(d, dict) else d
                if isinstance(name, str) and name.strip():
                    out.add(name.strip().lower())
        _fixed_domains = out
    return _fixed_domains


def is_fixed_host(host: str) -> bool:
    """host 是否属于行业库固定域名（含子域）。"""
    h = (host or "").strip().lower().split(":")[0]
    return bool(h) and any(h == d or h.endswith("." + d) for d in fixed_domains())


def vocab_text() -> str:
    """行业词表文本（供识别 prompt）：每行「- 行业（释义）」；排除保留键「通用权威」。"""
    reg = load_registry()
    lines = [f"- {k}（{v.get('hint', '')}）" if isinstance(v, dict) and v.get("hint") else f"- {k}"
             for k, v in reg.items() if k != AUTHORITY_KEY]
    return "\n".join(lines) or f"- {FALLBACK}"


def normalize(raw: str) -> str:
    """把 LLM 返回的行业名归一为行业库键：精确 → 子串（双向）→ 别名 →「其他」。"""
    s = (raw or "").strip()
    reg = load_registry()
    if s in reg and s != AUTHORITY_KEY:
        return s
    for k in reg:
        if k not in (FALLBACK, AUTHORITY_KEY) and s and k in s:
            return k
    for k in reg:
        if k not in (FALLBACK, AUTHORITY_KEY) and s and s in k:
            return k
    if s in _ALIASES:
        return _ALIASES[s]
    for k in sorted(_ALIASES, key=len, reverse=True):
        if k and k in s:
            return _ALIASES[k]
    return FALLBACK


def detect_industry(name: str, entity_type: str = "person") -> str:
    """独立识别行业（供 run_deep 等无消歧结果的入口）：百科 + LLM；失败返回「其他」。"""
    if not settings.llm.api_key or not name:
        return FALLBACK
    try:
        b = baike.query(name)
        prompt = templates.render(
            "detect_industry.md",
            entity=name,
            entity_type=entity_type,
            baike=json.dumps(b, ensure_ascii=False) if b else "（无百科数据）",
            industries=vocab_text(),
        )
        data = client.create_llm_client().chat_json(prompt)
        return normalize((data or {}).get("industry"))
    except Exception:  # noqa: BLE001 —— 识别失败不影响主流程，退回通用模板
        return FALLBACK


def _templates(industry: str, entity_type: str) -> list[str]:
    reg = load_registry()
    entry = reg.get(industry) or reg.get(FALLBACK) or {}
    tpl = entry.get("person" if entity_type == "person" else "company") or []
    return [t for t in tpl if isinstance(t, str) and t.strip()]


def _fill(tpls: list[str], entity: str) -> list[str]:
    """填充 {name} 并去重（保序）。"""
    out: list[str] = []
    seen: set[str] = set()
    for t in tpls:
        q = t.replace("{name}", entity).strip()
        if q and q not in seen:
            seen.add(q)
            out.append(q)
    return out


def queries(entity: str, industry: str, entity_type: str = "person") -> list[str]:
    """生成定向检索关键词（行业 + 通用权威库，扁平，正常版用）。"""
    if not entity:
        return []
    ind = normalize(industry)
    tpls = _templates(ind, entity_type) + _templates(AUTHORITY_KEY, entity_type)
    return _fill(tpls, entity)


def rounds(entity: str, industry: str, entity_type: str = "person") -> list[tuple[str, str]]:
    """生成定向检索方向 [(dimension, query), …]（深度版用）：行业专业 + 通用权威库。"""
    ind = normalize(industry)
    out: list[tuple[str, str]] = []
    for q in _fill(_templates(ind, entity_type), entity):
        out.append((f"行业专业检索（{ind}）", q))
    for q in _fill(_templates(AUTHORITY_KEY, entity_type), entity):
        out.append(("权威库检索（通用）", q))
    return out
