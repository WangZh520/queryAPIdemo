<script setup>
import { ref } from 'vue'

const tab = ref('pipeline')
const TABS = [
  ['pipeline', '抓取流水线'],
  ['walls', '合规五道墙'],
  ['ledgers', '双账本与扩词'],
]

const NODES = [
  { step: '01', title: '交替取任务', desc: '种子队列 ↔ 行业 / 权威库队列，绝不饿死定向检索', code: '_next_task()' },
  { step: '02', title: '搜一页', desc: '拟人浏览器渲染搜索页，360 优先 → 百度兜底，最多翻 3 页', code: 'search_human() · _search_one()' },
  { step: '03', title: '去重认领', desc: '剔除已入材料 / 在途 URL，防止多线程重复抓同一链接', code: '_claim_results()' },
  { step: '04', title: '合规闸门', desc: '安全 URL → 垃圾过滤 → robots → 退避 → 上限 → 限速', code: '_fetch_one()' },
  { step: '05', title: '抓正文', desc: '浏览器取 inner_text；空正文截图 + 视觉模型识图', code: 'HumanBrowser.text() · read_image()' },
  { step: '06', title: '入材料', desc: 'URL 去重 + 来源分级 + 双账本增量提取', code: '_accumulate() · _extract_ledger()' },
]
const GATES = ['URL 安全门槛', '垃圾页过滤', 'robots.txt', '域名退避', '单域上限 30', '限速通道']

const WALLS = [
  {
    color: '#22d3ee', num: '01', title: 'URL 安全门槛',
    desc: '只抓公网 <code>http(s)</code> 地址；本机 / 内网 / 非 http(s) 一律拒绝，防止被诱导访问内网。',
    code: 'compliance=unsafe_url',
  },
  {
    color: '#818cf8', num: '02', title: '垃圾页过滤',
    desc: '登录墙、验证码页、广告聚合页整条丢弃 —— 撞墙就回头，绝不绕过。',
    code: 'compliance=junk_drop',
  },
  {
    color: '#a78bfa', num: '03', title: 'robots.txt',
    desc: '抓正文前先查站点 robots：5xx 视为完全禁止，遵守 <code>Crawl-delay</code>；robots 请求也走所属限速通道。',
    code: 'compliance=robots_skip',
  },
  {
    color: '#f472b6', num: '04', title: '域名退避',
    desc: '403 / 429 立即冷却该域名；503 尊重 <code>Retry-After</code>；连续失败进入指数退避，不重试风暴。',
    code: 'compliance=backoff',
  },
  {
    color: '#fbbf24', num: '05', title: '单站上限 + 双通道限速',
    desc: '单域名最多抓 30 篇正文；动态第三方走全局单通道（5s + 随机抖动），固定权威域名按域并行、同域仍保间隔。',
    code: 'compliance=domain_cap',
  },
]

const STANCE_STEPS = [
  '<b>抽取</b><code>stance.extract()</code> 每条正文识别公开观点：谁 · 何时 · 何议题 · 何态度 · 说了什么 · 出处',
  '<b>归一</b>代码统一日期 / 立场 / 归属，映射议题维度',
  '<b>判定</b>3 采样均值打分（is_viewpoint / is_subject / confidence）',
  '<b>去重</b>语义去重，合并近义观点',
  '<b>复审</b>3 采样多数表决的对抗复审',
  '<b>时间线</b><code>stance.timeline()</code> 合成「观点与立场」章节（≤150 条）',
]
const EVENT_STEPS = [
  '<b>抽取</b><code>events.extract()</code> 每条正文识别带日期的公开事实事件',
  '<b>清洗</b>日期归一、精确去重、镜像源合并',
  '<b>缺口检测</b>大事记 ≥8 条才扫描年份；连续缺失 ≥3 年触发补挖',
  '<b>缺口补挖</b>每轮最多生成 6 个针对性关键词入队',
  '<b>时间线</b><code>events.timeline()</code> 合成「大事记」章节（≤200 条）',
]
const SHARED = [
  '<b>ledger.py</b> · 日期归一 / 来源合并 / 提取骨架',
  '<b>代码后置注入</b> · 长章节不交给 reduce 照抄，防截断',
  '<b>抓到一条提取一条</b> · stop 时不丢账本',
  '<b>双账本开关</b> · STANCE_EXTRACT / EVENT_EXTRACT',
  '<b>只采公开、有出处的言论与事实</b> · 不做评价、不推断',
]
</script>

<template>
  <section class="flow-section reveal" id="engine">
    <div class="section-head">
      <div>
        <div class="eyebrow"><span class="pulse-dot"></span> 03 · DEEP CRAWLER</div>
        <h2>深度抓取引擎内部</h2>
        <p class="section-desc">全项目最复杂的模块 <code>core/crawler.py</code>：多线程 + 双队列 + 合规闸门 + 双账本 + 断点续跑。</p>
      </div>
    </div>

    <div class="segmented engine-tabs">
      <button
        v-for="[key, label] in TABS"
        :key="key"
        type="button"
        :class="{ 'is-active': tab === key }"
        @click="tab = key"
      >{{ label }}</button>
    </div>

    <!-- Tab 1：抓取流水线 -->
    <div v-if="tab === 'pipeline'" class="engine-tab is-active">
      <div class="panel board">
        <div class="board-head">
          <span class="board-title">Worker 循环 · 4 个线程并行</span>
          <span class="board-sub">core/crawler.py · DeepCrawler._worker_loop()</span>
        </div>
        <div class="flow-row">
          <div v-for="n in NODES" :key="n.step" class="flow-node">
            <span class="fn-step">{{ n.step }}</span>
            <div class="fn-title">{{ n.title }}</div>
            <div class="fn-desc">{{ n.desc }}</div>
            <div class="fn-code">{{ n.code }}</div>
          </div>
        </div>

        <div class="gate-strip">
          <span class="gate-label">抓正文前的合规闸门</span>
          <span v-for="g in GATES" :key="g" class="gate-chip">{{ g }}</span>
        </div>

        <div class="board-grid">
          <div class="mini-card">
            <div class="mini-title"><span class="mini-dot pink"></span> 每抓一条 · 双账本增量提取</div>
            <ul>
              <li><b>观点账本</b> <code>stance.extract()</code> → 判定 / 去重 / 复审</li>
              <li><b>大事记账本</b> <code>events.extract()</code> → 日期归一 / 去重</li>
              <li>抓到一条提取一条：温柔收尾（stop）时账本不丢</li>
              <li><b>来源分级</b> <code>source_grade.grade()</code> 按域名确定性打标</li>
            </ul>
          </div>
          <div class="mini-card">
            <div class="mini-title"><span class="mini-dot violet"></span> 队列空时 · 继续挖 or 收手</div>
            <ul>
              <li><b>迭代扩词</b> <code>llm.plan_next_round()</code> 读上轮结果 + 剩余时长</li>
              <li><b>兜底扩词</b> <code>llm.plan_more()</code> 避开已搜词再挖一轮</li>
              <li><b>年份缺口补挖</b> 大事记 ≥8 条扫描，连续缺 ≥3 年补挖，每轮 ≤6 词</li>
              <li><b>管理 AI</b> <code>llm.supervise()</code> 只能更慢 / 避域名 / 收手</li>
              <li><b>断点续跑</b> 每 5 秒 <code>_maybe_checkpoint()</code> 写 progress.json</li>
            </ul>
          </div>
        </div>
      </div>
    </div>

    <!-- Tab 2：合规五道墙 -->
    <div v-else-if="tab === 'walls'" class="engine-tab is-active">
      <div class="walls">
        <div v-for="w in WALLS" :key="w.num" class="wall" :style="{ '--wc': w.color }">
          <span class="wall-num">{{ w.num }}</span>
          <h4>{{ w.title }}</h4>
          <p v-html="w.desc"></p>
          <span class="code-chip">{{ w.code }}</span>
        </div>
      </div>
      <div class="panel compliance-banner">
        <div class="cb-icon">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
            <path d="M12 3l8 4v5c0 5-3.5 8-8 9-4.5-1-8-4-8-9V7z" /><path d="M9 12l2 2 4-4" />
          </svg>
        </div>
        <div>
          <strong>撞墙回头 · 全程可审计</strong>
          <p>
            搜索跳转链只解析 <code>Location</code>、不请求目标页；所有出站请求都过所属限速通道；管理 AI 只能踩刹车。运行日志里
            <code>grep compliance=</code> 即可复盘整次采集是否守住底线。
          </p>
        </div>
      </div>
    </div>

    <!-- Tab 3：双账本与扩词 -->
    <div v-else class="engine-tab is-active">
      <div class="ledger-grid">
        <div class="panel ledger-card stance">
          <div class="ledger-head">
            <span class="ledger-icon pink">
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
                <path d="M21 12a8 8 0 0 1-8 8H5l-2 2V12a8 8 0 0 1 8-8h2a8 8 0 0 1 8 8z" /><path d="M8 11h8M8 15h5" />
              </svg>
            </span>
            <div>
              <h3>观点账本</h3>
              <small>core/stance.py · 公开观点 / 立场时间线</small>
            </div>
          </div>
          <ol class="ledger-steps">
            <li v-for="(s, i) in STANCE_STEPS" :key="i" v-html="s"></li>
          </ol>
        </div>

        <div class="panel ledger-card events">
          <div class="ledger-head">
            <span class="ledger-icon amber">
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
                <rect x="3" y="5" width="18" height="16" rx="3" /><path d="M8 3v4M16 3v4M3 10h18" />
              </svg>
            </span>
            <div>
              <h3>大事记账本</h3>
              <small>core/events.py · 带日期的事实事件时间线</small>
            </div>
          </div>
          <ol class="ledger-steps">
            <li v-for="(s, i) in EVENT_STEPS" :key="i" v-html="s"></li>
          </ol>
        </div>
      </div>

      <div class="panel ledger-note">
        <div class="board-head">
          <span class="board-title">共享机制与注入方式</span>
          <span class="board-sub">core/ledger.py · core/llm/integrator.py</span>
        </div>
        <div class="chips">
          <span v-for="(c, i) in SHARED" :key="i" class="code-chip" v-html="c"></span>
        </div>
      </div>
    </div>
  </section>
</template>
