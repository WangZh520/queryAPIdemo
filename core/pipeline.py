"""深度整合管线：整合（map-reduce）→ 事实核验 → 追加「事实核验」段 → 域名声望打分。

供 DeepJob（Streamlit 后台任务）与 run_deep.py（独立跑批）共用，
避免两处重复同一段收尾逻辑。
"""
from config import settings
from core import domain_repo, llm


def finalize_deep(title: str, raw_data: dict, mode: str, baike: dict | None,
                  material: list, viewpoints: list | None = None,
                  events: list | None = None) -> str:
    """深度版收尾：域名评分 → 整合 → 事实核验 → 落盘。

    域名评分必须放在整合**之前**：新域名在抓取时尚未评分（权重 0.5），评分后回填材料，
    报告来源列表才能显示真实权威度。
    """
    try:
        if settings.crawl.domain_rate:
            domain_repo.rate_domains(domain_repo.unrated_batches(material))
    except Exception:  # noqa: BLE001 —— 打分失败不影响报告
        pass
    domain_repo.flush()
    domain_repo.annotate_all(material)  # 评分后回填权重（静态域名始终用静态基础分）

    md = llm.integrate_deep(title, raw_data, mode, baike, material,
                            viewpoints=viewpoints, events=events)
    note = llm.verify(title, md, material)
    if note:
        md = md.rstrip() + "\n\n---\n\n## 事实核验\n\n" + note
    return md
