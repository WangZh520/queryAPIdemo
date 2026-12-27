"""按域名失败退避（撞墙就回头）+ Retry-After 解析：供抓取层与搜索层共用。

拆成独立模块，避免 `crawler`（抓正文）与 `search`（搜索结果页）互相 import。
合规原则：403/429/503 或连接失败就停手、冷却该域名，尊重服务器 Retry-After，绝不硬撞。
"""
import datetime
import threading
import time
from urllib.parse import urlparse


def host_from_url(url: str) -> str:
    """取 URL 的主机名（域名），用于按域名失败退避。"""
    return urlparse(url).netloc


def retry_after_seconds(headers: dict) -> float | None:
    """从响应头解析 Retry-After（秒数或 HTTP 日期）；无则返回 None。

    服务器在 429/503 上给出「稍后再来」的时长，遵守它：用它作为该域名冷却时长。
    """
    if not headers:
        return None
    for k, v in headers.items():
        if str(k).lower() != "retry-after":
            continue
        s = str(v).strip()
        if not s:
            return None
        if s.isdigit():
            return float(s)
        try:
            from email.utils import parsedate_to_datetime
            dt = parsedate_to_datetime(s)
            if dt is None:
                return None
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=datetime.timezone.utc)
            return max(0.0, (dt - datetime.datetime.now(datetime.timezone.utc)).total_seconds())
        except Exception:
            return None
    return None


class DomainBackoff:
    """按域名失败退避：连续失败达上限后，冷却该域名一段时间（撞墙就回头，不硬撞）。

    - 有 Retry-After 时**立即**按它给的秒数冷却（无论连续失败次数，尊重服务器指令）；
    - 否则用基准冷却 × 指数退避；
    - 一旦该域名有一次成功，即清零计数、解除冷却；
    - `avoid()` 可被「管理 AI」或明确的 403 拒绝用于主动避开某域名。
    """

    def __init__(self, fail_limit: int = 3, base_cooldown: float = 300.0):
        self.fail_limit = max(1, fail_limit)
        self.base_cooldown = max(0.0, base_cooldown)
        self._fail = {}
        self._until = {}
        self._lock = threading.Lock()

    def blocked(self, domain: str) -> bool:
        """该域名当前是否处于冷却期（是否应停手）。"""
        with self._lock:
            return time.monotonic() < self._until.get(domain, 0.0)

    def success(self, domain: str):
        with self._lock:
            self._fail.pop(domain, None)
            self._until.pop(domain, None)

    def failure(self, domain: str, retry_after: float | None = None):
        with self._lock:
            n = self._fail.get(domain, 0) + 1
            self._fail[domain] = n
            if retry_after is not None and retry_after > 0:
                # 服务器明确给出 Retry-After：立即冷却，不再等凑满 fail_limit
                self._until[domain] = time.monotonic() + retry_after
            elif n >= self.fail_limit:
                wait = self.base_cooldown * (2 ** min(n - self.fail_limit, 4))
                self._until[domain] = time.monotonic() + wait

    def avoid(self, domain: str, seconds: float | None = None):
        """主动避开某域名（管理 AI 下令）：立即进入冷却。默认用基准冷却时长。"""
        with self._lock:
            wait = seconds if (seconds is not None and seconds > 0) else self.base_cooldown
            self._until[domain] = time.monotonic() + wait
