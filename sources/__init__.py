"""数据源扩展点。

当前数据源走 MCP（企查查），由 core/mcp_client.py + query_tools.json 驱动。
此处保留 BaseSource 作为未来非 MCP 数据源的扩展点。
"""
from .base import BaseSource

__all__ = ["BaseSource"]
