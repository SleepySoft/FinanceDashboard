"""Insights API — 对话录：扫描 data/insights/ 目录下的 Markdown 记录并对外提供读取/搜索。

记录由 AI/用户直接写入磁盘发布，API 只读。与 articles 模块同源，增加全文搜索。
"""
import os
import re
from datetime import datetime
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from auth import get_current_user


def _require_login(request: Request) -> str:
    """对话录强制登录：匿名只读全局开启时，本模块仍要求已认证身份（Cookie 会话或 X-API-Key）。"""
    user = get_current_user(request)
    if not user:
        raise HTTPException(401, "需要登录")
    return user

router = APIRouter(prefix="/api/insights", tags=["insights"])

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
# backend/modules/insights/routes.py → 仓库根
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(BASE_DIR)))
INSIGHTS_ROOT = os.path.join(REPO_ROOT, "data", "insights")

_REAL_ROOT = os.path.realpath(INSIGHTS_ROOT)

_FRONTMATTER_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n?", re.DOTALL)


def _safe_join(rel: str) -> str:
    rel = (rel or "").lstrip("/").replace("\\", "/")
    if not rel:
        raise HTTPException(400, "缺少记录路径")
    abs_path = os.path.realpath(os.path.join(_REAL_ROOT, rel))
    if abs_path != _REAL_ROOT and not abs_path.startswith(_REAL_ROOT + os.sep):
        raise HTTPException(403, "非法路径")
    if not os.path.isfile(abs_path):
        raise HTTPException(404, f"记录不存在: {rel}")
    return abs_path


def _parse_frontmatter(raw: str) -> Dict[str, Any]:
    meta: Dict[str, Any] = {}
    m = _FRONTMATTER_RE.match(raw)
    if not m:
        return meta
    for line in m.group(1).splitlines():
        line = line.strip()
        if not line or line.startswith("#") or ":" not in line:
            continue
        key, _, val = line.partition(":")
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key == "tags":
            inner = val
            if inner.startswith("[") and inner.endswith("]"):
                inner = inner[1:-1]
            parts = [p.strip().strip('"').strip("'") for p in inner.split(",") if p.strip()]
            meta["tags"] = parts
        elif key == "date":
            meta["date"] = val
        else:
            meta[key] = val
    return meta


def _strip_frontmatter(raw: str) -> str:
    return _FRONTMATTER_RE.sub("", raw, count=1)


def _first_heading(md: str) -> Optional[str]:
    for line in md.splitlines():
        s = line.strip()
        if s.startswith("#"):
            return s.lstrip("#").strip() or None
        if s and not s.startswith("---"):
            return None
    return None


def _excerpt(md: str, n: int = 160) -> str:
    text_lines = []
    in_code = False
    for line in md.splitlines():
        s = line.strip()
        if s.startswith("```"):
            in_code = not in_code
            continue
        if in_code or not s or s.startswith("#") or s.startswith("|") or s.startswith("!["):
            continue
        s = re.sub(r"[`*_>\[\]()]", "", s)
        if s:
            text_lines.append(s)
        if sum(len(x) for x in text_lines) >= n:
            break
    text = " ".join(text_lines)
    return text[:n] + ("…" if len(text) > n else "")


def _hit_snippet(body: str, q: str, radius: int = 60) -> Optional[str]:
    """返回正文首个命中处的前后片段；未命中返回 None。"""
    text = re.sub(r"\s+", " ", body)
    idx = text.lower().find(q.lower())
    if idx < 0:
        return None
    start = max(0, idx - radius)
    end = min(len(text), idx + len(q) + radius)
    prefix = "…" if start > 0 else ""
    suffix = "…" if end < len(text) else ""
    return prefix + text[start:end] + suffix


def _scan_dir(rel_dir: str = "") -> List[Dict[str, Any]]:
    abs_dir = os.path.realpath(os.path.join(_REAL_ROOT, rel_dir)) if rel_dir else _REAL_ROOT
    if not os.path.isdir(abs_dir):
        return []
    entries: List[Dict[str, Any]] = []
    try:
        names = sorted(os.listdir(abs_dir))
    except OSError:
        return []
    for name in names:
        if name.startswith("."):
            continue
        abs_p = os.path.join(abs_dir, name)
        rel = f"{rel_dir}/{name}" if rel_dir else name
        if os.path.isdir(abs_p):
            children = _scan_dir(rel)
            if children:
                entries.append({"type": "dir", "name": name, "path": rel, "children": children})
        elif name.lower().endswith(".md"):
            try:
                stat = os.stat(abs_p)
                with open(abs_p, "r", encoding="utf-8") as f:
                    raw = f.read()
            except (OSError, UnicodeDecodeError):
                continue
            body = _strip_frontmatter(raw)
            meta = _parse_frontmatter(raw)
            title = meta.get("title") or _first_heading(body) or os.path.splitext(name)[0]
            date = meta.get("date") or ""
            if not date:
                date = datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d")
            entries.append({
                "type": "file",
                "name": name,
                "path": rel,
                "title": title,
                "date": date,
                "tags": meta.get("tags", []),
                "summary": meta.get("summary") or _excerpt(body),
                "size": stat.st_size,
                "mtime": int(stat.st_mtime),
                "_raw": raw,
            })
    files = [e for e in entries if e["type"] == "file"]
    dirs = [e for e in entries if e["type"] == "dir"]
    files.sort(key=lambda e: e.get("date", ""), reverse=True)
    return dirs + files


def _flatten(tree: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    flat: List[Dict[str, Any]] = []

    def _walk(nodes):
        for n in nodes:
            if n["type"] == "file":
                flat.append(n)
            else:
                _walk(n["children"])

    _walk(tree)
    return flat


def _search(flat: List[Dict[str, Any]], q: str) -> List[Dict[str, Any]]:
    """全文搜索：命中标题/tags/summary/正文任意一处即保留，附命中片段。"""
    q = (q or "").strip()
    if not q:
        return flat
    ql = q.lower()
    results = []
    for e in flat:
        hay_title = (e.get("title") or "").lower()
        hay_tags = " ".join(e.get("tags") or []).lower()
        hay_summary = (e.get("summary") or "").lower()
        body = e.get("_raw") or ""
        matches = body.lower().count(ql)
        in_head = ql in hay_title or ql in hay_tags or ql in hay_summary
        if matches or in_head:
            item = {k: v for k, v in e.items() if not k.startswith("_")}
            item["matches"] = matches
            item["hit_title"] = ql in hay_title or ql in hay_tags
            if matches and not in_head:
                item["snippet"] = _hit_snippet(body, q)
            results.append(item)
    # 标题/标签命中优先，其次按正文命中次数
    results.sort(key=lambda e: (not e.get("hit_title", False), -(e.get("matches") or 0), e.get("date", "")))
    return results


@router.get("", dependencies=[Depends(_require_login)])
def list_insights(q: str = Query(default="", description="全文搜索关键词")):
    """扫描对话录目录；q 非空时执行全文搜索（标题/标签/摘要/正文）。"""
    tree = _scan_dir()
    flat = _flatten(tree)
    searched = bool(q and q.strip())
    if searched:
        flat = _search(flat, q)
    public = [{k: v for k, v in e.items() if not k.startswith("_")} for e in flat]
    return {"root": "data/insights", "total": len(public), "searched": searched, "q": q, "insights": public}


@router.get("/content", dependencies=[Depends(_require_login)])
def get_content(path: str = Query(..., description="记录相对路径")):
    """读取单条记录：frontmatter + 正文 markdown。"""
    abs_path = _safe_join(path)
    try:
        with open(abs_path, "r", encoding="utf-8") as f:
            raw = f.read()
    except UnicodeDecodeError:
        raise HTTPException(415, "记录不是 UTF-8 文本")
    meta = _parse_frontmatter(raw)
    body = _strip_frontmatter(raw)
    stat = os.stat(abs_path)
    return {
        "path": path,
        "meta": meta,
        "title": meta.get("title") or _first_heading(body) or os.path.splitext(os.path.basename(path))[0],
        "markdown": body,
        "mtime": int(stat.st_mtime),
    }
