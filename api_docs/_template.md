# {server_name} MCP 服务器工具文档

> 复制本文件为 `{server_name}.md`，逐项填写后即可按此接入工具集（`query_tools.json`）。

## 基本信息

- server: {mcp_config.json 中的 server 名，如 qcc-company}
- 简介: {一句话说明该 server 覆盖的维度（工商 / 风险 / 知识产权 / 经营 …）}
- 传输: {Streamable HTTP / stdio}

## 工具清单

| 工具（tool） | 输入关键字参数名 | 返回维度 | 说明 |
|--------------|------------------|----------|------|
| get_company_by_query | {如 searchKey} | 企业解析（候选列表） | 关键词 → 多候选 |
| get_xxx | {keyword_param} | {工商/风险/…} | {说明} |

## 认证

- 方式: Bearer Token（`mcp_config.json` 里该 server 的 `headers.Authorization`）

## 入参约定

- 大多数工具接受「完整企业名称」或「18 位统一社会信用代码」。
- 仅 `resolve_tool`（如 `get_company_by_query`）接受模糊关键词。
- 详情工具需先经解析工具拿到完整企业名后再调用（两阶段）。

## 返回结构

```json
{
  "示例字段": "粘贴一条真实返回（call_tool 的 content[0].text），供整合提示词对照"
}
```

## 备注

{字段含义、限流、空结果约定（「无匹配项」）、编码、注意事项等}
