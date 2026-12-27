"""FastAPI 后端 + Vue 3 前端托管。

前端：web-vue/（Vue 3 + Vite），构建产物 web-vue/dist/ 由本服务直接托管：
  GET  /                                检索台（单页应用）
  GET  /flow                            代码流程全景（前端路由，回退到 index.html）
  GET  /assets/*                        前端构建产物静态资源

接口一览：
  GET  /api/status                     运行环境状态（LLM / MCP 是否配置）
  POST /api/settings                   更新 LLM 配置（可选写回 .env）
  POST /api/resolve                    实体消歧（查企业 / 查人）
  POST /api/companies                  解析企业候选（仅启用企查查 MCP 时）
  POST /api/jobs                       创建检索任务（正常 / 深度）
  GET  /api/jobs/{job_id}              轮询任务快照（阶段 / 进度 / 日志 / 结果）
  POST /api/jobs/{job_id}/pause|resume|stop   深度任务控制
  GET  /api/history                    历史报告列表（data/index.json）
  GET  /api/reports/{doc_id}           读取历史报告（含场景简报）
  GET  /api/docs                       OpenAPI 文档

启动方式：在项目根目录运行 `python web_app.py`。
"""
import json
import os
import re
import threading
from pathlib import Path

from fastapi import Body, FastAPI, HTTPException
from fastapi.responses import FileResponse, RedirectResponse

ROOT = Path(__file__).resolve().parent.parent
# 与原有 Streamlit 入口一致：数据目录（data/raw、data/final…）按项目根相对路径解析
os.chdir(ROOT)

from config import settings  # noqa: E402
from core import brief, entity_resolver, industry, orchestrator  # noqa: E402
from web import jobs  # noqa: E402

# Vue 3 前端构建产物目录（cd web-vue && npm run build）
VUE_DIST = (ROOT / "web-vue" / "dist").resolve()
_DOC_ID_RE = re.compile(r"^[\w\u4e00-\u9fff-]+$")

app = FastAPI(title="queryAPIdemo Web", docs_url="/api/docs", redoc_url=None)

_jobs: dict[str, jobs._BaseJob] = {}
_jobs_lock = threading.Lock()


# ============================ 配置辅助 ============================


def _mcp_configured() -> tuple[bool, str]:
    """企查查 MCP 是否已配置（mcp_config.json 存在且包含 mcpServers）。"""
    path = Path(settings.paths.mcp_config)
    if not path.exists():
        return False, "未找到 mcp_config.json（企查查 MCP 配置不入库，需自行创建）"
    try:
        cfg = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        return False, f"mcp_config.json 读取失败：{e}"
    servers = cfg.get("mcpServers") or {}
    if not servers:
        return False, "mcp_config.json 中未配置 mcpServers"
    return True, ""


def _status_payload() -> dict:
    mcp_ok, mcp_msg = _mcp_configured()
    return {
        "llm_configured": bool(settings.llm.api_key),
        "llm_model": settings.llm.model,
        "llm_base_url": settings.llm.base_url,
        "llm_vision_model": settings.llm.vision_model,
        "mcp_configured": mcp_ok,
        "mcp_message": mcp_msg,
        "stance_default": settings.crawl.stance,
        "events_default": settings.crawl.events,
        "industry_default": settings.crawl.industry,
        "brief_scenario": settings.brief.scenario,
        "brief_scenario_label": brief.scenario_label(settings.brief.scenario),
        "data_dir": settings.paths.data_dir,
    }


def _persist_env(values: dict[str, str]) -> None:
    """把 LLM 配置写回 .env（保留其余行；.env 不存在时以 .env.example 为模板）。"""
    env_path = ROOT / ".env"
    if env_path.exists():
        lines = env_path.read_text(encoding="utf-8").splitlines()
    elif (ROOT / ".env.example").exists():
        lines = (ROOT / ".env.example").read_text(encoding="utf-8").splitlines()
    else:
        lines = []

    for key, value in values.items():
        if not value:
            continue
        replaced = False
        for i, line in enumerate(lines):
            if re.match(rf"^\s*#?\s*{re.escape(key)}\s*=", line):
                lines[i] = f"{key}={value}"
                replaced = True
                break
        if not replaced:
            lines.append(f"{key}={value}")
    env_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


# ============================ 状态 / 设置 ============================


@app.get("/api/status")
def status():
    return _status_payload()


@app.post("/api/settings")
def update_settings(payload: dict = Body(...)):
    api_key = str(payload.get("llm_api_key") or "").strip()
    model = str(payload.get("llm_model") or "").strip()
    base_url = str(payload.get("llm_base_url") or "").strip()
    vision_model = str(payload.get("llm_vision_model") or "").strip()

    if api_key:
        settings.llm.api_key = api_key
    if model:
        settings.llm.model = model
    if base_url:
        settings.llm.base_url = base_url
    if vision_model:
        settings.llm.vision_model = vision_model

    persisted = False
    if payload.get("persist") and (api_key or model or base_url or vision_model):
        _persist_env({
            "LLM_API_KEY": api_key,
            "LLM_MODEL": model,
            "LLM_BASE_URL": base_url,
            "LLM_VISION_MODEL": vision_model,
        })
        persisted = True

    out = _status_payload()
    out.update({"ok": True, "persisted": persisted})
    return out


# ============================ 实体消歧 / 候选企业 ============================


@app.post("/api/resolve")
def resolve(payload: dict = Body(...)):
    mode = payload.get("mode") or "company"
    text = str(payload.get("text") or "").strip()
    if not text:
        raise HTTPException(status_code=400, detail="请输入检索关键词")
    if mode == "company":
        res = entity_resolver.resolve_company_keyword(text)
    else:
        res = entity_resolver.resolve(text)
    if "error" in res:
        return {"error": res["error"]}
    result = res.get("result") or {}
    res["industry_label"] = industry.normalize(result.get("industry"))
    return res


@app.post("/api/companies")
def companies(payload: dict = Body(...)):
    keyword = str(payload.get("keyword") or "").strip()
    if not keyword:
        raise HTTPException(status_code=400, detail="缺少企业关键词")
    ok, msg = _mcp_configured()
    if not ok:
        return {"candidates": [], "error": msg}
    try:
        candidates = orchestrator.resolve_company(keyword)
    except Exception as e:  # noqa: BLE001 —— 网络 / MCP 异常交给前端提示
        return {"candidates": [], "error": f"企业解析失败：{type(e).__name__}: {e}"}
    return {"candidates": candidates, "error": ""}


# ============================ 检索任务 ============================


@app.post("/api/jobs")
def create_job(payload: dict = Body(...)):
    company = str(payload.get("company") or "").strip()
    if not company:
        raise HTTPException(status_code=400, detail="缺少企业名称")

    depth = payload.get("depth") or "normal"
    use_mcp = bool(payload.get("use_mcp"))
    if use_mcp and not _mcp_configured()[0]:
        payload["use_mcp"] = False

    job = jobs.DeepHandle(payload) if depth == "deep" else jobs.NormalJob(payload)
    with _jobs_lock:
        _jobs[job.id] = job
    # 只保留最近 50 个任务的内存记录，避免长时间运行无限增长
    if len(_jobs) > 50:
        for old_id in list(_jobs)[:-50]:
            old = _jobs.get(old_id)
            if old is None or old.status != "running":
                _jobs.pop(old_id, None)
    job.start()
    return job.snapshot()


def _get_job(job_id: str) -> jobs._BaseJob:
    with _jobs_lock:
        job = _jobs.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="任务不存在或已过期")
    return job


@app.get("/api/jobs/{job_id}")
def job_state(job_id: str):
    return _get_job(job_id).snapshot()


@app.post("/api/jobs/{job_id}/pause")
def job_pause(job_id: str):
    job = _get_job(job_id)
    job.pause()
    return job.snapshot()


@app.post("/api/jobs/{job_id}/resume")
def job_resume(job_id: str):
    job = _get_job(job_id)
    job.resume()
    return job.snapshot()


@app.post("/api/jobs/{job_id}/stop")
def job_stop(job_id: str):
    job = _get_job(job_id)
    job.stop()
    return job.snapshot()


# ============================ 历史报告 ============================


def _load_index() -> list[dict]:
    path = Path(settings.paths.index_file)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    docs = data.get("documents") or []
    return [d for d in docs if isinstance(d, dict) and d.get("doc_id")]


@app.get("/api/history")
def history():
    final_dir = Path(settings.paths.final_dir)
    brief_dir = Path(settings.paths.brief_dir)
    docs = []
    for d in reversed(_load_index()):
        doc_id = str(d.get("doc_id"))
        if not _DOC_ID_RE.match(doc_id):
            continue
        item = dict(d)
        item["has_final"] = (final_dir / f"{doc_id}.md").exists()
        item["has_brief"] = (brief_dir / f"{doc_id}_brief.md").exists()
        docs.append(item)
    return {"documents": docs}


@app.get("/api/reports/{doc_id}")
def get_report(doc_id: str):
    if not _DOC_ID_RE.match(doc_id):
        raise HTTPException(status_code=400, detail="非法的文档 ID")
    final_path = Path(settings.paths.final_dir) / f"{doc_id}.md"
    if not final_path.exists():
        raise HTTPException(status_code=404, detail="报告文件不存在")
    brief_path = Path(settings.paths.brief_dir) / f"{doc_id}_brief.md"
    brief_md = brief_path.read_text(encoding="utf-8") if brief_path.exists() else None
    meta = next((d for d in _load_index() if str(d.get("doc_id")) == doc_id), {})
    return {
        "doc_id": doc_id,
        "markdown": final_path.read_text(encoding="utf-8"),
        "brief": brief_md,
        "meta": meta,
        "brief_scenario": settings.brief.scenario,
        "brief_scenario_label": brief.scenario_label(settings.brief.scenario),
        "created_at": meta.get("created_at", ""),
    }


# ============================ 前端（Vue 3 SPA）============================
# 注意：以下页面路由注册在所有 /api/* 路由之后，避免吞掉接口请求。


def _spa_index() -> FileResponse:
    index_file = VUE_DIST / "index.html"
    if not index_file.exists():
        raise HTTPException(status_code=503, detail="前端尚未构建：请在 web-vue 目录执行 npm install && npm run build")
    return FileResponse(index_file)


@app.get("/v2", include_in_schema=False)
@app.get("/v2/{full_path:path}", include_in_schema=False)
def legacy_v2_redirect(full_path: str = ""):
    """兼容旧预览地址：/v2/... 永久重定向到根路径。"""
    return RedirectResponse(url="/" + full_path, status_code=307)


@app.get("/", include_in_schema=False)
def index():
    return _spa_index()


@app.get("/{full_path:path}", include_in_schema=False)
def spa(full_path: str):
    """静态资源（/assets/*）直接返回文件；其余路径回退到 index.html（Vue Router history 模式）。"""
    if full_path == "api" or full_path.startswith("api/"):
        raise HTTPException(status_code=404, detail="Not Found")
    if full_path:
        candidate = (VUE_DIST / full_path).resolve()
        if candidate.is_file() and VUE_DIST in candidate.parents:
            return FileResponse(candidate)
    return _spa_index()
