"""观点/立场识别：把抓到的公开正文增量提取成「观点账本」，再合成为时间线。

这是「观点账本」的两步：
- ``extract`` 对每条抓到的正文跑一次识别，抽出结构化观点记录（谁/何时/何议题/何态度/说了什么/出处），
  只收公开、有出处的言论或表态，不做立场评价、不推断。
- ``timeline`` 把账本合成为「观点与立场」章节的 Markdown：纯时间线 + 分领域时间线 + 观点演变。

二者都是「不惜代价」的完整提取：不预筛、不跳过，正文里只要有观点就逐条抽出；
识别失败只是暂时跳过（下次 checkpoint 续跑时材料仍在），不影响主流程。
"""
import json
import re

from config import settings
from core import ledger
from core.llm import client, templates

# 账本记录字段（统一 schema，供 extract 结果与 timeline 输入使用）：
#   dimension 领域 | topic 议题 | stance 态度 | claim 主张 | quote 原话
#   date 时间(归一化 yyyy-mm，未知为 null) | source_url 出处 | source_title 出处标题


def extract(items: list[dict], entity_type: str = "person") -> list[dict]:
    """对抓到的材料逐条识别公开观点/立场，返回结构化记录列表。

    items 为 [{title, url, text, …}]（text 为正文）。没有 api_key 或材料为空时返回 []。
    """
    return ledger.extract_records(
        "stance_extract.md", "viewpoints",
        lambda v: bool(v.get("claim") or v.get("quote")),
        entity_type=entity_type, items=items,
    )


_DISCLAIMER = "本账本由公开材料抽取整理，未经本人确认；仅记录公开表述，不构成对主体的评价或定性。"

# 受控词表 + 归一映射（确定性，代码层保证，不依赖 LLM）
_STANCE_MAP = {
    "支持": "支持", "赞同": "支持", "认同": "支持", "肯定": "支持", "看好": "支持", "赞成": "支持",
    "反对": "反对", "不赞成": "反对", "抵制": "反对", "拒绝": "反对",
    "批评": "批评", "指责": "批评", "炮轰": "批评", "质疑": "批评", "谴责": "批评",
    "承诺": "承诺", "宣布": "承诺", "表态": "承诺", "规划": "承诺", "计划": "承诺",
    "预警": "预警", "警告": "预警", "警示": "预警", "担忧": "预警", "警惕": "预警",
    "期待": "期待", "希望": "期待", "呼吁": "期待", "建议": "期待", "期盼": "期待",
    "中立陈述": "中立陈述", "中立": "中立陈述", "认为": "中立陈述", "表示": "中立陈述",
    "称": "中立陈述", "回应": "中立陈述", "指出": "中立陈述", "提出": "中立陈述",
    "倡导": "中立陈述", "主张": "中立陈述", "转向": "中立陈述", "谈及": "中立陈述",
    "反思": "中立陈述", "回顾": "中立陈述",
}

_DIM_PERSON = {
    "职业经历": "职业经历", "当前工作方向": "职业经历", "工作方向": "职业经历",
    "专业能力": "专业能力",
    "公共言论": "公共言论", "政治观点": "公共言论", "经济观点": "公共言论",
    "社会观点": "公共言论", "行业观点": "公共言论", "行业判断": "公共言论",
    "商业行为": "商业行为", "战略方向": "商业行为", "商业观点": "商业行为",
    "私人生活": "私人生活",
    "争议事件": "争议事件", "争议": "争议事件",
}

_DIM_COMPANY = {
    "战略": "战略", "战略方向": "战略", "战略规划": "战略", "行业观点": "战略",
    "产品": "产品",
    "技术": "技术",
    "财务": "财务", "营收": "财务",
    "治理": "治理", "股权": "治理",
    "合规": "合规", "政策与监管态度": "合规", "监管": "合规",
    "社会责任": "社会责任", "社会责任与ESG": "社会责任", "ESG": "社会责任",
    "市场竞争": "市场竞争", "竞争": "市场竞争",
}

_STANCE_VOCAB = ("支持", "反对", "批评", "承诺", "预警", "期待", "中立陈述", "other")


def _map_stance(s: str) -> str:
    s = (s or "").strip()
    if not s:
        return "other"
    if s in _STANCE_MAP:
        return _STANCE_MAP[s]
    for k in sorted(_STANCE_MAP, key=len, reverse=True):
        if k in s:
            return _STANCE_MAP[k]
    return "other"


def _map_dimension(dim: str, entity_type: str) -> str:
    dim = (dim or "").strip()
    table = _DIM_PERSON if entity_type == "person" else _DIM_COMPANY
    if dim in table:
        return table[dim]
    for k, v in table.items():
        if k and k in dim:
            return v
    if not dim or dim in ("其他", "person", "company"):
        return "公共言论" if entity_type == "person" else "其他"
    return "其他"


_FIRST_PERSON = ("我", "我们", "本人", "笔者")
# 第三人称转述的报道动词：quote 里出现这些词、又无第一人称，多半是「马化腾认为…」式的转述。
# 简繁各列一份（正文常混用繁體：为/為、称/稱、调/調、对/對、张/張、绍/紹、态/態）。
# 注意：不收录「说/說」——「应该说/也就是说/换句话说」等是连接语而非报道动词，会误判。
_REPORT_VERBS = (
    "认为", "表示", "称", "指出", "坦言", "主张", "提出", "介绍",
    "强调", "相信", "反对", "看好", "透露", "希望", "呼吁", "期待",
    "警告", "提醒", "直言", "表态",
    "認為", "稱", "強調", "反對", "主張", "介紹", "表態",
)


def _detect_attribution(quote: str) -> str:
    """据引文语言形式判定出处类型，三档：

    - 原话直引：第一人称（我/我们/本人/笔者）→ 可认定是本人原话；
    - 转述：无第一人称、但含报道动词（“马化腾认为…”）→ 第三人称转述；
    - 无法确认：既非第一人称、也无报道动词标记 → 无法判定是否原话。

    extract 的 quote 常混入第三人称转述，不能因 quote 非空就标原话直引。
    """
    q = (quote or "").strip()
    if not q:
        return "无法确认"
    if any(p in q for p in _FIRST_PERSON):
        return "原话直引"
    if any(v in q for v in _REPORT_VERBS):
        return "转述"
    return "无法确认"


def _norm_fact_or_view(s: str) -> str:
    s = (s or "").strip()
    if s == "混合" or ("事实" in s and "观点" in s):
        return "混合"
    if "事实" in s:
        return "对其相关事实的陈述"
    return "观点"


def _detect_lang(*texts: str) -> str:
    joined = " ".join(t for t in texts if t)
    if not joined:
        return "zh"
    cjk = sum(1 for c in joined if "一" <= c <= "鿿")
    return "zh" if cjk > 0 else "en"


def _norm_url(url: str) -> str:
    u = (url or "").lower().strip()
    if not u:
        return ""
    if "#" in u:
        u = u[:u.index("#")]
    if "?" in u:
        u = u[:u.index("?")]
    return u.rstrip("/")


def _norm_sources(sources: list) -> list[dict]:
    """按 url（去 query/fragment/末尾斜杠、小写）去重来源。"""
    out: list[dict] = []
    seen: set[str] = set()
    for s in sources or []:
        if not isinstance(s, dict):
            continue
        url = (s.get("url") or "").strip()
        title = (s.get("title") or "").strip()
        key = _norm_url(url)
        if not key and not title:
            continue
        if key and key in seen:
            continue
        if key:
            seen.add(key)
        out.append({"url": url, "title": title})
    return out


def _normalize_record(v: dict, entity_type: str, entity_name: str, vid: str) -> dict:
    """代码层确定性归一：date/维度/态度/来源/字段全部落位，LLM 不再碰这些字段。"""
    claim = (v.get("claim") or "").strip()
    quote = (v.get("quote") or "").strip()
    date, dates, date_note = ledger.norm_date(v.get("date"))
    return {
        "id": vid,
        "dimension": _map_dimension(v.get("dimension"), entity_type),
        "topic": (v.get("topic") or "").strip(),
        "stance": _map_stance(v.get("stance")),
        "claim": claim,
        "quote": quote,
        "lang": _detect_lang(claim, quote),
        "speaker": entity_name or None,
        "speaker_role": None,
        "attribution": _detect_attribution(quote),
        "context": None,
        "fact_or_view": "观点",
        "date": date,
        "dates": dates,
        "date_note": date_note,
        "evolution": None,
        "superseded_by": None,
        "needs_review": False,
        "is_viewpoint": None,
        "is_subject": None,
        "confidence": None,
        "dup_score": None,
        "sources": _norm_sources(v.get("sources")),
    }


# —— 评分阈值（准确性优先：多层判定 + 打分 + 对抗复审）——
# 主观/观点丢弃、置信度复审三个阈值已配置化（settings.crawl.stance_subject_drop /
# stance_viewpoint_drop / stance_confidence_review），默认 0.5 / 0.5 / 0.7。
_DUP_SCORE_MERGE = 0.7          # dup_score >= 此值 → 合并
# 多次采样投票：deepseek-chat 非确定，单次打分方差大。时间不重要、准确优先 → 采样取均值/多数。
_JUDGE_SAMPLES = 3
_REVIEW_SAMPLES = 3


def _mean(vals: list[float]) -> float | None:
    """列表均值；全 None 返回 None。"""
    vs = [v for v in vals if v is not None]
    return (sum(vs) / len(vs)) if vs else None


def _f(x) -> float | None:
    """把 LLM 返回的分数转成 float；非法/缺省返回 None。"""
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if v >= 0 else None


def _judge_pass(norm: list[dict], entity_type: str, entity_name: str, alias: str) -> dict:
    """② 判定+打分：每条打 is_viewpoint / is_subject / confidence。

    多次采样取均值，压低单次 LLM 打分的方差（准确性优先）。
    """
    prompt = templates.render("stance_judge.md", entity_type=entity_type,
                              entity_name=entity_name, alias=alias,
                              viewpoints=json.dumps(norm, ensure_ascii=False, indent=2))
    agg: dict[str, dict[str, list[float | None]]] = {}
    for _ in range(_JUDGE_SAMPLES):
        try:
            data = client.create_llm_client().chat_json(prompt, temperature=0.0)
        except Exception:
            continue
        if not isinstance(data, dict):
            continue
        for j in data.get("judgments") or []:
            if not isinstance(j, dict) or not j.get("id"):
                continue
            slot = agg.setdefault(j["id"], {"v": [], "s": [], "c": []})
            slot["v"].append(_f(j.get("is_viewpoint")))
            slot["s"].append(_f(j.get("is_subject")))
            slot["c"].append(_f(j.get("confidence")))
    out: dict[str, dict] = {}
    for vid, slot in agg.items():
        out[vid] = {
            "is_viewpoint": _mean(slot["v"]),
            "is_subject": _mean(slot["s"]),
            "confidence": _mean(slot["c"]),
        }
    return out


def _dedup_pass(kept: list[dict], entity_name: str) -> list[tuple[str, list[str], float | None]]:
    """③ 去重：找出语义等价的重复组，返回 [(keep, absorb[], dup_score)]。"""
    prompt = templates.render("stance_dedup.md", entity_name=entity_name,
                              viewpoints=json.dumps(kept, ensure_ascii=False, indent=2))
    try:
        data = client.create_llm_client().chat_json(prompt, temperature=0.0)
    except Exception:
        return []
    ids = {rec["id"] for rec in kept}
    groups: list[tuple[str, list[str], float | None]] = []
    if isinstance(data, dict):
        for g in data.get("merge_groups") or []:
            if not isinstance(g, dict):
                continue
            keep = g.get("keep")
            score = _f(g.get("dup_score"))
            if score is not None and score < _DUP_SCORE_MERGE:
                continue
            absorb = [a for a in (g.get("absorb") or []) if isinstance(a, str)]
            absorb = [a for a in absorb if a in ids and a != keep]
            if keep in ids and absorb:
                groups.append((keep, absorb, score))
    return groups


def _review_pass(kept: list[dict], dropped: list[dict], entity_name: str) -> list[dict]:
    """④ 复审：对抗式挑错，返回 issues 列表。

    多次采样后按 (id, type) 多数投票，只保留多数样本都认同的错误，压低误报。
    """
    prompt = templates.render(
        "stance_review.md", entity_name=entity_name,
        viewpoints=json.dumps(kept, ensure_ascii=False, indent=2),
        dropped=json.dumps(dropped, ensure_ascii=False, indent=2),
    )
    votes: dict[tuple[str, str], tuple[int, dict]] = {}
    for _ in range(_REVIEW_SAMPLES):
        try:
            data = client.create_llm_client().chat_json(prompt, temperature=0.0)
        except Exception:
            continue
        if not isinstance(data, dict):
            continue
        for it in data.get("issues") or []:
            if not isinstance(it, dict) or not it.get("id"):
                continue
            key = (it["id"], it.get("type") or "")
            cnt, _ = votes.get(key, (0, {}))
            votes[key] = (cnt + 1, it)
    majority = (_REVIEW_SAMPLES // 2) + 1
    return [it for key, (cnt, it) in votes.items() if cnt >= majority]


def _dropped(rec: dict, reason: str, merged_into: str | None, score: float | None) -> dict:
    return {"id": rec["id"], "topic": rec["topic"], "claim": rec["claim"],
            "reason": reason, "merged_into": merged_into,
            "sources": rec["sources"], "score": score}


def clean(viewpoints: list[dict], entity_type: str = "person",
          entity_name: str = "", alias: str = "") -> dict:
    """清洗观点账本：① 代码归一 → ② 判定打分 → ③ 语义去重 → ④ 对抗复审。

    返回 {"meta", "viewpoints", "dropped"}。确定性字段由代码保证；LLM 分三层各司其职
    并打分（judge 的 is_viewpoint/is_subject/confidence、dedup 的 dup_score），复审再
    兜底挑错（wrong_drop 恢复、wrong_keep/wrong_merge/bias 标 needs_review）。
    任一层 LLM 失败都回退到已归一化的账本，不丢数据。
    """
    raw_count = len(viewpoints) if viewpoints else 0
    if not viewpoints:
        return _build_result(entity_type, entity_name, 0, [], [], 0, 0, 0)

    # ① 确定性归一 + 精确合并
    merged = _merge_similar(viewpoints)
    exact_merged = raw_count - len(merged)
    norm = [_normalize_record(v, entity_type, entity_name, f"v{i}") for i, v in enumerate(merged)]
    full_by_id = {rec["id"]: rec for rec in norm}
    has_llm = bool(settings.llm.api_key)

    # ② 判定打分
    dropped_by_id: dict[str, dict] = {}
    kept: list[dict] = []
    judgments = _judge_pass(norm, entity_type, entity_name, alias) if has_llm else {}
    for rec in norm:
        j = judgments.get(rec["id"]) if judgments else {}
        is_subject = _f(j.get("is_subject"))
        is_viewpoint = _f(j.get("is_viewpoint"))
        conf = _f(j.get("confidence"))
        rec["is_subject"] = is_subject
        rec["is_viewpoint"] = is_viewpoint
        rec["confidence"] = conf
        if not judgments:
            kept.append(rec)
            continue
        if is_subject is not None and is_subject < settings.crawl.stance_subject_drop:
            dropped_by_id[rec["id"]] = _dropped(rec, "not_subject", None, is_subject)
        elif is_viewpoint is not None and is_viewpoint < settings.crawl.stance_viewpoint_drop:
            dropped_by_id[rec["id"]] = _dropped(rec, "not_viewpoint", None, is_viewpoint)
        else:
            if conf is not None and conf < settings.crawl.stance_confidence_review:
                rec["needs_review"] = True
            kept.append(rec)

    # ③ 语义去重
    merge_cluster_count = 0
    if has_llm and len(kept) > 1:
        for keep_id, absorb_ids, score in _dedup_pass(kept, entity_name):
            krec = full_by_id.get(keep_id)
            if krec is None:
                continue
            for aid in absorb_ids:
                arec = full_by_id.get(aid)
                if arec is None:
                    continue
                krec["sources"] = _norm_sources((krec.get("sources") or []) + (arec.get("sources") or []))
                for dd in arec.get("dates") or []:
                    if dd not in krec["dates"]:
                        krec["dates"].append(dd)
                dropped_by_id[aid] = _dropped(arec, "duplicate", krec["topic"], score)
            krec["dup_score"] = score
            merge_cluster_count += 1
        kept = [rec for rec in kept if rec["id"] not in dropped_by_id]
    merged_clusters = exact_merged + merge_cluster_count

    # ④ 对抗复审
    review_issues: list[dict] = []
    restored = 0
    if has_llm and kept:
        review_issues = _review_pass(kept, list(dropped_by_id.values()), entity_name)
        for it in review_issues:
            rid = it.get("id")
            typ = it.get("type")
            if typ == "wrong_drop" and rid in dropped_by_id:
                d = dropped_by_id[rid]
                if d.get("reason") != "duplicate":
                    rec = full_by_id.get(rid)
                    if rec is not None:
                        rec["needs_review"] = True
                        kept.append(rec)
                        del dropped_by_id[rid]
                        restored += 1
                else:
                    krec = next((r for r in kept if r.get("topic") == d.get("merged_into")), None)
                    if krec is not None:
                        krec["needs_review"] = True
            elif typ in ("wrong_keep", "wrong_merge", "bias") and rid in full_by_id:
                rec = full_by_id[rid]
                if rec["id"] not in dropped_by_id:
                    rec["needs_review"] = True

    kept.sort(key=lambda x: x.get("date") or "9999-99")
    dropped = list(dropped_by_id.values())
    for rec in kept:
        rec["fact_or_view"] = _norm_fact_or_view(rec.get("fact_or_view"))

    return _build_result(entity_type, entity_name, raw_count, kept, dropped,
                         merged_clusters, len(review_issues), restored, review_issues)


def timeline(viewpoints: list[dict], entity_type: str = "person",
             entity_name: str = "", alias: str = "") -> str:
    """把观点账本清洗后合成为「观点与立场」章节 Markdown（含章节标题）。"""
    if not settings.llm.api_key or not viewpoints:
        return ""
    cleaned = clean(viewpoints, entity_type, entity_name, alias)
    # 长跑账本可能数百条：限长后再合成，避免章节输出撑爆 reduce 的输出预算
    vp = ledger.cap_chrono(cleaned.get("viewpoints") or [], 150)
    prompt = templates.render(
        "stance_timeline.md",
        entity_type=entity_type,
        viewpoints=json.dumps(vp, ensure_ascii=False, indent=2),
    )
    return ledger.chat_safe(prompt)


def _build_meta(entity_type: str, entity_name: str, input_count: int,
                viewpoints: list[dict], dropped: list[dict], merged_clusters: int,
                review_issues: int, review_restored: int) -> dict:
    dist = {k: 0 for k in _STANCE_VOCAB}
    confs = [v.get("confidence") for v in viewpoints
             if isinstance(v.get("confidence"), (int, float))]
    for v in viewpoints:
        s = v.get("stance") or "other"
        dist[s if s in dist else "other"] += 1
    return {
        "entity_type": entity_type,
        "entity_name": entity_name,
        "input_count": input_count,
        "kept_count": len(viewpoints),
        "dropped_count": len(dropped),
        "merged_clusters": merged_clusters,
        "needs_review_count": sum(1 for v in viewpoints if v.get("needs_review")),
        "mean_confidence": round(sum(confs) / len(confs), 3) if confs else None,
        "review_issues": review_issues,
        "review_restored": review_restored,
        "stance_distribution": dist,
        "disclaimer": _DISCLAIMER,
    }


def _build_result(entity_type: str, entity_name: str, input_count: int,
                  viewpoints: list[dict], dropped: list[dict], merged_clusters: int,
                  review_issues: int = 0, review_restored: int = 0,
                  review: list | None = None) -> dict:
    result = {
        "meta": _build_meta(entity_type, entity_name, input_count,
                            viewpoints, dropped, merged_clusters,
                            review_issues, review_restored),
        "viewpoints": viewpoints,
        "dropped": dropped,
        "review": review or [],
    }
    return result


_PUNCT_RE = re.compile(r"[\s　-〿＀-￯.,!?;:\"'`()\[\]{}<>…—\-_]+")


def _norm_claim(s: str) -> str:
    """归一化主张文本：去掉空白与中英文标点，用于识别「镜像源逐字相同」的重复。"""
    return _PUNCT_RE.sub("", s or "")


def _merge_similar(viewpoints: list[dict]) -> list[dict]:
    """合并「同一句话」的重复记录（镜像源同文会逐字一致），多来源并列成一个 sources 数组。

    只合并归一化后 claim 完全相同的记录；措辞不同的近义转述留给 timeline 的 LLM 去合并。
    合并后：date 取最早、quote 取最长、sources 去重并列，dimension/topic/stance 取首条。
    """
    buckets: dict[str, dict] = {}
    order: list[str] = []
    for v in viewpoints:
        claim = (v.get("claim") or v.get("quote") or "").strip()
        key = _norm_claim(claim)
        if not key:
            continue
        if key not in buckets:
            buckets[key] = {
                "dimension": v.get("dimension") or "其他",
                "topic": v.get("topic") or "",
                "stance": v.get("stance") or "",
                "claim": claim,
                "quote": v.get("quote") or "",
                "date": v.get("date") or None,
                "sources": [],
            }
            order.append(key)
        b = buckets[key]
        d = v.get("date") or None
        if d and (not b["date"] or d < b["date"]):
            b["date"] = d
        q = v.get("quote") or ""
        if len(q) > len(b["quote"]):
            b["quote"] = q
        ledger.add_source(b, v.get("source_url"), v.get("source_title"))
    return [buckets[k] for k in order]
