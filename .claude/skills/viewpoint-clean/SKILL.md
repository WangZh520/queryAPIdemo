---
name: viewpoint-clean
description: 清洗「观点/立场账本」——去重合并近义观点、日期归一、剔除非观点噪声，并可进一步合成「按时间段 + 找话题」的时间线章节。用于深度检索产出的观点账本（checkpoint 的 viewpoints 字段）或任意 viewpoints JSON。触发词：观点清洗、观点账本、清洗观点、观点时间线、观点合并、找话题、stance clean。
---

# 观点账本清洗 / 时间线合成

对 queryAPIdemo 抓取出的「观点账本」做独立清洗，并可合成时间线章节。

## 何时用
- 用户要给某个 doc 的观点账本去重、合并近义、归一日期、剔除非观点噪声。
- 用户要把账本整理成「按时间段 + 找话题」的《观点与立场》章节。
- 用户提到「清洗观点 / 观点账本 / 观点时间线 / 观点合并 / 找话题」。

## 输入从哪来
1. 深度检索的 checkpoint：`data/raw/{doc_id}/progress.json`，其中 `viewpoints` 字段就是账本。
2. 任意含 `viewpoints` 数组的 JSON，或直接是 viewpoints 数组。

## 怎么做
运行项目根目录的 CLI（需要已配好 `.env` 的 `LLM_API_KEY`）：

- 只看清洗结果（JSON，含 meta 统计 + dropped 处置日志）：
  `python clean_viewpoints.py "<账本.json>" [--entity-type person|company] [--entity-name 规范名] [--alias 别名] [--out 干净.json]`
- 直接合成时间线 Markdown（内部先清洗再合成）：
  `python clean_viewpoints.py "<账本.json>" --timeline [--entity-type person|company] [--entity-name 规范名] [--out 时间线.md]`

若账本藏在 checkpoint 里，先提取成独立 JSON：
`python -c "import json; d=json.load(open('data/raw/<doc_id>/progress.json', encoding='utf-8')); print(json.dumps(d.get('viewpoints', []), ensure_ascii=False))" > 账本.json`

## 说明
- 清洗是多遍流水线：① 代码确定性归一（日期 yyyy-mm、stance/dimension 受控词表、sources 去重、精确同句合并、attribution 由引文人称判定）→ ② LLM 判定打分（每条打 is_viewpoint / is_subject / confidence，多次采样取均值）→ ③ 语义去重（LLM 找近义重复组并打 dup_score）→ ④ 对抗复审（专门挑错：wrong_keep/wrong_drop/wrong_merge/bias，多次采样多数投票）。
- 输出 {meta, viewpoints, dropped, review}：确定性字段由代码保证（不丢出处、不改原意、正反观点对称保留）；LLM 三层各司其职并打分，复审兜底挑错（wrong_drop 恢复、wrong_keep/wrong_merge/bias 标 needs_review）。任一层 LLM 失败都回退到已归一账本，不丢数据。
- 时间线 = 观点演变（按时间段）+ 当前关注焦点（找话题）+ 长期稳定 vs 近期转向 + 分领域观点，全程客观中立。
