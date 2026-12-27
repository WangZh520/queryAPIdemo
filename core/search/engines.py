"""搜索引擎实现 + 引擎链工厂。

- 正常版：百度 → 360（httpx）→ 无头浏览器渲染兜底，按顺序降级。
- 深度版：用拟人浏览器会话渲染搜索页，360 优先 → 百度兜底（`human_engine_urls`）。
"""
import asyncio
from urllib.parse import quote, urlencode

import httpx

from config import settings
from core import browser
from core.search import deepseek, parse


async def _search_baidu_async(keyword: str, num: int, page: int = 1) -> list[dict]:
    timeout = httpx.Timeout(20.0)
    params = {"wd": keyword, "rn": str(num)}
    if page > 1:
        params["pn"] = str((page - 1) * 10)  # 百度用偏移量，每页 10 条
    async with httpx.AsyncClient(
        headers=settings.search.headers, timeout=timeout, follow_redirects=True
    ) as client:
        r = await client.get("https://www.baidu.com/s", params=params)
        results = parse._parse_results(r.text)
        # 串行解析跳转链（只请求跳转端点，不请求目标页；合规：不并发冲刺）
        for x in results:
            if parse._is_link(x["url"]):
                x["url"] = await parse._resolve_url(client, x["url"])
                await asyncio.sleep(settings.search.resolve_interval)
        return results


async def _search_so360_async(keyword: str, num: int, page: int = 1) -> list[dict]:
    timeout = httpx.Timeout(20.0)
    params = {"q": keyword}
    if page > 1:
        params["pn"] = str(page)  # 360 用页码，1 起
    async with httpx.AsyncClient(
        headers=settings.search.headers, timeout=timeout, follow_redirects=True
    ) as client:
        r = await client.get("https://www.so.com/s", params=params)
        results = parse._parse_so360(r.text)
        # 仅对仍带 360 跳转链（无 data-mdurl）的结果串行解析真实地址（不请求目标页）
        for x in results:
            if "so.com/link" in x["url"]:
                x["url"] = await parse._resolve_url(client, x["url"])
                await asyncio.sleep(settings.search.resolve_interval)
        return results


def search_baidu(keyword: str, num: int = 8, page: int = 1) -> list[dict]:
    try:
        return asyncio.run(_search_baidu_async(keyword, num, page))
    except Exception:
        return []


def search_so360(keyword: str, num: int = 8, page: int = 1) -> list[dict]:
    try:
        return asyncio.run(_search_so360_async(keyword, num, page))
    except Exception:
        return []


def search_deepseek(keyword: str, num: int = 8, page: int = 1) -> list[dict]:
    """DeepSeek 官方搜索（合法第一方源），未启用/失败返回 []，交下一引擎兜底。"""
    return deepseek.search(keyword, count=num)


def search_render(keyword: str, num: int = 8, page: int = 1) -> list[dict]:
    """引擎抓取均失败时，用无头浏览器渲染搜索结果页兜底。"""
    url = f"https://www.so.com/s?q={quote(keyword)}"
    if page > 1:
        url += f"&pn={page}"
    hb = browser.create_browser()
    try:
        html = hb.html(url)
        if not html:
            return []
        results = parse._parse_so360(html)
        # 同步解析跳转链（此时 Playwright 事件循环已随 hb 关闭，但同步解析本就与事件循环无关）
        return parse._resolve_sync(results)
    finally:
        hb.close()


def build_engine_chain() -> list:
    """正常版有序兜底链：百度 → 360 → 无头渲染，DeepSeek 官方搜索按优先级插入。

    `settings.search.deepseek_first` 控制官方源在前（优先）还是最后（兜底）。
    """
    chain = [search_baidu, search_so360, search_render]
    if settings.search.deepseek:
        if settings.search.deepseek_first:
            chain.insert(0, search_deepseek)
        else:
            chain.append(search_deepseek)
    return chain


def human_engine_urls(keyword: str, num: int = 10, page: int = 1) -> list[tuple[str, str]]:
    """深度版（拟人浏览器）引擎顺序，返回 [(name, url)]：360 优先 → 百度兜底。

    360 结果页带 `data-mdurl` 真实地址，标题解析干净，反爬阈值也更宽松；
    百度放在兜底，其旧版 `<h3>` 解析器会误抓导航/热闻，仅当 360 无结果时再试。
    """
    engines = []
    s = {"q": keyword}
    if page > 1:
        s["pn"] = str(page)
    engines.append(("so360", "https://www.so.com/s?" + urlencode(s)))

    b = {"wd": keyword, "rn": str(num)}
    if page > 1:
        b["pn"] = str((page - 1) * 10)
    engines.append(("baidu", "https://www.baidu.com/s?" + urlencode(b)))
    return engines
