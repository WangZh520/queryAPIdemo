"""搜索结果解析 + 跳转链解析（百度 / 360 / 搜狗）。

从搜索引擎返回的 HTML 里提取 [{title, url, snippet}]，并把百度 / 360 / 搜狗
的跳转链（`/link?url=`）解析成真实地址。请求头统一取自 `settings.search.headers`。
"""
import asyncio
import re
import threading
import time
from html import unescape
from urllib.parse import urljoin

import httpx

from config import settings

# 搜索跳转链：只解析这些端点（不请求目标站点）；最多跟随跳数
_LINK_HINTS = ("baidu.com/link", "so.com/link", "sogou.com/link")
_MAX_HOPS = 3
_resolve_requests = 0  # 出站请求计数（合规审计）
_counter_lock = threading.Lock()


def _bump_resolve() -> None:
    global _resolve_requests
    with _counter_lock:
        _resolve_requests += 1


def reset_stats() -> None:
    """归零出站请求计数（每次深度检索开始时调用，保证审计口径按次而非按进程）。"""
    global _resolve_requests
    with _counter_lock:
        _resolve_requests = 0


_TAG_RE = re.compile(r"<[^>]+>")
_COMMENT_RE = re.compile(r"<!--.*?-->", re.S)
_WS_RE = re.compile(r"\s+")

# ---- 百度 ----
_H3_RE = re.compile(r"<h3[^>]*>(.*?)</h3>", re.S)
_BAIDU_LINK_RE = re.compile(r'href="(http://www\.baidu\.com/link\?url=[^"]+)"')
_ANY_LINK_RE = re.compile(r'href="(https?://[^"]+)"')

# ---- 360 ----
_H3_RES_RE = re.compile(r'<h3[^>]*class="res-title"[^>]*>(.*?)</h3>', re.S)
_A_RE = re.compile(r'<a\s[^>]*href="([^"]+)"[^>]*>(.*?)</a>', re.S)
_MDURL_RE = re.compile(r'data-mdurl="([^"]+)"')
_SUMMARY_RE = re.compile(r'<span[^>]*class="[^"]*res-list-summary[^"]*"[^>]*>(.*?)</span>', re.S)
_DESC_RE = re.compile(r'<div[^>]*class="[^"]*res-desc[^"]*"[^>]*>(.*?)</div>', re.S)


def _clean(text: str) -> str:
    text = _COMMENT_RE.sub("", text)
    text = _TAG_RE.sub(" ", text)
    return _WS_RE.sub(" ", unescape(text)).strip()


def _extract_snippet(seg: str) -> str:
    """从标题后的片段里尽力提取百度摘要。"""
    m = re.search(r'<p[^>]*cos-line-clamp[^>]*>(.*?)</p>', seg, re.S)
    if not m:
        m = re.search(
            r'<(?:span|div)[^>]*(?:c-abstract|content-right|cos-abstract)[^>]*>(.*?)</(?:span|div)>',
            seg,
            re.S,
        )
    if not m:
        return ""
    return _clean(m.group(1))[:300]


def _parse_results(html: str) -> list[dict]:
    """解析百度结果页。"""
    results = []
    seen = set()
    for m in _H3_RE.finditer(html):
        block = m.group(1)
        title = _clean(block)
        if not title or len(title) < 4:
            continue
        href = _BAIDU_LINK_RE.search(block)
        if href:
            url = unescape(href.group(1))
        else:
            # 无跳转链时，仅接受非百度域名的直接链接，过滤百度自身的导航 tab（图片/地图/资讯等）
            m2 = _ANY_LINK_RE.search(block)
            if not m2 or "baidu.com" in m2.group(1):
                continue
            url = unescape(m2.group(1))
        if url in seen:
            continue
        seen.add(url)
        snippet = _extract_snippet(html[m.end() : m.end() + 1500])
        results.append({"title": title, "url": url, "snippet": snippet})
        if len(results) >= 10:
            break
    return results


def _parse_so360(html: str) -> list[dict]:
    """解析 360 结果页。标题在 h3.res-title 的 <a>，真实地址优先取 data-mdurl。"""
    results = []
    seen = set()
    for m in _H3_RES_RE.finditer(html):
        block = m.group(1)
        a = _A_RE.search(block)
        if not a:
            continue
        title = _clean(a.group(2))
        if not title or title == "其他人还搜了":
            continue
        href = unescape(a.group(1))
        md = _MDURL_RE.search(block)
        url = unescape(md.group(1)) if md else href
        if url.startswith("//"):
            url = "https:" + url  # 协议相对链接补全，避免被 URL 安全门槛误杀
        if url in seen:
            continue
        seen.add(url)
        snippet = ""
        seg = html[m.end() : m.end() + 2000]
        sm = _SUMMARY_RE.search(seg) or _DESC_RE.search(seg)
        if sm:
            snippet = _clean(sm.group(1))[:300]
        results.append({"title": title, "url": url, "snippet": snippet})
        if len(results) >= 10:
            break
    return results


def _is_link(url: str) -> bool:
    """是否是搜索引擎跳转链（只解析这些端点，不请求目标站点）。"""
    return any(k in url for k in _LINK_HINTS)


def _next_location(r: httpx.Response) -> str:
    """从 3xx 响应取下一跳地址（相对 URL 以当前 URL 为基准）。"""
    loc = (r.headers.get("location") or "").strip()
    return urljoin(str(r.url), loc) if loc else ""


async def _resolve_url(client: httpx.AsyncClient, url: str, throttle=None) -> str:
    """把搜索跳转链解析成真实 URL——只跟随跳转端点的 Location，绝不请求目标页（合规）。

    最多 _MAX_HOPS 跳；跳转端点返回 200（JS/meta 跳转）拿不到 Location 时保留原链，
    后续由 `filter_bad_results` 按「未解析跳转链」丢弃（合规优先，宁缺毋滥）。
    throttle：可选的全局限速回调，每个请求前调用（请求不得脱管）。
    """
    if not _is_link(url):
        return url
    cur = url
    for _ in range(_MAX_HOPS):
        if throttle is not None:
            throttle()
        _bump_resolve()
        try:
            r = await client.get(cur, follow_redirects=False)
        except Exception:
            return cur
        loc = _next_location(r)
        if not loc:
            return cur
        cur = loc
        if not _is_link(cur):
            return cur
        await asyncio.sleep(settings.search.resolve_interval)
    return cur


def _resolve_sync(results: list[dict], throttle=None) -> list[dict]:
    """同步解析跳转链（拟人浏览器线程内用）：串行 + 相邻间隔，不读目标页（合规）。

    throttle：可选的全局限速回调，每个请求前调用（请求不得脱管）。
    """
    with httpx.Client(
        headers=settings.search.headers, timeout=httpx.Timeout(20.0), follow_redirects=False
    ) as client:
        for x in results:
            url = x.get("url") or ""
            if not _is_link(url):
                continue
            cur = url
            for _ in range(_MAX_HOPS):
                if throttle is not None:
                    throttle()
                _bump_resolve()
                try:
                    r = client.get(cur, follow_redirects=False)
                except Exception:
                    break
                loc = _next_location(r)
                if not loc:
                    break
                cur = loc
                if not _is_link(cur):
                    x["url"] = cur
                    break
                time.sleep(settings.search.resolve_interval)
            time.sleep(settings.search.resolve_interval)
    return results


def stats() -> dict:
    """出站请求计数（合规审计）：跳转链解析请求数。"""
    return {"resolve": _resolve_requests}
