"""MCP 直连：加载服务器配置，按 server 分组调用工具。

工具调用统一为 ``{"server", "tool", "params"}``，params 为已填好的实际入参。
不同 server 之间可并行，但所有工具调用共享一个全局信号量（默认 2 并发）并带 0.2 秒
间隔——付费数据源也按拟人节奏调用，不形成突发压力。
"""
import asyncio
import json
import os
from pathlib import Path

from mcp import ClientSession
from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client

from config import settings

_CONFIG_PATH = Path(settings.paths.mcp_config)

# 付费数据源也按「拟人节奏」调用：全局最多 2 个并发，调用之间有 0.2 秒间隔，
# 避免一次查询把十几个工具同时打向同一服务（不对数据源造成突发压力）。
_MAX_CONCURRENCY = max(1, int(os.getenv("MCP_MAX_CONCURRENCY", "2")))
_CALL_INTERVAL = max(0.0, float(os.getenv("MCP_CALL_INTERVAL", "0.2")))


def load_servers() -> dict:
    cfg = json.loads(_CONFIG_PATH.read_text(encoding="utf-8"))
    return cfg.get("mcpServers", {})


def _extract_text(result) -> list[str]:
    texts = []
    for block in getattr(result, "content", []) or []:
        text = getattr(block, "text", None)
        if text:
            texts.append(text)
    return texts


async def _call_server_tools(server_name, server_cfg, tool_calls, sem: asyncio.Semaphore):
    headers = server_cfg.get("headers")
    http_client = create_mcp_http_client(headers=headers)
    results: dict[str, object] = {}

    try:
        async with streamable_http_client(server_cfg["url"], http_client=http_client) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()

                async def call_one(tc):
                    tool = tc["tool"]
                    try:
                        async with sem:  # 全局并发上限：不对付费数据源形成突发压力
                            result = await session.call_tool(tool, tc.get("params", {}))
                            await asyncio.sleep(_CALL_INTERVAL)
                        return tool, _extract_text(result)
                    except Exception as exc:
                        return tool, {"error": f"{type(exc).__name__}: {exc}"}

                items = await asyncio.gather(
                    *(call_one(tc) for tc in tool_calls), return_exceptions=True
                )
                for item in items:
                    if isinstance(item, BaseException):
                        continue
                    tool, data = item
                    results[tool] = data
    except Exception as exc:
        # 连接/初始化失败：整组工具都记为失败
        for tc in tool_calls:
            results[tc["tool"]] = {"error": f"{type(exc).__name__}: {exc}"}

    return server_name, results


def query(tool_calls: list[dict]) -> dict:
    """并发调用工具，返回 ``{server: {tool: [text]}}``。

    tool_calls: ``[{"server": "qcc-company", "tool": "...", "params": {...}}]``
    """
    servers = load_servers()
    by_server: dict[str, list] = {}
    for tc in tool_calls:
        if tc["server"] in servers:
            by_server.setdefault(tc["server"], []).append(tc)

    async def run():
        sem = asyncio.Semaphore(_MAX_CONCURRENCY)
        tasks = [
            _call_server_tools(name, servers[name], tcs, sem)
            for name, tcs in by_server.items()
        ]
        gathered = await asyncio.gather(*tasks, return_exceptions=True)
        out: dict[str, dict] = {}
        for item in gathered:
            if isinstance(item, BaseException):
                continue
            name, data = item
            out[name] = data
        return out

    return asyncio.run(run())
