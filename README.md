# queryAPIdemo

以 **多引擎网页搜索聚合为主、企查查（QCC）MCP 为辅**，用国内大模型（默认 **DeepSeek**）整合成
Markdown 报告，网页展示 + 下载 + 落盘保存。

- **查企业**：输入企业关键词 → 网页聚合该企业的完整信息，企查查工商数据作补充
- **查人**：输入「人名 + 企业名」→ 聚合该自然人的**生平简历**（获奖 / 任职 / 演讲 /
  发帖 / 事迹，带时间线），企查查任职 / 投资 / 风险数据作补充

**全程由 AI 控制**：先由 AI 规划一组搜索关键词，再聚合网页结果，最后把「网页（主）+
企查查（补充）+ 百科背景」整合成简历。网页来源的每条事实都**标注出处并携带链接**，来源
不限于百度（新闻站、论坛帖等均可）。

原始数据（**母版**）与整合结果（**完全版**）同时保留，目录结构为之后接入向量库预留。

## 核心流程

```
输入（两种维度）
  · 查企业：企业关键词
  · 查人：人名 + 企业名
     ↓
[阶段0 实体消歧] 百度百科 + AI（不联网搜索、不调企查查）
  · 百科查词条 → AI 判断规范化名称（工商全称 / 人名）+ 关系 + 行业 + 置信度
  · 不确定项（同名歧义、百科与输入不符）逐项向用户确认
     ↓ 确定的规范化名称（+ 人名 + 行业）
[阶段1 识别企业] get_company_by_query 解析候选企业（单个自动选中 / 多个手动选）
     ↓ 完整企业名（+ 人名）
[阶段2 AI 规划搜索] AI 生成一组关键词（生平 / 企业各维度）
  + 行业专业 / 通用权威库定向（官网、论文库、裁判文书、专利、政府采购等）
     ↓
[阶段3 免费网页检索] 百度 / 360 搜索聚合（主数据源）
  · 正常版：单轮快抓标题 / 链接 / 摘要；深度版：多线程 + 翻页 + 抓正文 + 迭代扩词 + 缺口补挖
  · 反爬兜底：Playwright 无头渲染 → 截图 + 视觉模型 deepseek-flash 识图
  · 抓正文时增量识别「观点账本」与「大事记账本」；材料按域名打来源等级
     ↓ 带标题 + 链接 + 摘要 + 正文的结果 [{query, results}] / 扁平材料
[阶段4 企查查补充]（付费数据源，检索流程最后；默认关）MCP 查询固定核心工具集
     ↓ 结构化事实 {server: {tool: [text]}}
[阶段5 AI 整合] 网页为主 + 企查查补充 + 百科背景
  · 观点 / 大事记章节注入；每条事实标注来源 [n] 与等级，人物产出时间线简历
  · 整合后追加「事实核验」段
     ↓ Markdown
[落盘] data/raw（母版）+ data/final（完全版）+ data/briefs（场景简报）+ data/index.json + data/domain_ledger.json（域名账本）+ logs（合规审计）
[输出] 网页展示 + 下载
```

> 企查查接口费用较高，因此先用免费的百度百科 + AI 消歧得到规范化名称，**用户确认后
> 才调用企查查**，且查询放在**检索流程最后**（网页检索完成后、整合前）。完整信息以公开
> 网页搜索为主，企查查降级为「结构化事实补充」（预设 1 个解析 + 14/18 个详情工具，不做
> 模型动态选工具）。反爬页面用「渲染文本 + 截图识图」两者结合兜底。
>
> 企查查 MCP 现在**默认关闭**（页面开关 `use_mcp`）；关闭时仅用网页搜索 + 百科 + 大模型。

**合规抓取（合法爬取、不攻击、撞墙就回头）**：深度抓正文前先查站点 `robots.txt`
（5xx 视为完全禁止、遵守 `Crawl-delay`）；登录墙 / 验证码页直接丢弃；403 / 429 立即回头，
503 尊重 `Retry-After`；搜索页软拦截（200 但解析为空）也计入失败；失败后等几十秒再试、
次数封顶，不重试风暴、不绕过验证码。**搜索跳转链只解析跳转端点的 `Location`，不请求、
不下载目标页面**；限速分两通道——动态第三方走全局单通道，行业库固定权威域名按域名限速、
可并行（同一域名仍保持间隔）；所有出站请求都过所属限速通道；单域名
默认最多抓 30 篇正文。访问的域名见 [docs/爬取域名清单.md](docs/爬取域名清单.md)。
可选启用 DeepSeek 官方 Search/Fetch API（`SEARCH_DEEPSEEK`），用合法第一方接口减少对
搜索结果页的依赖。

## 技术栈

| 组件 | 选型 |
|------|------|
| 界面 | Streamlit |
| 实体消歧 | 百度百科 `BaikeLemmaCardApi`（免费）+ 大模型判断 |
| 完整信息（主） | 多引擎搜索聚合：百度 / 360 httpx + Playwright 无头渲染兜底 |
| 官方搜索/抓取（可选） | DeepSeek Search/Fetch API（`SEARCH_DEEPSEEK` 开关，合法第一方）|
| 结构化补充 | 企查查 MCP 服务器（11 个可配置，本项目用 5 个；1 个解析 + 32 个详情工具），Python 直连 |
| 反爬识图 | Playwright 截图 + 视觉模型（DeepSeek `deepseek-flash`）|
| 行业专业检索 | `industry_sources.json` 行业库 + 通用权威库定向（官网 / 论文库 / 裁判文书 / 专利等）|
| 观点 / 大事记 | 双账本（`stance` / `events`，共享 `ledger`）+ 时间线合成 |
| 来源分级 | `source_grade` 按域名确定性分级，报告来源列表标注 |
| 大模型整合 | 国内大模型（OpenAI 兼容，默认 DeepSeek `deepseek-chat`）|
| MCP 传输 | `mcp` SDK，Streamable HTTP（`streamable_http_client` + Bearer 头）|
| 配置 | python-dotenv（`.env`）+ `mcp_config.json` |

## 目录结构

```
queryAPIdemo/
├── app.py                 # Streamlit 入口（双模式 + 消歧确认 + 查询交互）
├── config.py              # 配置（大模型 + 抓取参数 + 文档目录，Settings 分组）
├── run_deep.py            # 独立深度检索跑批（脱离界面，后台跑 N 小时；--mcp）
├── run_task.ps1           # 长跑包装：禁睡眠/合盖/休眠，结束自动恢复原电源设置
├── make_brief.py          # 场景简报补做 CLI（历史报告 → data/briefs/）
├── mcp_config.json        # 企查查 MCP 服务器配置（含 token，不入库）
├── query_tools.json       # 工具集配置（企业/人物两套核心工具）
├── industry_sources.json  # 行业库（行业 → 检索模板，含保留键「通用权威」）
├── core/                  # baike / entity_resolver / industry / mcp_client / content_filter / robots / backoff / browser / crawler / stance / events / ledger / source_grade / orchestrator / pipeline / output / search/ / llm/
├── sources/               # 数据源扩展点（BaseSource，非 MCP 源预留）
├── api_docs/              # 数据源接口文档（MCP 工具文档）
├── prompts/               # 提示词与模板（规划 / 实体 / 整合 / 观点账本 / 大事记 / 核验）
├── data/                  # 文档整理目录（raw / final / briefs / chunks / index / domain_ledger）
├── docs/                  # 方案设计 + 使用说明 + 爬取域名清单 + 合规审查 + 代码导览 + 调研报告
├── requirements.txt       # 直接依赖
├── requirements-lock.txt  # 完整锁定依赖（pip freeze）
└── .env.example           # 配置模板
```

## 快速开始

```powershell
# 1. 创建并激活虚拟环境
python -m venv .venv
.venv\Scripts\Activate.ps1

# 2. 安装依赖
pip install -r requirements.txt

# 3. 安装无头浏览器（反爬兜底用，一次即可）
.venv\Scripts\python.exe -m playwright install chromium

# 4. 配置两项凭证（两把不同的钥匙）：
#    a) .env：DeepSeek 大模型 key（含视觉模型，用于截图识图）
#       LLM_API_KEY=sk-你的key
#       LLM_VISION_MODEL=deepseek-flash
#    b) mcp_config.json：企查查 MCP 服务器地址 + Bearer token
#    注：百度百科、百度搜索为公开来源，无需配置凭证

# 5. 启动
.venv\Scripts\python.exe -m streamlit run app.py
```

浏览器打开 `http://localhost:8501`：

- **查企业**：输入企业名（如「腾讯」）→ 搜索 → 查看百科 + AI 消歧结果 → 确认不确定项 →
  选候选企业 → 确认查询
- **查人**：输入「人名 企业名」（如「马化腾 腾讯」）→ 搜索 → 查看消歧结果 → 逐项确认
  不确定项 → 选候选企业 → 确认查询

## Web 前端（Vue 3，推荐）

除了原有 Streamlit 入口，项目提供了一套现代化的 Vue 3 单页前端（深空极光视觉 + 玻璃拟态 + 霓虹渐变），
复用 `core/` 全部能力，不改动检索链路：

```powershell
# 在项目根目录（需已安装 Python 依赖；前端已构建在 web-vue/dist/）
python web_app.py                      # 默认 http://127.0.0.1:8600
python web_app.py --port 9000          # 自定义端口
```

- 检索台：`http://127.0.0.1:8600/`
- 代码流程全景：`http://127.0.0.1:8600/flow`（首页顶栏「流程」进入）

界面亮点：

- **分阶段引导**：首页检索入口 → 实体消歧确认（两张实体卡 + 置信度 + 百科词条）→ 候选企业选择 →
  实时进度 → 报告阅读，顶部步骤条贯穿全程
- **正常 / 深度双模式**：正常版展示阶段流水线 + 搜索关键词 chip + 实时日志；深度版展示
  用时环形仪表、8 项实时统计（自动滚动计数）、当前动作、暂停 / 继续 / 停止控制
- **报告阅读体验**：Markdown 渲染（marked + DOMPurify）、自动目录与滚动高亮、字数 / 阅读时长
  元信息、复制全文、下载 Markdown、场景简报 Tab
- **历史报告抽屉**：读取 `data/index.json`，一键回看 `data/final/*.md` 与 `data/briefs/*.md`
- **在线配置**：右上角「配置」可填写 LLM Base URL / 模型 / API Key / 视觉模型，支持写回 `.env`；
  未配置 Key 时提示并以 mock 模式运行
- **细节交互**：示例关键词一键填充、Enter 提交、开关与分段控件、Toast 提示、鼠标聚光背景、
  页面 / 阶段过渡动画、键盘可达性、响应式适配（桌面 / 移动端）
- **代码流程全景页 `/flow`**：8 个阶段交互式流程探索器（代码入口 / 数据交接 / 关键机制 / AI 参与 /
  失败降级）、正常版 vs 深度版对比、深度抓取引擎（流水线 / 合规五道墙 / 双账本）、分层代码地图
  （点击模块看职责与关键函数）、17 个 AI 调用点与降级表、落盘产物与四条职责边界

前端工程 `web-vue/`（Vue 3 + Vite + Vue Router 4）：

- 开发：`cd web-vue && npm install && npm run dev` → `http://127.0.0.1:5174/`（`/api` 自动代理到 8600）
- 重新构建：`cd web-vue && npm run build`（产物 `web-vue/dist/`，`server.py` 直接托管）
- 技术栈：Vue 3（`<script setup>` + Composition API）+ Vue Router 4 + Vite + marked + DOMPurify
- 结构：`views/ConsoleView.vue`（查询状态机编排）、`views/FlowView.vue`（流程全景）、
  `components/console/*`（Hero / Confirm / Select / Running / Report 阶段组件）、`components/flow/*`、
  `stores/`（ui / toast）、`composables/useStatus.js`、`data/flow.js`

后端：`web/server.py`（FastAPI 接口 + Vue 构建产物托管）、`web/jobs.py`（正常 / 深度后台任务包装）。

## 文档指引

| 文档 | 内容 |
|------|------|
| [docs/README.md](docs/README.md) | **文档索引**：文档地图、阅读路径、维护约定 |
| [docs/方案设计.md](docs/方案设计.md) | 完整技术方案、数据流架构、向量库预留 |
| [docs/使用说明.md](docs/使用说明.md) | 换电脑装环境、配置、启动 |
| [docs/代码导览.md](docs/代码导览.md) | 代码结构与业务流程导览（目录树 / 主流程 / 扩展点） |
| [docs/代码与AI分工.md](docs/代码与AI分工.md) | 用户侧 / 代码 / AI 三泳道分工、逐步传参、流程图、边界澄清 |
| [docs/爬取域名清单.md](docs/爬取域名清单.md) | 运行时会访问的网络域名（合规审计 / 白名单） |
| [docs/合规审查.md](docs/合规审查.md) | 模拟人工合法采集的目的、边界、五道墙、审查发现与运行守则 |
| [docs/调研报告.md](docs/调研报告.md) | 项目调研（技术栈 / 成本 / 评估 / 边界） |
| [docs/系统完善度评估.md](docs/系统完善度评估.md) | 设计总览 + 完善度矩阵 + 已知缺口与路线图 |
| [prompts/plan_search.md](prompts/plan_search.md) | AI 搜索规划提示词（生成关键词） |
| [prompts/entity_resolve.md](prompts/entity_resolve.md) | 查人模式实体消歧提示词（人名 + 企业名） |
| [prompts/entity_resolve_company.md](prompts/entity_resolve_company.md) | 查企业模式实体消歧提示词（企业关键词） |
| [prompts/output_format.md](prompts/output_format.md) | 企业维度 Markdown 格式模板 |
| [prompts/integrate.md](prompts/integrate.md) | 企业维度整合提示词 |
| [prompts/output_format_person.md](prompts/output_format_person.md) | 人物生平简历 Markdown 格式模板 |
| [prompts/integrate_person.md](prompts/integrate_person.md) | 人物维度整合提示词 |
| [prompts/source_guide.md](prompts/source_guide.md) | 数据源（MCP 工具）接入流程 |
| [api_docs/_template.md](api_docs/_template.md) | 数据源工具文档模板 |

## 当前状态

- ✅ 多引擎网页搜索聚合为主、企查查 MCP 为补充的新架构落地
- ✅ AI 全程控制：规划搜索关键词 → 聚合网页 → 整合（人物产出时间线简历）
- ✅ 网页来源标注出处并携带链接（来源不限百度，新闻站 / 论坛帖均可），来源列表标注等级
- ✅ 反爬兜底：Playwright 无头渲染 + 截图识图（deepseek-flash 视觉模型）
- ✅ 实体消歧前置（百度百科 + AI，确认后才调企查查，且查询在检索流程最后）
- ✅ 双模式并存 + 搜索深度开关（正常版快抓 / 深度版慢速深挖）
- ✅ 深度检索：时长选择（1/2/4/8/12 小时）+ 迭代扩词 + 管理 AI + 断点续跑
- ✅ 观点账本（四段式清洗 + 时间线）+ 大事记账本（事件时间线 + 年份缺口补挖）
- ✅ 行业专业检索 + 通用权威库定向（独立队列与种子并行）；来源分级标注
- ✅ 域名声望账本（静态名单必须参考 + 名单外域名由 LLM 评分、跨运行累积）
- ✅ 合规抓取：robots（含 5xx 保守禁止 / Crawl-delay）+ 垃圾过滤 + 域名退避 + Retry-After +
  拟人重试 + 逐请求双通道限速（固定权威域名按域并行；动态第三方全局单通道）
- ✅ 企查查 MCP 开关（默认关）+ 独立跑批 `run_deep.py`（--mcp）+ 域名清单
- ✅ 报告提炼层：多场景简报（拜会 / 合作洽谈 / 采访），独立目录 `data/briefs/`，`[n]` 沿用原报告来源、不改原报告
- ✅ 管理 AI（节奏 / 避域名 / 收手）+ 事实交叉核验
- ✅ DeepSeek 官方搜索/抓取源（开关 + 优先级反转）
- ⏳ 母版接入向量库存储（预留目录，后期处理）
- ⏳ 完全版整合质量优化（后期处理）
- ⏳ 待补：`qcc-history` 服务器连接、`qcc-document-mcp`（stdio/npx）支持
