# WHAT 总结 —— 规范要点速查

> 本文件是 what/ 目录的收口（总-分-总的第二个"总"）。完整内容回到各专题文档。

## 数据规范（写数据前必读）

- **meta.json**（静态）：`code`（必须带交易所后缀）、`name`、`sector`、`type`、`added_at`。
- **state.json**（可变）：`tags`（维度唯一存储地）、`status`、`price_marks`、`notes`、`record_prices`、`holdings`。
  - 维度值只允许 `green / yellow / red / none`；`watchlist`、`unread` 为布尔。
  - 用户面对的价格对象统一为 `PriceLevel`，按 `family=analysis/plan/fact`、`source` 和 `state` 管理；类型必须来自 `_config.json.price_level_types`。
  - `analysis` 兼容存入 `state.json.price_marks`，`plan` 存入 `ladder.json.levels`，`fact` 从 `holdings.json` 投影；统一经 `/api/stocks/{code}/price-levels` 读写。
  - AI 新增分析水位一律为 `proposed`，由用户接受后才成为 `active`；自由说明写 `note`，不创建临时类型或 label。
- **`dimensions` 永不落盘**：API 响应里的 `dimensions` 由 `_normalize_dimensions()` 从 `tags` 计算。
- **提醒按股票存储**：`reminders.json` 保存 `proposed/active/completed/cancelled` 状态；Agent 只提交待确认建议，全局时间轴由 `/api/reminders` 聚合。
- 机器可读版本在 `schemas/`；改完数据跑 `validate.bat`。

## 分析产出规范

- 基本面与技术报告**必须拆成两个文件**：`fundamental_YYYYMMDD.md` / `technical_YYYYMMDD.md`，禁止合并为 full 单文件。
- 报告要有明确观点（看好/观望/回避）和因果链，不做数据罗列（见 [analysis-spec.md](analysis-spec.md)）。

## 子系统一句话

- **总体架构**：采用薄内核 + 共享领域 + 功能模块；技术不变量进 `core`，股票/行情语义进共享领域，页面算法留在各自模块（[kernel-and-feature-architecture.md](kernel-and-feature-architecture.md)）。
- **页面边界**：顶层页面统一归入 `frontend/src/features/<feature>/views/`；独立后端服务归入 `backend/modules/<module>/`，看板和股票详情最后做内部整理（[page-module-boundaries.md](page-module-boundaries.md)）。
- **文件边界**：运行时、动态加载、运维工具、研究材料和兼容文件按 [file-usage-inventory.md](file-usage-inventory.md) 持续登记；低静态引用不等于可删除。
- **指数信号**：先看确认行情与市场状态，再看新观察；回测、当日与补录不混算（[index-signals.md](index-signals.md)）。
- **回测**：vectorbt 内核，策略注册表 + 记录持久化（[backtest-design.md](backtest-design.md)）。
- **powbox**：Hashcash 风格 POW，前后端自包含模块，可直接拷去其他项目（[powbox-design.md](powbox-design.md)）。
- **提醒**：个股面板负责创建与管理，顶部「提醒」进入跨股票时间轴；第一版只做站内持久提醒（[reminders.md](../drafts/reminders.md)）。

## 修改规范时

1. 改专题文档；2. 同步 `schemas/`（如涉及数据文件）；3. 更新本 SUMMARY 与 what/README；
4. 若影响 AI 行为，同步 `skill/SKILL.md` 硬性约束。
