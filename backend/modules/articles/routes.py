"""Articles API — 扫描 articles/ 目录下的 Markdown 文章并对外提供读取。

文章由 AI/用户直接写入磁盘发布，API 只读。支持多级目录与简易 frontmatter。
"""
import os
import re
from datetime import datetime
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Query

router = APIRouter(prefix="/api/articles", tags=["articles"])

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
# backend/modules/articles/routes.py → 仓库根
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(BASE_DIR)))
ARTICLES_ROOT = os.path.join(REPO_ROOT, "articles")

# 路径穿越防护：解析后的绝对路径必须仍位于 ARTICLES_ROOT 之内
_REAL_ROOT = os.path.realpath(ARTICLES_ROOT)

_FRONTMATTER_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n?", re.DOTALL)


def _safe_join(rel: str) -> str:
    rel = (rel or "").lstrip("/").replace("\\", "/")
    if not rel:
        raise HTTPException(400, "缺少文章路径")
    abs_path = os.path.realpath(os.path.join(_REAL_ROOT, rel))
    if abs_path != _REAL_ROOT and not abs_path.startswith(_REAL_ROOT + os.sep):
        raise HTTPException(403, "非法路径")
    if not os.path.isfile(abs_path):
        raise HTTPException(404, f"文章不存在: {rel}")
    return abs_path


def _parse_frontmatter(raw: str) -> Dict[str, Any]:
    """简易 frontmatter：key: value 行；tags 支持逗号分隔或 - 列表。"""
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
            })
    files = [e for e in entries if e["type"] == "file"]
    dirs = [e for e in entries if e["type"] == "dir"]
    files.sort(key=lambda e: e.get("date", ""), reverse=True)
    return dirs + files


@router.get("")
def list_articles():
    """扫描文章目录，返回按目录分组的树（文件按日期倒序，目录按名称）。"""
    tree = _scan_dir()
    flat: List[Dict[str, Any]] = []

    def _flatten(nodes, depth):
        for n in nodes:
            if n["type"] == "file":
                flat.append({**n, "depth": depth, "folder": n["path"].rsplit("/", 1)[0] if "/" in n["path"] else ""})
            else:
                _flatten(n["children"], depth + 1)

    _flatten(tree, 0)
    return {"root": "articles", "tree": tree, "articles": flat, "total": len(flat)}


@router.get("/content")
def get_content(path: str = Query(..., description="文章相对路径")):
    """读取单篇文章：frontmatter + 正文 markdown。"""
    abs_path = _safe_join(path)
    try:
        with open(abs_path, "r", encoding="utf-8") as f:
            raw = f.read()
    except UnicodeDecodeError:
        raise HTTPException(415, "文章不是 UTF-8 文本")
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
