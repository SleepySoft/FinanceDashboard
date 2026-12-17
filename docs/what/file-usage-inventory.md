# 文件使用台账

> 最近审计：2026-10-14
> 目的：记录文件是否参与运行、为何保留，以及下一批清理候选。后续文件整理以本台账为基线，不再仅凭文件名删除。

## 使用分类

| 分类 | 含义 | 处理原则 |
|------|------|----------|
| 运行时 | 被应用入口、路由、组件或调度器直接使用 | 修改必须跑对应测试门禁 |
| 动态/约定 | 通过目录扫描、文件名或运行时路径加载 | 静态搜索无引用也不能直接删除 |
| 运维工具 | 由开发者或部署流程手工执行 | 保留明确入口和文档 |
| 研究材料 | 不参与产品运行，用于实验、分析与留档 | 统一放 `research/` |
| 兼容保留 | 当前 UI 不调用，但历史数据或外部调用仍可能依赖 | 删除前先做调用与数据迁移核对 |
| 待确认 | 未发现调用，但用途或外部依赖尚未排除 | 不删除，进入下一轮审计 |

## 当前运行边界

- 前端入口：`frontend/index.html` → `frontend/src/main.js` → `frontend/src/features/*/views/`。
- 后端入口：`backend/main.py`，页面服务主要由 `backend/modules/*/` 的路由装配。
- 正式数据：`data/`；凡被加载的 JSON 由 `schemas/` 按文件名约定校验。
- 动态代码：`backend/modules/backtest/strategies/` 和运行时创建的 `backend/modules/backtest/custom/`。
- 运维入口：根目录启动/停止脚本、`scripts/install_systemd_service.sh`、`scripts/fault_injection_test.ps1`、`scripts/validate_data.py`。
- 诊断入口：`scripts/diagnostics/`；不参与正常启动。
- 研究入口：`research/`；不参与应用运行和数据校验。

## 2026-12-17 异动观察

- `backend/modules/anomaly/market.py` 调用 Tushare，按日缓存完整截面到 `data/_anomaly_cache/`（CSV，忽略提交）。
- `events.py` 计算事件，`observation.py` 独占 `data/_anomaly_events/*.json` 的发布，`routes.py` 提供查询和后台扫描。
- 旧 `_anomalies.json`、`core.py` 及插件接口为查询历史和显式调用保留。新版页面、手工扫描和自动扫描不依赖评分。
- `frontend/src/features/anomaly/views/AnomalyBoard.vue` 展示记录，`EventEvidence.vue` 展示价格、成交额和统计证据。

## 2026-12-17 分析入口

- 移除前端 `features/analysis/views/AnalysisRequests.vue` 和个股手动触发分析的按钮。旧链接 `#/requests` 返回看板。
- Agent 继续通过后端 `/api/requests` 和 `/api/agent/tasks` 管理任务。报告仍在个股时间线阅读。

## 2026-10-13 已处理

### 删除

- Vue/Vite 模板遗留：`HelloWorld.vue`、`hero.png`、`vite.svg`、`vue.svg`、`public/icons.svg`。
- 未被构建或部署使用的根目录 `index.html`。
- Vue/Vite 默认模板说明 `frontend/README.md`。
- 未使用的前端依赖 `axios`；请求层继续使用原生 `fetch`。

### 移入研究目录

- `backend/grid_screener.py` → `research/grid-screening/grid_screener.py`。
- `data/grid_screener_etfs.csv` → `research/grid-screening/grid_screener_etfs.csv`。
- `data/tech-analysis-summary.md` → `research/stock-analysis/mlcc-technical-analysis-summary.md`。
- `docs/index-timeline.md/json` → `research/index-cycles/`。

网格筛选脚本的输出路径已改为脚本所在目录，不再污染正式 `data/`。

## 2026-10-14 指数研究补全

- `research/index-cycles/build_index_timeline.py`：全历史指数周期生成器，只写研究目录。
- `research/index-cycles/l1-segments.csv`、`l2-segments.csv`：共享时间轴上的牛熊阶段与阶段内主要涨跌，可直接用于回测分组。
- `research/index-cycles/daily/*.csv`：六个主要指数从各自首日起的回测切片日线，带 L1/L2 阶段 ID。
- `research/index-cycles/index-timeline.md/json`：由生成器重建为全历史逐年分析及两级阶段摘要。

### 移入诊断目录

- `scripts/qmt_test_xtdata.py` → `scripts/diagnostics/qmt_test_xtdata.py`。
- `scripts/qmt_test_xttrader.py` → `scripts/diagnostics/qmt_test_xttrader.py`。

## 必须保留的低引用文件

- 各级 `__init__.py`：Python 包边界。
- `schemas/_strategies.schema.json`、`_messages.schema.json`、`feedback.schema.json`：对应数据尚未产生时也必须保留。
- 回测内置策略文件：由注册表动态加载。
- `skill/SKILL.md`：Agent 工作协议，被 README 和文档引用。
- QMT 诊断脚本：只手工执行，但仍由 `docs/why/qmt-integration-notes.md` 维护使用说明。

## 下一轮候选，尚未处理

1. `deploy.sh`：旧 Nginx + nohup 发布流程，当前文档已说明不能覆盖 Arachne；确认生产机无外部调用后再归档。
2. `backend/start_production.bat`：默认端口 80，与统一后端端口 8010 不一致。
3. `scripts/migrate_schema.py`：历史迁移脚本，适合移入 `scripts/migrations/`，但需先确认是否还会重复执行。
4. `frontend/src/api.js` 中未被当前 UI 调用的兼容方法：不能按静态未使用直接删除，应先核对外部 Agent 和历史入口。
5. `backend/main.py` 未使用导入：`StaticFiles`、`subprocess`。
6. `docs/what/backtest-design.md`、`docs/drafts/reminders.md` 等仍包含重构前路径；属于文档校正任务，不代表对应代码文件无用。

## 审计方法

后续检查至少包含：

1. `rg` 搜索导入、路由装配、脚本调用和文档引用。
2. 检查动态目录扫描与按文件名加载，避免误删低引用文件。
3. 对照 `git ls-files` 区分版本文件、运行时文件和忽略文件。
4. 前端清理后运行 `npm run lint`、`npm run build`、`npm run smoke`。
5. 数据文件移动或数据读写变化后运行 `validate.bat --strict`。
