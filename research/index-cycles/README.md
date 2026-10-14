# A 股主要指数两级周期研究

本目录是不参与应用运行的可复现研究档案。六个主要指数共用一条阶段时间轴：L1 是牛熊大阶段，L2 是大阶段内的主要上涨和下跌，用于按阶段切片回测。

## 文件

- `build_index_timeline.py`：从东方财富公开指数日 K 接口重新拉取全历史并生成下列产物。
- `index-timeline.md`：适合阅读的逐年分析、L1 牛熊阶段和 L2 主要涨跌段。
- `index-timeline.json`：与阅读版对应的结构化摘要。
- `l1-segments.csv`：一级牛熊阶段及六个指数在各阶段的收益、最大回撤和年化波动。
- `l2-segments.csv`：二级主要涨跌段及六个指数在各段的同口径指标。
- `daily/{code}.csv`：每个交易日一行的原始行情和辅助字段，包含可用于切片的 `l1_id` / `l2_id`。

L1/L2 是明确使用前后行情的事后研究分段，不是实时确认信号。L1 使用上证收盘价的居中 MA41 平滑、20% 宏观反转并把转折吸附到实际收盘极值；L2 在每个 L1 内识别 15% 主要波段。当前最后一段标记为 `provisional`。

阶段文件中的 `start/end` 是收益计算用的峰谷锚点，相邻阶段共享转折日；`slice_start/slice_end` 是不重叠的实际样本范围。直接按日线的 `l1_id` / `l2_id` 分组时使用后者。

## 重新生成

在项目根目录执行：

```powershell
backend\venv\Scripts\python.exe research\index-cycles\build_index_timeline.py
```

需要固定截止日以便复现时：

```powershell
backend\venv\Scripts\python.exe research\index-cycles\build_index_timeline.py --end 2026-10-13
```

只基于上次完整日线重新计算分段时：

```powershell
backend\venv\Scripts\python.exe research\index-cycles\build_index_timeline.py --end 2026-10-13 --offline
```

脚本只写本目录，不修改 `data/_index_daily_cache.json` 或 `data/_index_signals.json`。
