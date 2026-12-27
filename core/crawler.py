"""深度抓取循环：多线程 + 全局限速 + 断点续跑，供「深度版」使用。

与正常版（一次性 `search.search_many`）不同，深度版要跑十几个小时，因此：
- 用多个工作线程并行「搜一个方向 → 抓正文」，方向间重叠推进；
- 用全局 `RateLimiter` 控制整体请求频率（避免并发触发搜索反爬）；
- 支持暂停 / 继续 / 停止（`threading.Event`）；
- 每轮写 checkpoint（`data/raw/{doc_id}/progress.json`），中断后重跑可续。
"""
import difflib
import json
import queue
import random
import threading
import time
import traceback
from pathlib import Path

from config import settings
from core import (browser, content_filter, domain_repo, events, industry, llm, logger, robots,
                  search, source_grade, stance)
from core.backoff import DomainBackoff, host_from_url, retry_after_seconds
from core.industry import fixed_domains as _fixed_domains
from core.search import deepseek

def _similarity(a: str, b: str) -> float:
    """两个关键词的字符级相似度（0~1），先去空白；近义去重阈值见 settings.crawl.near_dup_threshold。"""
    """两个关键词的字符级相似度（0~1），先去空白；容忍「加字 / 换字」的近义改写。"""
    a = "".join(a.split())
    b = "".join(b.split())
    if not a or not b:
        return 0.0
    return difflib.SequenceMatcher(None, a, b).ratio()


class RateLimiter:
    """动态 / 未知域名的全局单通道限速。

    相邻两次请求间隔 = min_interval + 随机 [0, jitter] 秒（跨线程串行）；
    若传入 host 与 Crawl-delay，则在同一把锁内再保证该域名的间隔（不会脱管）。
    固定权威域名不走这里，走 HostRateLimiter（可按域名并行）。
    """

    def __init__(self, min_interval: float, jitter: float = 0.0):
        self.min_interval = max(0.0, min_interval)
        self.jitter = max(0.0, jitter)
        self.extra = 0.0          # 管理 AI 可动态追加的额外间隔（秒）
        self.calls = 0            # 累计限速的出站请求数（证明「每个请求都经过限速」）
        self._lock = threading.Lock()
        self._last = 0.0
        self._host_last: dict[str, float] = {}

    def wait(self, host: str | None = None, crawl_delay: float = 0.0):
        with self._lock:
            self.calls += 1
            now = time.monotonic()
            wait = self.min_interval + self.extra + random.uniform(0, self.jitter) - (now - self._last)
            if wait > 0:
                time.sleep(wait)
            if host and crawl_delay > 0:
                # 动态通道仍是单通道；域名的 Crawl-delay 只会让本通道更慢，不拖累固定域名
                host_wait = crawl_delay - (time.monotonic() - self._host_last.get(host, 0.0))
                if host_wait > 0:
                    time.sleep(host_wait)
                self._host_last[host] = time.monotonic()
            self._last = time.monotonic()

    def get_calls(self) -> int:
        with self._lock:
            return self.calls


class HostRateLimiter:
    """固定权威域名的按域名限速：不同域名可并行，同一域名仍保持最小间隔/Crawl-delay。

    不设全局锁；并发上限由 worker 数决定（默认 4），每个域名仍受
    max(min_interval, Crawl-delay) + 随机抖动约束，不会对单站形成突发压力。
    """

    def __init__(self, min_interval: float, jitter: float = 0.0):
        self.min_interval = max(0.0, min_interval)
        self.jitter = max(0.0, jitter)
        self.extra = 0.0
        self.calls = 0
        self._lock = threading.Lock()
        self._host_locks: dict[str, threading.Lock] = {}
        self._host_last: dict[str, float] = {}

    def wait(self, host: str, crawl_delay: float = 0.0):
        host = (host or "").lower().split(":")[0]
        with self._lock:
            self.calls += 1
            lock = self._host_locks.setdefault(host, threading.Lock())
        with lock:
            interval = max(self.min_interval, crawl_delay) + self.extra + random.uniform(0, self.jitter)
            now = time.monotonic()
            wait = interval - (now - self._host_last.get(host, 0.0))
            if wait > 0:
                time.sleep(wait)
            self._host_last[host] = time.monotonic()

    def get_calls(self) -> int:
        with self._lock:
            return self.calls


class DeepCrawler:
    """深度抓取器。run() 返回扁平材料列表 [{dimension, query, title, url, snippet, text}]。"""

    def __init__(self, entity: str, entity_type: str, doc_id: str,
                 max_seconds: float | None = None,
                 industry: str = "其他", industry_entity: str | None = None):
        self.entity = entity
        self.entity_type = entity_type
        self.doc_id = doc_id
        self.max_seconds = max_seconds  # 时长上限（秒）；None 表示不限（跑到扩词耗尽为止）
        self.industry = industry                  # 识别出的行业（行业专业检索用）
        self.industry_entity = industry_entity    # 行业检索填模板用名（默认同 entity）
        self.log = logger.get_run_logger(doc_id)

        self.workers = settings.crawl.workers
        self.pages = settings.crawl.pages
        self.fetch_text = settings.crawl.fetch_text
        self.expand = settings.crawl.expand
        self.max_retries = settings.crawl.max_retries
        self.retry_delay = settings.crawl.retry_delay
        self.retry_jitter = settings.crawl.retry_jitter
        self.max_per_domain = settings.crawl.max_per_domain
        self._limiter = RateLimiter(settings.crawl.min_interval, settings.crawl.jitter)
        # 固定权威域名：按域名限速、不同域名可并行（同一域名仍保持间隔）
        self._fixed_limiter = HostRateLimiter(settings.crawl.min_interval, settings.crawl.jitter)
        self._fixed_hosts = _fixed_domains()
        self._pool = browser.create_browser_pool()  # 拟人浏览器池（按线程懒加载）
        # 抓正文前先查 robots.txt（撞墙回头）；robots 请求走所属域名通道（首次每域一次）
        self._robots = robots.create_robots_cache(throttle=self._robots_throttle)
        # 按域名失败退避：403/429/503 或连接失败就停手、冷却该域名（撞墙回头，尊重 Retry-After）
        self._backoff = DomainBackoff(settings.crawl.fail_limit, settings.crawl.cooldown)

        self._stop = threading.Event()
        self._pause = threading.Event()
        self._pause.set()  # 初始不暂停

        self._seen = set()
        self._inflight: set[str] = set()          # 正在抓取的 URL（避免多 worker 重复抓同一链接）
        self._logged_delays: set[str] = set()     # 已记录过 crawl_delay 的域名（避免刷屏）
        self._domain_fetches: dict[str, int] = {}  # 单域名已抓正文数（防单站负担过重）
        self._material = []
        self._viewpoints = []          # 观点账本：增量识别的公开观点/立场记录
        self._viewpoint_keys = set()   # 观点去重键（claim|url|date）
        self._events = []              # 大事记账本：增量识别的带日期事实事件
        self._event_keys = set()       # 事件去重键（event|date|url）
        self._used_queries = set()   # 本次运行已搜过的「维度|关键词」，避免兜底扩词死循环
        self._supervisor_note = ""   # 管理 AI 提前收手的原因
        self._lock = threading.Lock()
        self._queue = queue.Queue()          # 普通种子方向队列 (dimension, query)
        self._industry_queue = queue.Queue() # 行业专业 / 通用权威库方向队列（与种子并行消费）
        self._turn = 0                       # 两条队列的轮转计数（公平交替，不偏袒）
        self._expand_lock = threading.Lock() # 扩词单线程化：避免并发计费 LLM 调用
        self._idle = 0                       # 当前空转等扩词的线程数（用于判定自然结束）
        self._wave = 0                       # 扩词轮次（原 round 语义）
        self._last_checkpoint = 0.0          # checkpoint 节流时间戳
        self._deadline = None                # 时长上限（monotonic 时间戳，None=不限）
        self._expand_exhausted = False       # 扩词已判定耗尽；无新材料前不再重复调 LLM
        self._expand_exhausted_len = 0       # 判定耗尽时的材料数

        self._status = "idle"
        # found = 实时原始收集数；unique = 去重后材料数（跑批日志 / UI 用）
        self._progress = {"status": "idle", "round": 0, "found": 0, "unique": 0, "fetched": 0,
                          "errors": 0, "skipped_junk": 0, "skipped_robots": 0,
                          "skipped_blocked": 0, "skipped_cap": 0, "viewpoints": 0, "events": 0,
                          "current": "", "done": 0, "total": 0}

        self._base = Path(settings.paths.raw_dir) / doc_id
        self._base.mkdir(parents=True, exist_ok=True)

    # ---------- 状态 / 控制 ----------

    def stop(self):
        self._stop.set()
        self._pause.set()  # 唤醒可能阻塞在 pause.wait() 的线程，让其看到 stop 标志退出

    def mark_error(self, msg: str = ""):
        self._set("error", error=msg)

    def pause(self):
        self._pause.clear()

    def resume(self):
        self._pause.set()

    def get_progress(self) -> dict:
        with self._lock:
            return dict(self._progress)

    def get_viewpoints(self) -> list[dict]:
        """返回已识别的观点账本（按时间排序的副本），供整合阶段合成时间线。"""
        with self._lock:
            return list(self._viewpoints)

    def get_events(self) -> list[dict]:
        """返回已识别的大事记账本（按时间排序的副本），供整合阶段合成事件时间线。"""
        with self._lock:
            return list(self._events)

    def is_done(self) -> bool:
        return self._status in ("done", "stopped", "error")

    def _set(self, status: str, **kw):
        with self._lock:
            self._status = status
            self._progress.update({"status": status, "last_update": time.time(), **kw})

    # ---------- checkpoint ----------

    def _checkpoint(self):
        with self._lock:
            data = {
                "status": self._status,
                "progress": dict(self._progress),
                "seen_urls": sorted(self._seen),
                "material": self._material,
                "viewpoints": self._viewpoints,
                "events": self._events,
                "used_queries": sorted(self._used_queries),
            }
        tmp = self._base / "progress.json"
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    def _restore(self) -> bool:
        """启动时读 checkpoint，恢复已抓 URL 与材料（跨进程续跑去重用）。"""
        cp = self._base / "progress.json"
        if not cp.exists():
            return False
        try:
            data = json.loads(cp.read_text(encoding="utf-8"))
            self._seen = set(data.get("seen_urls", []))
            self._material = list(data.get("material", []))
            self._viewpoints = list(data.get("viewpoints", []))
            self._events = list(data.get("events", []))
            self._used_queries = set(data.get("used_queries", []))
            with self._lock:
                self._viewpoint_keys = {self._viewpoint_key(v) for v in self._viewpoints}
                self._event_keys = {self._event_key(v) for v in self._events}
                self._progress["found"] = len(self._material)
                self._progress["unique"] = len(self._material)
                self._progress["viewpoints"] = len(self._viewpoints)
                self._progress["events"] = len(self._events)
            return True
        except (json.JSONDecodeError, OSError):
            return False

    # ---------- 主流程 ----------

    def run(self) -> list[dict]:
        self._restore()
        search.reset_stats()  # 审计口径按次：进程复用（Streamlit）时不吃上一次的计数
        logger.compliance(self.log, "config", "info",
                          entity=self.entity, type=self.entity_type,
                          workers=self.workers, min_interval=settings.crawl.min_interval,
                          jitter=settings.crawl.jitter, fail_limit=settings.crawl.fail_limit,
                          cooldown=settings.crawl.cooldown,
                          supervisor=settings.crawl.supervisor, stance=settings.crawl.stance,
                          deepseek=settings.search.deepseek)
        self.log.info(f"深度检索启动 entity={self.entity!r} type={self.entity_type}")
        try:
            self._set("planning", current="AI 规划深度检索关键词…")

            # 1. 规划种子关键词（分轮 → 扁平 (dimension, query)，去重后入队）
            rounds = llm.plan_search_deep(self.entity, self.entity_type)
            seeds = self._filter_queries(self._flatten(rounds))
            self.log.info(f"规划完成：{len(seeds)} 个种子方向")

            # 2. 行业专业/权威库方向放入独立队列：worker 在两条队列间**交替取任务**，
            #    两类方向真正并行推进、公平不偏袒——既不饿死行业方向，也不挤占常规种子。
            ind_items: list[tuple[str, str]] = []
            if settings.crawl.industry:
                ind_entity = self.industry_entity or self.entity
                ind_items = self._filter_queries(
                    industry.rounds(ind_entity, self.industry, self.entity_type))
                for item in ind_items:
                    self._industry_queue.put(item)
                self.log.info(f"行业专业检索（{industry.normalize(self.industry)}）"
                              f"注入 {len(ind_items)} 个方向（独立队列，与种子并行）")
            for item in seeds:
                self._queue.put(item)

            self._deadline = time.monotonic() + self.max_seconds if self.max_seconds else None
            total = len(seeds) + len(ind_items)
            self._set("crawling", round=0, total=total,
                      current=f"并行展开：{total} 个方向 × {self.workers} 线程")

            # 2. 启动工作线程：每个线程独立「搜一个方向 → 抓正文 → 入材料」，方向间并行
            threads = [threading.Thread(target=self._worker_loop, daemon=True)
                       for _ in range(self.workers)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()

            if self._stop.is_set():
                self._set("stopped")
            elif self._deadline is not None and time.monotonic() >= self._deadline:
                self._set("done", current=f"达到时长上限（{self.max_seconds:.0f} 秒）")
            elif self._supervisor_note:
                self._set("done", current=self._supervisor_note)
            else:
                self._set("done", current="抓取完成")
            self._checkpoint()
            self._log_compliance_summary()
            return list(self._material)
        finally:
            self._pool.close()
            # 域名账本先落盘：即使后续整合失败/被停止，本次记录与信号也不丢（评分由 pipeline 补写）
            domain_repo.flush()

    def _log_compliance_summary(self):
        """运行结束的合规汇总：一次 grep 即可核对是否守住底线。"""
        p = self.get_progress()
        logger.compliance(self.log, "summary", "info",
                          status=self._status,
                          robots=p.get("skipped_robots", 0),
                          blocked=p.get("skipped_blocked", 0),
                          cap=p.get("skipped_cap", 0),
                          junk=p.get("skipped_junk", 0),
                          errors=p.get("errors", 0),
                          viewpoints=p.get("viewpoints", 0),
                          events=p.get("events", 0),
                          rate_limited=self._limiter.get_calls() + self._fixed_limiter.get_calls(),
                          robots_fetch=self._robots.fetches,
                          resolve_requests=search.stats().get("resolve", 0),
                          material=p.get("unique", 0))

    def _next_task(self):
        """交替从两条队列取任务（行业/权威库 ↔ 普通种子），实现真正的并行推进。"""
        with self._lock:
            self._turn += 1
            prefer_ind = self._turn % 2 == 1
        order = ((self._industry_queue, self._queue) if prefer_ind
                 else (self._queue, self._industry_queue))
        for q in order:
            try:
                return q.get_nowait()
            except queue.Empty:
                continue
        return None

    def _pending(self) -> int:
        """两条队列的待处理任务总数。"""
        return self._queue.qsize() + self._industry_queue.qsize()

    def _is_fixed(self, domain: str) -> bool:
        """是否行业库登记的固定权威域名（含子域）。"""
        h = (domain or "").lower().split(":")[0]
        return any(h == d or h.endswith("." + d) for d in self._fixed_hosts)

    def _wait_lane(self, domain: str, crawl_delay: float = 0.0):
        """按域名选择限速通道：固定权威域名可按域名并行；动态域名走全局单通道。"""
        if self._is_fixed(domain):
            self._fixed_limiter.wait(domain, crawl_delay)
        else:
            self._limiter.wait(domain, crawl_delay)

    def _robots_throttle(self, origin: str):
        """robots.txt 请求也走所属域名通道（固定域名并行 / 动态域名全局单通道）。"""
        self._wait_lane(host_from_url(origin))

    def _claim_results(self, results: list[dict]) -> list[dict]:
        """批次去重：跳过已入材料 / 正在抓取的 URL，避免多 worker 重复抓同一链接。"""
        out: list[dict] = []
        with self._lock:
            for r in results:
                url = r.get("url") or ""
                if not url or url in self._seen or url in self._inflight:
                    continue
                self._inflight.add(url)
                out.append(r)
        return out

    def _release_results(self, results: list[dict]):
        with self._lock:
            for r in results:
                self._inflight.discard(r.get("url") or "")

    def _worker_loop(self):
        """工作线程：循环取方向任务 → 搜索 → 抓正文 → 累积；队列空时参与扩词。"""
        while not self._stop.is_set():
            if self._deadline is not None and time.monotonic() >= self._deadline:
                break
            task = self._next_task()
            if task is None:
                # 队列空：扩词（单线程执行）；扩不出且所有线程都空转 → 自然结束
                if self._expand():
                    continue
                with self._lock:
                    self._idle += 1
                    idle = self._idle
                if idle >= self.workers:
                    break
                time.sleep(0.3)
                with self._lock:
                    self._idle -= 1
                continue
            dim, query = task

            self._pause.wait()
            if self._stop.is_set():
                break
            results: list[dict] = []
            try:
                # 先按 URL 去重（已入材料 / 正在抓取），别再重复抓同一链接
                results = self._claim_results(self._search_one(dim, query))
                extractors = []
                if settings.crawl.stance:
                    extractors.append(self._extract_stance)
                if settings.crawl.events:
                    extractors.append(self._extract_events)
                # 抓到一条就当场提取一条：温柔收尾（stop）时已抓到的材料不丢账本；
                # stop 之后 _fetch_one 不再抓新正文，无 text 的条目提取会自然跳过。
                fetched = []
                for x in results:
                    r = self._fetch_one(x) if self.fetch_text else x
                    if r is None:
                        continue
                    if extractors:
                        for extract in extractors:
                            extract(r)
                    fetched.append(r)
                self._accumulate(fetched)
            except Exception as e:  # noqa: BLE001
                self._bump_errors()
                self.log.warning(f"worker 异常 dim={dim} query={query} err={e!r}\n"
                                 f"{traceback.format_exc()}")
            finally:
                self._release_results(results)
            self._maybe_checkpoint()

    def _expand(self) -> bool:
        """扩词（单线程执行）：读累计材料生成下一批方向；返回是否新增了任务。"""
        if not self.expand or self._stop.is_set():
            return False
        if self._deadline is not None and time.monotonic() >= self._deadline:
            return False
        with self._expand_lock:
            if not self._queue.empty() or not self._industry_queue.empty():
                return True  # 别的线程刚扩过，或行业队列还有任务，无需重复扩
            with self._lock:
                if self._expand_exhausted and len(self._material) == self._expand_exhausted_len:
                    return False  # 已判定耗尽且无新材料，跳过重复的 LLM 调用
            self._wave += 1
            self._set("planning", round=self._wave, current="AI 据结果迭代扩词…")
            recent = list(self._material[-200:])
            used = sorted({k.split("\x1f", 1)[1] for k in self._used_queries})
            remaining = None
            if self._deadline is not None:
                remaining = max(0.0, self._deadline - time.monotonic())
            new = self._filter_queries(self._flatten(
                llm.plan_next_round(self.entity, self.entity_type, recent=recent,
                                    used=used, remaining_seconds=remaining)))
            if not new:
                # 兜底：扩词耗尽但时长未用尽 → 避开已搜关键词继续挖，跑满时长
                self._set("planning", current="扩词耗尽，AI 补挖未覆盖角度…")
                new = self._filter_queries(self._flatten(llm.plan_more(
                    self.entity, self.entity_type, used=used, remaining_seconds=remaining)))
            # 缺口补挖：大事记覆盖稀疏的年份补一轮按年份关键词（确定性，零额外 LLM；
            # 年份词之间高度相似，只做精确去重，不做近义互杀）
            gap = self._filter_queries(self._gap_queries(), near_dup=False)
            if gap:
                self.log.info(f"缺口补挖：新增 {len(gap)} 个按年份关键词")
                new = new + gap
            if self._supervise(self._wave):
                return False  # 管理 AI 判定已足够：不再扩，让线程自然收尾
            if not new:
                with self._lock:
                    self._expand_exhausted = True
                    self._expand_exhausted_len = len(self._material)
                return False
            for item in new:
                self._queue.put(item)
            self._set("crawling", round=self._wave, total=self._pending(),
                      current=f"第 {self._wave} 轮扩词：新增 {len(new)} 个方向")
            self.log.info(f"第 {self._wave} 轮扩词：新增 {len(new)} 个方向，队列 {self._pending()}")
            return True

    def _gap_queries(self) -> list[tuple[str, str]]:
        """按大事记年份覆盖检测缺口：连续缺失 ≥ 3 年的区间生成按年份关键词（最多 6 个）。

        确定性代码逻辑（零额外 LLM 调用）：事件年份的 min~max 范围内，连续缺失 ≥ 3 年的
        区间补一个中间年份的查询词（如「张三 2014 年」）；`_filter_queries` 后续做去重。
        """
        with self._lock:
            evs = list(self._events)
        if len(evs) < settings.crawl.events_min_gap_scan:
            return []
        ys = events.years(evs)
        if len(ys) < settings.crawl.gap_min_years:
            return []
        lo, hi = min(ys), max(ys)
        gaps: list[tuple[int, int]] = []
        start = None
        for y in range(lo, hi + 1):
            if y in ys:
                if start is not None:
                    gaps.append((start, y - 1))
                    start = None
            elif start is None:
                start = y
        if start is not None:
            gaps.append((start, hi))
        entity = self.industry_entity or self.entity
        out: list[tuple[str, str]] = []
        for a, b in gaps:
            if b - a + 1 < settings.crawl.gap_min_years:
                continue
            out.append((f"缺口补挖（{a}-{b}）", f"{entity} {(a + b) // 2} 年"))
            if len(out) >= settings.crawl.gap_max_queries:
                break
        return out

    def _maybe_checkpoint(self):
        """checkpoint 节流：最多每 5 秒写一次盘，避免多线程高频落盘。"""
        now = time.monotonic()
        with self._lock:
            if now - self._last_checkpoint < 5.0:
                return
            self._last_checkpoint = now
        self._checkpoint()

    # ---------- 搜索 / 正文 ----------

    def _search_one(self, dimension: str, query: str) -> list[dict]:
        items = []
        for page in range(1, self.pages + 1):
            if self._stop.is_set():
                break
            self._pause.wait()
            with self._lock:
                self._progress["current"] = f"{query}（第 {page} 页）"
            try:
                # 限速在 search_human 内部逐请求执行（搜索页/官方搜索/跳转链解析都过同一把锁）
                results = search.search_human(self._pool.get(), query, num=10, page=page,
                                              throttle=self._limiter.wait)
            except Exception as e:  # noqa: BLE001
                self._bump_errors()
                self.log.warning(f"搜索异常 query={query!r} page={page} err={e!r}\n"
                                 f"{traceback.format_exc()}")
                results = []
            if not results:
                # 翻页无结果即停；稍等再取下一个方向——引擎全部冷却时本函数不会产生任何请求，
                # 若无此退避，worker 会空转队列并快速触发密集扩词调用（限速已前移到逐请求）。
                if not self._stop.is_set():
                    time.sleep(min(settings.search.delay, 3.0))
                break
            self._bump_found(len(results))  # 实时进度：找到即计入，不再等到轮末才更新
            self.log.info(f"搜索[{dimension}] {query} 第{page}页 → {len(results)} 条")
            for r in results:
                r.update({"dimension": dimension, "query": query})
            items.extend(results)
        return items

    def _fetch_attempt(self, hb, url: str) -> tuple[int, str, dict, str]:
        """单次拟人抓取，返回 (status, text, headers, final_url)；异常时返回 (0, "", {}, "")。"""
        try:
            text = hb.text(url)
            return hb.last_status, text, hb.last_headers, getattr(hb, "last_url", "") or ""
        except Exception:
            return 0, "", {}, ""

    def _wait_retry(self):
        """拟人「卡了就缓一缓再试」：等待几十秒（基准 + 随机抖动），分段睡眠以便随时停止。"""
        wait = self.retry_delay + random.uniform(0, self.retry_jitter)
        deadline = time.monotonic() + wait
        while time.monotonic() < deadline and not self._stop.is_set():
            time.sleep(min(1.0, max(0.0, deadline - time.monotonic())))

    def _fetch_one(self, r: dict) -> dict | None:
        if self._stop.is_set() or r.get("text"):
            return r
        self._pause.wait()
        url = r.get("url") or ""
        if not url:
            return r
        with self._lock:
            if url in self._seen:
                return r  # 已入材料：不再重复抓正文
        if not content_filter.is_safe_fetch_url(url):
            # 安全边界：只抓公网 http(s)，拒绝本机 / 内网 / 非 http 协议（避免误触内部服务）
            self._bump_junk()
            logger.compliance(self.log, "unsafe_url", "debug", url=url)
            return None
        if content_filter.is_junk_fetch_url(url):
            self._bump_junk()
            domain_repo.record_signal(host_from_url(url), "junk_drop")
            logger.compliance(self.log, "junk_drop", "debug", url=url, reason="bad_url")
            return None
        if not self._robots.can_fetch(url):
            # robots.txt 禁止抓取：撞墙回头，保留标题/摘要/链接，不抓正文全文
            self._bump_robots()
            domain_repo.record_signal(host_from_url(url), "robots_skip")
            logger.compliance(self.log, "robots_skip", "debug", url=url)
            return r
        domain = host_from_url(url)
        # 站点 Crawl-delay：由所属限速通道按域名遵守，不再拖慢所有域名
        delay = self._robots.crawl_delay(url)
        if delay > 0:
            with self._lock:
                first = domain not in self._logged_delays
                if first:
                    self._logged_delays.add(domain)
            if first:
                logger.compliance(self.log, "crawl_delay", "info",
                                  domain=domain, delay=delay,
                                  lane="fixed" if self._is_fixed(domain) else "dynamic")
        if self._backoff.blocked(domain):
            # 该域名刚被限流/拒绝，正在冷却：撞墙回头，不再撞
            self._bump_blocked()
            logger.compliance(self.log, "backoff", "debug", domain=domain, status="cooling")
            return r

        # 单域名抓取上限：一次运行不把同一站点翻个底朝天（防「造成困扰」）
        with self._lock:
            used = self._domain_fetches.get(domain, 0)
            capped = self.max_per_domain > 0 and used >= self.max_per_domain
            if not capped:
                self._domain_fetches[domain] = used + 1
        if capped:
            self._bump_cap()
            logger.compliance(self.log, "domain_cap", "debug",
                              domain=domain, cap=self.max_per_domain)
            return r

        # 正文两条路：DeepSeek 官方 fetch（合法第一方）与浏览器渲染；优先级可由配置反转
        if settings.search.deepseek and settings.search.deepseek_first:
            text = self._fetch_via_deepseek(url, domain, delay)
            if text:
                r["text"] = text[:4000]
                return r
        r = self._fetch_via_browser(r, url, domain, delay)
        if r is None:
            return None  # 浏览器判定为垃圾页（登录墙/广告/验证码），整条丢弃，不再继续
        if (not r.get("text") and settings.search.deepseek
                and not settings.search.deepseek_first):
            text = self._fetch_via_deepseek(url, domain, delay)
            if text:
                r["text"] = text[:4000]
        return r

    def _fetch_via_deepseek(self, url: str, domain: str, crawl_delay: float = 0.0) -> str:
        """DeepSeek 官方 fetch 抓正文 → Markdown；失败 / 垃圾页返回 ""。"""
        if self._stop.is_set():
            return ""
        self._pause.wait()
        self._wait_lane(domain, crawl_delay)  # 固定域名按域名限速可并行；动态域名走全局单通道
        with self._lock:
            self._progress["current"] = f"正文（官方 fetch）：{url[:50]}"
        # 官方 fetch 失败不计入目标域名退避：失败多属官方服务侧，目标站点并未拒绝我们；
        # 目标域名的 robots / 退避由浏览器路径单独管理（避免误伤站点）。
        text = deepseek.fetch(url)
        if text and content_filter.is_junk_page(text):
            self._bump_junk()
            domain_repo.record_signal(host_from_url(url), "junk_drop")
            logger.compliance(self.log, "junk_drop", "debug", url=url, reason="deepseek_junk")
            return ""
        if text:
            self.log.info(f"官方fetch {url[:60]} → {len(text)} 字")
        return text

    def _fetch_via_browser(self, r: dict, url: str, domain: str,
                           crawl_delay: float = 0.0) -> dict | None:
        """浏览器渲染抓正文（含拟人重试 / 域名退避 / 截图识图）。"""
        hb = self._pool.get()
        max_attempts = 1 + max(0, self.max_retries)
        for attempt in range(max_attempts):
            if self._stop.is_set():
                return r
            self._pause.wait()
            with self._lock:
                self._progress["current"] = f"正文：{url[:50]}（第 {attempt + 1} 次尝试）"

            # 每一次页面加载（含重试）都过所属限速通道：固定域名按域名并行，动态域名全局串行
            self._wait_lane(domain, crawl_delay)
            status, text, headers, final_url = self._fetch_attempt(hb, url)

            # 重定向后的最终 URL 也复核 robots：不允许借重定向绕过站点禁抓路径
            if final_url and final_url != url and not self._robots.can_fetch(final_url):
                self._bump_robots()
                domain_repo.record_signal(host_from_url(final_url), "robots_skip")
                logger.compliance(self.log, "robots_skip", "debug",
                                  url=url, final=final_url, reason="redirect")
                return r

            if status == 403:
                # 明确拒绝（多半是被反爬拦下）：立即冷却该域名，不硬撞
                self._backoff.avoid(domain)
                domain_repo.record_signal(domain, "backoff")
                self._bump_blocked()
                logger.compliance(self.log, "backoff", "warning",
                                  domain=domain, status=status, retry_after=0)
                return r
            if status == 429:
                # 明确限流：立即回头，不重试；有 Retry-After 时按服务器时长冷却
                retry_after = retry_after_seconds(headers)
                if retry_after is not None and retry_after > 0:
                    self._backoff.failure(domain, retry_after)
                else:
                    self._backoff.avoid(domain)
                domain_repo.record_signal(domain, "backoff")
                self._bump_blocked()
                logger.compliance(self.log, "backoff", "warning",
                                  domain=domain, status=status,
                                  retry_after=retry_after or 0, retried=0)
                return r
            if status == 503:
                # 服务暂不可用：有 Retry-After 不提前重试；无则缓一缓再试（几十秒，拟人）
                retry_after = retry_after_seconds(headers)
                if retry_after is not None and retry_after > 0:
                    self._backoff.failure(domain, retry_after)
                    domain_repo.record_signal(domain, "backoff")
                    self._bump_blocked()
                    logger.compliance(self.log, "backoff", "warning",
                                      domain=domain, status=status,
                                      retry_after=retry_after, retried=0)
                    return r
                if attempt + 1 < max_attempts:
                    self._wait_retry()
                    continue
                self._backoff.avoid(domain)
                domain_repo.record_signal(domain, "backoff")
                self._bump_blocked()
                logger.compliance(self.log, "backoff", "warning",
                                  domain=domain, status=status, retry_after=0)
                return r
            if status == 0:
                # 连接失败/超时：先记录，等几十秒再试（人操作：卡了就缓一缓再点）
                if attempt + 1 < max_attempts:
                    self._wait_retry()
                    continue
                self._backoff.avoid(domain)
                domain_repo.record_signal(domain, "backoff")
                logger.compliance(self.log, "backoff", "warning",
                                  domain=domain, status="timeout", retry_after=0)
                return r
            if status >= 400:
                # 404/410/5xx 等：死链或错误页，无正文可抓，直接跳过（不算限流退避）
                return r

            # status 2xx：正文质量判断
            if text and content_filter.is_junk_page(text):
                # 广告/登录墙/注册墙：整条丢弃，不进报告
                self._bump_junk()
                domain_repo.record_signal(domain, "junk_drop")
                logger.compliance(self.log, "junk_drop", "debug",
                                  url=url, reason="loginwall/ad/captcha")
                return None
            if not text:
                # 软反爬/JS 渲染页：截图 + 视觉模型识图
                if self._stop.is_set():
                    return r
                self._pause.wait()
                self._wait_lane(domain, crawl_delay)  # 截图 = 再次加载页面，同样过所属限速通道
                shot = self._base / "shots" / f"{abs(hash(url))}.png"
                if hb.screenshot(url, str(shot)):
                    try:
                        text = llm.read_image(str(shot), "提取页面正文与关键事实，尽量完整。")
                    except Exception:
                        text = ""
                if text and content_filter.is_junk_page(text):
                    # 截图识别到的仍是登录墙 / 验证码 / 广告页：丢弃，不当作正文
                    self._bump_junk()
                    domain_repo.record_signal(domain, "junk_drop")
                    logger.compliance(self.log, "junk_drop", "debug",
                                      url=url, reason="screenshot_wall")
                    return None
                if not text and attempt + 1 < max_attempts:
                    self._wait_retry()
                    continue
            if not text:
                # 正文始终拿不到（软反爬）：冷却该域名，回头
                self._backoff.avoid(domain)
                return r

            self._backoff.success(domain)
            r["text"] = (text or "")[:4000]
            self.log.info(f"浏览器抓取 {url[:60]} → {len(r['text'])} 字")
            return r
        return r

    def _accumulate(self, results: list[dict]) -> int:
        added = 0
        with self._lock:
            for r in results:
                url = r.get("url") or ""
                if not url or url in self._seen:
                    continue
                self._seen.add(url)
                r["source_grade"] = source_grade.grade(url)  # 来源分级（报告标注用）
                host = host_from_url(url)
                domain_repo.record_domain(host, r["source_grade"])  # 临时账本：记录域名
                domain_repo.annotate(r, host)                      # 权威度（名单内=静态分/名单外=LLM分）
                self._material.append(r)
                added += 1
            self._progress["unique"] = len(self._material)
            if added:
                self._expand_exhausted = False  # 有新材料：扩词可能还能出新角度
        if added:
            self.log.info(f"材料 +{added}（去重累计 {self._progress['unique']}）")
        return added

    def _extract_ledger(self, r: dict, extractor, records: list, keys: set,
                        key_fn, progress_key: str, kind: str):
        """通用账本增量识别：守卫 → 提取 → 去重入账 → 排序 → 进度 → 合规日志。

        只处理有正文的材料；识别失败只是暂时跳过（正文仍在材料里，checkpoint 续跑时不会丢）。
        """
        if not r.get("text"):
            return
        url = r.get("url") or ""
        if url and url in self._seen:
            return  # 续跑重搜已处理过的 URL，不再重复识别
        try:
            recs = extractor([r], self.entity_type)
        except Exception:
            return
        if not recs:
            return
        added = 0
        with self._lock:
            for v in recs:
                v.setdefault("source_url", r.get("url") or "")
                v.setdefault("source_title", r.get("title") or "")
                key = key_fn(v)
                if key in keys:
                    continue
                keys.add(key)
                records.append(v)
                added += 1
            records.sort(key=lambda x: str(x.get("date") or "9999-99"))
            self._progress[progress_key] = len(records)
        if added:
            logger.compliance(self.log, kind, "debug", n=added, url=r.get("url") or "")

    def _extract_stance(self, r: dict):
        """增量识别观点/立场账本（通用逻辑见 _extract_ledger）。"""
        self._extract_ledger(r, stance.extract, self._viewpoints, self._viewpoint_keys,
                             self._viewpoint_key, "viewpoints", "stance")

    @staticmethod
    def _viewpoint_key(v: dict) -> tuple:
        """观点去重键：主张 + 出处 + 时间。"""
        return (
            (v.get("claim") or "").strip()[:500],
            v.get("source_url") or "",
            str(v.get("date") or ""),
        )

    def _extract_events(self, r: dict):
        """增量识别大事记账本（通用逻辑见 _extract_ledger）。"""
        self._extract_ledger(r, events.extract, self._events, self._event_keys,
                             self._event_key, "events", "event")

    @staticmethod
    def _event_key(v: dict) -> tuple:
        """事件去重键：事件 + 出处 + 时间。"""
        return (
            (v.get("event") or v.get("detail") or "").strip()[:300],
            str(v.get("date") or ""),
            v.get("source_url") or "",
        )

    def _bump_errors(self):
        with self._lock:
            self._progress["errors"] += 1

    def _bump_junk(self):
        with self._lock:
            self._progress["skipped_junk"] = self._progress.get("skipped_junk", 0) + 1

    def _bump_robots(self):
        with self._lock:
            self._progress["skipped_robots"] = self._progress.get("skipped_robots", 0) + 1

    def _bump_blocked(self):
        with self._lock:
            self._progress["skipped_blocked"] = self._progress.get("skipped_blocked", 0) + 1

    def _bump_cap(self):
        with self._lock:
            self._progress["skipped_cap"] = self._progress.get("skipped_cap", 0) + 1

    def _bump_found(self, n: int):
        with self._lock:
            self._progress["found"] = self._progress.get("found", 0) + n

    def _filter_queries(self, queries: list[tuple[str, str]],
                        near_dup: bool = True) -> list[tuple[str, str]]:
        """去掉本次运行已搜过的关键词（精确 + 近义），避免兜底扩词陷入死循环（线程安全）。

        `near_dup=False` 时只做精确去重（缺口补挖的年份词彼此高度相似，不应按近义互杀）。
        """
        out = []
        with self._lock:
            existing = [k.split("\x1f", 1)[1] for k in self._used_queries]
            for d, q in queries:
                key = f"{d}\x1f{q}"
                if key in self._used_queries:
                    continue
                if near_dup and any(_similarity(q, e) >= settings.crawl.near_dup_threshold
                                    for e in existing):
                    continue  # 与已搜词语义近重复，跳过，不浪费搜索配额
                self._used_queries.add(key)
                out.append((d, q))
        return out

    def _supervise(self, round_no: int) -> bool:
        """管理 AI：每轮读统计，输出放慢 / 避域名 / 收手（辅助，失败忽略）。返回是否提前收手。"""
        if not settings.crawl.supervisor or not settings.llm.api_key:
            return False
        try:
            p = self.get_progress()
            advice = llm.supervise({
                "entity": self.entity, "round": round_no,
                "found": p.get("found", 0), "unique": p.get("unique", 0),
                "errors": p.get("errors", 0), "skipped_junk": p.get("skipped_junk", 0),
                "skipped_robots": p.get("skipped_robots", 0),
                "skipped_blocked": p.get("skipped_blocked", 0),
            })
            if not advice:
                return False
            self.log.info(f"管理AI建议 slowdown={advice.get('slowdown')} "
                          f"avoid={advice.get('avoid_domains')} stop={advice.get('stop')}")
            if advice.get("slowdown"):
                # 只允许「更慢」，不得覆盖 robots Crawl-delay 造成的更严格间隔
                extra = max(0.0, float(advice["slowdown"]))
                self._limiter.extra = max(self._limiter.extra, extra)
                self._fixed_limiter.extra = max(self._fixed_limiter.extra, extra)
                logger.compliance(self.log, "slowdown", "info",
                                  extra=self._limiter.extra,
                                  fixed_extra=self._fixed_limiter.extra)
            for d in advice.get("avoid_domains") or []:
                if isinstance(d, str) and d.strip():
                    self._backoff.avoid(d.strip())
            if advice.get("stop"):
                self._supervisor_note = "管理 AI 判定材料已足够，提前收手"
                self.log.info(self._supervisor_note)
                return True
        except Exception:
            pass
        return False

    @staticmethod
    def _flatten(rounds) -> list[tuple[str, str]]:
        """把 [{dimension, queries:[…]}] 展平成 [(dimension, query)]。"""
        out = []
        for d in rounds or []:
            dim = d.get("dimension") or "其他"
            for q in d.get("queries") or []:
                if isinstance(q, str) and q.strip():
                    out.append((dim, q.strip()))
        return out
