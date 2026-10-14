# Research

这里存放不参与 FinanceDashboard 运行的研究材料、实验脚本和可复现产物。

## 目录

- `grid-screening/`：ETF 网格适配度研究；脚本和当前 CSV 结果放在一起。
- `index-cycles/`：A 股主要指数全历史两级周期研究；含可复跑脚本、阶段清单、Markdown/JSON 摘要和回测切片日线。
- `stock-analysis/`：未纳入正式个股 `data/{code}/reports/` 体系的历史专题分析。

## 边界

- `research/` 中的文件不会被 FastAPI、Vue、调度器或数据校验器加载。
- 正式个股分析仍必须写入 `data/{code}/reports/`，基本面和技术面分别存储。
- 可复用的运维诊断工具放 `scripts/diagnostics/`，数据迁移工具放 `scripts/` 或后续的 `scripts/migrations/`。
- 研究脚本生成的文件不得写回应用运行时 `data/`，除非已经定义 schema 和正式读取接口。
