"""域名声望账本（临时账本）：静态名单必须参考 + 名单外域名由 LLM 核验打分管控。

两层模型：
- **静态名单内**（`core/source_grade.py` 能判出非「其他」的域名）：等级固定，
  权威度 = 静态基础分，**不被 LLM 覆盖**（必须参考）。
- **静态名单外**（grade == 「其他」）：记录到全局临时账本 `data/domain_ledger.json`，
  核验阶段由 LLM 打分，权威度 = 最近 5 次打分的滑动平均；未评级时 0.5 中性。

账本只存元数据（域名 / 出现次数 / 行为信号 / 分数），**不存任何抓取内容**。
"""
import json
import threading
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

from config import settings
from core import source_grade
from core.llm import client, templates

_LOCK = threading.RLock()
_LEDGER: dict | None = None

# 静态等级 → 权威基础分（必须参考，不随 LLM 浮动）
_BASE = {
    source_grade.OFFICIAL: 0.95,
    source_grade.MEDIA: 0.8,
    source_grade.INDUSTRY: 0.75,
    source_grade.CORPORATE: 0.6,
    source_grade.SOCIAL: 0.4,
}
NEUTRAL = 0.5        # 名单外、尚未评级时的中性分
_SCORE_WINDOW = 5    # 每域名保留最近 N 次 LLM 打分做滑动平均


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _path() -> Path:
    return Path(settings.paths.domain_ledger)


def _empty() -> dict:
    return {"version": 1, "domains": {}}


def load() -> dict:
    """加载账本（进程内缓存）；文件缺失 / 损坏返回空账本。"""
    global _LEDGER
    with _LOCK:
        if _LEDGER is not None:
            return _LEDGER
        data = _empty()
        try:
            raw = json.loads(_path().read_text(encoding="utf-8"))
            if isinstance(raw, dict) and isinstance(raw.get("domains"), dict):
                data = {"version": 1, "domains": raw["domains"]}
        except (OSError, json.JSONDecodeError):
            pass
        _LEDGER = data
        return _LEDGER


def flush() -> None:
    """落盘账本（核验完成后调用）；失败静默，不影响主流程。

    注意：本进程从未 `load()` 过账本时直接返回——绝不能用空账本覆盖磁盘上的已有数据。
    """
    with _LOCK:
        if _LEDGER is None:
            return
        try:
            path = _path()
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(_LEDGER, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError:
            pass


def _new_entry(static_grade: str | None) -> dict:
    return {
        "first_seen": _now(),
        "last_seen": _now(),
        "seen": 0,
        "static_grade": static_grade,
        "signals": {},
        "llm_scores": [],
        "llm_avg": None,
        "rated_at": None,
    }


def record_domain(host: str, grade: str | None = None) -> None:
    """记录一次域名出现；首次建档（静态名单内记等级，名单外记 None）。"""
    host = (host or "").strip().lower()
    if not host:
        return
    with _LOCK:
        domains = load()["domains"]
        entry = domains.get(host)
        if entry is None:
            entry = _new_entry(None if not grade or grade == source_grade.OTHER else grade)
            domains[host] = entry
        entry["seen"] = int(entry.get("seen") or 0) + 1
        entry["last_seen"] = _now()
        # 静态等级只补齐空值、不被覆盖（必须参考）
        if entry.get("static_grade") is None and grade and grade != source_grade.OTHER:
            entry["static_grade"] = grade


def record_signal(host: str, kind: str) -> None:
    """记录行为信号（robots_skip / junk_drop / backoff），供人工参考；不参与权重计算。"""
    host = (host or "").strip().lower()
    if not host:
        return
    with _LOCK:
        domains = load()["domains"]
        entry = domains.get(host)
        if entry is None:
            entry = _new_entry(None)
            domains[host] = entry
        signals = entry.setdefault("signals", {})
        signals[kind] = int(signals.get(kind) or 0) + 1


def base_for_grade(grade: str | None) -> float | None:
    """静态等级 → 权威基础分（名单外/未知返回 None）。用于账本尚无记录时的普通版标注。"""
    if grade and grade != source_grade.OTHER:
        return round(_BASE.get(grade, NEUTRAL), 3)
    return None


def weight(host: str) -> float | None:
    """域名权威度：静态名单内 → 静态基础分（必须参考）；名单外 → LLM 平均分或 0.5。

    账本中无此域名时返回 None（报告只写等级、不写权威度）。
    """
    host = (host or "").strip().lower()
    if not host:
        return None
    with _LOCK:
        entry = load()["domains"].get(host)
        if entry is None:
            return None
        static = entry.get("static_grade")
        if static:
            return round(_BASE.get(static, NEUTRAL), 3)
        avg = entry.get("llm_avg")
        return round(float(avg), 3) if isinstance(avg, (int, float)) else NEUTRAL


def annotate(r: dict, host: str) -> None:
    """给材料打 domain_weight（账本无此域名时保持不设置）。"""
    w = weight(host)
    if w is not None:
        r["domain_weight"] = w


def annotate_all(materials: list[dict]) -> None:
    """整合前把账本最新权重回填到全部材料（新域名在抓取时还没评分，需在评分后刷新）。"""
    for r in materials or []:
        url = str(r.get("url") or "")
        grade = source_grade.grade(url)
        w = base_for_grade(grade)
        if w is None:
            w = weight(host_of(url))
        if w is not None:
            r["domain_weight"] = w


def host_of(url: str) -> str:
    """取 URL 的主机名（与账本键一致：小写、去端口）。"""
    return (urlparse(str(url or "")).netloc or "").lower().split(":")[0]


def unrated_batches(materials: list[dict]) -> list[dict]:
    """汇总本次材料中「静态名单外」的域名样本（每域名 ≤2 条 title/snippet）。"""
    with _LOCK:
        domains = dict(load()["domains"])
    out: dict[str, dict] = {}
    for r in materials or []:
        host = host_of(r.get("url") or "")
        if not host:
            continue
        entry = domains.get(host)
        if entry is None or entry.get("static_grade"):
            continue  # 静态名单内：必须参考，不送 LLM 打分
        b = out.setdefault(host, {"host": host, "samples": []})
        if len(b["samples"]) < 2:
            b["samples"].append({
                "title": (r.get("title") or "")[:120],
                "snippet": (r.get("snippet") or "")[:200],
            })
    return list(out.values())


def rate_domains(batches: list[dict]) -> None:
    """一次 LLM 调用，给静态名单外的域名打分并写回账本；失败静默跳过。"""
    if not settings.llm.api_key or not batches:
        return
    with _LOCK:
        domains = load()["domains"]
        payload = [
            b for b in batches
            if b.get("host") and (domains.get(b["host"]) or {}).get("static_grade") is None
            and b["host"] in domains
        ]
    if not payload:
        return
    prompt = templates.render(
        "rate_sources.md",
        domains=json.dumps(payload, ensure_ascii=False, indent=2),
    )
    try:
        data = client.create_llm_client().chat_json(prompt)
    except Exception:
        return
    scores = (data or {}).get("scores") or []
    with _LOCK:
        for item in scores:
            if not isinstance(item, dict):
                continue
            host = str(item.get("host") or "").strip().lower()
            entry = domains.get(host)
            if entry is None or entry.get("static_grade"):
                continue  # 只由 LLM 管控静态名单外的域名
            try:
                score = float(item.get("score"))
            except (TypeError, ValueError):
                continue
            if not 0.0 <= score <= 1.0:
                continue
            arr = list(entry.get("llm_scores") or [])
            arr.append(round(score, 3))
            arr = arr[-_SCORE_WINDOW:]
            entry["llm_scores"] = arr
            entry["llm_avg"] = round(sum(arr) / len(arr), 3)
            entry["rated_at"] = _now()
