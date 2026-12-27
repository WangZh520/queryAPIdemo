"""来源分级：按域名把来源分为 官方 / 权威媒体 / 行业专业 / 企业官方 / 自媒体论坛 / 其他。

确定性代码规则（不调 LLM），供报告标注来源等级、提示「单一来源 vs 多方印证」。
未命中名单的域名一律归「其他」，不猜测。
"""
from urllib.parse import urlparse

OFFICIAL = "官方"
MEDIA = "权威媒体"
INDUSTRY = "行业专业"
CORPORATE = "企业官方"
SOCIAL = "自媒体论坛"
OTHER = "其他"

# 权威媒体（含主流新闻门户与财经/科技媒体）；按主域名匹配（含子域）
_MEDIA_DOMAINS = (
    "people.com.cn", "xinhuanet.com", "news.cn", "cctv.com", "cnr.cn", "chinanews.com",
    "ce.cn", "gmw.cn", "china.com.cn", "caixin.com", "thepaper.cn", "jiemian.com",
    "yicai.com", "stcn.com", "cs.com.cn", "cnstock.com", "21jingji.com", "nbd.com.cn",
    "eeo.com.cn", "sina.com.cn", "ifeng.com", "163.com", "sohu.com", "qq.com",
    "36kr.com", "tmtpost.com", "huxiu.com", "pedaily.cn", "eastmoney.com",
)

# 行业专业（论文库 / 研究机构 / 专业数据库）
_INDUSTRY_DOMAINS = (
    "cnki.net", "wanfangdata.com.cn", "cqvip.com", "pubmed.ncbi.nlm.nih.gov",
    "ncbi.nlm.nih.gov", "arxiv.org", "ieee.org", "sciencedirect.com", "springer.com",
    "ssrn.com", "caict.ac.cn", "aclweb.org",
)

# 企业官方（公众号平台；企业自身官网无法通用识别，归「其他」）
_CORPORATE_DOMAINS = (
    "mp.weixin.qq.com",
)

# 自媒体 / 论坛 / UGC 平台
_SOCIAL_DOMAINS = (
    "zhihu.com", "weibo.com", "tieba.baidu.com", "xueqiu.com", "guba.eastmoney.com",
    "toutiao.com", "baijiahao.baidu.com", "douban.com", "jianshu.com", "csdn.net",
    "bilibili.com", "douyin.com", "kuaishou.com", "fanqienovel.com", "zhuanlan.zhihu.com",
)


def _host(url: str) -> str:
    try:
        host = (urlparse(url).netloc or "").lower()
    except Exception:
        return ""
    return host.split(":")[0]


def _match(host: str, domains: tuple) -> bool:
    return any(host == d or host.endswith("." + d) for d in domains)


def grade(url: str) -> str:
    """按域名给出确定性来源等级；无法解析/未命中 → 「其他」。"""
    host = _host(url)
    if not host:
        return OTHER
    if host.endswith(".gov.cn") or host == "gov.cn":
        return OFFICIAL
    if _match(host, _SOCIAL_DOMAINS):
        return SOCIAL
    if _match(host, _CORPORATE_DOMAINS):  # 先于媒体：mp.weixin.qq.com 不能命中 qq.com
        return CORPORATE
    if _match(host, _MEDIA_DOMAINS):
        return MEDIA
    if _match(host, _INDUSTRY_DOMAINS):
        return INDUSTRY
    return OTHER
