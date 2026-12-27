"""拟人无头浏览器（Playwright）：反检测 + 拟人延迟/滚动，供深度抓取复用。

Playwright 的同步 API 非线程安全，故用线程级 BrowserPool 惰性复用；
浏览器指纹（UA/stealth/viewport/locale/timezone）统一取自 `settings.browser`。

合规边界：反检测脚本仅用于让无头浏览器获得与普通用户一致的页面渲染（避免公开页面被
误判为脚本而不可用），**不用于绕过登录墙 / 付费墙 / 验证码**；命中墙一律由
`content_filter` 丢弃并触发域名退避（撞墙回头）。
"""
import random
import threading
import time
from pathlib import Path

from config import settings


class HumanBrowser:
    """持久无头浏览器会话：反检测 + 拟人延迟/滚动，供深度抓取复用（单线程内使用）。"""

    def __init__(self, headless: bool = True):
        self._headless = headless
        self._pw = None
        self._browser = None
        self._context = None
        self.last_status = 0      # 最近一次 get() 的最终 HTTP 状态码（撞墙回头判断用）
        self.last_headers = {}    # 最近一次 get() 的响应头（读 Retry-After 用）
        self.last_url = ""        # 最近一次 get() 的最终 URL（重定向后复核 robots 用）

    def start(self) -> "HumanBrowser":
        from playwright.sync_api import sync_playwright

        b = settings.browser
        self._pw = sync_playwright().start()
        self._browser = self._pw.chromium.launch(
            headless=self._headless,
            args=["--disable-blink-features=AutomationControlled"],
        )
        self._context = self._browser.new_context(
            user_agent=b.user_agent,
            viewport=b.viewport,
            locale=b.locale,
            timezone_id=b.timezone,
            color_scheme=b.color_scheme,
        )
        self._context.add_init_script(b.stealth_js)
        return self

    def _sleep(self, lo: float = 1.0, hi: float = 3.0):
        time.sleep(random.uniform(lo, hi))

    def get(self, url: str, timeout: int = 30000):
        """拟人打开一个页面：访问前随机停顿 + 打开后随机滚动。

        打开后把最终 HTTP 状态码与响应头记到 `last_status` / `last_headers`，
        供上层「撞墙回头」判断（403/429/503 与 Retry-After）。
        """
        page = self._context.new_page()
        self.last_status = 0
        self.last_headers = {}
        self.last_url = ""
        self._sleep(1.0, 3.0)
        resp = page.goto(url, timeout=timeout, wait_until="domcontentloaded")
        self.last_status = resp.status if resp else 0
        try:
            self.last_headers = resp.headers if resp else {}
        except Exception:
            self.last_headers = {}
        try:
            self.last_url = str(resp.url) if resp else page.url
        except Exception:
            self.last_url = ""
        try:
            page.mouse.move(random.randint(200, 1200), random.randint(200, 800))
            for _ in range(random.randint(1, 3)):
                page.mouse.wheel(0, random.randint(300, 900))
                time.sleep(random.uniform(0.3, 1.2))
        except Exception:
            pass
        return page

    def html(self, url: str, timeout: int = 30000) -> str:
        page = self.get(url, timeout)
        try:
            return page.content()
        finally:
            page.close()

    def text(self, url: str, timeout: int = 30000) -> str:
        page = self.get(url, timeout)
        try:
            return page.inner_text("body")
        finally:
            page.close()

    def screenshot(self, url: str, out_path: str, timeout: int = 30000) -> bool:
        page = self.get(url, timeout)
        try:
            Path(out_path).parent.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=out_path, full_page=True)
            return True
        except Exception:
            return False
        finally:
            page.close()

    def close(self):
        for obj in (self._context, self._browser):
            try:
                if obj is not None:
                    obj.close()
            except Exception:
                pass
        try:
            if self._pw is not None:
                self._pw.stop()
        except Exception:
            pass
        self._context = self._browser = self._pw = None


class BrowserPool:
    """线程级浏览器池：每个工作线程各持一个 HumanBrowser（Playwright 同步 API 非线程安全）。

    线程惰性创建并复用；close() 统一关闭，供深度抓取的多线程并发安全地使用。
    """

    def __init__(self, headless: bool = True):
        self._headless = headless
        self._tls = threading.local()
        self._all = []
        self._lock = threading.Lock()

    def get(self) -> HumanBrowser:
        hb = getattr(self._tls, "hb", None)
        if hb is None:
            hb = HumanBrowser(self._headless).start()
            self._tls.hb = hb
            with self._lock:
                self._all.append(hb)
        return hb

    def close(self):
        with self._lock:
            for hb in self._all:
                hb.close()
            self._all = []


def create_browser(headless: bool | None = None) -> HumanBrowser:
    """工厂：创建一个已启动的拟人浏览器。headless 默认取 settings.browser.headless。"""
    if headless is None:
        headless = settings.browser.headless
    return HumanBrowser(headless).start()


def create_browser_pool(headless: bool | None = None) -> BrowserPool:
    """工厂：创建一个线程级拟人浏览器池。headless 默认取 settings.browser.headless。"""
    if headless is None:
        headless = settings.browser.headless
    return BrowserPool(headless)
