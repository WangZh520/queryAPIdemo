"""queryAPIdemo — Streamlit 入口。

两个查询维度，共用同一套「先消歧、后查数」流程：
  输入 → 百度百科 + AI 消歧 → 逐项向用户确认不确定项 → 才调用企查查数据源 → 整合成 Markdown。
- 查企业：关键词 → 百科 + AI 确认工商全称 → 识别企业 → 查多维数据
- 查人：人名 + 企业名 → 百科 + AI 消歧两实体 → 确认 → 查该人在企业的关联信息
"""
import streamlit as st
from pathlib import Path

from config import settings
from core import brief, entity_resolver, industry, llm, logger, orchestrator, output

st.set_page_config(page_title="queryAPIdemo", layout="wide")

st.title("queryAPIdemo")
st.caption("聚合企查查多维数据 + 百度百科消歧，用大模型整合成 Markdown 报告")

_DEFAULTS = {
    "mode": "查企业",
    "depth": "正常",
    "deep_hours": 2,           # 深度检索时长上限（小时，1/2/4/8/12）
    "candidates": [],
    "company": None,
    "person": None,
    "result": None,
    "doc_id": None,
    "job": None,               # 深度检索后台任务（DeepJob）
    # 消歧状态机
    "stage": "input",          # input / confirming / selecting / querying
    "resolution": None,        # 实体解析结果（含 result + 百科词条）
    "pending": [],             # 待确认的不确定项
    "final_person": None,
    "final_company": None,
}

_FLOW_KEYS = ("candidates", "company", "person", "result", "doc_id", "job",
              "stage", "resolution", "pending", "final_person", "final_company")

for _k, _v in _DEFAULTS.items():
    if _k not in st.session_state:
        st.session_state[_k] = _v


def _reset_flow():
    job = st.session_state.get("job")
    if job is not None:
        try:
            job.stop()
        except Exception:
            pass
    for k in _FLOW_KEYS:
        st.session_state[k] = _DEFAULTS[k]


def _render_deep_progress(company, person, mode_key, title, doc_id, baike_data, industry_label):
    """深度检索：启动后台任务并轮询进度，提供暂停/继续/停止。

    MCP 查询不在这里做：它是付费数据源，由 DeepJob 在检索流程最后（网页检索完成后）执行。
    """
    job = st.session_state.job
    if job is None:
        with st.spinner("启动深度检索…"):
            hours = int(st.session_state.get("deep_hours", 2))
            job = orchestrator.DeepJob(title, doc_id, mode_key, company, person,
                                       baike_data,
                                       max_seconds=hours * 3600,
                                       industry=industry_label,
                                       use_mcp=st.session_state.use_mcp)
            st.session_state.job = job
            job.start()

    p = job.progress()
    status = p.get("status", "…")
    st.subheader("深度检索运行中")
    st.write(f"状态：**{status}**　|　第 {p.get('round', 0)} 轮　|　"
             f"已抓 **{p.get('found', 0)}** 条（去重 {p.get('unique', 0)}）　|　"
             f"观点 {p.get('viewpoints', 0)} 条　|　"
             f"大事记 {p.get('events', 0)} 条　|　"
             f"错误 {p.get('errors', 0)}　|　跳过垃圾页 {p.get('skipped_junk', 0)}　|　"
             f"跳过 robots {p.get('skipped_robots', 0)}　|　域名退避 {p.get('skipped_blocked', 0)}")
    if p.get("current"):
        st.caption(f"当前：{p['current']}")

    log_file = logger.log_path(doc_id)
    with st.expander("运行日志（实时刷新）"):
        if log_file.exists():
            lines = log_file.read_text(encoding="utf-8").splitlines()[-40:]
            st.code("\n".join(lines), language="log")
            st.caption("合规事件已内联为 `compliance=…` 字段，grep `compliance=` 即可审计。")
        else:
            st.caption("暂无日志。")

    if job.result:
        st.session_state.result = job.result
        st.session_state.doc_id = doc_id
        st.rerun()
    elif job.error or status == "stopped":
        if job.error:
            st.error(f"深度检索出错：{job.error}")
        else:
            st.info("已停止。")
        if st.button("开始新查询"):
            _reset_flow()
            st.rerun()
    else:
        col1, col2, col3 = st.columns(3)
        col1.button("暂停", on_click=job.pause)
        col2.button("继续", on_click=job.resume)
        col3.button("停止", on_click=job.stop)
        st.markdown('<meta http-equiv="refresh" content="4">', unsafe_allow_html=True)


mode = st.radio("查询维度", ["查企业", "查人"], horizontal=True)
if st.session_state.mode != mode:
    st.session_state.mode = mode
    _reset_flow()

st.radio("搜索深度", ["正常", "深度"], horizontal=True, key="depth",
         help="正常：快抓一轮；深度：多线程拟人慢速深挖，可跑数小时（后台运行，可暂停/停止）")

if st.session_state.depth == "深度":
    st.selectbox("深度检索时长（小时）", [1, 2, 4, 8, 12], key="deep_hours",
                 help="深度检索最多运行多久后温柔收尾；实际可能因材料耗尽或管理 AI 判定提前完成")

st.toggle("启用企查查 MCP", value=False, key="use_mcp",
          help="开启后调用企查查 MCP 查询工商 / 风险 / 知产 / 经营等结构化数据（会产生数据源费用）；"
               "关闭时仅用网页搜索 + 百度百科 + 大模型整合")

# 账本识别开关（默认开）：观点/立场 + 大事记；深度检索抓正文时增量识别对应账本
_LEDGER_TOGGLES = (
    ("use_stance", "识别观点/立场（观点账本 + 时间线）", "stance",
     "深度检索抓正文时，逐条识别目标公开的观点/立场（工作方向、政治/经济/社会观点等），"
     "合成「观点时间线 + 分领域时间线 + 观点演变」；只采用公开、有出处的言论，"
     "不做立场评价、不推断。默认开，可关闭。"),
    ("use_events", "识别大事记（事件时间线）", "events",
     "深度检索抓正文时，逐条识别带日期的事实事件，合成「大事记」章节；"
     "只收公开、有出处的事实，不做评价。每条正文多一次 LLM 调用，默认开，可关闭。"),
)
for _key, _label, _attr, _help in _LEDGER_TOGGLES:
    setattr(settings.crawl, _attr,
            st.toggle(_label, value=getattr(settings.crawl, _attr), key=_key, help=_help))

company_only = mode == "查企业"
stage = st.session_state.stage


# ============================ 阶段 input：输入 + 百科/AI 消歧 ============================
if stage == "input":
    if company_only:
        raw = st.text_input("企业名称", key="inp_company",
                            placeholder="如：腾讯 / 深圳市腾讯计算机系统有限公司")
        btn_key, spinner = "search_company", "百度百科 + AI 消歧中…"
    else:
        raw = st.text_input("人名 + 企业名", key="inp_person",
                            placeholder="如：马化腾 腾讯（空格分隔）")
        btn_key, spinner = "search_person", "百度百科 + AI 实体解析中…"

    if st.button("搜索", type="primary", key=btn_key):
        if not raw.strip():
            st.warning("请先输入")
        else:
            with st.spinner(spinner):
                res = (entity_resolver.resolve_company_keyword(raw.strip())
                       if company_only
                       else entity_resolver.resolve(raw.strip()))
            if "error" in res:
                st.warning(res["error"])
            else:
                st.session_state.resolution = res
                r = res["result"]
                st.session_state.final_company = r["company"]["canonical"]
                if not company_only:
                    st.session_state.final_person = r["person"]["canonical"]
                st.session_state.pending = list(r.get("uncertainties", []))
                st.session_state.stage = "confirming"
                st.rerun()


# ============================ 阶段 confirming：逐项确认不确定项 ============================
elif stage == "confirming":
    r = st.session_state.resolution["result"]
    st.subheader("实体解析结果")
    if not company_only:
        p = r.get("person", {})
        st.write(f"人员：**{st.session_state.final_person}**（置信度 {p.get('confidence', '?')}）")
    c = r.get("company", {})
    st.write(f"企业：**{st.session_state.final_company}**（置信度 {c.get('confidence', '?')}）")
    if r.get("relation"):
        st.write(f"关系：{r['relation']}")

    pending = st.session_state.pending
    if pending:
        u = pending[0]
        field = u.get("field", "company")
        st.info(f"需要确认（{field}）：{u.get('reason', '')}")
        options = u.get("options") or []
        if options:
            choice = st.selectbox("请选择", options)
            col1, col2 = st.columns(2)
            if col1.button("确认此选项", type="primary"):
                if field == "person":
                    st.session_state.final_person = choice
                else:
                    st.session_state.final_company = choice
                st.session_state.pending = pending[1:]
                st.rerun()
            if col2.button("跳过此项"):
                st.session_state.pending = pending[1:]
                st.rerun()
        else:
            manual = st.text_input("无候选选项，请手动输入正确值", key="confirm_manual")
            if st.button("确认", type="primary"):
                if field == "person":
                    st.session_state.final_person = manual.strip()
                else:
                    st.session_state.final_company = manual.strip()
                st.session_state.pending = pending[1:]
                st.rerun()
        if st.button("跳过剩余全部确认，直接查询"):
            st.session_state.pending = []
            st.rerun()
    else:
        st.session_state.stage = "selecting"
        st.rerun()


# ============================ 阶段 selecting：解析企业候选（确认后才调企查查） ============================
elif stage == "selecting":
    if not st.session_state.use_mcp:
        # 未启用企查查 MCP：直接采用消歧得到的规范企业名，跳过候选解析
        st.session_state.company = st.session_state.final_company
        if not company_only:
            st.session_state.person = st.session_state.final_person
        st.session_state.stage = "querying"
        st.rerun()

    if not st.session_state.candidates:
        with st.spinner("正在解析企业…"):
            st.session_state.candidates = orchestrator.resolve_company(
                st.session_state.final_company
            )
        st.rerun()

    candidates = st.session_state.candidates
    if not candidates:
        st.warning(f"未找到企业「{st.session_state.final_company}」，请重新输入")
        if st.button("重新输入"):
            _reset_flow()
            st.rerun()
    elif len(candidates) == 1:
        st.session_state.company = candidates[0]["name"]
        if not company_only:
            st.session_state.person = st.session_state.final_person
        st.session_state.stage = "querying"
        st.rerun()
    else:
        st.subheader("找到多个候选企业，请选择：")
        labels = [f"{c['name']}（{c['code']}）" for c in candidates]
        choice = st.selectbox("选择企业", labels)
        if st.button("确认并查询", type="primary"):
            st.session_state.company = candidates[labels.index(choice)]["name"]
            if not company_only:
                st.session_state.person = st.session_state.final_person
            st.session_state.stage = "querying"
            st.rerun()


# ============================ 阶段 querying：查详情 + 整合 + 展示 ============================
elif stage == "querying":
    company = st.session_state.company
    mcp_note = "" if st.session_state.use_mcp else " · 未启用企查查 MCP（仅网页来源）"
    st.info(f"已选定企业：**{company}**"
            + (f" · 人员：**{st.session_state.person}**" if not company_only else "")
            + mcp_note)

    if st.session_state.result is None:
        deep = st.session_state.depth == "深度"
        mode_key = "company" if company_only else "person"
        # 行业专业检索：消歧时 AI 自动识别行业（纯自动，无 UI 步骤），识别失败为「其他」
        resolution_result = (st.session_state.resolution or {}).get("result") or {}
        industry_label = industry.normalize(resolution_result.get("industry"))

        if company_only:
            title, doc_id = company, output.make_doc_id(company)
            person, baike_data = None, None
        else:
            person = st.session_state.person
            title = f"{person}（{company}）"
            doc_id = output.make_doc_id(f"{person}_{company}")
            baike_data = {
                "person": st.session_state.resolution.get("person_baike"),
                "company": st.session_state.resolution.get("company_baike"),
            }

        if deep:
            _render_deep_progress(company, person, mode_key, title, doc_id,
                                  baike_data, industry_label)
        else:
            with st.spinner("AI 规划搜索关键词…"):
                queries = llm.plan_searches(person or company, entity_type=mode_key)
            # 行业专业检索方向（官网/论文库定向 + 通用关键词），与 AI 关键词一同搜索
            ind_queries = (industry.queries(person or company, industry_label, mode_key)
                           if settings.crawl.industry else [])
            queries = list(queries) + [q for q in ind_queries if q not in queries]
            with st.spinner("网页搜索聚合…"):
                web = orchestrator.search_web(queries)
            raw_data = {}
            if st.session_state.use_mcp:
                with st.spinner("企查查补充查询…"):
                    raw_data = (orchestrator.fetch_company_details(company) if company_only
                                else orchestrator.fetch_person_details(company, person))
            with st.spinner("正在整合…"):
                markdown = llm.integrate(title, raw_data, mode=mode_key,
                                         baike=baike_data, web=web)

            output.save_report(doc_id, title, raw_data, markdown, web=web)
            st.session_state.result = markdown
            st.session_state.doc_id = doc_id

    if st.session_state.result is not None:
        st.markdown(st.session_state.result)
        # 场景简报（独立文件，不改原报告）；不存在则跳过
        cur_doc_id = st.session_state.get("doc_id")
        brief_path = Path(settings.paths.brief_dir) / f"{cur_doc_id}_brief.md" if cur_doc_id else None
        if brief_path and brief_path.exists():
            brief_text = brief_path.read_text(encoding="utf-8")
            with st.expander(f"场景简报（{brief.scenario_label(settings.brief.scenario)}）", expanded=False):
                st.markdown(brief_text)
                st.download_button(
                    "下载简报 Markdown",
                    data=brief_text,
                    file_name=f"{cur_doc_id}_brief.md",
                    mime="text/markdown",
                )
        col1, col2 = st.columns([1, 3])
        col1.download_button(
            "下载 Markdown",
            data=st.session_state.result,
            file_name=f"{st.session_state.doc_id}.md",
            mime="text/markdown",
        )
        if col2.button("开始新查询"):
            _reset_flow()
            st.rerun()
