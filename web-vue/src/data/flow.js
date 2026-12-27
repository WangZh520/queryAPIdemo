/** 代码流程全景页数据（与静态版 flow.js 保持一致，Vue 版以数据驱动渲染）。 */

export const TAG_LABEL = { code: '代码', ai: 'AI', mix: '代码 + AI', paid: '可选 · 付费', free: '免费' }

export const STAGES = [
  {
    key: 'input', num: '00', phase: '入口', title: '输入与入口', short: '一句话，两个维度，两种深度',
    icon: 'sparkles', accent: 'cyan', tags: ['code'],
    tagline: '用户输入的「企业关键词」或「人名 + 企业名」，经由入口层进入统一的 core 流程。',
    files: [
      ['app.py', 'Streamlit 四态状态机'],
      ['web/server.py', 'FastAPI /api/*'],
      ['web/jobs.py', 'NormalJob · DeepHandle'],
      ['run_deep.py', '独立跑批 CLI'],
      ['config.py', 'Settings 单例'],
    ],
    flow: [
      ['用户输入', '企业关键词 / 人名 + 企业名'],
      ['选择', '查询维度 · 搜索深度 · MCP / 账本开关'],
      ['进入', 'doc_id = output.make_doc_id()'],
    ],
    points: [
      'Streamlit（app.py）与新版 Web（web/）两个入口共享同一套 core/ 流程',
      '查企业：关键词 → 企业全貌；查人：人名 + 企业名 → 生平简历 + 时间线',
      '正常版分钟级快抓 / 深度版多线程深挖（1 ~ 12 小时，可暂停 / 继续 / 停止）',
      '所有可调参数集中在 config.py（.env 驱动），换大模型只改三行配置',
    ],
    ai: [],
    fallback: ['未配置 LLM_API_KEY 时各 AI 调用点走 mock 占位，流程仍可完整跑通'],
  },
  {
    key: 'resolve', num: '01', phase: '阶段 0 · 实体消歧', title: '实体消歧', short: '百科 + AI 先认人认企业，不调企查查',
    icon: 'scan', accent: 'violet', tags: ['mix', 'free'],
    tagline: '百度百科 + 大模型先认人认企业 —— 不联网搜索、不调企查查；不确定项交给用户拍板。',
    files: [
      ['core/entity_resolver.py', 'split_input · resolve · resolve_company_keyword'],
      ['core/baike.py', 'query'],
      ['core/llm/resolver.py', 'resolve_entities · resolve_company_entity'],
      ['prompts/', 'entity_resolve.md · entity_resolve_company.md'],
    ],
    flow: [
      ['输入', 'raw 文本'],
      ['百科', 'baike.query ×2 → 词条卡片'],
      ['AI 消歧', '规范名 / 关系 / 行业 / 置信度'],
      ['确认', '不确定项逐项拍板'],
    ],
    points: [
      '人物 / 企业词条类型反了会自动交换（顺序自纠）',
      'AI 只依据喂入的百科数据判断，候选选项不得编造；没有候选时由用户手动输入',
      '输出规范化名称（企业优先工商全称）、关系、行业标签（61 个行业词表逐字选一）与置信度',
      '确认完成后才进入后续流程 —— 付费的企查查阶段永远排在后面',
    ],
    ai: [
      'LLM 输出：{person, company, relation, industry, uncertainties}',
      '提示词：entity_resolve.md / entity_resolve_company.md',
    ],
    fallback: [
      '无 key 或异常 → mock：保留原名、置信度 low、行业「其他」',
      '不确定项由界面逐项确认（选项 / 手动输入 / 跳过）兜底',
    ],
  },
  {
    key: 'company', num: '02', phase: '阶段 1 · 识别企业', title: '候选企业（可选）', short: '仅启用企查查 MCP 时，解析企业候选',
    icon: 'building', accent: 'amber', tags: ['code', 'paid'],
    tagline: '只有打开「启用企查查 MCP」时才执行：用解析工具拿到完整企业名候选。',
    files: [
      ['core/orchestrator.py', 'resolve_company'],
      ['core/mcp_client.py', 'query'],
      ['query_tools.json', 'resolve_tool → qcc-company.get_company_by_query'],
    ],
    flow: [
      ['输入', '规范化企业名'],
      ['MCP', 'get_company_by_query'],
      ['输出', '候选 [{name, code}]'],
      ['选择', '单个自动选中 / 多个手动选择'],
    ],
    points: [
      '工具清单固定在 query_tools.json，不做模型动态选工具',
      '未开启 MCP 时直接采用消歧得到的规范企业名，跳过本阶段',
      '未配置 mcp_config.json 时界面开关置灰，不会发起付费调用',
    ],
    ai: [],
    fallback: [
      '解析失败 / 无候选 → 提示返回修改，或仍用当前名称继续',
      'MCP 连接异常 → 前端提示错误，不阻塞用户重新输入',
    ],
  },
  {
    key: 'plan', num: '03', phase: '阶段 2 · 搜索规划', title: 'AI 规划搜索', short: 'AI 决定搜什么，代码负责去重与定向',
    icon: 'target', accent: 'violet', tags: ['mix'],
    tagline: '让 AI 决定「搜什么」，代码负责去重、补齐行业专业与通用权威库定向。',
    files: [
      ['core/llm/planner.py', 'plan_searches · plan_search_deep'],
      ['core/industry.py', 'normalize · queries · rounds'],
      ['industry_sources.json', '行业 → 检索模板'],
      ['prompts/', 'plan_search.md · plan_search_deep.md'],
    ],
    flow: [
      ['输入', '实体名 + 类型（person / company）'],
      ['AI', '关键词列表 / 分轮计划'],
      ['代码', '近义去重（阈值 0.8）+ 行业定向'],
      ['输出', '关键词队列 / 双队列'],
    ],
    points: [
      '正常版：最多 6 个宽泛关键词；深度版：输出分轮计划 [{dimension, queries}]（20~50 词）',
      '行业自动识别（消歧时顺带输出，失败「其他」）；保留键「通用权威」始终叠加',
      '定向模板覆盖官网 / 论文库 / 裁判文书 / 专利 / 政府采购等 site: 检索',
      '深度版行业方向进入独立队列，与 AI 种子队列交替消费、公平推进',
    ],
    ai: [
      'llm.plan_searches() → {queries: [...]}（≤6）',
      'llm.plan_search_deep() → {rounds: [{dimension, queries}]}',
    ],
    fallback: ['无 key / 异常 → mock 模板关键词，不阻塞检索'],
  },
  {
    key: 'search', num: '04', phase: '阶段 3 · 网页检索', title: '网页检索（主数据源）', short: '百度 / 360 / 渲染兜底；深度版多线程 + 抓正文',
    icon: 'globe', accent: 'cyan', tags: ['mix'],
    tagline: '免费网页为主：正常版单轮快抓，深度版多线程抓正文并同步维护两本账本。',
    files: [
      ['core/search/', 'search · search_many · search_human'],
      ['core/search/engines.py', '百度 → 360 → 无头渲染'],
      ['core/search/parse.py', '结果解析 · 跳转链解析'],
      ['core/crawler.py', 'DeepCrawler.run · _worker_loop'],
      ['core/browser.py', 'Playwright HumanBrowser'],
      ['core/robots.py · backoff.py · content_filter.py', '合规三件套'],
    ],
    flow: [
      ['输入', '关键词列表 / 分轮计划'],
      ['检索', '百度 · 360 · 渲染兜底'],
      ['抓取', 'robots → 限速 → 正文 → 识图'],
      ['输出', '扁平材料 + 双账本'],
    ],
    points: [
      '正常版：search_many 串行 + 3 秒间隔，单轮首页标题 / 摘要；兼容 360 跳转链解析',
      '深度版：4 worker 双队列交替、翻页 ×3、正文全文、迭代扩词、年份缺口补挖、每 5 秒 checkpoint',
      '抓正文前过合规闸门：URL 安全门槛 → 垃圾页过滤 → robots → 域名退避 → 单域上限 30 → 限速通道',
      '反爬兜底：空正文页截图 + 视觉模型（deepseek-flash）识图；可选 DeepSeek 官方搜索 / 抓取 API',
    ],
    ai: [
      'llm.read_image() 截图识图（仅页面无文字时）',
      'stance.extract() / events.extract()：每抓一条正文增量抽取',
      'llm.plan_next_round() / plan_more() / supervise()：队列空时的扩词与收手建议',
    ],
    fallback: [
      '引擎失败顺延下一引擎；全部失败保留标题摘要',
      'robots 禁止 / 403 / 429 / 验证码 → 整条跳过并冷却该域名',
      '识图失败 → 空正文，不阻塞后续抓取',
    ],
  },
  {
    key: 'mcp', num: '05', phase: '阶段 4 · 企查查补充', title: '企查查 MCP（可选 · 付费）', short: '放在检索流程最后，默认关闭 = 零费用',
    icon: 'plug', accent: 'amber', tags: ['code', 'paid'],
    tagline: '付费数据源放在检索流程最后、整合之前；开关默认关闭 —— 关着就是零费用。',
    files: [
      ['core/orchestrator.py', 'fetch_company_details · fetch_person_details'],
      ['core/mcp_client.py', 'query（按 server 分组并发）'],
      ['query_tools.json', 'company 14 工具 / person 18 工具'],
    ],
    flow: [
      ['输入', '完整企业名（+ 人名）'],
      ['MCP', '工具集并发（2 并发 + 0.2s 间隔）'],
      ['输出', '{server: {tool: [text]}}'],
    ],
    points: [
      '固定核心工具集：企业查工商 / 股东 / 财务 / 风险 / 知产 / 经营；人物查任职 / 投资 / 风险',
      '全局最多 2 个并发工具调用 + 0.2 秒间隔，不形成突发压力',
      '单个工具失败只记该工具错误，不影响其他工具',
      '查询时机在网页检索完成后、AI 整合之前（付费阶段不参与免费检索）',
    ],
    ai: [],
    fallback: [
      '开关关闭 / 未配置 → 直接跳过，不产生费用',
      '整批失败 → 仅用网页 + 百科材料继续整合',
    ],
  },
  {
    key: 'integrate', num: '06', phase: '阶段 5 · 收尾整合', title: 'AI 整合与核验', short: '域名评分 → map-reduce → 后置注入 → 核验',
    icon: 'layers', accent: 'pink', tags: ['mix'],
    tagline: '域名打分 → map-reduce 整合 → 代码后置注入时间线 → 追加事实核验段。',
    files: [
      ['core/pipeline.py', 'finalize_deep'],
      ['core/domain_repo.py', 'rate_domains · annotate_all'],
      ['core/llm/integrator.py', 'integrate · integrate_deep · verify'],
      ['core/stance.py · core/events.py', 'timeline'],
      ['prompts/', 'integrate*.md · summarize_dimension.md · verify.md'],
    ],
    flow: [
      ['输入', '材料 + 百科 + 企查查'],
      ['map', '分维度总结（每维 ≤20 条）'],
      ['reduce', '最终报告 Markdown'],
      ['后置', '注入时间线 + 事实核验'],
    ],
    points: [
      '域名声望评分在整合前完成并回填权重，来源列表才显示真实权威度（静态名单永不被覆盖）',
      '每条事实标注 [n] + 链接 + 来源等级与权威度；观点 / 大事记长章节由代码后置注入，避免 reduce 输出截断',
      '观点清洗四段式：归一 → 判定（3 采样均值）→ 语义去重 → 对抗复审（3 采样多数表决）',
      '正常版走一次 integrate()；深度版走 map-reduce（integrate_deep）',
    ],
    ai: [
      'summarize_dimension.md（map）· integrate*.md（reduce）',
      'stance_timeline.md · events_timeline.md（时间线）· verify.md（核验）',
      'rate_sources.md（域名权威评分）',
    ],
    fallback: [
      '单维度总结失败 → 跳过该维度；整合失败 → 上层报错并保留 raw',
      '核验失败 → 不追加核验段；无 key → mock 罗列',
    ],
  },
  {
    key: 'output', num: '07', phase: '落盘与输出', title: '落盘与输出', short: '母版 + 完全版 + 简报 + 索引 + 合规日志',
    icon: 'archive', accent: 'cyan', tags: ['code'],
    tagline: '母版与完全版同时保留，[n] 沿用原报告编号，全程留下可审计轨迹。',
    files: [
      ['core/output.py', 'save_raw · save_final · save_brief · update_index · save_report'],
      ['core/brief.py', 'build_for_doc · build'],
      ['core/logger.py', 'get_run_logger · compliance'],
    ],
    flow: [
      ['输入', 'Markdown + 原始材料'],
      ['落盘', 'raw · final · briefs · index'],
      ['展示', '前端阅读 / 下载 Markdown'],
    ],
    points: [
      '深度版额外产出 progress.json（断点续跑）与 shots/（反爬截图）',
      '场景简报（拜会 / 合作洽谈 / 采访）默认在深版结束后自动生成，不改原报告、不新增来源编号',
      '日志内联 compliance= 字段，grep 一次即可复盘整次运行的合规事件',
      'data/chunks/ 目录为后续接入向量库预留',
    ],
    ai: ['brief_visit / cooperation / interview.md：按场景把报告提炼成精炼简报'],
    fallback: ['简报生成失败不影响原报告；写盘失败抛错并保留 raw 便于排查'],
  },
]

export const RIBBON = [
  { label: '输入', state: 0, icon: 'sparkles' },
  { label: '消歧', state: 1, icon: 'scan' },
  { label: '确认', state: 1, icon: 'check' },
  { label: '规划', state: 3, icon: 'target' },
  { label: '检索', state: 4, icon: 'globe' },
  { label: '企查查', state: 5, icon: 'plug' },
  { label: '整合', state: 6, icon: 'layers' },
  { label: '落盘', state: 7, icon: 'archive' },
]

export const MODES = {
  normal: {
    summary: '<b>正常版</b>：单轮首页快抓，一次整合成稿，分钟级出结果 —— 适合快速摸底。代码入口：<code>web/jobs.py NormalJob</code> · <code>app.py querying 分支</code>。',
    steps: [
      { title: '消歧与确认', desc: '百度百科 + AI 规范化实体，不确定项由用户逐项确认（同阶段 0）', code: ['entity_resolver.resolve()', 'resolve_company_keyword()'] },
      { title: 'AI 规划关键词', desc: '最多 6 个宽泛搜索词；再追加行业专业 + 通用权威库定向关键词', code: ['llm.plan_searches()', 'industry.queries()'] },
      { title: '网页搜索聚合', desc: '多关键词串行搜索（间隔 3 秒）：百度 → 360 → 无头渲染兜底，只取标题 / 链接 / 摘要', code: ['orchestrator.search_web()', 'search.search_many()'] },
      { title: '企查查补充（可选）', desc: '仅当开关打开时调用 MCP 核心工具集；关闭则跳过、零费用', code: ['orchestrator.fetch_company_details()', 'fetch_person_details()'] },
      { title: '一次整合', desc: '网页为主 + 企查查补充 + 百科背景，一次 LLM 调用写成带 [n] 出处的 Markdown', code: ['llm.integrate()'] },
      { title: '落盘与展示', desc: '母版 raw + 完全版 final + 索引 index 三连落盘，界面展示并支持下载', code: ['output.save_report()'] },
    ],
  },
  deep: {
    summary: '<b>深度版</b>：4 个 worker 并行、翻页 + 抓正文 + 迭代扩词 + 双账本，可跑 1 ~ 12 小时并断点续跑 —— 适合人物生平 / 企业全貌深挖。代码入口：<code>orchestrator.DeepJob</code> → <code>crawler.DeepCrawler</code>。',
    steps: [
      { title: '消歧与确认', desc: '同正常版阶段 0；识别出行业标签供后续行业专业检索使用', code: ['entity_resolver.resolve()'] },
      { title: '深度规划 → 双队列', desc: 'AI 输出分轮计划（20~50 词）进种子队列；行业专业 + 通用权威库方向进独立队列，交替消费', code: ['llm.plan_search_deep()', 'industry.rounds()'] },
      { title: '多线程抓取', desc: '4 个 worker 并行：搜索（360 → 百度，翻页 ×3）→ 合规闸门 → 抓正文；空正文截图 + 视觉模型识图', code: ['crawler.DeepCrawler.run()', 'search.search_human()', '_fetch_one()'] },
      { title: '双账本增量提取', desc: '每抓到一条正文就抽取公开观点与带日期事件，代码清洗 / 去重后入账，stop 时不丢', code: ['_extract_stance()', '_extract_events()', 'stance.extract()', 'events.extract()'] },
      { title: '扩词与管理 AI', desc: '队列空时：迭代扩词 → 兜底扩词 → 年份缺口补挖；管理 AI 读统计给建议，只能更慢 / 避域名 / 收手', code: ['llm.plan_next_round()', 'llm.plan_more()', 'llm.supervise()', '_gap_queries()'] },
      { title: '企查查补充 + 收尾整合', desc: '网页检索完成后才查企查查（可选）；finalize_deep：域名评分 → map-reduce 整合 → 时间线注入 → 事实核验', code: ['fetch_company_details()', 'pipeline.finalize_deep()', 'llm.integrate_deep()', 'llm.verify()'] },
      { title: '落盘 + 自动场景简报', desc: '报告 + 母版 + checkpoint（progress.json 可续跑）；按场景自动生成拜会 / 合作洽谈 / 采访简报', code: ['output.save_report()', 'brief.build_for_doc()'] },
    ],
  },
}

export const COMPARE = [
  ['关键词规划', '最多 6 个宽泛词 + 行业定向', '分轮 20~50 词 + 行业 / 权威库独立队列'],
  ['搜索方式', '首页快抓，串行 3 秒间隔', '4 worker 并行，翻页 ×3，拟人浏览器'],
  ['正文与识图', '标题 + 摘要', '正文全文 + 空正文截图识图'],
  ['账本与补挖', '仅来源分级', '观点账本 + 大事记 + 域名声望账本 + 年份缺口补挖'],
  ['耗时', '分钟级', '1 ~ 12 小时（可暂停 / 继续 / 停止）'],
  ['额外产物', '报告 + 母版', '报告 + 场景简报 + checkpoint（断点续跑）'],
  ['整合方式', '一次整合 integrate()', 'map-reduce + 后置注入 + 事实核验'],
]

export const LAYERS = [
  {
    id: 'entry', name: '入口层', color: '#22d3ee', desc: '用户怎么触发',
    modules: [
      { id: 'app', name: 'app.py', path: 'app.py', role: 'Streamlit 入口：四态状态机 input → confirming → selecting → querying，支持正常版同步流程与深度版 DeepJob 后台轮询。', fns: ['input → confirming → selecting → querying', '_render_deep_progress', '_reset_flow'], links: ['entity_resolver', 'orchestrator', 'llm', 'industry', 'output', 'brief'] },
      { id: 'web', name: 'Vue 前端 + web/', path: 'web_app.py · web/server.py · web/jobs.py · web-vue/', role: 'Vue 3 单页前端（检索台 + 流程全景）+ FastAPI 接口：复用同一套 core 能力，提供任务轮询、深度控制、历史报告回看与在线配置。', fns: ['/api/resolve', '/api/jobs', '/api/history', '/api/reports/{doc_id}', '/api/settings', 'NormalJob._run', 'DeepHandle.snapshot'], links: ['entity_resolver', 'orchestrator', 'brief', 'output', 'config'] },
      { id: 'run_deep', name: 'run_deep.py', path: 'run_deep.py', role: '独立深度跑批 CLI：脱离界面后台跑 N 小时；--mcp 在检索最后补充企查查；跑完自动整合、核验、落盘并生成简报。', fns: ['main', '_fetch_mcp', 'pipeline.finalize_deep'], links: ['crawler', 'pipeline', 'brief', 'output'] },
      { id: 'cli', name: 'CLI 工具', path: 'make_brief.py · clean_viewpoints.py · run_task.ps1', role: '场景简报补做 CLI、观点账本清洗 / 时间线 CLI、长跑电源包装脚本（禁睡眠 / 合盖，结束自动恢复）。', fns: ['make_brief.main', 'clean_viewpoints.main', 'stance.clean', 'stance.timeline'], links: ['brief', 'stance', 'output'] },
    ],
  },
  {
    id: 'orch', name: '编排层', color: '#818cf8', desc: '把步骤串起来',
    modules: [
      { id: 'entity_resolver', name: 'entity_resolver.py', path: 'core/entity_resolver.py', role: '实体解析编排：拆分输入 → 百度百科查询 → AI 消歧（只调百科 + AI，不调企查查）；词条类型反了自动交换。', fns: ['split_input', 'resolve', 'resolve_company_keyword'], links: ['baike', 'llm', 'industry'] },
      { id: 'orchestrator', name: 'orchestrator.py', path: 'core/orchestrator.py', role: '调度器：候选企业解析、企查查工具集查询、正常版网页检索入口，以及深度版后台任务 DeepJob（线程 + 进度）。', fns: ['resolve_company', 'fetch_company_details', 'fetch_person_details', 'search_web', 'DeepJob.start / progress / pause / resume / stop'], links: ['mcp_client', 'search', 'crawler', 'pipeline', 'output'] },
      { id: 'pipeline', name: 'pipeline.py', path: 'core/pipeline.py', role: '深度整合收尾管线（DeepJob 与 run_deep 共用）：域名声望评分 → 权重回填 → map-reduce 整合 → 事实核验段追加。', fns: ['finalize_deep'], links: ['domain_repo', 'llm', 'brief'] },
    ],
  },
  {
    id: 'ability', name: '能力层', color: '#a78bfa', desc: '采集与合规引擎',
    modules: [
      { id: 'crawler', name: 'crawler.py', path: 'core/crawler.py（全项目最大模块）', role: '深度抓取器：4 线程 + 双队列交替 + 双通道限速 + 双账本增量提取 + 迭代扩词 + 年份缺口补挖 + checkpoint 断点续跑。', fns: ['DeepCrawler.run', '_worker_loop', '_next_task', '_search_one', '_claim_results', '_fetch_one', '_accumulate', '_extract_stance', '_extract_events', '_expand', '_gap_queries', '_supervise', '_maybe_checkpoint'], links: ['search', 'browser', 'robots', 'backoff', 'content_filter', 'stance', 'events', 'industry', 'ledger'] },
      { id: 'search', name: 'search/', path: 'core/search/__init__.py · engines.py · parse.py · deepseek.py', role: '搜索门面：多引擎顺序兜底（百度 → 360 → 渲染）、结果页解析、跳转链只解析 Location；可选 DeepSeek 官方搜索 / 抓取 API。', fns: ['search', 'search_many', 'search_human', 'engines.build_engine_chain', 'parse._resolve_url', 'deepseek.search / fetch'], links: ['browser', 'content_filter', 'backoff', 'config'] },
      { id: 'browser', name: 'browser.py', path: 'core/browser.py', role: 'Playwright 拟人无头浏览器：反检测指纹 + 随机停顿 / 滚动；线程级 BrowserPool，每个 worker 独立会话。', fns: ['HumanBrowser.start / html / text / screenshot', 'BrowserPool.get', 'create_browser'], links: ['config'] },
      { id: 'robots', name: 'robots.py', path: 'core/robots.py', role: 'robots.txt 检查缓存：5xx 视为完全禁止、遵守 Crawl-delay；robots 请求也走所属限速通道。', fns: ['create_robots_cache', 'can_fetch'], links: ['config'] },
      { id: 'backoff', name: 'backoff.py', path: 'core/backoff.py', role: '域名失败退避 + Retry-After 解析：403 / 429 立即冷却，503 尊重服务器时长，搜索层与抓取层共用。', fns: ['DomainBackoff.failure / success / avoid / blocked', 'retry_after_seconds'], links: ['config'] },
      { id: 'content_filter', name: 'content_filter.py', path: 'core/content_filter.py', role: '垃圾页与坏链过滤：登录墙、验证码、广告聚合页整条丢弃（撞墙回头，不绕过）。', fns: ['filter_bad_results'], links: ['crawler', 'search'] },
    ],
  },
  {
    id: 'domain', name: '领域层', color: '#f472b6', desc: '业务规则与产物',
    modules: [
      { id: 'stance', name: 'stance.py', path: 'core/stance.py', role: '观点账本：抽取公开观点 / 立场 → 四段式清洗（归一 / 判定 3 采样 / 语义去重 / 对抗复审 3 采样多数）→ 合成时间线章节（≤150 条）。', fns: ['extract', 'clean', '_judge_pass', '_dedup_pass', '_review_pass', 'timeline'], links: ['llm', 'ledger'] },
      { id: 'events', name: 'events.py', path: 'core/events.py', role: '大事记账本：抽取带日期的事实事件 → 清洗（日期归一 / 精确去重 / 镜像源合并）→ 事件时间线（≤200 条）。', fns: ['extract', 'clean', 'timeline'], links: ['llm', 'ledger'] },
      { id: 'ledger', name: 'ledger.py', path: 'core/ledger.py', role: '两本账本共享工具：日期归一、来源合并、提取骨架，避免重复实现。', fns: ['slim', 'normalize_date', 'merge_sources', 'extract_ledger'], links: ['llm', 'stance', 'events'] },
      { id: 'industry', name: 'industry.py', path: 'core/industry.py', role: '行业库加载与别名归一；生成行业专业 + 通用权威库检索方向（queries 扁平 / rounds 分组）。', fns: ['load_registry', 'normalize', 'queries', 'rounds', 'detect_industry', 'vocab_text'], links: ['baike', 'llm', 'configs'] },
      { id: 'source_grade', name: 'source_grade.py', path: 'core/source_grade.py', role: '来源分级：按域名确定性划分为官方 / 权威媒体 / 行业专业 / 企业官方 / 自媒体论坛 / 其他。', fns: ['grade'], links: ['domain_repo'] },
      { id: 'domain_repo', name: 'domain_repo.py', path: 'core/domain_repo.py', role: '域名声望账本：静态名单必须参考、永不被 LLM 覆盖；名单外新域名由 LLM 打权威分，跨运行累积到 domain_ledger.json。', fns: ['rate_domains', 'unrated_batches', 'annotate_all', 'base_for_grade', 'weight', 'flush'], links: ['llm', 'source_grade', 'output'] },
      { id: 'brief', name: 'brief.py', path: 'core/brief.py', role: '报告提炼层：按场景（拜会 / 合作洽谈 / 采访）在完全版报告上再提炼一份简报；[n] 沿用原报告编号，不改原报告。', fns: ['build', 'build_for_doc', 'parse_sources', 'deep_sources', 'finalize_brief'], links: ['llm', 'output'] },
      { id: 'output', name: 'output.py', path: 'core/output.py', role: 'doc_id 生成与落盘：母版 raw / 完全版 final / 场景简报 briefs / 索引 index 三连保存。', fns: ['make_doc_id', 'save_raw', 'save_final', 'save_brief', 'update_index', 'save_report'], links: ['config', 'brief'] },
    ],
  },
  {
    id: 'data', name: '数据 / 模型层', color: '#fbbf24', desc: '外部能力接入',
    modules: [
      { id: 'llm', name: 'llm/', path: 'core/llm/__init__.py · client.py · templates.py · planner.py · integrator.py · resolver.py', role: '模型门面（OpenAI 兼容，默认 DeepSeek）：带超时 + 重试的客户端、提示词渲染，以及规划 / 整合 / 核验 / 消歧 / 识图等调用。', fns: ['LLMClient.chat / chat_json / vision', 'plan_searches', 'plan_search_deep', 'plan_next_round', 'plan_more', 'supervise', 'integrate', 'integrate_deep', 'verify', 'resolve_entities', 'resolve_company_entity', 'read_image'], links: ['prompts', 'config', 'domain_repo'] },
      { id: 'baike', name: 'baike.py', path: 'core/baike.py', role: '百度百科词条卡片 API（免费）：返回标题、简介、结构化字段与人物 / 企业类型粗判，用于实体消歧。', fns: ['query'], links: ['config'] },
      { id: 'mcp_client', name: 'mcp_client.py', path: 'core/mcp_client.py', role: 'MCP 直连：按 server 分组调用企查查工具；全局 2 并发 + 0.2 秒间隔，单工具失败只记自身错误。', fns: ['query', 'load_servers', '_call_server_tools'], links: ['configs', 'config'] },
      { id: 'sources', name: 'sources/', path: 'sources/base.py', role: '非 MCP 数据源扩展点：BaseSource 预留接口，当前未启用。', fns: ['BaseSource'], links: ['config'] },
    ],
  },
  {
    id: 'base', name: '基础层', color: '#a3e635', desc: '配置 / 提示词 / 审计',
    modules: [
      { id: 'config', name: 'config.py', path: 'config.py + .env', role: 'Settings 分组 dataclass + 模块级 settings 单例：LLM / 抓取参数 / 搜索 / 浏览器 / 百科 / 路径 / 日志 / 简报，全部由 .env 驱动。', fns: ['load_settings', 'LLMSettings', 'CrawlSettings', 'SearchSettings', 'BrowserSettings', 'BaikeSettings', 'PathSettings', 'LogSettings', 'BriefSettings'], links: ['logger'] },
      { id: 'logger', name: 'logger.py', path: 'core/logger.py', role: '每个 doc 一个日志文件 + stdout 镜像；compliance= 合规事件（config / robots_skip / backoff / junk_drop / unsafe_url / domain_cap / summary）。', fns: ['get_run_logger', 'compliance', 'TailFileHandler'], links: ['config'] },
      { id: 'prompts', name: 'prompts/', path: 'prompts/*.md（26 个）', role: '提示词与输出格式模板：规划 / 实体 / 整合 / 观点账本 / 大事记 / 来源评分 / 场景简报 / 核验。', fns: ['templates.render(name, **vars)', 'plan_*.md', 'entity_resolve*.md', 'integrate*.md', 'stance_*.md', 'events_*.md', 'brief_*.md', 'verify.md'], links: ['llm'] },
      { id: 'configs', name: 'JSON 配置', path: 'query_tools.json · industry_sources.json · mcp_config.json', role: '企查查工具集清单、行业检索模板库（含保留键「通用权威」）、企查查 MCP 服务器配置（含 token，不入库）。', fns: ['resolve_tool', 'company.detail_tools（14）', 'person.detail_tools（18）', 'industry templates'], links: ['mcp_client', 'industry', 'orchestrator'] },
    ],
  },
]

export const AI_CALLS = [
  ['人物实体消歧', '消歧阶段', 'llm.resolve_entities() · entity_resolve.md', '无 key / 异常 → mock 原名；不确定项交给用户确认'],
  ['企业实体消歧', '消歧阶段', 'llm.resolve_company_entity() · entity_resolve_company.md', '同上；行业退回「其他」'],
  ['行业识别（跑批入口）', '规划阶段', 'industry.detect_industry() · detect_industry.md', '识别失败 → 「其他」兜底模板'],
  ['正常版搜索规划', '规划阶段', 'llm.plan_searches() · plan_search.md', '无 key / 异常 → mock 6 个模板词'],
  ['深度版搜索规划', '规划阶段', 'llm.plan_search_deep() · plan_search_deep.md', '异常 → mock 分维度计划'],
  ['迭代扩词', '抓取阶段', 'llm.plan_next_round() · plan_next_round.md', '失败 → 返回空，自然收尾'],
  ['兜底扩词', '抓取阶段', 'llm.plan_more() · plan_more.md', '失败 → 返回空，转年份缺口补挖'],
  ['管理 AI', '抓取阶段', 'llm.supervise() · supervise.md', '失败 → 忽略；只执行「更慢 / 避开 / 收手」'],
  ['观点抽取', '双账本', 'stance.extract() · stance_extract.md', '单条失败 → 跳过该条，不丢已入账观点'],
  ['观点判定 / 去重 / 复审', '双账本', 'stance._judge_pass / _dedup_pass / _review_pass · stance_*.md', '逐层回退已归一账本；3 采样均值 / 多数表决'],
  ['事件抽取', '双账本', 'events.extract() · events_extract.md', '单条失败 → 跳过；无 key → 不生成时间线'],
  ['域名权威评分', '整合前', 'domain_repo.rate_domains() · rate_sources.md', '失败 → 中性 0.5；静态名单永不被覆盖'],
  ['分维度总结（map）', '整合阶段', '_summarize_dimension() · summarize_dimension.md', '单维度失败 → 跳过该维度'],
  ['报告整合（reduce）', '整合阶段', 'llm.integrate() / integrate_deep() · integrate*.md', '无 key → mock 罗列；失败 → 保留 raw'],
  ['事实核验', '整合阶段', 'llm.verify() · verify.md', '失败 → 不追加核验段'],
  ['场景简报', '产物阶段', 'brief.build() · brief_visit / cooperation / interview.md', '失败 / 为空 → 不生成，不影响原报告'],
  ['截图识图', '抓取阶段', 'llm.read_image() · 内联 prompt（deepseek-flash）', '失败 → 空正文，不阻塞抓取'],
]

export const OUTPUTS = [
  ['JSON', 'data/raw/{doc_id}.json', '母版：网页搜索结果 + 企查查原始数据（整合前的原始材料）'],
  ['CHK', 'data/raw/{doc_id}/progress.json', '深度 checkpoint：material / viewpoints / events / seen_urls / used_queries，可断点续跑'],
  ['PNG', 'data/raw/{doc_id}/shots/*.png', '反爬页截图（空正文时交给视觉模型识图）'],
  ['MD', 'data/final/{doc_id}.md', '完全版报告：AI 整合后的 Markdown（带 [n] 出处与来源等级）'],
  ['BRF', 'data/briefs/{doc_id}_brief.md', '场景简报：拜会 / 合作洽谈 / 采访，独立目录不与原报告混放'],
  ['IDX', 'data/index.json', '文档索引：每次查询追加一条元数据（doc_id / keyword / 文件路径）'],
  ['LED', 'data/domain_ledger.json', '域名声望账本：静态名单外域名的 LLM 权威分，跨运行累积'],
  ['VDB', 'data/chunks/', '预留：接入向量库时的文档切片目录'],
  ['LOG', 'logs/{doc_id}.log', '运行日志：compliance= 合规审计字段，可 grep 复盘'],
]

export const PRINCIPLES = [
  ['#22d3ee', '01', 'AI 不会自己上网', 'AI 只负责「想」：规划关键词、判断语义、打分、写报告。真正发请求、查 robots、限速、退避、保存的都是代码 —— AI 无法绕过合规限制。'],
  ['#a78bfa', '02', '来源编号由代码校正', '报告与简报里的 [n] 和来源列表由代码解析和重建；AI 漏列、多列、编造不存在的编号都会被修正。'],
  ['#f472b6', '03', '管理 AI 只能踩刹车', '它可以说「慢一点 / 避开某域名 / 收手」，代码只执行这三类；不能提速，也不能覆盖 robots、Crawl-delay 与单站上限。'],
  ['#fbbf24', '04', 'AI 出错不会让任务失败', '每个调用点都有 mock / 跳过 / 中性分 / 不追加等降级策略；采集、合规、整合、落盘照常继续，关键事实再由人工复核。'],
]

export const ALL_MODULES = {}
LAYERS.forEach((layer) => layer.modules.forEach((m) => { ALL_MODULES[m.id] = { ...m, layer } }))
