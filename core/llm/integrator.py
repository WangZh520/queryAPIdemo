"""报告整合：把数据整合成 Markdown（正常版一次整合 + 深度版 map-reduce）。"""
import json
import re

from config import settings
from core import source_grade
from core.llm import client, templates


def integrate(keyword: str, raw_data: dict, mode: str = "company",
              baike: dict | None = None, web: list | None = None) -> str:
    """把数据整合成 Markdown。mode: "company" | "person"。

    web 为网页搜索结果（主数据源，形如 [{"query", "results": [{"title","url","snippet"}]}]）；
    raw_data 为企查查 MCP 原始数据（补充数据源）。
    """
    if not settings.llm.api_key:
        return _mock_integrate(keyword, raw_data, mode, web)
    return _llm_integrate(keyword, raw_data, mode, baike, web)


def _truncate(raw_data: dict) -> dict:
    """截断各工具返回的文本，防止超大字段超 token。"""
    out: dict[str, dict] = {}
    total = 0
    for server, tools in raw_data.items():
        for tool, content in tools.items():
            if isinstance(content, dict):
                # error 字典原样保留；其他 dict 形态按空处理，避免遍历 key 字符串
                out.setdefault(server, {})[tool] = content if "error" in content else {}
                continue
            if not isinstance(content, (list, tuple)):
                out.setdefault(server, {})[tool] = []
                continue
            kept = []
            for text in content:
                if total >= settings.llm.max_raw_total:
                    break
                snippet = text[: settings.llm.max_per_text]
                kept.append(snippet)
                total += len(snippet)
            out.setdefault(server, {})[tool] = kept
    return out


def _truncate_web(web: list | None) -> list:
    """截断网页搜索结果，控制总长度。web 形如 [{"query", "results": [{"title","url","snippet"}]}]。

    同时补来源等级与权威度（普通版没有 crawler 链路，也要让报告能如实标注，而不是让 LLM 猜）。
    """
    from core import domain_repo  # 延迟导入：避免 core.llm 包初始化期的循环依赖

    out = []
    total = 0
    for grp in web or []:
        g = {"query": grp.get("query", ""), "results": []}
        for r in grp.get("results", []):
            if total >= settings.llm.max_web_total:
                break
            url = r.get("url") or ""
            grade = source_grade.grade(url)
            entry = {
                "title": (r.get("title") or "")[: settings.llm.max_web_per_text],
                "url": url,
                "snippet": (r.get("snippet") or "")[: settings.llm.max_web_per_text],
                "source_grade": grade,
            }
            # 静态名单内 → 必须用静态基础分（不因账本状态漂移）；名单外才查 LLM 账本分
            w = domain_repo.base_for_grade(grade)
            if w is None:
                w = domain_repo.weight(domain_repo.host_of(url))
            if w is not None:
                entry["domain_weight"] = w
            g["results"].append(entry)
            total += len(entry["title"]) + len(entry["snippet"])
        out.append(g)
    return out


def _llm_integrate(keyword: str, raw_data: dict, mode: str, baike: dict | None, web: list | None) -> str:
    # 整合是一次长文本生成，给更宽的超时、只重试 1 次；仍失败则调用点降级为罗列原始数据
    return client.create_llm_client().chat(
        _build_prompt(keyword, raw_data, mode, baike, web), timeout=120, max_retries=1
    )


def _build_prompt(keyword: str, raw_data: dict, mode: str, baike: dict | None, web: list | None) -> str:
    template_file = "integrate_person.md" if mode == "person" else "integrate.md"
    fmt_file = "output_format_person.md" if mode == "person" else "output_format.md"

    fmt = templates.load(fmt_file)
    raw_json = json.dumps(_truncate(raw_data), ensure_ascii=False, indent=2)
    web_json = json.dumps(_truncate_web(web), ensure_ascii=False, indent=2) if web else "（无网页搜索结果）"
    baike_json = json.dumps(baike, ensure_ascii=False, indent=2) if baike else "（无百度百科数据）"
    prompt = templates.render(
        template_file,
        keyword=keyword,
        raw_data=raw_json,
        web=web_json,
        baike=baike_json,
    )
    return f"{prompt}\n\n## 输出格式模板（严格遵循）\n{fmt}"


def _mock_integrate(keyword: str, raw_data: dict, mode: str, web: list | None = None) -> str:
    """占位整合：未配置 key 时，把网页结果与各工具原始结果罗列成 md。"""
    title = "人物生平简历" if mode == "person" else "整合报告"
    lines = [
        f"# {title}：{keyword}",
        "",
        "## 摘要",
        f"> （占位）关于「{keyword}」的整合结果。当前未配置 `LLM_API_KEY`，",
        "> 以下为网页搜索与数据源原始结果罗列，配置后改由 DeepSeek 生成。",
        "",
    ]

    if web:
        lines += ["## 网页搜索", ""]
        for grp in web:
            lines.append(f"### 关键词：{grp.get('query', '')}")
            for r in grp.get("results", []):
                lines.append(f"- [{r.get('title', '')}]({r.get('url', '')}) — {r.get('snippet', '')[:120]}")
            lines.append("")

    lines += ["## 数据来源", "| 来源 | 状态 |", "|------|------|"]
    for server, tools in raw_data.items():
        for tool, content in tools.items():
            failed = isinstance(content, dict) and "error" in content
            lines.append(f"| {server}.{tool} | {'失败' if failed else '成功'} |")

    lines += ["", "## 主要发现", "### 原始结果"]
    for server, tools in raw_data.items():
        for tool, content in tools.items():
            lines.append(f"#### {server}.{tool}")
            if isinstance(content, dict) and "error" in content:
                lines.append(f"```\n{content['error']}\n```")
            else:
                for text in content:
                    lines.append(f"```\n{text[:300]}\n```")

    lines += ["", "## 备注", "（mock 整合模式：未配置 `LLM_API_KEY`）"]
    return "\n".join(lines)


# ============================ 深度整合（map-reduce） ============================


def integrate_deep(keyword: str, raw_data: dict, mode: str,
                   baike: dict | None, web: list | None,
                   viewpoints: list | None = None, events: list | None = None) -> str:
    """深度版整合：先把各维度正文分别总结（map），再合并成最终报告（reduce）。

    web 为爬虫产出的扁平材料列表 [{dimension, query, title, url, snippet, text}]；
    viewpoints 为观点账本（可选），提供时先合成观点时间线并注入报告对应章节；
    events 为大事记账本（可选），提供时先合成事件时间线并注入「大事记」章节。
    """
    if not settings.llm.api_key:
        return _mock_integrate(keyword, raw_data, mode, [{"query": "深度检索", "results": web or []}])

    summaries = []
    for dim, items in _group_by_dimension(web).items():
        s = _summarize_dimension(dim, items)
        if s:
            summaries.append(f"### {dim}\n{s}")
    blob = "\n\n".join(summaries) or "（无深度检索结果）"

    md = client.create_llm_client().chat(
        _build_prompt_deep(keyword, raw_data, mode, baike, blob),
        timeout=120, max_retries=1,
    )

    stance_block = ""
    if viewpoints:
        from core import stance

        stance_block = stance.timeline(viewpoints, mode, entity_name=keyword)

    event_block = ""
    if events:
        from core import events as events_mod

        event_block = events_mod.timeline(events, mode, entity_name=keyword)

    # 长章节由代码后置注入：不再让 reduce「完整照抄」，避免输出 token 爆掉导致报告后半截被截断
    md = _inject_section(md, _stance_heading(mode), stance_block)
    md = _inject_section(md, "## 大事记", event_block)
    return md


def _stance_heading(mode: str) -> str:
    """观点章节标题：人物「观点与立场」，企业「战略方向与立场」（与企业模板一致）。"""
    return "## 观点与立场" if mode == "person" else "## 战略方向与立场"


def _inject_section(md: str, heading: str, block: str) -> str:
    """把已生成的章节块注入报告：有同名章节则整体替换（含重复章节），无则插到来源列表之前。"""
    block = (block or "").strip()
    if not block:
        return md
    if not block.startswith(heading):
        block = f"{heading}\n\n{block.lstrip('#').strip()}"
    pattern = re.compile(rf"^{re.escape(heading)}[^\n]*\n.*?(?=^## |\Z)", re.S | re.M)
    matches = list(pattern.finditer(md))
    if matches:
        # 删除重复的同名章节（从后往前，保证前面位置不变），再把第一段替换成注入块
        for m in reversed(matches[1:]):
            md = md[:m.start()] + md[m.end():]
        m = matches[0]
        return (md[:m.start()] + block.rstrip() + "\n\n" + md[m.end():]).rstrip() + "\n"
    for anchor in ("## 来源列表", "## 备注", "## 工商与任职", "## 投资与持股"):
        idx = md.find(anchor)
        if idx != -1:
            return md[:idx] + block.rstrip() + "\n\n" + md[idx:]
    return md.rstrip() + "\n\n" + block.rstrip() + "\n"


def _group_by_dimension(web: list | None) -> dict:
    groups: dict[str, list] = {}
    for r in web or []:
        dim = r.get("dimension") or r.get("query") or "其他"
        groups.setdefault(dim, []).append(r)
    return groups


def _summarize_dimension(dimension: str, items: list) -> str:
    """map 步：把某个维度的材料总结成带来源链接的要点。"""
    items_json = json.dumps(
        [{"title": (r.get("title") or "")[:200], "url": r.get("url") or "",
          "snippet": (r.get("snippet") or "")[:300], "text": (r.get("text") or "")[:1500],
          "source_grade": r.get("source_grade") or "",
          "domain_weight": r.get("domain_weight")}
         for r in items[:20]],
        ensure_ascii=False,
        indent=2,
    )
    prompt = templates.render("summarize_dimension.md", dimension=dimension, items=items_json)
    try:
        return (client.create_llm_client().chat(prompt) or "").strip()
    except Exception:
        return ""


def _build_prompt_deep(keyword: str, raw_data: dict, mode: str,
                       baike: dict | None, web_blob: str) -> str:
    """深度版 reduce：直接注入各维度总结文本，不经过 JSON 截断。"""
    template_file = "integrate_person.md" if mode == "person" else "integrate.md"
    fmt_file = "output_format_person.md" if mode == "person" else "output_format.md"

    fmt = templates.load(fmt_file)
    raw_json = json.dumps(_truncate(raw_data), ensure_ascii=False, indent=2)
    baike_json = json.dumps(baike, ensure_ascii=False, indent=2) if baike else "（无百度百科数据）"
    prompt = templates.render(
        template_file,
        keyword=keyword,
        raw_data=raw_json,
        web=web_blob,
        baike=baike_json,
    )
    prompt += (
        "\n\n## 后置注入说明\n"
        "「观点/立场」与「大事记」两个章节由系统在后处理阶段单独注入；报告中**不要撰写这两章**"
        "（输出格式模板中对应章节可跳过），避免重复与超长。\n"
    )
    return f"{prompt}\n\n## 输出格式模板（严格遵循）\n{fmt}"


def verify(keyword: str, markdown: str, web: list | None) -> str:
    """事实交叉核验：让 AI 读报告 + 原始材料，指出证据不足 / 可能不准 / 自相矛盾的事实。

    返回一段「事实核验」Markdown；无问题或未配置 key 时返回 ""。
    """
    if not settings.llm.api_key or not markdown:
        return ""
    material_json = json.dumps(
        [{"title": (r.get("title") or "")[:150], "url": r.get("url") or "",
          "snippet": (r.get("snippet") or "")[:200], "text": (r.get("text") or "")[:500]}
         for r in (web or [])[:40]],
        ensure_ascii=False,
        indent=2,
    )
    prompt = templates.render("verify.md", keyword=keyword, markdown=markdown, material=material_json)
    try:
        return (client.create_llm_client().chat(prompt) or "").strip()
    except Exception:
        return ""
