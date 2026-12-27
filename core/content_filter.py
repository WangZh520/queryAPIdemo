"""内容垃圾过滤：识别广告/登录墙/注册墙/验证码页，以及搜索结果里的坏链。

集中了「抓正文前要不要跳过这个 URL」和「抓到的正文是不是垃圾页」两类判断，
供搜索（filter_bad_results / is_bad_result_url）与深度抓取（is_junk_fetch_url / is_junk_page）共用。
另提供 `is_safe_fetch_url`：正文地址只允许公网 http(s)，拒绝本机 / 内网 / 非 http 协议。
"""
import ipaddress
from urllib.parse import urlparse

# 垃圾页特征：登录墙 / 注册墙 / 验证码 / 付费墙 / 广告落地页。
# 只收录「几乎只出现在墙上、正常正文与导航里不会出现」的短语，避免误杀正常页——
# 导航里的“登录/注册/下载”单独出现不算，必须命中墙页特有短语。
_JUNK_WALL = (
    "获取验证码", "发送验证码", "短信验证码", "语音验证码", "图形验证码",
    "请输入手机号", "输入手机号", "填写手机号", "留下手机号", "绑定手机号",
    "手机号登录", "验证码登录", "手机号注册", "账号注册", "注册并登录",
    "登录后查看", "登录后继续", "请登录后", "登录解锁", "登录后可看",
    "免费注册", "立即注册", "注册账号", "注册领", "注册即",
    "开通会员", "升级会员", "会员专享", "付费阅读", "开通VIP",
    "立即领取", "领取红包", "邀请好友",
)

# 明显是登录/注册/验证码跳转页的 URL 片段，抓正文前直接跳过
_JUNK_URL_HINTS = ("wappass", "/login", "/register", "/signin", "/signup", "passport.")


def is_junk_page(text: str) -> bool:
    """判断抓到的正文是否属广告/登录墙/注册墙等垃圾页（要填手机号/账号/验证码之类）。"""
    if not text:
        return False
    t = text.strip()
    if len(t) < 50:  # 错误页 / 空壳 / 跳转页，价值极低
        return True
    if "手机号" in t and "验证码" in t:  # 注册/登录表单的最强信号
        return True
    return any(k in t for k in _JUNK_WALL)


def is_junk_fetch_url(url: str) -> bool:
    """抓正文前判断：URL 是否明显指向登录/注册/验证码页，是则跳过。"""
    low = url.lower()
    return any(k in low for k in _JUNK_URL_HINTS)


def is_bad_result_url(url: str) -> bool:
    """搜索结果里的坏链：验证码页 / 未解析的搜索跳转链。"""
    if not url:
        return True
    return "wappass" in url or "/link?url=" in url


# 本机 / 内网 / 元数据服务主机名（防止搜索结果或跳转链把抓取引向内部服务）
_PRIVATE_HOST_SUFFIXES = (".localhost", ".local", ".internal")
_PRIVATE_HOSTS = {
    "localhost", "localhost.localdomain", "ip6-localhost", "ip6-loopback",
    "metadata.google.internal", "metadata",
}


def is_safe_fetch_url(url: str) -> bool:
    """抓正文前的 URL 安全门槛：只允许公网 http(s)，拒绝本机 / 内网 / 非 http 协议。

    这只是**安全边界**（避免误抓内网服务），不是内容过滤；返回 False 的 URL 一律不抓。
    说明：域名解析到内网 IP（DNS rebinding）无法在纯 URL 层完全阻断，运行环境应避免
    把本工具放在可访问敏感内网的网段。
    """
    try:
        p = urlparse((url or "").strip())
        if p.scheme not in ("http", "https"):
            return False
        host = (p.hostname or "").strip().lower().rstrip(".")
        if not host:
            return False
        if host in _PRIVATE_HOSTS or host.endswith(_PRIVATE_HOST_SUFFIXES):
            return False
        # 十进制 / 十六进制 / 省略段形式的 IP（如 2130706433、0x7f000001、127.1）不是合法域名
        if host.isdigit() or host.startswith("0x") or all(p.isdigit() for p in host.split(".")):
            return False
        try:
            ip = ipaddress.ip_address(host)
        except ValueError:
            return True  # 普通域名，交给后续 DNS / robots / 抓取流程
        return not (ip.is_private or ip.is_loopback or ip.is_link_local
                    or ip.is_reserved or ip.is_multicast or ip.is_unspecified)
    except (TypeError, ValueError):
        return False


def filter_bad_results(results: list[dict]) -> list[dict]:
    """剔除搜索结果中的验证码页、未解析跳转链、本机/内网/非 http 地址，防止污染报告。"""
    return [r for r in results
            if not is_bad_result_url(r.get("url") or "")
            and is_safe_fetch_url(r.get("url") or "")]
