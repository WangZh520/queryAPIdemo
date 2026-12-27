"""输出：生成 doc_id、保存母版/完全版、更新索引。"""
import json
import re
from datetime import datetime
from pathlib import Path

from config import settings


def make_doc_id(keyword: str) -> str:
    """生成文档唯一标识：{keyword}_{YYYYMMDD_HHMMSS}。"""
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    safe = re.sub(r"[^\w一-鿿-]+", "_", keyword.strip()).strip("_") or "query"
    return f"{safe}_{ts}"


def save_raw(doc_id: str, keyword: str, raw_data: dict, web: list | None = None) -> Path:
    """保存母版（网页搜索 + MCP 原始数据 JSON）。"""
    raw_dir = Path(settings.paths.raw_dir)
    raw_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "doc_id": doc_id,
        "keyword": keyword,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "web": web or [],
        "sources": raw_data,
    }
    path = raw_dir / f"{doc_id}.json"
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def save_final(doc_id: str, markdown: str) -> Path:
    """保存完全版（整合后 Markdown）。"""
    final_dir = Path(settings.paths.final_dir)
    final_dir.mkdir(parents=True, exist_ok=True)
    path = final_dir / f"{doc_id}.md"
    path.write_text(markdown, encoding="utf-8")
    return path


def save_brief(doc_id: str, markdown: str, suffix: str = "") -> Path:
    """保存场景简报到独立目录 data/briefs/（不改原报告、不改 index）。"""
    brief_dir = Path(settings.paths.brief_dir)
    brief_dir.mkdir(parents=True, exist_ok=True)
    path = brief_dir / f"{doc_id}_brief{suffix}.md"
    path.write_text(markdown, encoding="utf-8")
    return path


def update_index(doc_id: str, keyword: str, raw_data: dict, web: list | None = None) -> None:
    """在 index.json 登记本次查询的元数据（简单追加，后期可加锁/原子写）。"""
    index_path = Path(settings.paths.index_file)
    index_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        index = json.loads(index_path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        index = {"documents": []}

    index["documents"].append(
        {
            "doc_id": doc_id,
            "keyword": keyword,
            "created_at": datetime.now().isoformat(timespec="seconds"),
            "web_results": len(web or []),
            "sources": list(raw_data.keys()),
            "raw_file": f"raw/{doc_id}.json",
            "final_file": f"final/{doc_id}.md",
        }
    )
    index_path.write_text(json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8")


def save_report(doc_id: str, keyword: str, raw_data: dict, markdown: str,
                web: list | None = None) -> None:
    """三连落盘：母版（raw）+ 完全版（final）+ 索引（index）。"""
    save_raw(doc_id, keyword, raw_data, web=web)
    save_final(doc_id, markdown)
    update_index(doc_id, keyword, raw_data, web=web)
