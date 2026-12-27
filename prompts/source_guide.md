# 数据源接入说明（MCP 工具）

数据源当前是企查查 MCP 服务器，通过 `core/mcp_client.py` 直连。接入一个新工具
只需两步：**① 确认 server 在 `mcp_config.json` 里 → ② 把工具写进 `query_tools.json`**。

## 一、工具集配置（query_tools.json）

按查询维度分两套工具集：

```json
{
  "resolve_tool": { "server": "qcc-company", "tool": "get_company_by_query" },
  "company": {
    "detail_tools": [
      { "server": "qcc-company", "tool": "get_company_profile" },
      { "server": "qcc-risk",    "tool": "get_company_risk_scan" }
    ]
  },
  "person": {
    "detail_tools": [
      { "server": "qcc-executive", "tool": "get_executive_related_companies" },
      { "server": "qcc-executive", "tool": "get_executive_risk_scan" }
    ]
  }
}
```

- `resolve_tool`：解析关键词 → 候选企业，接受模糊关键词，**只配一个，两种模式共用**。
- `company.detail_tools`：企业维度工具，入参统一为 `searchKey`（完整企业名 / 信用代码）。
- `person.detail_tools`：人物维度工具，入参为 `searchKey` + `personName` 双参数。

入参由 orchestrator 按维度自动构造，工具配置里无需写参数。

## 二、接入一个新工具

1. 确认目标 server 已写在 `mcp_config.json` 的 `mcpServers` 里（含 url + Bearer 头）。
2. 在 `query_tools.json` 对应的 `company.detail_tools` 或 `person.detail_tools` 里加一条
   `{"server": …, "tool": …}`。
3. （可选）在 `api_docs/{server_name}.md` 记录该工具的入参参数名与返回维度。
4. 重启 Streamlit 即可生效，无需改 Python 代码。

## 三、三阶段约束（重要）

在调用本文件配置的企查查工具之前，还有一道**实体消歧前置**（不经过 `query_tools.json`，
也不调企查查）：

- `core/baike.py` 查百度百科词条 → `core/entity_resolver.py` + AI 判断规范化名称、
  识别同名歧义 → 界面逐项向用户确认。确认后才进入下面的企查查两阶段。

企查查两阶段约束：

1. 企查查详情工具要求「完整企业名称 / 18 位统一社会信用代码」，直接用模糊关键词会
   返回「多候选」或「无匹配项」。
2. 人物工具（`qcc-executive`）要求「企业名 + 人名」双参数锚定，避免同名误查。

因此企查查侧固定为两阶段：`resolve_tool` 用（已消歧的）规范化名称解析出候选企业 →
用选中的完整企业名（人物维度再加人名）调用 detail_tools。

> 新增工具时，务必确认它属于「详情类」（要完整企业名），而非「解析类」。

## 四、并发与容错

- `mcp_client.query` 按 server 分组调用，但所有工具共享全局信号量（默认 2 并发）与 0.2 秒
  调用间隔（`MCP_MAX_CONCURRENCY` / `MCP_CALL_INTERVAL`），不对付费服务形成突发压力。
- 单个工具失败不影响其他工具；失败结果以 `{"error": "…"}` 记录，交给大模型在报告里标注。

## 五、非 MCP 数据源（预留）

通用 HTTP 数据源走 `sources/base.py` 的 `BaseSource` 扩展点（当前未使用）：
- `name`：数据源名称
- `fetch(keyword) -> list[dict]`：返回 `[{"title", "url", "snippet", "extra"}]`

未来如需接入非 MCP 数据源，再在 `sources/` 下实现并注册。
