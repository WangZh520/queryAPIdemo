# 数据源工具文档（api_docs/）

本目录存放每个数据源工具（MCP tool）的说明，是「接入数据源工具」的唯一输入来源。

> 数据源当前为企查查 MCP 服务器。每个 MCP server 暴露多个工具（tool），本目录
> 记录工具的**入参语义、返回结构、适用维度**，供之后自动编排工具集（
> `query_tools.json`）和生成整合提示词使用。

## 约定

- 按 server 组织，文件名 `{server_name}.md`（如 `qcc-company.md`）。
- 新增/整理某个 server 的工具时，复制 `_template.md` 逐项填写。
- 工具清单与 `mcp_config.json` 里的 server、`query_tools.json` 里的 tool 一一对应。

## 自动接入（预留）

工具文档按统一模板存放后，可脚本化接入：
1. 扫描 `api_docs/` 下的 `*.md`（排除 `_template.md`）
2. 解析每个工具的「输入关键字参数名」与「返回维度」
3. 自动生成/校验 `query_tools.json` 的 `detail_tools`，并写入整合提示词的数据来源说明

（该脚本待文档积累后实现，流程见 `prompts/source_guide.md`。）

## 目录

```
api_docs/
├── README.md          # 本说明
├── _template.md       # 工具文档模板（复制后填写）
└── {server_name}.md   # 各 MCP server 的工具文档（陆续补充）
```
