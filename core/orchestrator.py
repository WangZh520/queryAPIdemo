"""调度器：企业解析（多候选）+ 按模式（查企业/查人）查询核心工具集 + 深度检索后台任务。"""
import json
import threading
from pathlib import Path

from config import settings
from core import brief, crawler, logger, mcp_client, output, pipeline, search

_TOOLS_PATH = Path(__file__).resolve().parent.parent / "query_tools.json"
_TOOLS_CACHE: dict | None = None


def _load_config() -> dict:
    """读取 query_tools.json（模块级缓存：改配置后需重启进程生效）。"""
    global _TOOLS_CACHE
    if _TOOLS_CACHE is not None:
        return _TOOLS_CACHE
    if not _TOOLS_PATH.exists():
        return {}
    try:
        _TOOLS_CACHE = json.loads(_TOOLS_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return _TOOLS_CACHE


def _detail_tools(mode: str) -> list:
    return _load_config().get(mode, {}).get("detail_tools", [])


def _build_calls(tools: list, company_name: str, person_name: str | None = None) -> list:
    """把工具清单填成实际调用：企业维度只传 searchKey，人维度加 personName。"""
    calls = []
    for t in tools:
        params = {"searchKey": company_name}
        if person_name:
            params["personName"] = person_name
        calls.append({"server": t["server"], "tool": t["tool"], "params": params})
    return calls


def resolve_company(keyword: str) -> list[dict]:
    """企业解析：输入关键词，返回候选企业列表 [{name, code}]。"""
    cfg = _load_config()
    resolve = cfg.get("resolve_tool")
    if not resolve:
        return []

    result = mcp_client.query(
        [{"server": resolve["server"], "tool": resolve["tool"], "params": {"searchKey": keyword}}]
    )
    texts = result.get(resolve["server"], {}).get(resolve["tool"], [])
    if not texts:
        return []

    try:
        data = json.loads(texts[0])
    except json.JSONDecodeError:
        return []

    info = data.get("企业信息", [])
    # 唯一精确匹配时「企业信息」是单个对象，多候选时是数组，统一成列表
    if isinstance(info, dict):
        info = [info]
    if not isinstance(info, list):
        return []

    candidates = []
    for c in info:
        candidates.append(
            {"name": c.get("企业名称", ""), "code": c.get("统一社会信用代码", "")}
        )
    return candidates


def fetch_company_details(company_name: str) -> dict:
    """企业维度：用完整企业名称查询核心详情工具集。"""
    tools = _detail_tools("company")
    if not tools:
        return {}
    return mcp_client.query(_build_calls(tools, company_name))


def fetch_person_details(company_name: str, person_name: str) -> dict:
    """人维度：用「完整企业名 + 人名」双参数查询核心人员工具集。"""
    tools = _detail_tools("person")
    if not tools:
        return {}
    return mcp_client.query(_build_calls(tools, company_name, person_name=person_name))


def search_web(queries: list[str]) -> list[dict]:
    """按 AI 规划的关键词做百度搜索聚合，返回 [{query, results:[{title,url,snippet}]}]。"""
    grouped = search.search_many(queries)
    return [{"query": q, "results": grouped.get(q, [])} for q in queries]


class DeepJob:
    """深度检索后台任务：多线程拟人抓取 → 深度整合 → 落盘。UI 轮询 progress()。"""

    def __init__(self, title: str, doc_id: str, mode: str, company: str,
                 person: str | None, baike: dict | None, raw_data: dict | None = None,
                 max_seconds: float | None = None, industry: str = "其他",
                 use_mcp: bool = False):
        self.title = title
        self.doc_id = doc_id
        self.mode = mode
        self.company = company
        self.person = person
        self.baike = baike
        self.raw_data = raw_data or {}
        self.use_mcp = use_mcp  # 付费数据源开关：检索流程最后才查企查查

        entity = person or company
        entity_type = "person" if mode == "person" else "company"
        self.crawler = crawler.DeepCrawler(entity, entity_type, doc_id, max_seconds=max_seconds,
                                           industry=industry)

        self._thread = None
        self.result = None
        self.brief_md = None
        self.error = None

    def start(self):
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self):
        log = logger.get_run_logger(self.doc_id)
        try:
            material = self.crawler.run()
            prog = self.crawler.get_progress()
            if prog.get("status") == "stopped":
                log.info("用户停止，不整合、不落盘")
                return  # 用户停止，不整合、不落盘

            # 付费数据源阶段（检索流程最后）：网页检索完成后、整合前，开关打开才查企查查
            raw_data = self.raw_data
            if self.use_mcp:
                log.info("检索流程最后：企查查 MCP 结构化补充…")
                try:
                    raw_data = (fetch_company_details(self.company) if self.mode == "company"
                                else fetch_person_details(self.company, self.person))
                except Exception as e:  # noqa: BLE001
                    log.warning(f"企查查补充查询失败，继续用网页材料整合：{e}")
                    raw_data = {}

            log.info("抓取完成，开始深度整合（map-reduce）…")
            viewpoints = self.crawler.get_viewpoints()
            events_list = self.crawler.get_events()
            md = pipeline.finalize_deep(self.title, raw_data, self.mode, self.baike,
                                        material, viewpoints=viewpoints, events=events_list)
            output.save_report(self.doc_id, self.title, raw_data, md, web=material)
            # 报告提炼层（增量步骤）：在既有报告落盘后生成场景简报；失败不影响主流程
            if settings.brief.enabled:
                try:
                    log.info(f"开始生成场景简报（{brief.scenario_label(settings.brief.scenario)}）…")
                    bmd = brief.build_for_doc(self.doc_id, settings.brief.scenario)
                    if bmd:
                        self.brief_md = bmd
                        log.info(f"场景简报已生成 doc_id={self.doc_id}_brief")
                    else:
                        log.warning("场景简报生成失败/为空，保留原报告")
                except Exception as e:  # noqa: BLE001
                    log.warning(f"场景简报生成异常（不影响报告）：{e}")
            self.result = md
            log.info(f"深度检索完成 doc_id={self.doc_id}")
        except Exception as e:  # noqa: BLE001
            self.error = str(e)
            self.crawler.mark_error(str(e))
            log.exception(f"深度检索失败：{e}")

    def progress(self) -> dict:
        return self.crawler.get_progress()

    def is_done(self) -> bool:
        return self.crawler.is_done() or self.result is not None or self.error is not None

    def stop(self):
        self.crawler.stop()

    def pause(self):
        self.crawler.pause()

    def resume(self):
        self.crawler.resume()
