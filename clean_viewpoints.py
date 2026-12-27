"""观点账本清洗 / 时间线合成 CLI。

用法：
    python clean_viewpoints.py 账本.json                 # 输出清洗后的 JSON（含 meta/dropped/打分）到 stdout
    python clean_viewpoints.py 账本.json --timeline      # 输出「观点与立场」Markdown 章节（内部先清洗）
    python clean_viewpoints.py 账本.json --out 干净.json
    python clean_viewpoints.py 账本.json --entity-type company --entity-name 腾讯 --alias 腾讯控股

账本来源：深度检索的 checkpoint（data/raw/{doc_id}/progress.json 里的 viewpoints 字段），
或任意含 viewpoints 数组的 JSON，或直接是 viewpoints 数组。
"""
import argparse
import json
import sys

from core import stance


def _load(path: str) -> list[dict]:
    raw = json.loads(open(path, encoding="utf-8-sig").read())
    if isinstance(raw, list):
        return raw
    return raw.get("viewpoints") or []


def main() -> None:
    ap = argparse.ArgumentParser(description="观点账本清洗 / 时间线合成")
    ap.add_argument("ledger", help="账本 JSON 文件（viewpoints 数组，或含 viewpoints 字段的对象）")
    ap.add_argument("--entity-type", default="person", choices=["person", "company"])
    ap.add_argument("--entity-name", default="", help="目标实体规范名（用于归属判定）")
    ap.add_argument("--alias", default="", help="别名/英文名/简称，多个用逗号分隔")
    ap.add_argument("--timeline", action="store_true", help="输出时间线 Markdown（清洗后合成）")
    ap.add_argument("--out", help="结果写到该文件（默认打印到 stdout）")
    args = ap.parse_args()

    vp = _load(args.ledger)
    if not vp:
        print("账本为空：没有观点记录", file=sys.stderr)
        sys.exit(1)

    if args.timeline:
        out = stance.timeline(vp, args.entity_type, args.entity_name, args.alias)
    else:
        cleaned = stance.clean(vp, args.entity_type, args.entity_name, args.alias)
        out = json.dumps(cleaned, ensure_ascii=False, indent=2)

    if args.out:
        open(args.out, "w", encoding="utf-8").write(out)
        print(f"已写入 {args.out}")
    else:
        print(out)


if __name__ == "__main__":
    main()
