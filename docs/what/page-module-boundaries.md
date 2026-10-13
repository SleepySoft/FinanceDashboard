# 页面模块边界

本文件记录页面级重构后的稳定边界。当前阶段只调整代码归属，不改变路由、API、数据格式或交互行为；后续再在各自模块内部整理子功能。

## 总体规则

- 前端页面统一位于 `frontend/src/features/<feature>/views/`，`main.js` 只负责路由装配。
- 后端可独立演进的页面服务位于 `backend/modules/<module>/`，模块通过 `APIRouter` 接入应用。
- 看板与股票详情共享大量股票领域能力，当前仍由 `backend/main.py`、`ladder.py`、`price_levels.py`、`views.py` 等现有服务共同支撑；在行为测试补齐前不做机械细拆。
- 页面内的组件、存储、算法可以继续细分，但应留在所属模块目录内，避免按 controller/service/repository 横向散落到全局目录。
- 对外 URL、API 路径、JSON/Markdown 存储格式和权限规则均属于兼容边界。

## 页面与服务映射

| 页面 | 前端入口 | 后端边界 | 当前策略 |
|------|----------|----------|----------|
| 看板 | `features/dashboard/views/Dashboard.vue` | `main.py` 的 dashboard/price/cache 能力及股票共享服务 | 成熟核心页，整页保留，最后做内部整理 |
| 股票详情 | `features/stock-detail/views/StockDetail.vue` | `main.py` 股票/报告/笔记接口及 `ladder.py`、`price_levels.py`、`views.py` | 成熟核心页，共享 `StockPanel`，不提前拆散 |
| 分析请求 | `features/analysis/views/AnalysisRequests.vue` | `modules/analysis/` | 请求队列、领取、完成、失败及股票侧完成编排形成独立工作流 |
| 回测 | `features/backtest/views/` | `modules/backtest/` | 页面、执行服务、记录仓库、策略注册、数据源和引擎集中在同一模块 |
| 异动 | `features/anomaly/views/AnomalyBoard.vue` | `modules/anomaly/` | 扫描与页面接口集中管理 |
| 指数征兆 | `features/index-signals/views/IndexSignals.vue` | `modules/index_signals/` | 数据源、检测器、缓存、扫描与路由集中管理 |
| 持仓 | `features/holdings/views/Holdings.vue` | `modules/holdings/` | `holdings.json` 读写、成交重建和 API 保持聚合 |
| 提醒 | `features/reminders/views/Reminders.vue` | `modules/reminders/` | 个股提醒与全局聚合属于同一领域模块 |
| 消息 | `features/messages/views/Messages.vue` | `modules/messages/` | 消息存储/API 独立；POW 继续作为共享能力 |
| 登录 | `features/auth/views/Login.vue` | `auth.py` | 认证是跨页面基础设施，暂不按页面重复拆分 |
| 设置 | `features/settings/views/Settings.vue` | `auth.py` 配置接口及各领域注册表 | 先明确页面归属，内部配置职责后续单独整理 |

## 后续内部重构顺序

1. 回测、分析：先补齐关键行为测试，再处理模块内部过长文件和职责交叉。
2. 异动、指数征兆、持仓、提醒、消息：只在出现明确维护问题时做模块内整理。
3. 设置/认证：将配置管理与会话认证的内部职责分开，但保持统一权限入口。
4. 看板、股票详情：最后处理；先建立 API 与关键交互的特征测试，再将子功能移动到各自模块目录，禁止拆成全局碎片。

## 验收门禁

- 修改前端 `.vue`/`.js`：运行 `npm run lint` 和 `npm run smoke`。
- 修改数据读写：运行根目录 `validate.bat`。
- 修改后端模块：运行 `backend/venv/Scripts/python.exe -m unittest discover -s tests -v`（Windows）。
- 每个阶段保持独立提交，便于定位行为回归和单独回退。
