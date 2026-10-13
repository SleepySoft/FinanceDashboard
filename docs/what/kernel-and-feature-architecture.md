# 薄内核与功能模块架构

> 决策日期：2026-10-13

FinanceDashboard 采用“薄内核 + 共享领域模块 + 功能模块/页面入口”的模块化单体。既不建设包含全部业务的统一大内核，也不允许每个功能重复实现文件安全、权限、股票身份和行情访问。

## 三层边界

### 1. 薄内核 `backend/core/`

只容纳稳定、跨模块、没有页面业务语义的能力：

- JSON 安全读取和原子写入；
- 配置与敏感配置加载；
- 当前身份与权限判断；
- 定时任务注册、运行状态和异常隔离；
- 统一错误转换、时间和 ID 等小型基础能力。

内核不得知道回测、持仓、提醒、异动、分析任务等具体业务概念，也不得反向导入业务模块。禁止建立无边界的 `utils.py`、`common.py` 或万能 `services.py`。

### 2. 共享领域模块 `backend/modules/stocks/` 与 `market_data/`

跨页面共享的业务语义不进入技术内核，而进入明确领域：

- `stocks`：股票身份与初始化、`meta.json/state.json`、报告索引与缓存、报告价格快照、笔记和股票基础信息；
- `market_data`：统一行情协议，以及 Sina 实时行情、Tushare 历史行情等适配器。

看板、股票详情、分析、持仓和价格水位通过公开领域服务使用这些能力，不能绕过所有者直接写其数据文件。

### 3. 功能模块 `backend/modules/<feature>/`

回测、分析、异动、指数征兆、持仓、提醒和消息保留独立业务闭环。算法、状态机、记录仓库和路由均留在所属模块目录，不按 controller/service/repository 技术类型散落到全局目录。

前端继续采用 `frontend/src/features/<feature>/`，页面是展示与交互边界；后端则按业务领域划分，不强求与每个页面一一对应。

## 进入内核的判定

一项能力只有满足下列条件之一，且语义稳定时，才考虑进入 `core/`：

- 被三个以上模块实际使用；
- 承担全系统数据安全、权限或运行不变量；
- 不随单个页面需求频繁变化；
- 可以在不知道具体业务名称的情况下成立。

FIFO/LIFO、因子回测、异常检测、提醒状态机、价格水位规则、报告有效期等都不属于内核。

## 依赖和数据所有权规则

1. `core` 不导入业务模块；业务模块可以依赖 `core`。
2. 模块之间通过公开服务或端口交互，不导入对方的私有函数。
3. 每种数据文件只有一个写入所有者。
4. FastAPI 路由只负责协议转换，不承担核心业务编排。
5. 动态加载、兼容 API 和外部 Agent 入口不能仅凭静态未引用删除。

当前及目标所有权：

| 数据 | 所有者 |
|------|--------|
| `_tasks.json` | `modules/analysis/repository.py` |
| `_backtest_records.json` | `modules/backtest/records.py` |
| `holdings.json` | `modules/holdings/` |
| `reminders.json` | `modules/reminders/` |
| `_messages.json` | `modules/messages/` |
| `meta.json/state.json` | 当前仍由 `main.py` 负责，目标迁入 `modules/stocks/` |

## 后续迁移顺序

1. 建立最小 `core/storage.py`，只统一安全 JSON 和原子写入。
2. 建立 `modules/stocks/`，先承接分析完成流程所需的股票与报告能力。
3. 分析完成模块改为调用 `stocks` 公共服务，移除对 `main.py` 私有函数的装配依赖。
4. 建立统一行情协议，Sina 和 Tushare 保持独立适配器。
5. 整理认证与配置内部职责。
6. 最后迁移看板和股票详情后端代码；迁移前补齐特征测试，前端交互保持不变。

## 相关记录

- 页面归属：[page-module-boundaries.md](page-module-boundaries.md)
- 文件使用情况：[file-usage-inventory.md](file-usage-inventory.md)
- 数据规范：[stock-schema.md](stock-schema.md)
