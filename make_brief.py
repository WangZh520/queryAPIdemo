"""对已有报告补做场景简报（不改原报告；独立落盘 data/briefs/{doc_id}_brief.md）。

用法：
    python make_brief.py data/final/钟南山_..._20261214_094244.md
    python make_brief.py data/final/xxx.md --scenario cooperation
    python make_brief.py data/final/xxx.md --all          # 三个场景各出一份 _brief_{scenario}.md
    python make_brief.py <doc_id> --entity "钟南山" --entity-type person
"""
import argparse
import sys
from pathlib import Path

from config import settings
from core import brief


def _doc_id_of(target: str) -> str:
    p = Path(target)
    if p.exists() and p.is_file():
        return p.stem
    # 允许只传 doc_id；若传了路径但文件不存在，取文件名去后缀
    if p.suffix.lower() == ".md":
        return p.stem
    return p.name


def main() -> int:
    ap = argparse.ArgumentParser(description="对已有报告生成场景简报（独立文件，不改原报告）")
    ap.add_argument("target", help="data/final/{doc_id}.md 路径，或直接传 doc_id")
    ap.add_argument("--scenario", choices=list(brief.SCENARIOS),
                    default=(settings.brief.scenario or brief.DEFAULT_SCENARIO),
                    help="场景：visit 拜会 / cooperation 合作洽谈 / interview 采访")
    ap.add_argument("--all", action="store_true", help="一次生成三个场景（写 _brief_{scenario}.md）")
    ap.add_argument("--entity", default=None, help="覆盖实体名（默认从 doc_id 推断）")
    ap.add_argument("--entity-type", choices=["person", "company"], default=None)
    args = ap.parse_args()

    if not settings.llm.api_key:
        print("未配置 LLM_API_KEY，无法生成简报。", file=sys.stderr)
        return 2

    doc_id = _doc_id_of(args.target)
    report_path = Path(settings.paths.final_dir) / f"{doc_id}.md"
    if not report_path.exists():
        print(f"找不到报告：{report_path}", file=sys.stderr)
        return 2

    default_scen = brief._scenario_name(settings.brief.scenario)
    if args.all:
        # 默认场景写 _brief.md（UI 读取），其余场景写 _brief_{scenario}.md
        targets = [(scen, label, "" if scen == default_scen else f"_{scen}")
                   for scen, label in brief.SCENARIOS.items()]
    else:
        scen = brief._scenario_name(args.scenario)
        suffix = "" if scen == default_scen else f"_{scen}"
        targets = [(scen, brief.SCENARIOS[scen], suffix)]

    ok = 0
    for scen, label, suffix in targets:
        print(f"生成「{label}」简报（doc_id={doc_id}）…", flush=True)
        md = brief.build_for_doc(doc_id, scen, entity=args.entity,
                                 entity_type=args.entity_type, suffix=suffix)
        if md:
            path = Path(settings.paths.brief_dir) / f"{doc_id}_brief{suffix}.md"
            print(f"  ✅ {label} → {path}（{len(md)} 字）")
            ok += 1
        else:
            print(f"  ⚠️ {label} 生成失败/为空（LLM 异常或材料不足），原报告未受影响")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
