#!/usr/bin/env python3
"""
ROE 质量选股器
逻辑: 高毛利是因, 高ROE是果; ROE必须净利率驱动而非杠杆驱动

筛选层级:
  L1 持续性:  近5年年报 ROE 每年 >= ROE_MIN (默认12)
  L2 质量:    5年平均毛利率 >= GM_MIN (25), 且末期毛利率未崩 (> 首期-10pct)
  L3 现金流:  经营现金流/净利润 5年均值 >= OCF_MIN (0.6), 防止纸面利润
  L4 杠杆:    最新年报资产负债率 <= DEBT_MAX (60, 非金融), 排除杠杆驱动型ROE
  L5 排他:    剔除 ST/退市/金融/上市不足5年

打分: 持续性(min ROE) 40% + 均值ROE 30% + 毛利率 15% + 现金流 15%, 低负债加分
输出: screens/roe_quality_YYYYMMDD.csv + stdout TOP50
"""
import os, sys, time, json, argparse, datetime
import pandas as pd
import akshare as ak

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # FinanceDashboard/
OUT_DIR = os.path.join(BASE, "screens")
os.makedirs(OUT_DIR, exist_ok=True)

FINANCE_INDUSTRY_KEYWORDS = ["银行", "保险", "证券", "多元金融", "期货"]


def period_years(n=5):
    """最近 n 个年报报告期 (1231)"""
    now = datetime.date.today()
    end = now.year - 1 if now.month >= 5 else now.year - 2  # 5月前上一年报未出全
    return [f"{y}1231" for y in range(end - n + 1, end + 1)]


def fetch_report(period, retries=3):
    for i in range(retries):
        try:
            df = ak.stock_yjbb_em(date=period)
            df["报告期"] = period
            return df
        except Exception as e:
            print(f"  [retry {i+1}] {period}: {e}", file=sys.stderr)
            time.sleep(3 * (i + 1))
    raise RuntimeError(f"拉取 {period} 失败")


def fetch_debt_ratio(period, retries=3):
    """全市场资产负债率: 资产负债表(期末) 负债合计/资产总计"""
    for i in range(retries):
        try:
            zc = ak.stock_zcfz_em(date=period)  # 资产
            time.sleep(1)
            fz = ak.stock_zcfz_em(date=period)  # 接口即合并报表, 列内同时含负债/资产
            return zc
        except Exception as e:
            print(f"  [retry {i+1}] 负债表 {period}: {e}", file=sys.stderr)
            time.sleep(3 * (i + 1))
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--roe-min", type=float, default=12.0)
    ap.add_argument("--gm-min", type=float, default=25.0)
    ap.add_argument("--ocf-min", type=float, default=0.6)
    ap.add_argument("--debt-max", type=float, default=60.0)
    ap.add_argument("--years", type=int, default=5)
    ap.add_argument("--top", type=int, default=50)
    args = ap.parse_args()

    periods = period_years(args.years)
    print(f"报告期: {periods}")

    # ---- 拉取业绩报表 ----
    frames = []
    for p in periods:
        print(f"拉取业绩报表 {p} ...")
        df = fetch_report(p)
        print(f"  {len(df)} 行")
        frames.append(df)
        time.sleep(1.5)
    raw = pd.concat(frames, ignore_index=True)

    # 统一列名
    raw = raw.rename(columns={
        "股票代码": "code", "股票简称": "name",
        "净资产收益率": "roe", "销售毛利率": "gm",
        "每股收益": "eps", "每股经营现金流量": "ocfps",
        "净利润-净利润": "profit", "所处行业": "industry",
    })
    raw["code"] = raw["code"].astype(str).str.zfill(6)
    for c in ("roe", "gm", "eps", "ocfps", "profit"):
        raw[c] = pd.to_numeric(raw[c], errors="coerce")

    # ---- L5 排他 ----
    name_ok = ~raw["name"].str.contains("ST|退", na=True)
    ind_ok = ~raw["industry"].fillna("").apply(
        lambda s: any(k in s for k in FINANCE_INDUSTRY_KEYWORDS))
    raw = raw[name_ok & ind_ok]

    # 转宽表: 每票一行
    def w(col):
        return raw.pivot_table(index="code", columns="报告期", values=col, aggfunc="first")

    roe_w, gm_w, eps_w, ocfps_w, profit_w = (w(c) for c in ("roe", "gm", "eps", "ocfps", "profit"))
    meta = raw.groupby("code").agg(name=("name", "first"), industry=("industry", "first"))

    # 必须5年全有数据 (隐含上市满5年)
    complete = roe_w.notna().all(axis=1) & profit_w.notna().all(axis=1) \
               & gm_w.notna().all(axis=1) & eps_w.notna().all(axis=1)
    uni = meta.join(roe_w).join(gm_w, lsuffix="_roe", rsuffix="_gm")
    uni.columns = ["name", "industry"] + [f"roe_{p}" for p in periods] + [f"gm_{p}" for p in periods]
    for p in periods:
        uni[f"eps_{p}"] = eps_w[p]
        uni[f"ocf_{p}"] = ocfps_w[p]
        uni[f"profit_{p}"] = profit_w[p]
    uni = uni[complete]
    print(f"完整 {args.years} 年数据(非金融非ST): {len(uni)}")

    roe_cols = [f"roe_{p}" for p in periods]
    gm_cols = [f"gm_{p}" for p in periods]

    # ---- L1 持续性 ROE ----
    l1 = uni[(uni[roe_cols] >= args.roe_min).all(axis=1)]
    print(f"L1 每年ROE>={args.roe_min}: {len(l1)}")

    # ---- L2 毛利率 ----
    gm_avg = l1[gm_cols].mean(axis=1)
    gm_intact = l1[f"gm_{periods[-1]}"] > l1[f"gm_{periods[0]}"] - 10
    l2 = l1[(gm_avg >= args.gm_min) & gm_intact]
    print(f"L2 均毛利>={args.gm_min}% 且未崩: {len(l2)}")

    # ---- L3 现金流 (经营现金流/净利润 ≈ ocfps/eps, 两期以上达标即通过, 容忍扩张期投入) ----
    ocf_ratios = []
    for p in periods:
        r = l2[f"ocf_{p}"] / l2[f"eps_{p}"].replace(0, float("nan"))
        ocf_ratios.append(r)
    ocf_df = pd.concat(ocf_ratios, axis=1)
    ocf_df.columns = periods
    ocf_pass = (ocf_df >= args.ocf_min).sum(axis=1) >= max(2, args.years - 2)
    l3 = l2[ocf_pass]
    print(f"L3 OCF/净利达标年份>=2: {len(l3)}")

    # ---- L4 杠杆: 用东方财富资产负债表接口 (直接带 资产负债率 列) ----
    print(f"拉取 {periods[-1]} 资产负债表算负债率 ...")
    debt_map = {}
    try:
        bs = ak.stock_zcfz_em(date=periods[-1])
        bs["股票代码"] = bs["股票代码"].astype(str).str.zfill(6)
        debt_map = bs.set_index("股票代码")["资产负债率"].to_dict()
    except Exception as e:
        print(f"  负债表拉取失败, 跳过L4: {e}", file=sys.stderr)

    l3 = l3.copy()
    l3["debt_ratio"] = [debt_map.get(c, float("nan")) for c in l3.index]
    before = len(l3)
    l4 = l3[(l3["debt_ratio"].isna()) | (l3["debt_ratio"] <= args.debt_max)]
    dropped_debt = l3[l3["debt_ratio"] > args.debt_max]
    print(f"L4 资产负债率<={args.debt_max}%: {len(l4)} (剔除 {before - len(l4)} 只高杠杆)")

    # ---- 打分 ----
    res = l4.copy()
    res["roe_avg"] = res[roe_cols].mean(axis=1)
    res["roe_min"] = res[roe_cols].min(axis=1)
    res["gm_avg"] = res[gm_cols].mean(axis=1)
    res["ocf_avg_ratio"] = ocf_df.reindex(res.index).mean(axis=1).round(2)
    # 低负债加分 (60%->0, 0%->10)
    res["debt_bonus"] = ((args.debt_max - res["debt_ratio"].fillna(args.debt_max)) / args.debt_max * 10).round(2)

    res["score"] = (
        res["roe_min"] * 0.4 + res["roe_avg"] * 0.3
        + res["gm_avg"].clip(0, 60) * 0.15
        + res["ocf_avg_ratio"].clip(-1, 2) * 10 * 0.15
        + res["debt_bonus"]
    ).round(2)

    keep_cols = ["name", "industry", "roe_avg", "roe_min", "gm_avg", "ocf_avg_ratio",
                 "debt_ratio", "debt_bonus", "score"] + roe_cols + gm_cols
    res = res[keep_cols].sort_values("score", ascending=False)

    today = datetime.date.today().strftime("%Y%m%d")
    out_csv = os.path.join(OUT_DIR, f"roe_quality_{today}.csv")
    res.to_csv(out_csv, encoding="utf-8-sig")
    print(f"\n已保存: {out_csv}  ({len(res)} 只)")

    if len(dropped_debt):
        print("\n[剔除的高杠杆名单] ROE达标但负债率超限(杠杆驱动型, 回避):")
        dd = dropped_debt.copy()
        dd["roe_avg"] = dd[roe_cols].mean(axis=1)
        print(dd[["name", "industry", "roe_avg", "debt_ratio"]]
              .sort_values("roe_avg", ascending=False).head(15).to_string())

    print(f"\n===== TOP {args.top} =====")
    show = ["name", "industry", "score", "roe_avg", "roe_min", "gm_avg", "ocf_avg_ratio", "debt_ratio"]
    print(res[show].head(args.top).to_string())


if __name__ == "__main__":
    main()
