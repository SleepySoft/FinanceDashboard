#!/usr/bin/env python3
"""
ROE 质量选股器 (Tushare 版)
逻辑: 高毛利是因, 高ROE是果; ROE必须净利率驱动而非杠杆驱动
数据: Tushare fina_indicator 分批拉取 (2000分档, 单次≤100行, 每批12只票)

筛选层级:
  L1 持续性:  近5年报 扣非ROE(roe_dt, 缺省回退roe) 每年 >= ROE_MIN (12)
  L2 质量:    5年平均毛利率 >= GM_MIN (25), 且末期未崩 (> 首期-10pct)
  L3 现金流:  OCF/净利(ocfps/eps) 5年中 >=3年达标 OCF_MIN (0.6)
  L4 杠杆:    最新年报资产负债率 <= DEBT_MAX (60), 排除杠杆驱动型ROE
  L5 排他:    剔除 ST/退市/金融(stock_basic行业)/上市不足5年(数据缺失自然过滤)

打分: 持续性40% + 均值ROE 30% + 毛利率 15% + 现金流 15% + 低负债加分
输出: screens/roe_quality_ts_YYYYMMDD.csv + stdout TOP50
"""
import os, sys, time, argparse, datetime
import pandas as pd
import tushare as ts

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # FinanceDashboard/
OUT_DIR = os.path.join(BASE, "screens")
os.makedirs(OUT_DIR, exist_ok=True)

def _load_token():
    token = os.environ.get("TUSHARE_TOKEN", "").strip()
    if token:
        return token
    import json
    secrets_file = os.path.join(BASE, "data", "_secrets.json")
    if os.path.exists(secrets_file):
        try:
            with open(secrets_file, encoding="utf-8") as f:
                return (json.load(f).get("tushare_token") or "").strip()
        except Exception:
            return ""
    return ""


TOKEN = _load_token()
if not TOKEN:
    sys.exit("缺少 Tushare token：请设置环境变量 TUSHARE_TOKEN 或写入 data/_secrets.json")

FINANCE_INDUSTRY_KEYWORDS = ["银行", "保险", "证券", "多元金融"]
FIELDS = "ts_code,end_date,f_ann_date,roe,roe_dt,grossprofit_margin,debt_to_assets,ocfps,eps"
BATCH = 4           # 每批票数: API单次硬上限100行, 4只×(5年报×重述)≈40-50行, 安全
SLEEP = 0.2         # 批次间隔


def get_periods(n=5):
    now = datetime.date.today()
    end = now.year - 1 if now.month >= 5 else now.year - 2
    return [f"{y}1231" for y in range(end - n + 1, end + 1)]


def fetch_all(stocks, periods, start_date, end_date):
    """分批拉 fina_indicator (批内先过滤年报期, 避免100行上限截断), 返回去重后长表"""
    pro = ts.pro_api(TOKEN)
    frames, codes = [], list(stocks)
    total = len(codes)
    for i in range(0, total, BATCH):
        chunk = codes[i:i + BATCH]
        for attempt in range(4):
            try:
                df = pro.fina_indicator(
                    ts_code=",".join(chunk),
                    start_date=start_date, end_date=end_date,
                    fields=FIELDS)
                if df is not None and len(df):
                    df = df[df["end_date"].isin(periods)]  # 只要年报, 控行数
                    if len(df):
                        frames.append(df.reindex(columns=FIELDS.split(",")))
                break
            except Exception as e:
                msg = str(e)
                if "限频" in msg or "freq" in msg.lower() or "次数" in msg:
                    wait = 5 * (attempt + 1)
                    print(f"    限频, 等待{wait}s...", file=sys.stderr)
                    time.sleep(wait)
                elif attempt < 3:
                    time.sleep(2 * (attempt + 1))
                else:
                    print(f"    批次{i} 失败跳过: {msg[:60]}", file=sys.stderr)
        if (i // BATCH) % 60 == 0:
            done = min(i + BATCH, total)
            print(f"  进度 {done}/{total} ({done*100//total}%)", flush=True)
        time.sleep(SLEEP)
    if not frames:
        raise RuntimeError("所有批次均无数据, 检查token权限或网络")
    raw = pd.concat(frames, ignore_index=True)
    # 同一(ts_code,end_date)可能多次公告(修正), 保留最新公告
    raw["f_ann_date"] = raw["f_ann_date"].fillna("")
    raw = raw.sort_values("f_ann_date").drop_duplicates(
        subset=["ts_code", "end_date"], keep="last")
    return raw


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--roe-min", type=float, default=12.0)
    ap.add_argument("--gm-min", type=float, default=25.0)
    ap.add_argument("--ocf-min", type=float, default=0.6)
    ap.add_argument("--debt-max", type=float, default=60.0)
    ap.add_argument("--years", type=int, default=5)
    ap.add_argument("--top", type=int, default=50)
    args = ap.parse_args()

    periods = get_periods(args.years)
    first_year = periods[0][:4]
    print(f"报告期: {periods} | 数据源: Tushare fina_indicator (扣非ROE)")

    pro = ts.pro_api(TOKEN)

    # ---- 股票池: 上市中, 剔ST/退市/金融 ----
    sb = pro.stock_basic(exchange="", list_status="L",
                         fields="ts_code,name,industry,list_date,market")
    sb = sb[~sb["name"].str.contains("ST|退", na=True)]
    sb = sb[~sb["industry"].fillna("").apply(
        lambda s: any(k in s for k in FINANCE_INDUSTRY_KEYWORDS))]
    sb = sb[sb["list_date"] <= first_year + "0101"]  # 上市满5年
    print(f"股票池: {len(sb)} (非ST非金融, 上市>={first_year})")

    # ---- 拉数据 ----
    print("分批拉取财务指标 (约%.0f次调用)..." % (len(sb) / BATCH))
    raw = fetch_all(sb["ts_code"].tolist(), periods,
                    start_date=periods[0], end_date=periods[-1])
    print(f"财务数据: {raw['ts_code'].nunique()} 只票 × {args.years} 期")

    # ---- 转宽表 ----
    raw["roe_best"] = raw["roe_dt"].fillna(raw["roe"])  # 扣非优先
    def w(col):
        return raw.pivot_table(index="ts_code", columns="end_date",
                               values=col, aggfunc="first")
    roe_w, gm_w, eps_w, ocf_w = (w(c) for c in ("roe_best", "grossprofit_margin", "eps", "ocfps"))
    meta = sb.set_index("ts_code")[["name", "industry"]]

    uni = meta.join(roe_w).join(gm_w, lsuffix="_r", rsuffix="_g")
    uni.columns = ["name", "industry"] + [f"roe_{p}" for p in periods] + [f"gm_{p}" for p in periods]
    for p in periods:
        uni[f"eps_{p}"] = eps_w[p]
        uni[f"ocf_{p}"] = ocf_w[p]

    # 完整性: 5年 ROE/毛利/EPS/OCF 全部非空
    val_cols = [f"roe_{p}" for p in periods] + [f"gm_{p}" for p in periods] \
               + [f"eps_{p}" for p in periods] + [f"ocf_{p}" for p in periods]
    uni = uni[uni[val_cols].notna().all(axis=1)]
    print(f"完整{args.years}年数据: {len(uni)}")

    roe_cols = [f"roe_{p}" for p in periods]
    gm_cols = [f"gm_{p}" for p in periods]

    # ---- L1 持续性 ----
    l1 = uni[(uni[roe_cols] >= args.roe_min).all(axis=1)]
    print(f"L1 每年扣非ROE>={args.roe_min}: {len(l1)}")

    # ---- L2 毛利率 ----
    gm_avg = l1[gm_cols].mean(axis=1)
    gm_intact = l1[f"gm_{periods[-1]}"] > l1[f"gm_{periods[0]}"] - 10
    l2 = l1[(gm_avg >= args.gm_min) & gm_intact]
    print(f"L2 均毛利>={args.gm_min}% 且未崩: {len(l2)}")

    # ---- L3 现金流 ----
    ocf_ratios = []
    for p in periods:
        r = l2[f"ocf_{p}"] / l2[f"eps_{p}"].replace(0, float("nan"))
        ocf_ratios.append(r)
    ocf_df = pd.concat(ocf_ratios, axis=1)
    ocf_df.columns = periods
    l3 = l2[(ocf_df >= args.ocf_min).sum(axis=1) >= max(2, args.years - 2)]
    print(f"L3 OCF/净利达标>={max(2,args.years-2)}年: {len(l3)}")

    # ---- L4 杠杆 (fina_indicator自带debt_to_assets) ----
    debt = raw[raw["end_date"] == periods[-1]].set_index("ts_code")["debt_to_assets"]
    l3 = l3.copy()
    l3["debt_ratio"] = debt.reindex(l3.index)
    before = len(l3)
    l4 = l3[l3["debt_ratio"].fillna(100) <= args.debt_max]
    dropped = l3[l3["debt_ratio"].fillna(100) > args.debt_max]
    print(f"L4 资产负债率<={args.debt_max}%: {len(l4)} (剔除 {before-len(l4)} 只高杠杆)")

    # ---- 打分 ----
    res = l4.copy()
    res["roe_avg"] = res[roe_cols].mean(axis=1).round(2)
    res["roe_min"] = res[roe_cols].min(axis=1).round(2)
    res["gm_avg"] = res[gm_cols].mean(axis=1).round(2)
    res["ocf_avg_ratio"] = ocf_df.reindex(res.index).mean(axis=1).round(2)
    res["debt_bonus"] = ((args.debt_max - res["debt_ratio"]) / args.debt_max * 10).round(2)
    res["score"] = (
        res["roe_min"] * 0.4 + res["roe_avg"] * 0.3
        + res["gm_avg"].clip(0, 60) * 0.15
        + res["ocf_avg_ratio"].clip(-1, 2) * 10 * 0.15
        + res["debt_bonus"]
    ).round(2)

    if len(dropped):
        print("\n[剔除的高杠杆名单] 扣非ROE达标但负债率超限(杠杆驱动型, 回避):")
        dd = dropped.copy()
        dd["roe_avg"] = dd[roe_cols].mean(axis=1).round(2)
        print(dd[["name", "industry", "roe_avg", "debt_ratio"]]
              .sort_values("roe_avg", ascending=False).head(15).to_string())

    keep = ["name", "industry", "roe_avg", "roe_min", "gm_avg", "ocf_avg_ratio",
            "debt_ratio", "debt_bonus", "score"] + roe_cols + gm_cols
    res = res[keep].sort_values("score", ascending=False)

    today = datetime.date.today().strftime("%Y%m%d")
    out_csv = os.path.join(OUT_DIR, f"roe_quality_ts_{today}.csv")
    res.to_csv(out_csv, encoding="utf-8-sig")
    print(f"\n已保存: {out_csv}  ({len(res)} 只)")

    print(f"\n===== TOP {args.top} (按score) =====")
    show = ["name", "industry", "score", "roe_avg", "roe_min", "gm_avg", "ocf_avg_ratio", "debt_ratio"]
    print(res[show].head(args.top).to_string())


if __name__ == "__main__":
    main()
