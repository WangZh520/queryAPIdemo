"""Web 端后台任务：把「正常版」与「深度版」检索流程包装成可轮询的任务对象。

- NormalJob：复用 app.py 正常版流程（规划 → 网页检索 → 企查查补充 → 整合 → 落盘），
  在后台线程执行，并把当前阶段 / 关键词 / 日志暴露给前端轮询；
- DeepHandle：包装 orchestrator.DeepJob（多线程深度抓取 + map-reduce 整合 + 场景简报），
  暴露 crawler 的实时进度与暂停 / 继续 / 停止控制。

两个任务都只做调度与状态记录，核心逻辑全部沿用 core/ 现有模块，不改动原有链路。
"""
import threading
import time
import uuid
from datetime import datetime

from config import settings
from core import industry, llm, logger, orchestrator, output

MAX_LOG_LINES = 80


def _tail_log(doc_id: str, max_lines: int = MAX_LOG_LINES) -> list[str]:
    """读取某次运行日志文件的末尾若干行（文件不存在 / 读失败返回空列表）。"""
    try:
        path = logger.log_path(doc_id)
        if not path.exists():
            return []
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        return lines[-max_lines:]
    except Exception:  # noqa: BLE001 —— 日志读取失败不影响任务
        return []


def _stage_defs(use_mcp: bool) -> list[dict]:
    stages = [
        {"key": "plan", "label": "AI 规划搜索", "detail": "生成多维度搜索关键词"},
        {"key": "search", "label": "多引擎网页检索", "detail": "聚合公开网页结果"},
    ]
    if use_mcp:
        stages.append({"key": "mcp", "label": "企查查补充", "detail": "MCP 结构化数据（付费）"})
    stages += [
        {"key": "integrate", "label": "AI 整合生成", "detail": "把材料整合为结构化报告"},
        {"key": "save", "label": "落盘归档", "detail": "保存母版 / 完全版 / 索引"},
    ]
    for s in stages:
        s["status"] = "pending"
    return stages


class _BaseJob:
    kind = "normal"

    def __init__(self, payload: dict):
        self.id = uuid.uuid4().hex[:12]
        self.mode = payload.get("mode") or "company"
        self.mode_key = "company" if self.mode == "company" else "person"
        self.company = (payload.get("company") or "").strip()
        self.person = (payload.get("person") or "").strip() or None
        self.baike = payload.get("baike")
        self.use_mcp = bool(payload.get("use_mcp"))
        self.title = payload.get("title") or (
            self.company if self.mode_key == "company" else f"{self.person}（{self.company}）"
        )
        seed = self.company if self.mode_key == "company" else f"{self.person}_{self.company}"
        self.doc_id = output.make_doc_id(seed)
        self.created_at = datetime.now().isoformat(timespec="seconds")
        self._start = time.monotonic()
        self.status = "running"
        self.error = None
        self.result = None
        self.brief_md = None
        self.queries: list[str] = []
        self.stage = "init"
        self.stage_label = "准备中"
        self._lock = threading.Lock()

    def elapsed(self) -> float:
        return round(time.monotonic() - self._start, 1)

    def _tail(self) -> list[str]:
        return _tail_log(self.doc_id)

    def start(self):  # pragma: no cover - 子类实现
        raise NotImplementedError

    def pause(self):
        pass

    def resume(self):
        pass

    def stop(self):
        pass

    def snapshot(self) -> dict:
        raise NotImplementedError


class NormalJob(_BaseJob):
    """正常版：单轮快抓 + 一次整合（与 app.py 的 querying 分支一致）。"""

    kind = "normal"

    def __init__(self, payload: dict):
        super().__init__(payload)
        self.industry_label = industry.normalize(payload.get("industry"))
        self.stages = _stage_defs(self.use_mcp)
        self._thread = None

    # ---------- 控制 ----------
    def start(self):
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _mark(self, key: str, detail: str | None = None):
        with self._lock:
            hit = False
            for s in self.stages:
                if s["key"] == key:
                    s["status"] = "active"
                    if detail:
                        s["detail"] = detail
                    self.stage = key
                    self.stage_label = s["label"]
                    hit = True
                elif not hit and s["status"] == "pending":
                    s["status"] = "done"

    def _finish_stage(self):
        with self._lock:
            for s in self.stages:
                if s["status"] in ("active", "pending"):
                    s["status"] = "done"

    # ---------- 主流程 ----------
    def _run(self):
        log = logger.get_run_logger(self.doc_id)
        try:
            entity = self.person or self.company
            log.info(f"正常版检索启动 entity={entity!r} mode={self.mode_key} doc_id={self.doc_id}")

            # 1. 规划搜索关键词 + 行业专业检索方向
            self._mark("plan", "AI 规划搜索关键词…")
            queries = llm.plan_searches(entity, entity_type=self.mode_key)
            ind_queries = (industry.queries(entity, self.industry_label, self.mode_key)
                           if settings.crawl.industry else [])
            queries = list(queries) + [q for q in ind_queries if q not in queries]
            with self._lock:
                self.queries = list(queries)
            log.info(f"规划完成：{len(queries)} 个关键词")

            # 2. 网页搜索聚合
            self._mark("search", f"正在聚合 {len(queries)} 个关键词的网页结果…")
            web = orchestrator.search_web(queries)
            total_hits = sum(len(g.get("results") or []) for g in web)
            log.info(f"网页检索完成：{len(web)} 组，共 {total_hits} 条结果")

            # 3. 企查查 MCP 补充（付费数据源，可选）
            raw_data: dict = {}
            if self.use_mcp:
                self._mark("mcp", "调用企查查 MCP 工具集…")
                try:
                    raw_data = (orchestrator.fetch_company_details(self.company)
                                if self.mode_key == "company"
                                else orchestrator.fetch_person_details(self.company, self.person))
                    log.info(f"企查查补充完成：{len(raw_data)} 个 server")
                except Exception as e:  # noqa: BLE001 —— 补充数据失败不阻塞主流程
                    log.warning(f"企查查补充查询失败，继续用网页材料整合：{e}")
                    raw_data = {}

            # 4. AI 整合
            self._mark("integrate", "AI 正在整合网页 + 百科材料…")
            markdown = llm.integrate(self.title, raw_data, mode=self.mode_key,
                                     baike=self.baike, web=web)

            # 5. 落盘
            self._mark("save", "保存母版 / 完全版 / 索引…")
            output.save_report(self.doc_id, self.title, raw_data, markdown, web=web)
            log.info(f"正常版检索完成 doc_id={self.doc_id}")

            with self._lock:
                self.result = markdown
                self.status = "done"
                self.stage = "done"
                self.stage_label = "完成"
            self._finish_stage()
        except Exception as e:  # noqa: BLE001
            log.exception(f"正常版检索失败：{e}")
            with self._lock:
                self.error = f"{type(e).__name__}: {e}"
                self.status = "error"
                self.stage_label = "失败"

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "id": self.id,
                "kind": "normal",
                "status": self.status,
                "stage": self.stage,
                "stage_label": self.stage_label,
                "stages": [dict(s) for s in self.stages],
                "queries": list(self.queries),
                "logs": self._tail(),
                "result": self.result,
                "brief": self.brief_md,
                "error": self.error,
                "doc_id": self.doc_id,
                "title": self.title,
                "mode": self.mode_key,
                "person": self.person,
                "company": self.company,
                "created_at": self.created_at,
                "elapsed": self.elapsed(),
            }


class DeepHandle(_BaseJob):
    """深度版：包装 orchestrator.DeepJob（后台线程 + 实时进度 + 暂停/继续/停止）。"""

    kind = "deep"

    def __init__(self, payload: dict):
        super().__init__(payload)
        self.hours = float(payload.get("hours") or 2)
        self.industry_label = industry.normalize(payload.get("industry"))
        # 账本开关（与 app.py 一致：在启动前写入 settings，crawler 运行时读取）
        settings.crawl.stance = bool(payload.get("use_stance", settings.crawl.stance))
        settings.crawl.events = bool(payload.get("use_events", settings.crawl.events))
        self.paused = False
        self.job = orchestrator.DeepJob(
            self.title, self.doc_id, self.mode_key, self.company, self.person,
            self.baike, max_seconds=self.hours * 3600, industry=self.industry_label,
            use_mcp=self.use_mcp,
        )

    def start(self):
        self.job.start()

    def pause(self):
        if self.status == "running":
            self.paused = True
            self.job.pause()

    def resume(self):
        if self.status == "running":
            self.paused = False
            self.job.resume()

    def stop(self):
        self.job.stop()

    def _settle(self):
        """根据 DeepJob 结果 / crawler 状态更新任务状态。"""
        if self.status != "running":
            return
        if self.job.result is not None:
            self.result = self.job.result
            self.brief_md = self.job.brief_md
            self.status = "done"
            return
        if self.job.error:
            self.error = self.job.error
            self.status = "error"
            return
        p = self.job.progress()
        ps = p.get("status") or ""
        if ps == "stopped":
            self.status = "stopped"
        elif ps == "error":
            self.error = p.get("error") or "深度检索失败"
            self.status = "error"
        elif ps == "planning":
            self.stage, self.stage_label = "plan", "AI 规划深度检索关键词"
        elif ps == "crawling":
            self.stage, self.stage_label = "crawling", "多线程深度抓取中"
        elif ps == "done":
            self.stage, self.stage_label = "integrate", "AI 整合 / 核验 / 简报生成中"
        elif ps == "idle":
            self.stage, self.stage_label = "init", "准备中"

    def snapshot(self) -> dict:
        self._settle()
        p = self.job.progress()
        with self._lock:
            status = self.status
        return {
            "id": self.id,
            "kind": "deep",
            "status": status,
            "stage": self.stage,
            "stage_label": self.stage_label,
            "paused": self.paused,
            "hours": self.hours,
            "progress": p,
            "queries": [],
            "logs": self._tail(),
            "result": self.result,
            "brief": self.brief_md,
            "error": self.error,
            "doc_id": self.doc_id,
            "title": self.title,
            "mode": self.mode_key,
            "person": self.person,
            "company": self.company,
            "created_at": self.created_at,
            "elapsed": self.elapsed(),
        }
