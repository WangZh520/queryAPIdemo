# 文档整理目录（data/）

查询结果的存储目录，遵循「向量库友好」结构：每次查询产生一对
**母版 + 完全版**，并登记到 `index.json` 索引，方便之后接入向量数据库。

## 结构

```
data/
├── raw/                # 母版：数据源原始结构化数据（JSON，整合前）
├── final/              # 完全版：AI 整合后的 Markdown（成品）
├── briefs/             # 场景简报（提炼层）：{doc_id}_brief*.md，独立目录，不与原报告混放
├── chunks/             # 预留：文档切片（接入向量库时切块存放）
├── index.json          # 索引：每次查询的元数据（向量库 metadata 雏形）
└── domain_ledger.json  # 域名声望临时账本（静态名单外域名的 LLM 权威分，跨运行累积）
```

## 流程

1. 免费网页检索（正常版一轮 / 深度版多线程全程）→ 原始数据写入 `raw/{doc_id}.json`（母版）
2. （开关打开时）检索流程最后查企查查 MCP，结果并入母版 `sources` 字段
3. AI 整合 → Markdown 写入 `final/{doc_id}.md`（完全版）
4. 更新 `index.json`，登记本次查询的元数据
5. （可选）报告提炼层：按场景（拜会 / 合作洽谈 / 采访）写 `briefs/{doc_id}_brief*.md`，
   不改原报告、不改 index；来源 `[n]` 沿用原报告编号

其中 `doc_id = {keyword}_{YYYYMMDD_HHMMSS}`（keyword 清洗为安全文件名字符）。

深度版另写 `raw/{doc_id}/progress.json`：已抓材料（`material`）、两本账本（`viewpoints` /
`events`）、已抓 URL（`seen_urls`）、已搜关键词（`used_queries`），用于断点续跑；
反爬截图存 `raw/{doc_id}/shots/`。

母版 JSON 有两个数据字段：

- `web`：网页搜索结果（主数据源）。正常版形如 `[{query, results: [{title, url, snippet}]}]`；
  深度版是扁平材料列表 `[{dimension, query, title, url, snippet, text, source_grade}]`。
- `sources`：企查查 MCP 原始数据（补充），是「server → 工具 → 文本列表」三层结构；
  开关打开时在检索流程最后查询后并入。

```json
// 正常版示例（深度版 web 为扁平材料列表）
{
  "web": [
    { "query": "马化腾 生平 履历",
      "results": [ { "title": "…", "url": "https://…", "snippet": "…" } ] }
  ],
  "sources": {
    "qcc-company": { "get_company_profile": ["…原始 JSON 文本…"] },
    "qcc-risk":    { "get_company_risk_scan": ["…"] }
  }
}
```

## 向量库接入（预留）

- 把 `final/` 下的 md 切块，存到 `chunks/`
- 以 `index.json` 中对应记录的元数据作为每个 chunk 的 metadata
- embedding 后入库，即可支持语义检索，无需重构现有目录
