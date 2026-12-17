# 页面模块边界

## 首页与全站入口

股票看板仍是首页。全站导航由 `frontend/src/App.vue` 的 `navigation` 维护，宽屏横排，窄屏每组一行。新增页面时同步核对路由、所属分组和 `frontend/tests/smoke.mjs` 的导航检查。

| 分组 | 入口 | 使用场景 |
|------|------|----------|
| 日常 | 看板、持仓、待分析、提醒 | 找股票、核对持仓、提交分析和跟踪事项 |
| 市场 | 异动雷达、指数信号、杠杆监测 | 查看市场异动、指数征兆、两融和质押 |
| 研究 | 文章、策略库、回测 | 阅读研究、挑选策略和验证假设 |
| 账户 | 消息、设置、登录或退出 | 按登录状态展示 |

个股详情从看板或持仓进入，产业图谱仍嵌在个股面板。市场情绪以带日期的摘要放在看板，展开偏好保存在本机。行情缓存时间取 `last_update`，仅代表缓存写入时间，各股报价可能更早。看板和持仓共用 `features/holdings/summary.js`，已实现盈亏含清仓，任一在持股票缺报价时暂停展示组合市值及浮动盈亏。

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
| 市场情绪 | `components/SentimentPanel.vue` | `modules/sentiment/` | 首页摘要和可展开图表 |
| 杠杆监测 | `features/leverage/views/Leverage.vue` | `modules/leverage/` | 两融、质押和计算器 |
| 文章 | `features/articles/views/` | `modules/articles/` | 目录与文章阅读共用导航入口 |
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
