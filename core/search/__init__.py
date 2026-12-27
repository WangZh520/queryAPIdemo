"""网页搜索聚合门面：`search` / `search_many` / `search_human`（对外 API 保持不变）。

作为「完整信息」的主数据源（人物生平 / 企业全貌）。百度无公开搜索 API，且百度 / 搜狗对
脚本请求会弹图形验证码反爬，故做成多引擎顺序兜底：百度 → 360 → 无头浏览器渲染。
360 结果页多数带 `data-mdurl` 真实地址，跳转链解析为真实 URL，摘要尽力提取。
全部失败时优雅降级为 []，不影响后续流程。

合规说明：搜索引擎结果页只作为「检索入口」——仅取标题 / 摘要 / 链接，不抓站内全文，
因此不做 robots 检查（见 docs/爬取域名清单.md「不适用」）；**第三方正文一律先查 robots.txt**。
跳转链解析只请求跳转端点的 Location，不请求、不下载目标页面（见 parse._resolve_url）。
"""
import time

from config import settings
from core import content_filter
from core.backoff import DomainBackoff, host_from_url, retry_after_seconds
from core.search import deepseek, engines, parse

# 搜索层域名退避：搜索页 403/429/503 也纳入「撞墙回头」，与抓正文层口径一致
_engine_backoff = DomainBackoff(settings.crawl.fail_limit, settings.crawl.cooldown)
# 正常版（httpx 引擎链）同口径退避；官方 API 是合法接口，不参与反爬退避
_normal_backoff = DomainBackoff(settings.crawl.fail_limit, settings.crawl.cooldown)
_NORMAL_ENGINE_HOSTS = {
    "search_baidu": "www.baidu.com",
    "search_so360": "www.so.com",
    "search_render": "www.so.com",
}


def search(keyword: str, num: int = 8, page: int = 1) -> list[dict]:
    """单关键词搜索，返回 [{title, url, snippet}]；按 百度 → 360 → 无头浏览器 顺序兜底。

    引擎域名失败退避（撞墙回头）：空结果/异常也计入，连续失败即冷却该引擎域名。
    """
    for fn in engines.build_engine_chain():
        host = _NORMAL_ENGINE_HOSTS.get(getattr(fn, "__name__", ""))
        if host and _normal_backoff.blocked(host):
            continue  # 该引擎域名正在冷却
        try:
            results = content_filter.filter_bad_results(fn(keyword, num, page))
        except Exception:
            results = []
        if results:
            if host:
                _normal_backoff.success(host)
            return results
        if host:
            _normal_backoff.failure(host)
    return []


def search_many(queries: list[str], num: int = 8) -> dict:
    """多关键词顺序搜索，返回 {query: [results]}；串行 + 间隔，避免触发反爬。"""
    if not queries:
        return {}

    out = {}
    for i, q in enumerate(queries):
        if i:
            time.sleep(settings.search.delay)
        res = search(q, num)
        if not res:
            # 偶发限流返回空，稍等重试一次
            time.sleep(settings.search.delay)
            res = search(q, num)
        out[q] = res
    return out


def search_human(hb, keyword: str, num: int = 10, page: int = 1, throttle=None) -> list[dict]:
    """用拟人浏览器会话渲染搜索页（深度版用），360 → 百度 顺序兜底；官方搜索按优先级插入。

    hb 为 `browser.HumanBrowser` 实例（已在调用方启动）。搜索层按域名退避（403/429/503 回头）。
    throttle：可选的全局限速回调；搜索页、官方搜索、跳转链解析的**每个出站请求**都先调用它
    （多线程下任何请求都不得脱离监管）。
    """
    # 官方搜索（仅第一页，无分页）：官方优先时先试
    if settings.search.deepseek and page == 1 and settings.search.deepseek_first:
        if throttle is not None:
            throttle()
        results = content_filter.filter_bad_results(deepseek.search(keyword, count=num))
        if results:
            return results

    for name, url in engines.human_engine_urls(keyword, num, page):
        host = host_from_url(url)
        if _engine_backoff.blocked(host):
            continue  # 该搜索引擎域名正在冷却（撞墙回头）
        if throttle is not None:
            throttle()
        html = hb.html(url)
        status = getattr(hb, "last_status", 0)
        if status == 403:
            # 明确拒绝：立即冷却该引擎域名，不硬撞
            _engine_backoff.avoid(host)
            continue
        if status == 429:
            # 明确限流：立即冷却；有 Retry-After 时按服务器时长（failure 内处理）
            retry_after = retry_after_seconds(getattr(hb, "last_headers", {}))
            if retry_after is not None and retry_after > 0:
                _engine_backoff.failure(host, retry_after)
            else:
                _engine_backoff.avoid(host)
            continue
        if status == 503:
            # 服务暂不可用：尊重 Retry-After，无则计入连续失败
            _engine_backoff.failure(host, retry_after_seconds(getattr(hb, "last_headers", {})))
            continue
        if not html:
            _engine_backoff.failure(host)
            continue
        results = parse._parse_results(html) if name == "baidu" else parse._parse_so360(html)
        if not results:
            # 200 但解析为空：多半是验证码 / 软拦截页 → 撞墙回头，计入该引擎域失败
            _engine_backoff.failure(host)
            continue
        # 同线程内有 Playwright 事件循环，不能用 asyncio.run，用同步解析跳转链；
        # 解析后剔除验证码页/未解析跳转链，若全部是脏结果则试下一引擎。
        results = content_filter.filter_bad_results(parse._resolve_sync(results, throttle=throttle))
        if results:
            _engine_backoff.success(host)
            return results

    # 官方搜索兜底（仅第一页）：反爬优先模式下，浏览器都失败才退回官方
    if settings.search.deepseek and page == 1 and not settings.search.deepseek_first:
        if throttle is not None:
            throttle()
        return content_filter.filter_bad_results(deepseek.search(keyword, count=num))
    return []


def stats() -> dict:
    """出站请求计数（合规审计用）：跳转链解析请求数。"""
    return parse.stats()


def reset_stats() -> None:
    """归零出站请求计数（每次深度检索开始时调用，审计口径按次而非按进程）。"""
    parse.reset_stats()
