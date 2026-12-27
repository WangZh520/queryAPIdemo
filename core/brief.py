"""报告提炼层：在「完全版报告」之上，按场景再提炼一份精炼简报。

- 输入：已有报告 Markdown + 原始材料（含正文）；
- 深度提炼：按报告「## 来源列表」的 [n] → URL 映射，从材料里取引用来源的正文；
- 来源索引：[n] 沿用原报告编号，不新增来源、不改原报告；
- 输出独立文件 `data/briefs/{doc_id}_brief.md`（`output.save_brief`）；
- 场景：visit 拜会 / cooperation 合作洽谈 / interview 采访（`prompts/brief_*.md`）。

只读既有产物，不参与也不改动报告生成链路（pipeline / integrator / 输出格式）。
"""
import json
import re
from pathlib import Path

from config import settings
from core import output
from core.llm import client, templates

SCENARIOS = {"visit": "拜会", "cooperation": "合作洽谈", "interview": "采访"}
DEFAULT_SCENARIO = "visit"

# `## 来源列表` 小节（到下一个 `## ` 或文末）
_SOURCES_SECTION_RE = re.compile(r"^##\s*来源列表\s*\n(.*?)(?=^##\s|\Z)", re.M | re.S)
# 单行来源：[1] 标题 — URL（等级·权威度 0.x）
_META_RE = re.compile(r"[（(]([^（）()]*)[）)]\s*$")
# 各场景的报告小节取舍与上限（顺序即给 LLM 的阅读顺序；不同场景看不同部分）
_SCENARIO_SECTIONS = {
    "visit": (
        ("摘要", 400), ("人物简介", 500), ("重要经历", 1200),
        ("观点与立场", 2200), ("战略方向与立场", 2200),
        ("行业专业信息", 800), ("大事记", 1200),
        ("备注", 800), ("事实核验", 1500),
        ("主要发现", 1200), ("数据来源", 300),
    ),
    "cooperation": (
        ("摘要", 500), ("工商与任职", 1200), ("投资与持股", 1000), ("风险与涉诉", 1000),
        ("行业专业信息", 1500), ("主要发现", 1500),
        ("观点与立场", 2200), ("战略方向与立场", 2200),
        ("大事记", 1200), ("人物简介", 400), ("重要经历", 500),
        ("事实核验", 700), ("备注", 500),
    ),
    "interview": (
        ("摘要", 500), ("观点与立场", 3200), ("战略方向与立场", 3200),
        ("大事记", 2200), ("事实核验", 2500), ("备注", 900),
        ("人物简介", 500), ("重要经历", 700),
        ("行业专业信息", 700), ("主要发现", 1000), ("数据来源", 300),
    ),
}
_HEAD_CAP = 400
_DEFAULT_SECTION_CAP = 600


def _scenario_name(scenario: str | None) -> str:
    s = (scenario or settings.brief.scenario or DEFAULT_SCENARIO).strip().lower()
    return s if s in SCENARIOS else DEFAULT_SCENARIO


def _norm_url(url: str) -> str:
    u = (url or "").strip()
    if "#" in u:
        u = u[: u.index("#")]
    return u.rstrip("/")


def _parse_source_line(line: str) -> dict | None:
    """解析一行来源：[n] 标题 — URL（等级·权威度 0.x）或旧格式无权威度。"""
    line = line.strip()
    m = re.match(r"^\[(\d+)\]\s*(.+)$", line)
    if not m:
        return None
    n = int(m.group(1))
    rest = m.group(2).strip()
    grade = ""
    weight = None
    gm = _META_RE.search(rest)
    if gm:
        meta = gm.group(1).strip()
        rest = rest[: gm.start()].strip()
        wm = re.search(r"权威度\s*([\d.]+)", meta)
        if wm:
            try:
                weight = float(wm.group(1))
            except ValueError:
                weight = None
            grade = meta[: wm.start()].strip(" ·")
        else:
            grade = meta
    um = re.search(r"(https?://\S+)$", rest)
    if not um:
        return None
    url = um.group(1)
    title = rest[: um.start()].strip().rstrip("—-").strip()
    return {"n": n, "title": title, "url": url, "grade": grade, "weight": weight}


def parse_sources(report_md: str) -> tuple[list[dict], str]:
    """解析报告「来源列表」→ (来源列表, 原始小节文本)。解析不到返回 ([], "")。"""
    m = _SOURCES_SECTION_RE.search(report_md or "")
    if not m:
        return [], ""
    block = m.group(1).strip()
    sources: list[dict] = []
    seen: set[int] = set()
    for line in block.splitlines():
        item = _parse_source_line(line)
        if item and item["n"] not in seen:
            seen.add(item["n"])
            sources.append(item)
    sources.sort(key=lambda x: x["n"])
    return sources, m.group(0).strip()


def _material_index(materials: list[dict] | None) -> tuple[dict, dict]:
    """材料索引：原始 URL / 归一 URL → 材料（同一 URL 保留正文更长的一条）。"""
    exact: dict[str, dict] = {}
    norm: dict[str, dict] = {}
    for r in materials or []:
        if not isinstance(r, dict):
            continue
        url = str(r.get("url") or "").strip()
        if not url:
            continue
        for idx, key in ((exact, url), (norm, _norm_url(url))):
            cur = idx.get(key)
            if cur is None or len(str(r.get("text") or "")) > len(str(cur.get("text") or "")):
                idx[key] = r
    return exact, norm


def _find_material(url: str, exact: dict, norm: dict) -> dict | None:
    return exact.get(url) or norm.get(_norm_url(url))


def deep_sources(materials: list[dict] | None, sources: list[dict]) -> tuple[list[dict], dict]:
    """按来源编号取引用来源的正文（截断 + 总量封顶），返回 (条目, 统计)。"""
    b = settings.brief
    exact, norm = _material_index(materials)
    stats = {"sources": len(sources), "matched": 0, "with_text": 0}
    picked: list[tuple[dict, dict | None]] = []
    for s in sources:
        mat = _find_material(s["url"], exact, norm)
        if mat is not None:
            stats["matched"] += 1
        picked.append((s, mat))
    # 优先带正文、权威度高的来源，再限制条数
    picked.sort(key=lambda p: (bool((p[1] or {}).get("text")), p[0].get("weight") or 0.0), reverse=True)
    picked = picked[: max(1, b.max_sources)]
    picked.sort(key=lambda p: p[0]["n"])  # 输出仍按原编号顺序

    out: list[dict] = []
    used = 0
    for s, mat in picked:
        raw_text = str((mat or {}).get("text") or "").strip()
        if raw_text:
            stats["with_text"] += 1
        text = raw_text
        if not text:
            text = str((mat or {}).get("snippet") or "").strip()
        if not text:
            text = str(s.get("title") or "").strip()
            text = f"（仅标题，无正文）{text}"
        remain = b.max_total - used
        if remain <= 0:
            break
        text = text[: min(b.max_text_per, remain)]
        used += len(text)
        out.append({
            "n": s["n"],
            "title": s.get("title") or "",
            "url": s.get("url") or "",
            "grade": s.get("grade") or "",
            "weight": s.get("weight"),
            "text": text,
        })
    return out, stats


def _cut(text: str, cap: int) -> str:
    if len(text) <= cap:
        return text
    return text[:cap].rstrip() + "\n…（本节已截断）"


def trim_report(report_md: str, scenario: str | None = None) -> str:
    """按 `## ` 分节裁剪报告：不同场景保留不同小节与篇幅（跳过来源列表，来源单独传）。"""
    scen = _scenario_name(scenario)
    report_md = report_md or ""
    parts = re.split(r"(?m)^(?=## )", report_md)
    head = parts[0].strip() if parts else ""
    sections: dict[str, str] = {}
    for sec in parts[1:]:
        m = re.match(r"##\s*(.+)", sec)
        title = m.group(1).strip() if m else ""
        if not title or title.startswith("来源列表"):
            continue
        sections[title] = sec.strip()
    out: list[str] = []
    if head:
        out.append(_cut(head, _HEAD_CAP))
    used: set[str] = set()
    for key, cap in _SCENARIO_SECTIONS.get(scen, _SCENARIO_SECTIONS["visit"]):
        for title, sec in sections.items():
            if title in used or key not in title:
                continue
            used.add(title)
            out.append(_cut(sec, cap))
    # 场景表未覆盖的小节：给一个较小的兜底额度，避免丢失关键信息
    for title, sec in sections.items():
        if title in used:
            continue
        out.append(_cut(sec, _DEFAULT_SECTION_CAP))
    text = "\n\n".join(out)
    cap = max(1000, settings.brief.report_cap)
    if len(text) > cap:
        text = text[:cap].rstrip() + "\n…（报告已按上限截断）"
    return text


def _format_source_line(s: dict) -> str:
    grade = s.get("grade") or ""
    w = s.get("weight")
    meta = grade
    if isinstance(w, (int, float)):
        w_txt = f"权威度 {w:g}"
        meta = f"{grade}·{w_txt}" if grade else w_txt
    meta_txt = f"（{meta}）" if meta else ""
    return f"[{s['n']}] {s.get('title') or ''} — {s.get('url') or ''}{meta_txt}"


def finalize_brief(md: str, sources: list[dict], source_block: str = "") -> str:
    """代码兜底引用一致性：删除越界编号；来源列表严格重写为「正文实际用到的 [n]」。

    LLM 偶尔漏列来源、多列来源或引用不存在的编号；这里按原报告来源列表确定性修正，
    保证「简报用到的每个 [n] 都能在来源列表找到，且不出现未用来源 / 越界编号」。
    """
    md = (md or "").strip()
    if not sources:
        return md
    valid = {s["n"]: s for s in sources}
    # 去掉模型输出的来源列表段（稍后按 used 重建）
    m = re.search(r"(?m)^##\s*来源列表\s*$", md)
    body = md[: m.start()].rstrip() if m else md.rstrip()

    def _strip_outside(mo):
        n = int(mo.group(1))
        return mo.group(0) if n in valid else ""

    body = re.sub(r"\[(\d+)\]", _strip_outside, body)
    used = sorted({int(x) for x in re.findall(r"\[(\d+)\]", body)})
    if not used:
        return body
    # 优先沿用原报告来源行（保留原格式），否则按解析字段重建
    orig: dict[int, str] = {}
    for line in (source_block or "").splitlines():
        mm = re.match(r"^\[(\d+)\]", line.strip())
        if mm:
            orig[int(mm.group(1))] = line.strip()
    lines = [orig.get(n) or _format_source_line(valid[n]) for n in used]
    return body + "\n\n## 来源列表\n" + "\n".join(lines) + "\n"


def build(report_md: str, materials: list[dict] | None, entity: str,
          entity_type: str = "person", scenario: str | None = None) -> str:
    """生成场景简报 Markdown；失败返回 ""。"""
    if not settings.llm.api_key or not (report_md or "").strip():
        return ""
    scen = _scenario_name(scenario)
    sources, source_block = parse_sources(report_md)
    deep, stats = deep_sources(materials, sources)
    prompt = templates.render(
        f"brief_{scen}.md",
        entity=entity or "",
        entity_type=entity_type or "person",
        report=trim_report(report_md, scen),
        sources=json.dumps(deep, ensure_ascii=False, indent=2),
        source_list=source_block or "（原报告未解析到来源列表）",
    )
    try:
        md = client.create_llm_client().chat(prompt, timeout=120, max_retries=1,
                                             temperature=0.3)
        return finalize_brief((md or "").strip(), sources, source_block)
    except Exception:  # noqa: BLE001 —— 简报失败不影响报告
        return ""


def _doc_entity(doc_id: str) -> str:
    return re.sub(r"_\d{8}_\d{6}$", "", doc_id).replace("_", " ").strip() or doc_id


def _doc_entity_type(report_md: str) -> str:
    head = (report_md or "").lstrip()[:80]
    return "person" if head.startswith("# 人物") else "company"


def load_materials(doc_id: str) -> list[dict]:
    """材料定位：深版 progress.json 的 material → 正常版 raw {doc_id}.json 的 web 兜底。"""
    raw_dir = Path(settings.paths.raw_dir)
    cp = raw_dir / doc_id / "progress.json"
    if cp.exists():
        try:
            data = json.loads(cp.read_text(encoding="utf-8"))
            mat = data.get("material")
            if isinstance(mat, list):
                return mat
        except (OSError, json.JSONDecodeError):
            pass
    raw = raw_dir / f"{doc_id}.json"
    if raw.exists():
        try:
            data = json.loads(raw.read_text(encoding="utf-8"))
            out: list[dict] = []
            for grp in data.get("web") or []:
                for r in (grp.get("results") or []) if isinstance(grp, dict) else []:
                    if isinstance(r, dict):
                        out.append(r)
            return out
        except (OSError, json.JSONDecodeError):
            pass
    return []


def build_for_doc(doc_id: str, scenario: str | None = None,
                  entity: str | None = None, entity_type: str | None = None,
                  suffix: str = "") -> str:
    """对已有 doc_id 报告生成场景简报并落盘；失败返回 ""。suffix 见 output.save_brief。"""
    final_dir = Path(settings.paths.final_dir)
    report_path = final_dir / f"{doc_id}.md"
    if not report_path.exists():
        return ""
    report_md = report_path.read_text(encoding="utf-8")
    md = build(report_md, load_materials(doc_id),
               entity or _doc_entity(doc_id),
               entity_type or _doc_entity_type(report_md), scenario)
    if md:
        output.save_brief(doc_id, md, suffix=suffix)
    return md


def scenario_label(scenario: str | None) -> str:
    return SCENARIOS.get(_scenario_name(scenario), "拜会")
