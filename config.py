"""项目配置：从 .env 读取，分组为 `Settings` dataclass；模块级 `settings` 单例。

切换其他大模型只需改 .env 中的三个变量（LLM_BASE_URL / LLM_API_KEY / LLM_MODEL），
无需改代码。所有可调常量（截断上限、抓取参数、搜索间隔、浏览器指纹等）都集中在这里。
"""
import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

# 项目根目录（config.py 所在目录）
ROOT = Path(__file__).resolve().parent

# 指定 .env 路径，确保从任意工作目录运行都能读到
load_dotenv(ROOT / ".env")


def _bool(v, default: bool) -> bool:
    if v is None or v == "":
        return default
    return str(v).strip().lower() in ("1", "true", "yes", "on")


@dataclass
class LLMSettings:
    base_url: str = "https://api.deepseek.com"
    api_key: str = ""           # 未配置时相关函数走 mock（离线可跑通）
    model: str = "deepseek-chat"
    vision_model: str = "deepseek-flash"
    timeout: float = 60.0       # 单次 LLM 请求超时（秒），防挂起白等
    max_retries: int = 2        # 失败（含超时）后额外重试次数；重试仍失败由各调用点降级
    max_tokens: int = 8192      # 单次输出上限（长报告防截断；<=0 表示不显式设置）
    # 整合时截断参数（防超大字段撑爆上下文）
    max_per_text: int = 2500
    max_raw_total: int = 60000
    max_web_total: int = 20000
    max_web_per_text: int = 600


@dataclass
class CrawlSettings:
    workers: int = 4
    min_interval: float = 5.0   # 全局最小请求间隔（秒）
    jitter: float = 10.0        # 请求间隔随机抖动上限（秒）
    pages: int = 3              # 每个关键词翻页数
    fetch_text: bool = True     # 是否抓正文全文（反爬页截图识图）
    expand: bool = True         # 是否迭代扩词
    fail_limit: int = 3         # 单域名连续失败多少次后进入冷却（撞墙回头）
    cooldown: float = 300.0     # 域名冷却基准秒数（指数退避起点）
    max_per_domain: int = 30    # 单域名单次运行最多抓多少篇正文（0=不限；防止对同一站点造成负担）
    max_retries: int = 2        # 单 URL 抓取失败后的额外重试次数（总尝试 ≤ 3，人操作合理范围）
    retry_delay: float = 30.0   # 两次尝试之间等待的基准秒数（几十秒，拟人「卡了就缓一缓再试」）
    retry_jitter: float = 15.0  # 重试等待的随机抖动上限
    supervisor: bool = True     # 深度检索「管理 AI」：每轮读统计，调整节奏/避域名/收手
    stance: bool = True         # 抓正文时增量识别公开观点/立场，生成「观点账本 + 时间线」（默认开）
    industry: bool = True       # 行业专业检索：自动识别行业，额外注入官网/论文库定向方向（默认开）
    events: bool = True         # 大事记识别：抓正文时增量识别带日期的事实事件，生成事件时间线（默认开）
    domain_rate: bool = True    # 域名声望账本：核验后用 LLM 给静态名单外的新域名打权威分（默认开）
    # 关键词 / 缺口补挖阈值
    near_dup_threshold: float = 0.8   # 关键词近义去重阈值（字符级相似度 ≥ 此值视为重复）
    events_min_gap_scan: int = 8      # 大事记 ≥ 此条数才做年份缺口检测
    gap_min_years: int = 3            # 连续缺失 ≥ 此年数的区间才补挖
    gap_max_queries: int = 6          # 每轮缺口补挖最多生成的关键词数
    # 观点账本清洗阈值（越低越宽松；可调严格程度）
    stance_subject_drop: float = 0.5      # is_subject < 此值 → not_subject 丢弃
    stance_viewpoint_drop: float = 0.5    # is_viewpoint < 此值 → not_viewpoint 丢弃
    stance_confidence_review: float = 0.7 # confidence < 此值 → needs_review 标注


@dataclass
class SearchSettings:
    delay: float = 3.0          # 多关键词串行搜索间隔（秒）
    resolve_interval: float = 0.5  # 搜索跳转链解析的相邻请求间隔（秒，串行；合规：不并发冲刺）
    deepseek: bool = False      # 启用 DeepSeek 官方搜索/抓取 API（合法第一方源，计费 ¥5/千次）
    deepseek_first: bool = True # 优先级：True=官方优先/反爬兜底；False=反爬优先/官方兜底
    headers: dict = field(default_factory=lambda: {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Accept-Encoding": "gzip, deflate",
    })


@dataclass
class BrowserSettings:
    user_agent: str = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                       "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
    stealth_js: str = """
Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
Object.defineProperty(navigator, 'languages', {get: () => ['zh-CN', 'zh', 'en']});
Object.defineProperty(navigator, 'plugins', {get: () => [1, 2, 3, 4, 5]});
Object.defineProperty(navigator, 'platform', {get: () => 'Win32'});
Object.defineProperty(navigator, 'hardwareConcurrency', {get: () => 8});
window.chrome = window.chrome || { runtime: {} };
const _q = navigator.permissions && navigator.permissions.query;
if (_q) navigator.permissions.query = (p) => p.name === 'notifications'
    ? Promise.resolve({state: Notification.permission})
    : _q(p);
"""
    viewport: dict = field(default_factory=lambda: {"width": 1920, "height": 1080})
    locale: str = "zh-CN"
    timezone: str = "Asia/Shanghai"
    color_scheme: str = "light"
    headless: bool = True


@dataclass
class BaikeSettings:
    url: str = "https://baike.baidu.com/api/openapi/BaikeLemmaCardApi"
    appid: str = "379020"  # 百度百科公开示例 appid
    headers: dict = field(default_factory=lambda: {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                      "(KHTML, like Gecko) Chrome/120.0 Safari/537.36",
    })


@dataclass
class PathSettings:
    data_dir: str = "data"
    raw_dir: str = "data/raw"
    final_dir: str = "data/final"
    brief_dir: str = "data/briefs"   # 场景简报独立目录（不与原报告混放）
    chunks_dir: str = "data/chunks"
    index_file: str = "data/index.json"
    domain_ledger: str = "data/domain_ledger.json"  # 域名声望临时账本（静态名单外域名由 LLM 打分）
    prompts_dir: str = str(ROOT / "prompts")
    mcp_config: str = str(ROOT / "mcp_config.json")
    industry_sources: str = str(ROOT / "industry_sources.json")  # 行业库（官网/论文库检索模板）


@dataclass
class LogSettings:
    level: str = "INFO"     # DEBUG / INFO / WARNING / ERROR
    dir: str = "logs"       # 日志目录（相对项目根；未配置绝对路径时拼 ROOT）
    max_lines: int = 5000   # 每个日志文件只保留末尾 N 行（超过后裁剪到末尾）


@dataclass
class BriefSettings:
    """报告提炼层（多场景简报）：在完全版报告之上按场景再提炼一层。"""
    enabled: bool = True          # 深版任务结束后自动生成简报
    scenario: str = "visit"       # visit 拜会 / cooperation 合作洽谈 / interview 采访
    max_sources: int = 60         # 最多带多少条引用来源的正文给 LLM
    max_text_per: int = 1000      # 每个来源正文截断字符数
    max_total: int = 30000        # 来源正文总字符上限
    report_cap: int = 20000       # 报告本身裁剪后的字符上限


@dataclass
class Settings:
    llm: LLMSettings
    crawl: CrawlSettings
    search: SearchSettings
    browser: BrowserSettings
    baike: BaikeSettings
    paths: PathSettings
    log: LogSettings
    brief: BriefSettings
    search_depth: str = "normal"   # normal / deep（保留默认值；实际以 UI 的搜索深度选择为准）


def load_settings() -> Settings:
    llm = LLMSettings(
        base_url=os.getenv("LLM_BASE_URL", LLMSettings.base_url),
        api_key=os.getenv("LLM_API_KEY", ""),
        model=os.getenv("LLM_MODEL", LLMSettings.model),
        vision_model=os.getenv("LLM_VISION_MODEL", LLMSettings.vision_model),
        timeout=float(os.getenv("LLM_TIMEOUT", str(LLMSettings.timeout))),
        max_retries=int(os.getenv("LLM_MAX_RETRIES", str(LLMSettings.max_retries))),
        max_tokens=int(os.getenv("LLM_MAX_TOKENS", str(LLMSettings.max_tokens))),
    )
    crawl = CrawlSettings(
        workers=int(os.getenv("CRAWL_WORKERS", str(CrawlSettings.workers))),
        min_interval=float(os.getenv("CRAWL_MIN_INTERVAL", str(CrawlSettings.min_interval))),
        jitter=float(os.getenv("CRAWL_JITTER", str(CrawlSettings.jitter))),
        pages=int(os.getenv("CRAWL_PAGES", str(CrawlSettings.pages))),
        fetch_text=_bool(os.getenv("CRAWL_FETCH_TEXT"), CrawlSettings.fetch_text),
        expand=_bool(os.getenv("CRAWL_EXPAND"), CrawlSettings.expand),
        fail_limit=int(os.getenv("CRAWL_FAIL_LIMIT", str(CrawlSettings.fail_limit))),
        cooldown=float(os.getenv("CRAWL_COOLDOWN", str(CrawlSettings.cooldown))),
        max_per_domain=int(os.getenv("CRAWL_MAX_PER_DOMAIN", str(CrawlSettings.max_per_domain))),
        max_retries=int(os.getenv("CRAWL_MAX_RETRIES", str(CrawlSettings.max_retries))),
        retry_delay=float(os.getenv("CRAWL_RETRY_DELAY", str(CrawlSettings.retry_delay))),
        retry_jitter=float(os.getenv("CRAWL_RETRY_JITTER", str(CrawlSettings.retry_jitter))),
        supervisor=_bool(os.getenv("CRAWL_SUPERVISOR"), CrawlSettings.supervisor),
        stance=_bool(os.getenv("STANCE_EXTRACT"), CrawlSettings.stance),
        industry=_bool(os.getenv("INDUSTRY_SEARCH"), CrawlSettings.industry),
        events=_bool(os.getenv("EVENT_EXTRACT"), CrawlSettings.events),
        domain_rate=_bool(os.getenv("DOMAIN_RATE"), CrawlSettings.domain_rate),
        near_dup_threshold=float(os.getenv("CRAWL_NEAR_DUP", str(CrawlSettings.near_dup_threshold))),
        events_min_gap_scan=int(os.getenv("EVENT_GAP_MIN_SCAN", str(CrawlSettings.events_min_gap_scan))),
        gap_min_years=int(os.getenv("EVENT_GAP_MIN_YEARS", str(CrawlSettings.gap_min_years))),
        gap_max_queries=int(os.getenv("EVENT_GAP_MAX_QUERIES", str(CrawlSettings.gap_max_queries))),
        stance_subject_drop=float(os.getenv("STANCE_SUBJECT_DROP", str(CrawlSettings.stance_subject_drop))),
        stance_viewpoint_drop=float(os.getenv("STANCE_VIEWPOINT_DROP", str(CrawlSettings.stance_viewpoint_drop))),
        stance_confidence_review=float(os.getenv("STANCE_CONFIDENCE_THRESHOLD", str(CrawlSettings.stance_confidence_review))),
    )

    data_dir = os.getenv("DATA_DIR", PathSettings.data_dir)
    paths = PathSettings(
        data_dir=data_dir,
        raw_dir=os.path.join(data_dir, "raw"),
        final_dir=os.path.join(data_dir, "final"),
        brief_dir=os.getenv("BRIEF_DIR") or os.path.join(data_dir, "briefs"),
        chunks_dir=os.path.join(data_dir, "chunks"),
        index_file=os.path.join(data_dir, "index.json"),
        domain_ledger=os.path.join(data_dir, "domain_ledger.json"),
    )

    return Settings(
        llm=llm,
        crawl=crawl,
        search=SearchSettings(
            resolve_interval=float(os.getenv("SEARCH_RESOLVE_INTERVAL", str(SearchSettings.resolve_interval))),
            deepseek=_bool(os.getenv("SEARCH_DEEPSEEK"), SearchSettings.deepseek),
            deepseek_first=_bool(os.getenv("SEARCH_DEEPSEEK_FIRST"), SearchSettings.deepseek_first),
        ),
        browser=BrowserSettings(),
        baike=BaikeSettings(appid=os.getenv("BAIKE_APPID", BaikeSettings.appid)),
        paths=paths,
        log=LogSettings(
            level=os.getenv("LOG_LEVEL", LogSettings.level),
            dir=os.getenv("LOG_DIR", LogSettings.dir),
            max_lines=int(os.getenv("LOG_MAX_LINES", str(LogSettings.max_lines))),
        ),
        brief=BriefSettings(
            enabled=_bool(os.getenv("BRIEF_GENERATE"), BriefSettings.enabled),
            scenario=(os.getenv("BRIEF_SCENARIO") or BriefSettings.scenario).strip().lower(),
            max_sources=int(os.getenv("BRIEF_MAX_SOURCES", str(BriefSettings.max_sources))),
            max_text_per=int(os.getenv("BRIEF_MAX_TEXT_PER", str(BriefSettings.max_text_per))),
            max_total=int(os.getenv("BRIEF_MAX_TOTAL", str(BriefSettings.max_total))),
            report_cap=int(os.getenv("BRIEF_REPORT_CAP", str(BriefSettings.report_cap))),
        ),
        search_depth=os.getenv("SEARCH_DEPTH", "normal"),
    )


# 模块级单例：其它模块统一 `from config import settings` 后访问 settings.llm / settings.crawl 等
settings = load_settings()
