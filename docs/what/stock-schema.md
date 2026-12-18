# Stock Metadata Schema

## Overview

This document defines the canonical data schema for stock metadata in FinanceDashboard.
All stock data is stored under `data/{code}/` with the following files:

- `meta.json` — static fields (code, name, sector, type, added_at)
- `state.json` — mutable fields (tags, status, dimensions, price_marks, notes, etc.)
- `reports/` — analysis report markdown files
- `notes.md` — free-form notes
- `reminders.json` — reminders attached to this stock

## Schema Definition

### meta.json (Static)

```json
{
  "code": "688018.SH",
  "name": "乐鑫科技",
  "sector": "半导体/物联网芯片",
  "type": "stock",
  "added_at": "2026-07-23T05:12:52+00:00"
}
```

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| code | string | yes | Stock code with exchange suffix (e.g., 688018.SH) |
| name | string | yes | Company name |
| sector | string | no | Industry sector |
| type | string | no | Asset type (default: "stock") |
| added_at | string | no | ISO 8601 timestamp when added |

### state.json (Mutable)

```json
{
  "tags": {
    "overall": "yellow",
    "watchlist": false,
    "quality": "green",
    "valuation": "red",
    "timing": "yellow",
    "risk": "none",
    "verdict": "yellow"
  },
  "status": "neutral",
  "price_marks": [],
  "notes": [],
  "record_prices": {
    "notes": {"2026-09-03 12:34": 12.34},
    "reports": {"technical_20260903": 12.34}
  },
  "holdings": null
}
```

`record_prices` 是内部快照索引：写笔记时以笔记时间戳为键，Agent 完成分析时以报告文件名主干为键，记录当时 `_dashboard.json` 中可用的正数价格。取价失败不会阻止保存；旧记录或无快照记录在时间线显示 `--`。

#### tags (Evaluation Dimensions)

**Canonical location for all dimension evaluations.** The `_normalize_dimensions()` function reads dimensions exclusively from `tags`.

| Field | Type | Values | Description |
|-------|------|--------|-------------|
| overall | string | "green", "yellow", "red", "none" | Overall investment rating |
| watchlist | boolean | true, false | Whether on watchlist |
| quality | string | "green", "yellow", "red", "none" | Business quality (moat) |
| valuation | string | "green", "yellow", "red", "none" | Valuation attractiveness |
| timing | string | "green", "yellow", "red", "none" | Entry timing |
| risk | string | "green", "yellow", "red", "none" | Risk level |
| verdict | string | "green", "yellow", "red", "none" | Final verdict |
| unread | boolean | true, false | 未读标记：分析完成（agent complete）后自动置 true，用户打开个股面板/详情页后自动清除 |

#### status

| Value | Label |
|-------|-------|
| tracking | 跟踪中 |
| bullish | 看好 |
| neutral | 观望 |
| waiting | 伺机 |
| avoid | 回避 |
| no_interest | 无兴趣 |
| blacklist | 黑名单 |
| archive | 归档 |
| core_position | 底仓备选 |

#### price_marks

```json
[
  {
    "id": "mark-001",
    "label": "目标买入",
    "price": 100.0,
    "type": "target_buy",
    "created_at": "2026-07-23T10:00:00+00:00"
  }
]
```

| Field | Type | Description |
|-------|------|-------------|
| id | string | Unique mark ID（缺失时后端按内容哈希生成） |
| label | string | 兼容显示字段；新写入的语义名称由类型注册表决定，自由说明使用 `note` |
| price | number | Mark price |
| type | string | `_config.json.price_level_types` 中 `family=analysis` 的注册 key |
| source | string | `manual`（用户手工，默认）/ `agent`（AI 技术面标记：阻力位/支撑位/筹码密集区等，经 `PUT /api/agent/stocks/{code}/price-marks` 整体替换，手工标记不受影响） |
| note | string | 可选备注（AI 标记的理由等） |
| created_at | string | ISO 8601 timestamp |

兼容存储中的 `price_marks` 对应统一价格水位模型的 `family=analysis`。新增字段：

| Field | Type | Description |
|-------|------|-------------|
| state | string | proposed / active / retired / invalidated / expired；旧数据缺失视为 active |
| valid_from | string/null | 可选生效时间 |
| valid_until | string/null | 可选有效期；读取时超过日期表现为 expired |
| updated_at | string | 最近更新时间 |

统一读取接口 `GET /api/stocks/{code}/price-levels` 同时聚合：

- `family=analysis`：来自 `state.json.price_marks`；
- `family=plan`：来自 `ladder.json.levels`，扩展字段 `plan={side, qty}`；
- `family=fact`：从 `holdings.json` 投影最后买入、最后卖出和持仓成本，不另行存储。

类型语义来自 `_config.json.price_level_types` 注册表，而不是单条水位的自由文本 `label`。历史 label 与标准名称不同时，统一接口将其作为兼容说明返回在 `note` 中。
AI 经 `PUT /api/agent/stocks/{code}/price-marks` 写入的新增分析水位必须为 `state=proposed`；用户接受后才转为 `active`。成交事实只读，不能复制成手工标记。

### reminders.json

提醒以股票为边界保存，全局时间轴由后端扫描各股票文件聚合，不维护第二份索引：

```json
{
  "version": 1,
  "items": [{
    "id": "rem_7b8f4a2d",
    "action": "查看三季报并复核毛利率和经营现金流",
    "remind_at": "2026-10-30T09:00:00+08:00",
    "state": "active",
    "source": "manual",
    "origin": null,
    "created_by": "admin",
    "created_at": "2026-10-07T05:30:00+00:00",
    "updated_at": "2026-10-07T05:30:00+00:00",
    "completed_at": null
  }]
}
```

`state` 只能是 `proposed / active / completed / cancelled`，`source` 只能是 `manual / agent`。Agent 条目的 `origin` 保存任务 ID 和来源报告 ID。到期、今日和逾期由后端按 `Asia/Shanghai` 及当前时间计算，不写回文件。机器校验规则见 `schemas/reminders.schema.json`。

### API Response Format

The `/api/stocks/{code}` and `/api/dashboard` endpoints return stock objects with the following structure:

```json
{
  "code": "688018.SH",
  "name": "乐鑫科技",
  "sector": "半导体/物联网芯片",
  "tags": { "overall": "yellow", "watchlist": false },
  "status": "neutral",
  "dimensions": {
    "quality": "green",
    "valuation": "red",
    "timing": "yellow",
    "risk": "none",
    "verdict": "yellow"
  },
  "watchlist": false,
  "overall": "yellow",
  "price_marks": [],
  "report_count": 2,
  "last_analysis": "2026-07-23",
  "last_price": 105.11,
  "change_pct": -6.54
}
```

**Important**: The `dimensions` field in API responses is **computed** from `tags` via `_normalize_dimensions()`. It is NOT stored in state.json. Do NOT write dimensions to a top-level `dimensions` field in state.json.

## Migration Notes

### Legacy Formats

Some older entries may have dimensions stored in:
- `tags.moat` → maps to `tags.quality`
- `tags.fundamental` → maps to `tags.quality`
- `tags.technical` → maps to `tags.timing`
- Top-level `dimensions` field in state.json → should be migrated to `tags`

### Migration Script

Run the following to fix inconsistent entries:

```python
import os, json
from backend.main import _load_meta, _save_meta, REPORTS_DIR

for entry in os.listdir(REPORTS_DIR):
    if entry.startswith("_"):
        continue
    meta_path = os.path.join(REPORTS_DIR, entry, "meta.json")
    if not os.path.exists(meta_path):
        continue
    try:
        meta = _load_meta(entry)
    except Exception:
        continue
    
    # Migrate top-level dimensions to tags
    if "dimensions" in meta and isinstance(meta["dimensions"], dict):
        dims = meta["dimensions"]
        for key in ["quality", "valuation", "timing", "risk", "verdict"]:
            if key in dims and dims[key]:
                meta["tags"][key] = dims[key]
        # Remove stale top-level dimensions
        del meta["dimensions"]
        _save_meta(entry, meta)
        print(f"Migrated {entry}")
```

## Validation Rules

1. `code` must include exchange suffix (`.SH`, `.SZ`, `.BJ`)
2. `tags` must contain at minimum: `overall` and `watchlist`
3. Dimension values must be one of: "green", "yellow", "red", "none"
4. `status` must be one of the valid status values
5. `notes` must always be an array (legacy string format is auto-converted)

## Backend Implementation Notes

### _normalize_dimensions()

This function is the **single source of truth** for dimension extraction:

```python
def _normalize_dimensions(meta: dict) -> dict:
    tags = meta.get("tags", {})
    dims = {}
    
    # New format: direct dimension fields in tags
    if "quality" in tags:
        dims["quality"] = tags["quality"]
    else:
        # Legacy fallback
        dims["quality"] = tags.get("moat") or tags.get("fundamental") or "none"
    
    dims["valuation"] = tags.get("valuation", "none")
    
    if "timing" in tags:
        dims["timing"] = tags["timing"]
    else:
        dims["timing"] = tags.get("technical", "none")
    
    dims["risk"] = tags.get("risk", "none")
    
    if "verdict" in tags:
        dims["verdict"] = tags["verdict"]
    else:
        dims["verdict"] = tags.get("overall", "none")
    
    return dims
```

**Never** modify this function to read from top-level `dimensions`. Instead, migrate data to `tags`.

## 异动观察日文件（version 2）

`data/_anomaly_events/YYYY-MM-DD.json` 由 `backend/modules/anomaly/observation.py` 按交易日原子替换，使用 `schemas/_anomaly_events.schema.json` 校验。旧版 `_anomalies.json` 保留独立日期列表，旧分数与新版统计不可混合。失败不覆盖上一次成功结果，成功且零事件的交易日照常保存。

#### 趋势初现（可选的 trend 扩展，算法版本 1）

**WHY：**「前面安静，现在刚形成方向」与「今天有大异动」是两个问题。三日连续急涨急跌也不等于温和启动，因此两者各自有独立的入口和结果。

**WHAT：**同一次收盘扫描在原 v2 快照附加 `trend: {version, eligible, rows}`。`eligible` 是可判断的股票数，不是候选数。每行带方向、分数、平静期起止/净位移/相对噪声、近 3 日逐日涨跌与单日集中度，并列展示 5/10 日累计收益与成交额变化作为背景。「市场 → 趋势初现」是独立入口；旧快照缺该扩展时明确提示尚未生成，不会显示为零候选。仍可切换到单日异动；重扫那天可生成新结果。扩展损坏只降级该页签，不影响单日记录。

**HOW：**设观察日为 T。用 T−2…T 的 3 日方向窗口，T−12…T−3 的 10 日平静期，和截至 T−13 的更早历史基准。近 13 个市场交易日必须都有个股有效报价；停牌、缺数据和样本不足不当成零收益。历史要有至少 50 个完整 10 日窗口、60 个完整 3 日窗口（可以重叠，但不与平静期或观察期重叠）。检测采用行情源提供的涨跌幅转成可加的对数百分点，展示用复合收益。

- 平静期：10 日绝对日收益中位数不高于历史 10 日窗口的中位基准，净位移不大于历史典型 3 日净位移的 1.5 倍，也不得超过平静期总路径的 40%。最大日位移不超过典型日波动的 3 倍，且至少 7 日有非零涨跌，避免只靠陈旧价格判断平静。
- 近 3 日：同向 ≥2 天，最新日同向；净位移 / 总路径 ≥70%，最大单日 / 总路径 ≤60%。净位移还需达到自身典型位移和近期波动的相对门槛，最低仅 0.30 对数百分点；不要求当日大涨。单日与三日的上限按自身历史尺度截断，绝对上限分别为 3 与 5 对数百分点，排除连续急涨急跌。
- 排序不看涨跌幅大小：基于安静程度（35%）、路径效率（30%）、三日分布均衡（20%）、同向天数（15%）。5/10 日描述更长窗口，不参与触发或排序。行业作展示，不控制信号；全市场或行业同向时，本榜不保证是个股独立启动。相邻日可重复出现，这是按日观察，不是去重后的事件提醒。

复现：使用后端虚拟环境运行 `research/replay_trend.py data/_anomaly_cache --end 20261217 --sessions 15`，只读本地日线缓存，不触发下载或发布。日期以缓存为准，不独立重建交易日历。15 个交易日覆盖 82,766 个可判断的股票日，单日候选 4 至 153 只、中位数 13 只；460 次入选中有 49 次在前两个观察日已出现同股同方向。合成对照验证温和连续移动、同累计涨跌的单日脉冲、噪声横盘、已有漂移、连续过热、缺报价和向下镜像。实际回放没有人工标签，也未证明预测能力。

| 字段 | 口径 |
|---|---|
| date / start / scanned_at | 观察日、基准窗口首日、生成时间（北京时间） |
| total / valid / comparable | 当日有效日线数、至少有 100 个有效历史样本的股票数、能计算同行超额稳健 Z 的股票数 |
| stocks | 每股一行。tags 为命中事件，change_pct 为涨跌幅（%），peer 为不含自身的行业中位涨跌，excess 为两者之差（百分点），amount_ratio 为成交额相对历史中位数的倍数 |
| metrics | price、excess、amount、range 分别记录涨跌、超额、成交额（亿元）、振幅。value、median、scale、z、percentile、n 分别为当日值、中位数、1.4826 × MAD、稳健 Z、严格小于当日值的历史比例（%）及历史样本量。涨跌和超额取绝对值排分位，Z 保留方向。无效值为 null |
| high20 / low20 / bars | 前 20 根有效日线高低点，最近 60 个交易日内的有效日线数组，每项为日期、开、高、低、收、成交额（亿元）。采用每日除权昨收与收盘价串联回推至观察日的价格口径 |
| sectors | 行业有效家数 count、同向家数 aligned、中位涨跌 median 与历史绝对分位 percentile，使用所有有效同行 |
| recent / study / study_days | 个股近三次同类事件、按标签和 1/5/20 日聚合的表现、此前 120 个交易日内有新版快照的天数。次日起累计收益减去同期每日同行中位涨跌的复合收益，缺少任何一天则跳过该期限。重复样本可能重叠，不含交易成本。补扫旧日后，重扫较新日期才会刷新其统计 |

首次扫描向 Tushare 按交易日分页取 121 日行情，缓存到 `data/_anomaly_cache/YYYYMMDD.csv`，观察日强制刷新。单日行情须覆盖扫描时在市名录中已上市股票数量的至少 95%，当日代码与名录匹配率至少 95%。停牌缺失不补零。行业以查询时的在市股票名录为准，历史回看存在成分变化和幸存者偏差。

阈值是便于验证的初始设定。价格和同行超额需绝对分位 ≥ 99%、|Z| ≥ 3.5、绝对幅度 ≥ 2 个百分点；超额比较至少有 5 家其他同行。振幅需分位 ≥ 99% 且 Z ≥ 3.5。成交额达到历史中位数 2 倍且分位 ≥ 99% 时触发放量，可叠加突破、跌破或区间内涨跌不超过 1% 的滞涨。行业至少 10 家参与、同向比例 ≥ 75%、中位涨跌绝对值 ≥ 1% 且其历史分位 ≥ 97.5% 时显示共振。

## 指数信号快照及缓存

- _index_daily_cache.json 是旧版滚动日线缓存，保留供兼容工具读取；新版扫描不依赖、也不更新这个缓存。
- _index_signals.json 保留历史信号、T+5/10/20 核对结果、各指数行情日期与最近扫描摘要。新版按收盘确认的新增观察与历史补录有不同来源；旧快照和历史结果兼容读取，不在升级时迁移或重算。
- GET 响应另有市场状态与最新观察：来源、行情日期、扫描时间和已核对的样本分开显示。完整口径见 [指数信号](index-signals.md)。
