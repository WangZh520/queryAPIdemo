"""独立深度检索跑批脚本（不依赖 Streamlit，后台跑 N 小时）。

用法：
    python run_deep.py "深圳市腾讯计算机系统有限公司" company 2.0 [--mcp]

- `--mcp`：网页检索结束后（检索流程最后）才解析企业并查询企查查结构化补充，注入最终报告（默认关）。
- 跑满 N 小时（或自然跑完）后温柔收尾（stop），并把已抓材料做 map-reduce 整合、落盘。
- 进度写 stdout（重定向到日志），每 60 秒一行；checkpoint 每轮写 data/raw/{doc_id}/progress.json。
"""
import sys
import threading
import time
import traceback

from config import settings
from core import browser, brief, crawler, industry, logger, orchestrator, output, pipeline


def _fetch_mcp(entity: str, entity_type: str) -> tuple[dict, str]:
    """解析企业并查询企查查 MCP 结构化补充，返回 (raw_data, 选中的企业全称)。

    批处理无 UI 确认，自动取首个候选企业；人维度用「企业全称 + 人名」双参数。任何失败返回 ({}, "")。
    """
    if entity_type == "person":
        parts = entity.split()
        person = parts[0] if parts else ""
        company_kw = " ".join(parts[1:])
    else:
        person = None
        company_kw = entity
    if not company_kw:
        return {}, ""
    try:
        candidates = orchestrator.resolve_company(company_kw)
        if not candidates:
            return {}, ""
        company_name = candidates[0].get("name") or ""
        if not company_name:
            return {}, ""
        if entity_type == "person":
            return orchestrator.fetch_person_details(company_name, person), company_name
        return orchestrator.fetch_company_details(company_name), company_name
    except Exception:  # noqa: BLE001
        return {}, ""


def main() -> None:
    argv = [a for a in sys.argv[1:] if a != "--mcp"]
    with_mcp = "--mcp" in sys.argv[1:]
    entity = argv[0] if len(argv) > 0 else "深圳市腾讯计算机系统有限公司"
    entity_type = argv[1] if len(argv) > 1 else "company"   # company / person
    hours = float(argv[2]) if len(argv) > 2 else 2.0

    mode = entity_type
    title = entity
    doc_id = output.make_doc_id(entity)
    budget = hours * 3600.0

    log = logger.get_run_logger(doc_id)
    log.info(f"run_deep 启动 entity={entity!r} type={entity_type} doc_id={doc_id} budget={hours}h mcp={with_mcp}")

    # 启动自检：确认 chromium 内核可用，避免跑满时长后才发现浏览器起不来
    try:
        hb = browser.create_browser()
        hb.close()
        log.info("chromium 自检 OK")
    except Exception as e:  # noqa: BLE001
        log.error(f"chromium 自检失败：{e}")
        traceback.print_exc()
        sys.exit(2)

    # 行业专业检索：自动识别行业（批处理无消歧环节，百科 + LLM 独立识别；失败为「其他」）
    ind_entity = entity.split()[0] if entity_type == "person" and entity.split() else entity
    ind_label = "其他"
    if settings.crawl.industry:
        ind_label = industry.detect_industry(ind_entity, entity_type)
        log.info(f"行业识别：{ind_label}（检索名={ind_entity!r}）")

    c = crawler.DeepCrawler(entity, entity_type, doc_id, max_seconds=budget,
                            industry=ind_label, industry_entity=ind_entity)
    box: dict = {}

    def _run():
        try:
            box["material"] = c.run()
        except Exception as e:  # noqa: BLE001
            box["error"] = str(e)
            log.exception(f"抓取阶段异常：{e}")
        box["done"] = True

    t = threading.Thread(target=_run, daemon=True)
    t.start()

    deadline = time.monotonic() + budget
    last_log = 0.0
    while time.monotonic() < deadline and not c.is_done():
        time.sleep(5)
        now = time.monotonic()
        if now - last_log >= 60:
            p = c.get_progress()
            log.info(f"进度 {time.strftime('%H:%M:%S')} status={p.get('status')} "
                     f"round={p.get('round')} found={p.get('found')} uniq={p.get('unique')} "
                     f"vp={p.get('viewpoints')} ev={p.get('events')} errors={p.get('errors')} junk={p.get('skipped_junk')} "
                     f"robots={p.get('skipped_robots')} blocked={p.get('skipped_blocked')} "
                     f"| {p.get('current', '')[:40]}")
            last_log = now

    if not c.is_done():
        log.info("达到时长上限，温柔收尾（stop）…")
        c.stop()

    t.join()
    material = box.get("material") or []
    status = c.get_progress().get("status")
    log.info(f"抓取结束 status={status} material={len(material)} 条")

    if box.get("error"):
        log.error(f"抓取阶段出错：{box['error']}")

    # 付费数据源阶段（检索流程最后）：网页检索完成后才查企查查，失败不影响整合
    raw_data: dict = {}
    if with_mcp:
        log.info("检索流程最后：企查查 MCP 结构化补充…")
        raw_data, mcp_company = _fetch_mcp(entity, entity_type)
        if raw_data:
            log.info(f"企查查 MCP 查询完成：公司={mcp_company!r}，{len(raw_data)} 个 server")
        else:
            log.warning("企查查 MCP 查询为空/失败，继续仅用网页搜索")

    log.info("开始深度整合（map-reduce）…")
    try:
        viewpoints = c.get_viewpoints()
        events_list = c.get_events()
        log.info(f"观点账本 {len(viewpoints)} 条，大事记账本 {len(events_list)} 条")
        md = pipeline.finalize_deep(title, raw_data, mode, None, material,
                                    viewpoints=viewpoints, events=events_list)
    except Exception:  # noqa: BLE001
        log.exception("整合阶段出错")
        md = (f"# 整合失败：{entity}\n\n（整合阶段出错，原始材料已存 raw）\n\n"
              f"```\n{traceback.format_exc()[:2000]}\n```")

    output.save_report(doc_id, title, raw_data, md, web=material)
    log.info(f"完成 doc_id={doc_id} → data/final/{doc_id}.md")

    # 报告提炼层（增量步骤，失败不影响原报告）：按场景生成独立简报 _brief.md
    if settings.brief.enabled:
        try:
            log.info(f"开始生成场景简报（{brief.scenario_label(settings.brief.scenario)}）…")
            bmd = brief.build_for_doc(doc_id, settings.brief.scenario)
            if bmd:
                log.info(f"场景简报完成 → data/briefs/{doc_id}_brief.md")
            else:
                log.warning("场景简报生成失败/为空，保留原报告")
        except Exception as e:  # noqa: BLE001
            log.warning(f"场景简报生成异常（不影响报告）：{e}")


if __name__ == "__main__":
    main()
