"""robots.txt 合规检查：抓正文前判断该 URL 是否被站点 robots.txt 禁止。

「撞墙就回头」原则的第一道墙：站点在 robots.txt 里声明禁止的路径，抓正文前先查、
禁止就跳过（只保留标题/摘要/链接，不抓全文）。用标准库 `urllib.robotparser` 解析，
按 (scheme, host) 缓存结果，避免每抓一页都重复下载 robots.txt。

合规细节：
- robots.txt 请求本身也纳入全局限速（由 crawler 注入 throttle；未注入时内部串行最小间隔）；
- 404 / 其他 4xx（robots.txt 不可获取）→ 视为无禁止（标准约定）；
- 5xx → 视为「完全禁止」（RFC 9309 §2.3.1.4，保守处理）；
- 提供 `crawl_delay()`，由 crawler 主动遵守站点的 Crawl-delay；
- `fetches` 计数用于运行结束的合规审计（全部出站请求不得脱管）。
"""
import threading
import time
from typing import Callable
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import httpx

from config import settings


def _deny_all() -> RobotFileParser:
    """返回一个「禁止一切」的解析器（robots.txt 5xx 时的保守处理）。"""
    rp = RobotFileParser()
    rp.parse(["User-agent: *", "Disallow: /"])
    return rp


class RobotsCache:
    """按域名缓存 robots.txt 解析结果，线程安全地判断某 URL 是否允许抓取。"""

    def __init__(self, user_agent: str | None = None, timeout: int = 10,
                 throttle: Callable[[str], None] | None = None):
        self.user_agent = user_agent or settings.search.headers.get("User-Agent", "*")
        self.timeout = timeout
        self._throttle = throttle
        self._cache: dict[str, RobotFileParser | None] = {}
        self._lock = threading.Lock()
        self._default_lock = threading.Lock()
        self._last_fetch = 0.0
        self.fetches = 0  # robots.txt 请求计数（合规审计）

    def _wait(self, origin: str):
        """请求 robots.txt 前节流：优先走所属域名的限速通道；否则内部串行最小间隔。"""
        if self._throttle is not None:
            self._throttle(origin)
            return
        with self._default_lock:
            wait = settings.crawl.min_interval - (time.monotonic() - self._last_fetch)
            if wait > 0:
                time.sleep(wait)
            self._last_fetch = time.monotonic()

    def _parser(self, origin: str):
        with self._lock:
            if origin in self._cache:
                return self._cache[origin]

        self._wait(origin)
        self.fetches += 1
        rp: RobotFileParser | None
        try:
            r = httpx.get(
                f"{origin}/robots.txt",
                headers=settings.search.headers,
                timeout=self.timeout,
                follow_redirects=True,
            )
            if r.status_code >= 500:
                rp = _deny_all()      # RFC 9309：5xx → 视为完全禁止（保守）
            elif r.status_code >= 400:
                rp = None             # robots.txt 不存在 / 不可获取 → 无禁止
            else:
                rp = RobotFileParser()
                rp.parse(r.text.splitlines())
        except Exception:
            rp = None  # 网络不可达 → 按标准约定视为无禁止

        with self._lock:
            self._cache[origin] = rp
        return rp

    @staticmethod
    def _origin(url: str) -> str:
        parts = urlparse(url)
        return f"{parts.scheme}://{parts.netloc}"

    def can_fetch(self, url: str) -> bool:
        """判断能否抓取该 URL；robots.txt 未禁止则返回 True。"""
        try:
            rp = self._parser(self._origin(url))
            if rp is None:
                return True
            return rp.can_fetch(self.user_agent, url)
        except Exception:
            return True

    def crawl_delay(self, url: str) -> float:
        """该 URL 所属站点的 robots Crawl-delay（秒）；无 / 不可用返回 0。"""
        try:
            rp = self._parser(self._origin(url))
            if rp is None:
                return 0.0
            return float(rp.crawl_delay(self.user_agent) or 0.0)
        except Exception:
            return 0.0


def create_robots_cache(throttle: Callable[[str], None] | None = None) -> RobotsCache:
    """工厂：创建 robots.txt 检查缓存；throttle 通常传 crawler 的全局限速器 wait。"""
    return RobotsCache(throttle=throttle)
