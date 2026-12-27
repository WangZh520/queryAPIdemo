"""非 MCP 数据源的统一接口（扩展点）。

当前数据源走企查查 MCP（core/mcp_client.py + query_tools.json），不经此基类。
此处保留 BaseSource 作为未来接入通用 HTTP 数据源的扩展点。
"""
from typing import Any


class BaseSource:
    """数据源适配器基类。"""

    name: str = ""  # 数据源名称，用于展示和日志

    def fetch(self, keyword: str) -> list[dict[str, Any]]:
        """按关键字搜索并返回结构化结果。

        返回元素统一结构：
            {"title": str, "url": str, "snippet": str, "extra": dict}
        """
        raise NotImplementedError
