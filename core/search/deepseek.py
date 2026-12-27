"""DeepSeek 官方第一方「搜索 / 抓取」API（合法源，替代对搜索引擎的反爬抓取）。

- 搜索：`POST {base}/v1/tools/search` → `results:[{title,url,snippet,summary,content,…}]`
- 抓取：`POST {base}/v1/tools/fetch` → `{title, content}`（content 为 Markdown 正文）

鉴权复用 `settings.llm.api_key`（Bearer）。按请求次数计费（¥5/千次，仅成功且有结果才计费），
默认由 `SEARCH_DEEPSEEK` 开关关闭。任何失败一律降级返回空，不影响后续兜底链。
"""
import httpx

from config import settings


def _post(path: str, payload: dict) -> dict:
    with httpx.Client(
        base_url=settings.llm.base_url.rstrip("/"),
        headers={"Authorization": f"Bearer {settings.llm.api_key}"},
        timeout=httpx.Timeout(30.0),
    ) as c:
        r = c.post(path, json=payload)
        r.raise_for_status()
        return r.json()


def search(query: str, count: int = 10) -> list[dict]:
    """官方联网搜索，返回 [{title,url,snippet}]；失败 / 未启用返回 []。"""
    if not settings.search.deepseek or not settings.llm.api_key:
        return []
    try:
        data = _post("/v1/tools/search", {
            "query": query.strip()[:128],
            "count": min(max(1, count), 50),
            "need_content": False,
        })
        results = data.get("results") or []
        return [
            {"title": x.get("title") or "", "url": x.get("url") or "",
             "snippet": x.get("snippet") or x.get("summary") or ""}
            for x in results if x.get("url")
        ]
    except Exception:
        return []


def fetch(url: str) -> str:
    """官方抓单页 → Markdown 正文；失败 / 未启用返回 ""。"""
    if not settings.search.deepseek or not settings.llm.api_key:
        return ""
    try:
        data = _post("/v1/tools/fetch", {"url": url})
        return (data.get("content") or "").strip()
    except Exception:
        return ""
