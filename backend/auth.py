# -*- coding: utf-8 -*-
"""
FinanceDashboard 认证模块

- 用户与密码哈希：data/_users.json（PBKDF2-HMAC-SHA256 + 随机盐）
- 会话：data/_sessions.json + HttpOnly Cookie（fd_session）
- 配置：data/_config.json
  - allow_anonymous_read: false=未登录完全看不到任何数据；true=未登录只读
  - session_ttl_hours: 会话有效期（小时）
  - api_key: Agent 访问密钥（请求头 X-API-Key），未配置则 Agent 接口也需要登录

首次运行：自动创建管理员账号。
  - 用户名取环境变量 FD_ADMIN_USERNAME（默认 admin）
  - 密码取环境变量 FD_ADMIN_PASSWORD；未设置则首次启动随机生成
    并打印到启动日志（登录后建议在「设置」中尽快修改）
  - Agent 访问密钥：未设置 FD_API_KEY 且 _config.json 无 api_key 时，
    首次访问自动生成并保存到 data/_config.json（打印到启动日志）。
"""
import hashlib
import hmac
import json
import os
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel

from tushare_config import get_tushare_token_source

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(os.path.dirname(BASE_DIR), "data")
USERS_FILE = os.path.join(DATA_DIR, "_users.json")
SESSIONS_FILE = os.path.join(DATA_DIR, "_sessions.json")
CONFIG_FILE = os.path.join(DATA_DIR, "_config.json")
SECRETS_FILE = os.path.join(DATA_DIR, "_secrets.json")
# Agent 访问密钥落盘位置：项目根目录（本地 Agent 直接读取，不通过接口返回明文）
AGENT_TOKEN_FILE = os.path.join(os.path.dirname(BASE_DIR), "agent_token.txt")

SESSION_COOKIE = "fd_session"
GUEST_COOKIE = "fd_guest"
API_KEY_HEADER = "x-api-key"
PBKDF2_ITERATIONS = 200_000
MIN_PASSWORD_LEN = 6
def _initial_admin_password() -> str:
    """未配置 FD_ADMIN_PASSWORD 时生成随机初始密码（打印到启动日志，只出现一次）。"""
    return secrets.token_urlsafe(12)

DEFAULT_CONFIG = {
    "allow_anonymous_read": False,
    "session_ttl_hours": 24 * 7,
    "api_key": "",
    "tushare_token": "",
    "price_refresh_interval_min": 5,
    "anomaly_scan_interval_min": 0,
    "pow_difficulty": 20,
    "pow_max_difficulty": 32,
    "comments_require_login": True,
    "comments_visibility": "public",
    "stale_view_days": 7,
    "status_categories": [
        {"key": "unassessed", "label": "未分析"},
        {"key": "tracking", "label": "跟踪中"},
        {"key": "bullish", "label": "看好"},
        {"key": "neutral", "label": "观望"},
        {"key": "waiting", "label": "伺机"},
        {"key": "core_position", "label": "底仓备选"},
        {"key": "avoid", "label": "回避"},
        {"key": "no_interest", "label": "无兴趣"},
        {"key": "archive", "label": "归档"},
        {"key": "blacklist", "label": "黑名单"},
    ],
    "price_mark_labels": [
        {"key": "target_buy", "label": "目标买入"},
        {"key": "stop_loss", "label": "止损"},
        {"key": "take_profit", "label": "止盈"},
        {"key": "add", "label": "加仓"},
        {"key": "reduce", "label": "减仓"},
        {"key": "mark", "label": "标记"},
        {"key": "last_buy", "label": "最后买入"},
        {"key": "last_sell", "label": "最后卖出"},
    ],
    "price_level_types": [
        {"key": "support", "label": "支撑位", "family": "analysis"},
        {"key": "resistance", "label": "阻力位", "family": "analysis"},
        {"key": "chip_dense", "label": "筹码密集区", "family": "analysis"},
        {"key": "fair_value", "label": "合理估值", "family": "analysis"},
        {"key": "mark", "label": "关注价", "family": "analysis"},
        {"key": "custom", "label": "自定义", "family": "analysis"},
        {"key": "buy", "label": "买入", "family": "plan", "side": "buy"},
        {"key": "target_buy", "label": "目标买入", "family": "plan", "side": "buy"},
        {"key": "add", "label": "加仓", "family": "plan", "side": "buy"},
        {"key": "sell", "label": "卖出", "family": "plan", "side": "sell"},
        {"key": "reduce", "label": "减仓", "family": "plan", "side": "sell"},
        {"key": "take_profit", "label": "止盈", "family": "plan", "side": "sell"},
        {"key": "stop_loss", "label": "止损", "family": "plan", "side": "sell"},
        {"key": "exit", "label": "清仓", "family": "plan", "side": "sell"},
        {"key": "last_buy", "label": "最后买入", "family": "fact"},
        {"key": "last_sell", "label": "最后卖出", "family": "fact"},
        {"key": "average_cost", "label": "持仓成本", "family": "fact"},
    ],
}

# 内置兜底分类：删除有股票的分类时，这些股票移入该分类。
# 不可删除/改名，不出现在状态选择下拉中，看板仅在有股票时显示。
NONE_STATUS_KEY = "none"

os.makedirs(DATA_DIR, exist_ok=True)


# ---------- 基础读写 ----------

def _now() -> datetime:
    return datetime.now(timezone.utc)


def _load_json(path: str, default):
    if not os.path.exists(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _save_json(path: str, data):
    """原子写：先写临时文件再替换，避免写盘半截留下损坏 JSON。"""
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


# ---------- 密码 ----------

def _new_salt() -> str:
    return secrets.token_hex(16)


def _hash_password(password: str, salt: str) -> str:
    dk = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), bytes.fromhex(salt), PBKDF2_ITERATIONS
    )
    return dk.hex()


def _verify_password(password: str, salt: str, expected_hash: str) -> bool:
    return hmac.compare_digest(_hash_password(password, salt), expected_hash)


# ---------- 用户 ----------

def _load_users() -> dict:
    users = _load_json(USERS_FILE, {"users": []})
    if not isinstance(users, dict) or not isinstance(users.get("users"), list):
        users = {"users": []}
    # 角色兜底：老数据没有 role 字段，一律视为 admin（保持原有权限不变）
    for u in users["users"]:
        if isinstance(u, dict) and u.get("role") not in ("admin", "readonly"):
            u["role"] = "admin"
    return users


def _save_users(users: dict):
    _save_json(USERS_FILE, users)


def get_user_role(username: str) -> str:
    """查询用户角色；用户不存在或数据异常时按 admin 处理（兼容老数据）。"""
    users = _load_users()
    user = next((u for u in users["users"] if u.get("username") == username), None)
    if not user:
        return "admin"
    return user.get("role", "admin")


def _ensure_admin_user() -> dict:
    """首次运行时创建管理员账号。返回用户列表。"""
    users = _load_users()
    if users["users"]:
        return users

    username = os.environ.get("FD_ADMIN_USERNAME", "admin").strip() or "admin"
    password = os.environ.get("FD_ADMIN_PASSWORD", "") or _initial_admin_password()

    salt = _new_salt()
    user = {
        "username": username,
        "salt": salt,
        "password_hash": _hash_password(password, salt),
        "role": "admin",
        "created_at": _now().isoformat(),
    }
    users["users"].append(user)
    _save_users(users)
    print(f"[auth] 首次运行：已创建管理员账号「{username}」")
    print(f"[auth] 初始密码：{password}（请登录后在「设置-修改密码」中尽快更换）")
    return users


# ---------- 配置 ----------
#
# 配置拆两个文件：
# - data/_config.json  可入库的普通配置（权限、分类标签、定时任务间隔等）
# - data/_secrets.json 敏感项（api_key / tushare_token），被 .gitignore 排除
# 读取时合并两者；旧版本把敏感项写在 _config.json 里，首次读取时自动迁移。

SECRET_KEYS = ("api_key", "tushare_token")


def load_config() -> dict:
    cfg = dict(DEFAULT_CONFIG)
    data = _load_json(CONFIG_FILE, None)
    if isinstance(data, dict):
        cfg.update(data)
    secrets_data = _load_json(SECRETS_FILE, None)
    # 迁移：_config.json 中残留的敏感项移入 _secrets.json 并从 _config.json 剔除
    if isinstance(data, dict) and any(k in data for k in SECRET_KEYS):
        base = secrets_data if isinstance(secrets_data, dict) else {}
        for k in SECRET_KEYS:
            v = data.pop(k, None)
            if v:
                base[k] = v
        _save_json(SECRETS_FILE, base)
        _save_json(CONFIG_FILE, data)
        secrets_data = base
    if isinstance(secrets_data, dict):
        cfg.update({k: v for k, v in secrets_data.items() if k in SECRET_KEYS})
    # 环境变量优先：FD_API_KEY 用于 Agent 访问
    env_key = os.environ.get("FD_API_KEY", "")
    if env_key:
        cfg["api_key"] = env_key
    return cfg


def save_config(cfg: dict):
    """拆分写盘：敏感项入 _secrets.json（git 忽略），其余入 _config.json（可入库）。"""
    public = {k: v for k, v in cfg.items() if k not in SECRET_KEYS}
    secrets_data = {k: cfg.get(k, "") for k in SECRET_KEYS}
    if os.environ.get("FD_API_KEY", ""):
        # api_key 由环境变量提供时不落盘，保留 secrets 文件里的原值
        existing = _load_json(SECRETS_FILE, None)
        secrets_data["api_key"] = (existing or {}).get("api_key", "") if isinstance(existing, dict) else ""
    _save_json(SECRETS_FILE, secrets_data)
    _save_json(CONFIG_FILE, public)


# ---------- 分类标签（status_categories） ----------

_STATUS_KEY_RE = re.compile(r"^[a-z0-9_]{1,32}$")

# 删除分类时的股票迁移回调，由 main.py 注册（避免 auth 反向依赖股票数据逻辑）。
_status_reassign_hook = None


def register_status_reassign_hook(fn):
    global _status_reassign_hook
    _status_reassign_hook = fn


def get_status_categories(cfg: dict) -> list:
    """从配置中取分类列表；缺失/损坏时回退默认值。返回 [{key, label, desc}, ...]。"""
    raw = cfg.get("status_categories")
    if not isinstance(raw, list):
        return [dict(item) for item in DEFAULT_CONFIG["status_categories"]]
    out = []
    for item in raw:
        if isinstance(item, dict) and isinstance(item.get("key"), str) and isinstance(item.get("label"), str):
            desc = item.get("desc")
            out.append({"key": item["key"], "label": item["label"], "desc": desc if isinstance(desc, str) else ""})
    return out


def _validate_status_categories(raw) -> list:
    """校验 PATCH 传入的分类列表，返回规范化列表；非法抛 400。"""
    if not isinstance(raw, list):
        raise HTTPException(400, "status_categories 必须是数组")
    seen = set()
    out = []
    for item in raw:
        if not isinstance(item, dict):
            raise HTTPException(400, "status_categories 元素必须是对象 {key, label}")
        key = item.get("key")
        label = item.get("label")
        if not isinstance(key, str) or not _STATUS_KEY_RE.match(key):
            raise HTTPException(400, f"非法的分类 key: {key!r}（仅限小写字母/数字/下划线，1~32 字符）")
        if key == NONE_STATUS_KEY:
            raise HTTPException(400, f"分类 key「{NONE_STATUS_KEY}」为内置保留，不可使用")
        if key in seen:
            raise HTTPException(400, f"分类 key 重复: {key}")
        if not isinstance(label, str) or not label.strip():
            raise HTTPException(400, f"分类 {key} 的名称不能为空")
        label = label.strip()
        if len(label) > 20:
            raise HTTPException(400, f"分类名称过长（≤20 字）: {label}")
        desc = item.get("desc") or ""
        if not isinstance(desc, str):
            raise HTTPException(400, f"分类 {key} 的说明必须是字符串")
        desc = desc.strip()
        if len(desc) > 200:
            raise HTTPException(400, f"分类说明过长（≤200 字）: {key}")
        seen.add(key)
        out.append({"key": key, "label": label, "desc": desc})
    return out


def get_price_mark_labels(cfg: dict) -> list:
    """获取价格标记标签；缺失/损坏时回退默认值。返回 [{key, label}, ...]。"""
    raw = cfg.get("price_mark_labels")
    if not isinstance(raw, list):
        return [dict(item) for item in DEFAULT_CONFIG["price_mark_labels"]]
    return [
        {"key": item["key"], "label": item["label"]}
        for item in raw
        if isinstance(item, dict) and isinstance(item.get("key"), str) and isinstance(item.get("label"), str)
    ]


def _validate_price_mark_labels(raw) -> list:
    """校验价格标记标签列表，保持用户设置的显示顺序。"""
    if not isinstance(raw, list):
        raise HTTPException(400, "price_mark_labels 必须是数组")
    seen_keys = set()
    seen_labels = set()
    out = []
    for item in raw:
        if not isinstance(item, dict):
            raise HTTPException(400, "price_mark_labels 元素必须是对象 {key, label}")
        key = item.get("key")
        label = item.get("label")
        if not isinstance(key, str) or not _STATUS_KEY_RE.match(key):
            raise HTTPException(400, f"非法的价格标记 key: {key!r}（仅限小写字母/数字/下划线，1~32 字符）")
        if key in seen_keys:
            raise HTTPException(400, f"价格标记 key 重复: {key}")
        if not isinstance(label, str) or not label.strip():
            raise HTTPException(400, f"价格标记 {key} 的名称不能为空")
        label = label.strip()
        if len(label) > 20:
            raise HTTPException(400, f"价格标记名称过长（≤20 字）: {label}")
        if label in seen_labels:
            raise HTTPException(400, f"价格标记名称重复: {label}")
        seen_keys.add(key)
        seen_labels.add(label)
        out.append({"key": key, "label": label})
    return out


def get_price_level_types(cfg: dict) -> list:
    """Return the governed price-level type registry with legacy label overrides."""
    raw = cfg.get("price_level_types")
    if isinstance(raw, list):
        try:
            return _validate_price_level_types(raw)
        except HTTPException:
            pass
    defaults = [dict(item) for item in DEFAULT_CONFIG["price_level_types"]]
    legacy_labels = {
        item["key"]: item["label"]
        for item in get_price_mark_labels(cfg)
        if isinstance(item, dict) and item.get("key") and item.get("label")
    }
    for item in defaults:
        if item["key"] in legacy_labels:
            item["label"] = legacy_labels[item["key"]]
    return defaults


def _validate_price_level_types(raw) -> list:
    if not isinstance(raw, list):
        raise HTTPException(400, "price_level_types 必须是数组")
    seen = set()
    out = []
    for item in raw:
        if not isinstance(item, dict):
            raise HTTPException(400, "价格水位类型必须是对象")
        key = item.get("key")
        label = item.get("label")
        family = item.get("family")
        side = item.get("side")
        if not isinstance(key, str) or not _STATUS_KEY_RE.match(key):
            raise HTTPException(400, f"非法的价格水位类型 key: {key!r}")
        if key in seen:
            raise HTTPException(400, f"价格水位类型 key 重复: {key}")
        if not isinstance(label, str) or not label.strip() or len(label.strip()) > 20:
            raise HTTPException(400, f"价格水位类型 {key} 的名称无效")
        if family not in ("analysis", "plan", "fact"):
            raise HTTPException(400, f"价格水位类型 {key} 的 family 无效")
        if family == "plan" and side not in ("buy", "sell"):
            raise HTTPException(400, f"计划类型 {key} 必须指定 buy/sell")
        normalized = {"key": key, "label": label.strip(), "family": family}
        if family == "plan":
            normalized["side"] = side
        seen.add(key)
        out.append(normalized)
    if not any(item["family"] == "analysis" for item in out):
        raise HTTPException(400, "至少保留一个 analysis 类型")
    fact_keys = {item["key"] for item in out if item["family"] == "fact"}
    required_facts = {"last_buy", "last_sell", "average_cost"}
    if not required_facts.issubset(fact_keys):
        raise HTTPException(400, "系统事实类型 last_buy/last_sell/average_cost 不可删除或改组")
    return out


def _ensure_api_key():
    """首次运行时自动生成 Agent 访问密钥（未配置 FD_API_KEY / api_key 时）。"""
    if os.environ.get("FD_API_KEY", ""):
        return
    cfg = load_config()
    if cfg.get("api_key"):
        return
    cfg["api_key"] = secrets.token_urlsafe(24)
    save_config(cfg)
    _write_agent_token(cfg["api_key"])
    print(f"[auth] 已生成 Agent 访问密钥：{cfg['api_key']}")
    print(f"[auth] 已写入本地文件供 Agent 使用：{AGENT_TOKEN_FILE}")


def _write_agent_token(token: str) -> bool:
    """将 token 写入项目根目录 agent_token.txt，供本机 Agent 读取。
    该文件不通过任何 API 暴露，非本机无法读取。"""
    try:
        with open(AGENT_TOKEN_FILE, "w", encoding="utf-8") as f:
            f.write(token + "\n")
        if os.name == "posix":
            try:
                os.chmod(AGENT_TOKEN_FILE, 0o600)
            except Exception:
                pass
        return True
    except Exception as e:
        print(f"[auth] 写入 token 文件失败：{e}")
        return False


# ---------- 会话 ----------

def _load_sessions() -> dict:
    sessions = _load_json(SESSIONS_FILE, {})
    if not isinstance(sessions, dict):
        sessions = {}
    return sessions


def _save_sessions(sessions: dict):
    _save_json(SESSIONS_FILE, sessions)


def _purge_expired(sessions: dict):
    now = _now()
    for token in list(sessions):
        expires = sessions[token].get("expires_at")
        try:
            if datetime.fromisoformat(expires) <= now:
                del sessions[token]
        except Exception:
            del sessions[token]


def _create_session(username: str, ttl_hours: float) -> str:
    token = secrets.token_urlsafe(32)
    sessions = _load_sessions()
    _purge_expired(sessions)
    sessions[token] = {
        "username": username,
        "created_at": _now().isoformat(),
        "expires_at": (_now() + timedelta(hours=ttl_hours)).isoformat(),
    }
    _save_sessions(sessions)
    return token


def _revoke_other_sessions(username: str, keep_token: Optional[str]):
    sessions = _load_sessions()
    for token in list(sessions):
        if sessions[token].get("username") == username and token != keep_token:
            del sessions[token]
    _save_sessions(sessions)


# ---------- 认证判定 ----------

def _api_key_valid(request: Request) -> bool:
    key = request.headers.get(API_KEY_HEADER, "")
    if not key:
        return False
    expected = load_config().get("api_key", "")
    return bool(expected) and hmac.compare_digest(key, expected)


def get_session_user(request: Request) -> Optional[str]:
    """仅凭 Cookie 会话识别用户（用于 /api/auth/* 自身接口）。"""
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return None
    sessions = _load_sessions()
    sess = sessions.get(token)
    if not sess:
        return None
    try:
        expires = datetime.fromisoformat(sess["expires_at"])
    except Exception:
        return None
    if expires <= _now():
        del sessions[token]
        _save_sessions(sessions)
        return None
    return sess.get("username")


def get_current_user(request: Request) -> Optional[str]:
    """全局身份：Cookie 会话或 X-API-Key。Agent 使用 API Key 视为已认证。"""
    user = get_session_user(request)
    if user:
        return user
    if _api_key_valid(request):
        return "_agent"
    return None


def get_guest_id(request: Request) -> Optional[str]:
    """读取并校验浏览器游客标识；不落盘，仅由 HttpOnly Cookie 持有。"""
    guest_id = request.cookies.get(GUEST_COOKIE, "")
    return guest_id if re.fullmatch(r"[A-Za-z0-9_-]{32}", guest_id) else None


def get_guest_identity(request: Request) -> Optional[str]:
    guest_id = get_guest_id(request)
    return f"guest:{guest_id}" if guest_id else None


def ensure_guest_identity(request: Request, response: Response) -> str:
    """确保游客反馈身份存在，并把长效 HttpOnly Cookie 下发给浏览器。"""
    guest_id = get_guest_id(request)
    if not guest_id:
        guest_id = secrets.token_urlsafe(24)
        response.set_cookie(
            GUEST_COOKIE,
            guest_id,
            max_age=10 * 365 * 24 * 3600,
            httponly=True,
            samesite="lax",
            secure=os.environ.get("FD_COOKIE_SECURE", "").lower() in ("1", "true", "yes"),
            path="/",
        )
    return f"guest:{guest_id}"


def require_session(request: Request) -> str:
    user = get_session_user(request)
    if not user:
        raise HTTPException(401, "需要登录")
    return user


def require_admin(request: Request) -> str:
    """仅管理员可用的接口（用户管理、权限配置、密钥等）。"""
    user = require_session(request)
    if get_user_role(user) != "admin":
        raise HTTPException(403, "需要管理员权限")
    return user


# ---------- API ----------

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginReq(BaseModel):
    username: str
    password: str


class ChangePasswordReq(BaseModel):
    old_password: str
    new_password: str


class ConfigUpdateReq(BaseModel):
    allow_anonymous_read: Optional[bool] = None
    session_ttl_hours: Optional[int] = None
    tushare_token: Optional[str] = None
    price_refresh_interval_min: Optional[int] = None
    anomaly_scan_interval_min: Optional[int] = None
    status_categories: Optional[List[dict]] = None
    price_mark_labels: Optional[List[dict]] = None
    price_level_types: Optional[List[dict]] = None
    pow_difficulty: Optional[int] = None
    pow_max_difficulty: Optional[int] = None
    comments_require_login: Optional[bool] = None
    comments_visibility: Optional[str] = None
    stale_view_days: Optional[int] = None


def _config_payload(cfg: dict) -> dict:
    """对外暴露的配置视图（不含敏感明文 token）。"""
    token_source = get_tushare_token_source()
    return {
        "initialized": True,
        "allow_anonymous_read": cfg.get("allow_anonymous_read", False),
        "session_ttl_hours": cfg.get("session_ttl_hours", DEFAULT_CONFIG["session_ttl_hours"]),
        "api_key_configured": bool(cfg.get("api_key")),
        "tushare_token_configured": token_source != "none",
        "tushare_token_source": token_source,
        "price_refresh_interval_min": int(
            cfg.get("price_refresh_interval_min", DEFAULT_CONFIG["price_refresh_interval_min"]) or 0
        ),
        "anomaly_scan_interval_min": int(
            cfg.get("anomaly_scan_interval_min", DEFAULT_CONFIG["anomaly_scan_interval_min"]) or 0
        ),
        "status_categories": get_status_categories(cfg),
        "price_mark_labels": get_price_mark_labels(cfg),
        "price_level_types": get_price_level_types(cfg),
        "pow_difficulty": int(cfg.get("pow_difficulty", DEFAULT_CONFIG["pow_difficulty"]) or DEFAULT_CONFIG["pow_difficulty"]),
        "pow_max_difficulty": int(cfg.get("pow_max_difficulty", DEFAULT_CONFIG["pow_max_difficulty"]) or DEFAULT_CONFIG["pow_max_difficulty"]),
        "comments_require_login": bool(cfg.get("comments_require_login", True)),
        "comments_visibility": cfg.get("comments_visibility", DEFAULT_CONFIG["comments_visibility"]),
        "stale_view_days": int(cfg.get("stale_view_days", DEFAULT_CONFIG["stale_view_days"]) or 0),
    }


@router.get("/config")
def get_config(request: Request):
    """公开配置：登录页/前端引导依赖它判断是否需要登录。"""
    _ensure_admin_user()
    _ensure_api_key()
    cfg = load_config()
    return _config_payload(cfg)


@router.get("/me")
def me(request: Request):
    user = get_session_user(request)
    return {
        "authenticated": user is not None,
        "user": user,
        "role": get_user_role(user) if user else None,
    }


# ---------- 用户管理（仅管理员） ----------

_USERNAME_RE = re.compile(r"^[A-Za-z0-9_\-]{2,32}$")


class UserCreateReq(BaseModel):
    username: str
    password: str
    role: str = "readonly"


class UserPasswordReq(BaseModel):
    new_password: str


def _public_user(u: dict) -> dict:
    return {
        "username": u.get("username"),
        "role": u.get("role", "admin"),
        "created_at": u.get("created_at"),
    }


@router.get("/users")
def list_users(username: str = Depends(require_admin)):
    return [_public_user(u) for u in _load_users()["users"]]


@router.post("/users")
def create_user(req: UserCreateReq, username: str = Depends(require_admin)):
    if not _USERNAME_RE.match(req.username or ""):
        raise HTTPException(400, "用户名仅限字母/数字/下划线/短横线，2~32 字符")
    if req.role not in ("admin", "readonly"):
        raise HTTPException(400, "role 只能是 admin 或 readonly")
    if len(req.password) < MIN_PASSWORD_LEN:
        raise HTTPException(400, f"密码至少 {MIN_PASSWORD_LEN} 位")
    users = _load_users()
    if any(u["username"] == req.username for u in users["users"]):
        raise HTTPException(400, "用户名已存在")
    salt = _new_salt()
    users["users"].append({
        "username": req.username,
        "salt": salt,
        "password_hash": _hash_password(req.password, salt),
        "role": req.role,
        "created_at": _now().isoformat(),
    })
    _save_users(users)
    return {"ok": True, "user": _public_user(users["users"][-1])}


@router.delete("/users/{name}")
def delete_user(name: str, username: str = Depends(require_admin)):
    users = _load_users()
    target = next((u for u in users["users"] if u["username"] == name), None)
    if not target:
        raise HTTPException(404, "用户不存在")
    if name == username:
        raise HTTPException(400, "不能删除当前登录的管理员账号")
    if target.get("role") == "admin" and sum(1 for u in users["users"] if u.get("role") == "admin") <= 1:
        raise HTTPException(400, "至少保留一个管理员账号")
    users["users"] = [u for u in users["users"] if u["username"] != name]
    _save_users(users)
    _revoke_other_sessions(name, keep_token=None)
    return {"ok": True}


@router.post("/users/{name}/password")
def reset_user_password(name: str, req: UserPasswordReq, username: str = Depends(require_admin)):
    if len(req.new_password) < MIN_PASSWORD_LEN:
        raise HTTPException(400, f"新密码至少 {MIN_PASSWORD_LEN} 位")
    users = _load_users()
    target = next((u for u in users["users"] if u["username"] == name), None)
    if not target:
        raise HTTPException(404, "用户不存在")
    target["salt"] = _new_salt()
    target["password_hash"] = _hash_password(req.new_password, target["salt"])
    _save_users(users)
    # 重置密码后吊销该用户所有会话，需用新密码重新登录
    _revoke_other_sessions(name, keep_token=None)
    return {"ok": True}


@router.post("/login")
def login(req: LoginReq, response: Response):
    _ensure_admin_user()
    users = _load_users()
    user = next((u for u in users["users"] if u["username"] == req.username), None)
    if not user or not _verify_password(req.password, user["salt"], user["password_hash"]):
        raise HTTPException(401, "用户名或密码错误")

    cfg = load_config()
    ttl_hours = cfg.get("session_ttl_hours") or DEFAULT_CONFIG["session_ttl_hours"]
    token = _create_session(user["username"], ttl_hours)
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=int(ttl_hours * 3600),
        httponly=True,
        samesite="lax",
        secure=os.environ.get("FD_COOKIE_SECURE", "").lower() in ("1", "true", "yes"),
        path="/",
    )
    return {"ok": True, "username": user["username"]}


@router.post("/logout")
def logout(request: Request, response: Response):
    """幂等登出：无需登录态。"""
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        sessions = _load_sessions()
        sessions.pop(token, None)
        _save_sessions(sessions)
    response.delete_cookie(SESSION_COOKIE, path="/")
    return {"ok": True}


@router.post("/change-password")
def change_password(req: ChangePasswordReq, request: Request, username: str = Depends(require_session)):
    users = _load_users()
    user = next((u for u in users["users"] if u["username"] == username), None)
    if not user:
        raise HTTPException(404, "用户不存在")
    if not _verify_password(req.old_password, user["salt"], user["password_hash"]):
        raise HTTPException(400, "原密码错误")
    if len(req.new_password) < MIN_PASSWORD_LEN:
        raise HTTPException(400, f"新密码至少 {MIN_PASSWORD_LEN} 位")
    if req.new_password == req.old_password:
        raise HTTPException(400, "新密码不能与原密码相同")

    user["salt"] = _new_salt()
    user["password_hash"] = _hash_password(req.new_password, user["salt"])
    user["password_changed_at"] = _now().isoformat()
    users.pop("initial_password", None)
    _save_users(users)
    # 修改密码后吊销该用户其他会话，仅保留当前会话
    _revoke_other_sessions(username, keep_token=request.cookies.get(SESSION_COOKIE))
    return {"ok": True}


@router.patch("/config")
def update_config(req: ConfigUpdateReq, username: str = Depends(require_admin)):
    cfg = load_config()
    if req.allow_anonymous_read is not None:
        cfg["allow_anonymous_read"] = bool(req.allow_anonymous_read)
    if req.session_ttl_hours is not None:
        if not (1 <= req.session_ttl_hours <= 24 * 30):
            raise HTTPException(400, "session_ttl_hours 需在 1~720 之间")
        cfg["session_ttl_hours"] = req.session_ttl_hours
    if req.tushare_token is not None:
        cfg["tushare_token"] = req.tushare_token.strip()
    if req.price_refresh_interval_min is not None:
        if not (0 <= req.price_refresh_interval_min <= 1440):
            raise HTTPException(400, "price_refresh_interval_min 需在 0~1440 之间")
        cfg["price_refresh_interval_min"] = req.price_refresh_interval_min
    if req.anomaly_scan_interval_min is not None:
        if not (0 <= req.anomaly_scan_interval_min <= 1440):
            raise HTTPException(400, "anomaly_scan_interval_min 需在 0~1440 之间")
        cfg["anomaly_scan_interval_min"] = req.anomaly_scan_interval_min
    removed_status_keys = []
    if req.comments_require_login is not None:
        cfg["comments_require_login"] = bool(req.comments_require_login)
    if req.comments_visibility is not None:
        if req.comments_visibility not in ("public", "admin"):
            raise HTTPException(400, "comments_visibility 只能是 public 或 admin")
        cfg["comments_visibility"] = req.comments_visibility
    min_difficulty = req.pow_difficulty if req.pow_difficulty is not None else int(cfg.get("pow_difficulty", DEFAULT_CONFIG["pow_difficulty"]) or 0)
    max_difficulty = req.pow_max_difficulty if req.pow_max_difficulty is not None else int(cfg.get("pow_max_difficulty", DEFAULT_CONFIG["pow_max_difficulty"]) or 0)
    if not (8 <= min_difficulty <= 64):
        raise HTTPException(400, "pow_difficulty 需在 8~64 之间")
    if not (8 <= max_difficulty <= 64):
        raise HTTPException(400, "pow_max_difficulty 需在 8~64 之间")
    if min_difficulty > max_difficulty:
        raise HTTPException(400, "POW 最低难度不能高于最高难度")
    if req.pow_difficulty is not None:
        cfg["pow_difficulty"] = req.pow_difficulty
    if req.pow_max_difficulty is not None:
        cfg["pow_max_difficulty"] = req.pow_max_difficulty
    if req.stale_view_days is not None:
        if not (0 <= req.stale_view_days <= 365):
            raise HTTPException(400, "stale_view_days 需在 0~365 之间（0=关闭提醒）")
        cfg["stale_view_days"] = req.stale_view_days
    if req.status_categories is not None:
        new_categories = _validate_status_categories(req.status_categories)
        old_keys = {c["key"] for c in get_status_categories(cfg)}
        new_keys = {c["key"] for c in new_categories}
        removed_status_keys = sorted(old_keys - new_keys)
        cfg["status_categories"] = new_categories
    if req.price_mark_labels is not None:
        cfg["price_mark_labels"] = _validate_price_mark_labels(req.price_mark_labels)
    if req.price_level_types is not None:
        cfg["price_level_types"] = _validate_price_level_types(req.price_level_types)
    save_config(cfg)
    payload = _config_payload(cfg)
    # 删除的分类下仍有股票时，移入内置「无分类」（迁移由 main.py 注册的 hook 执行）
    if removed_status_keys and _status_reassign_hook is not None:
        try:
            payload["reassigned_count"] = int(_status_reassign_hook(removed_status_keys) or 0)
        except Exception as e:
            print(f"[data-guard] 分类删除后的股票迁移失败: {type(e).__name__}: {e}")
            payload["reassigned_count"] = 0
    return payload


@router.post("/token/regenerate")
def regenerate_token(username: str = Depends(require_admin)):
    """重新生成 Agent 访问密钥（旧密钥立即失效）。
    密钥只写入项目根目录 agent_token.txt，不通过接口返回明文，避免远程暴露。"""
    if os.environ.get("FD_API_KEY", ""):
        raise HTTPException(
            400,
            "当前通过环境变量 FD_API_KEY 配置密钥，请直接修改环境变量；或移除该变量后使用此功能",
        )
    token = secrets.token_urlsafe(24)
    cfg = load_config()
    cfg["api_key"] = token
    save_config(cfg)
    if not _write_agent_token(token):
        raise HTTPException(500, "Token 已更新，但写入项目根目录 agent_token.txt 失败，请检查目录权限")
    return {
        "ok": True,
        "path": AGENT_TOKEN_FILE,
        "message": f"已生成并保存到 {AGENT_TOKEN_FILE}，仅供本机 Agent 读取",
    }
