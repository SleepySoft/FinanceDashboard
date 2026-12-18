# AGENTS.md - FinanceDashboard Development Context

This file captures the living state of the project so any AI (or future-you) can pick up where we left off without asking 20 questions.

## Project Identity

- **Name:** FinanceDashboard
- **Path:** `/root/data/FinanceDashboard/`
- **Purpose:** Personal stock analysis dashboard — track stocks, tag them, mark prices, run fundamental/technical analysis
- **Owner:** Sleepy (sleepysoft@gmail.com)
- **Runtime User:** root (uid=0) on VM-47-161-ubuntu (Tencent Cloud)

## Architecture

```
Internet: https://www.sleepysoft.dev/dashboard/
  │
  ▼
公网入口 Nginx（经 Tailscale 反代）
  │
  ▼
应用主机 100.105.210.96:80（Nginx）
  ├── /api/* → 127.0.0.1:8010（systemd + Uvicorn + FastAPI）
  └── /*     → /var/www/financedashboard（Vue3 静态文件）
                │
                ▼
          /root/data/FinanceDashboard/data/
```

| Layer | Tech | Port | Notes |
|-------|------|------|-------|
| Public Gateway | Nginx on remote Tailscale host | 443 | 发布 `/dashboard/`，API 仍使用 `/api/*` |
| App Gateway | Nginx | 80 | 静态文件 + `/api/` 反代 |
| App Server | systemd + Uvicorn + FastAPI | 127.0.0.1:8010 | 单元 `financedashboard.service`，禁止生产使用 `--reload` |
| Data | JSON + Markdown | — | One dir per stock, `_dashboard.json` for prices |
| Auth | backend/auth.py（stdlib，无新依赖） | — | PBKDF2 密码哈希 + 文件会话 + 权限配置 |
| Gateway | OpenClaw | 18789 | localhost only, not exposed |
| Industry Graph | Arachne submodule + FastAPI/React/Neo4j/PostgreSQL | 16060/3000/7687/5433 | 独立服务，经 `/arachne/` 嵌入 |

## Data Layout

```
data/
├── _dashboard.json          # Price snapshot (updated by backend via Sina API) + stock_order
├── _tasks.json              # Pending analysis task queue
├── _users.json              # 用户账号（PBKDF2 密码哈希；首次运行自动创建 admin）
├── _sessions.json           # 登录会话（token → username/expires_at）
├── _config.json             # 普通配置（权限 / 分类标签 / 定时任务间隔等，可入库）
├── _secrets.json            # 敏感配置（api_key / tushare_token，git 忽略）
├── _providers.json          # 交易数据网站跳转配置（网站 + URL 模板 + 默认网站）
├── _template/
│   └── meta.json            # Template for new stock entries
└── {CODE}/                  # One dir per stock (e.g. 002430.SZ/)
    ├── meta.json            # Tags, marks, cache timestamps, report list
    ├── notes.md             # User notes (markdown, ## timestamp format)
    ├── holdings.json        # Trade history + T-trade analysis + position summary
    ├── ladder.json          # 价格阶梯：买入/卖出计划价位（source: manual/strategy/agent）
    ├── reminders.json       # 个股提醒：手工 active + Agent proposed，供全局时间轴聚合
    ├── views.json           # 最后浏览时间：{"views": {username: iso_time}}
    └── reports/
        ├── fundamental_YYYYMMDD.md   # Fundamental analysis ONLY
        └── technical_YYYYMMDD.md     # Technical analysis ONLY
```

**IMPORTANT:** Never combine fundamental and technical into one file. When doing `full` analysis, generate two separate files and call complete API with `reports: [{path, type}, {path, type}]`.

## Key Design Decisions

1. **No Authentication** — All API endpoints are public. User explicitly requested this.
   **已变更（2026-08-11）**：接入登录与权限控制，默认未登录完全锁定。
2. **Two-speed Data** — Real-time prices via Sina API (backend direct); deep analysis via kimi_finance/Tushare (agent tool calls).
3. **Separate Caches** — Fundamental (30 days) and Technical (7 days) have independent expiry.
4. **Agent-triggered Analysis** — User asks agent directly → agent submits request → pool → agent claims → runs analysis → writes report. No automatic polling.
5. **File-based Storage** — No database. Everything is JSON or Markdown files.
6. **Unread Tag** — Agent `complete` 后 `tags.unread=true`，看板显示红色「未读」徽章；用户打开个股面板/详情页时前端自动 PATCH 清除。
7. **后台定时任务（2026-08-16 新增）** — 后端内置 asyncio 调度器：价格刷新（默认每 5 分钟）与异动扫描（默认关闭），
   刷新间隔及异动开关在「设置 → 自动更新」页配置，存于 `data/_config.json`，修改后下个周期生效，无需重启。
8. **数据文件防护（2026-08-19 新增）** — 原则：任何单个数据文件损坏都不能让接口 500。
   - 读取统一走 `main.py:_safe_json_load()`（解析失败/类型不符 → 返回默认值并打 `[data-guard]` 日志）；
   - 写入统一走 `_atomic_json_dump()`（临时文件 + `os.replace`，杜绝写盘半截留下坏 JSON；`auth.py:_save_json` 同样原子写）；
   - `/api/dashboard`、`/api/stocks`、`/api/holdings` 逐个股票隔离：单股数据异常只跳过该股票；
   - `_scan_reports` 对文件名日期段做校验，非法日期 `created_at` 置空，`id` 直接用文件名主干；
  - 注册子系统同样隔离坏文件：异动与交易网站配置使用安全读取和原子写，回测策略元数据/记录使用项目相对路径、类型校验和原子写；
   - FastAPI 全局 `exception_handler` 把未处理异常转为结构化 500 JSON 并打印堆栈；
  - 前端主页和持仓页加载失败显示错误横幅 + 重试按钮；股票面板对笔记、持仓、供应商等附属接口逐项降级，不再因单项失败白屏；
  - 回归测试脚本：`scripts/fault_injection_test.ps1`（仓库相对路径，注入坏 JSON、错误字段类型、非 UTF-8 notes 和异常报告名，验证接口仍 200 并自动恢复数据）；`frontend/tests/smoke.mjs` 同时模拟附属接口返回损坏 JSON。
  - 价格标记规范化（2026-09-17）：`_load_meta` 经 `_normalize_price_marks()` 兼容历史脏数据——缺 `id` 时按内容哈希生成确定性 id、`note` 字段映射为 `label`、`price` 转 float、无法修复的条目丢弃；`DELETE price-marks/{id}` 找不到标记返回 404 而非 KeyError 500；`PriceMarkReq.type` 放宽支持 `support`/`resistance`/`custom`。
9. **记录价格快照（2026-09-03 新增）** — 新增笔记和 Agent 完成分析时，从 `_dashboard.json` 读取可用价格并写入股票 `state.json.record_prices`；时间线按固定列显示，旧记录或取价失败显示 `--`。报告键为文件名主干，笔记键为 `##` 时间戳。
10. **计划水位的兼容存储（2026-09-10 新增，2026-10-05 纳入统一模型；`backend/ladder.py`）** — 每股票 `ladder.json` 存 `family=plan` 水位，三种来源按 `source` 分区替换互不覆盖：`manual`（面板手动增删改）、`strategy`（内置策略计算，首期 grid 网格，注册表 `STRATEGIES` 可扩展）、`agent`（AI 经 `/api/agent/stocks/{code}/ladder` 整体替换明确带买卖方向的交易计划）。距离状态基于 `_dashboard.json` 当前价：买入档 current≤price、卖出档 current≥price 为 `triggered`，距离 ≤ `alert_threshold_pct`（默认 2%）为 `near`；`/api/dashboard` 每股附 `ladder_hint`（最近买/卖档 + 触及计数）。
11. **最后浏览时间（2026-09-11 新增，`backend/views.py`；2026-09-12 改为管理员专属）** — 管理员打开股票面板/详情页时前端调 `POST /api/stocks/{code}/viewed` 记录（按用户存 `views.json`）；`/api/dashboard` 与 `/api/stocks/{code}` 仅对管理员返回 `last_viewed`（展示的是「上次」浏览，本次记录在返回之后）。非管理员不记录、不返回、不显示浏览时间。超过配置 `stale_view_days`（默认 7 天，0=关闭，设置页可改）未浏览时，卡片/面板上的「👁 最后浏览」闪烁提醒；从未浏览不闪烁。
12. **首页卡片顺序与搜索（2026-09-13 新增）** — 分组视图下的股票卡支持管理员 HTML5 拖动排序；拖动仅在当前分组内生效，不跨组。全局顺序保存在 `data/_dashboard.json` 的 `stock_order`，`/api/dashboard` 返回并用于初始排序；`PUT /api/dashboard/order`（仅 admin）保存规范化后的全局顺序。首页工具栏提供名称/代码实时模糊搜索，前端在所有视图的股票列表上过滤。首页工具栏另提供按交易所过滤（全部/沪/深/北，2026-09-17 新增），按代码后缀 `.SH`/`.SZ`/`.BJ` 过滤，选择同步到 URL `?exchange=` 与 `dash:context` 会话记录。
13. **笔记只能用户写（硬性约束）** — `notes.md` 是用户的私人记录区。AI 只负责编写 `reports/` 下的分析报告，**严禁**通过 `POST /api/stocks/{code}/notes` 或直接写文件的方式添加/修改/删除笔记；读取笔记用于了解用户想法是允许的。分析结论一律写进报告文件，不是笔记。
14. **「价格网格」属于计划水位（硬性约束）** — 用户说「设置价格网格」时，使用 `backend/ladder.py` 的 grid 策略生成一组 `family=plan` 水位，不得生成分析水位。底层仍写 `ladder.json` 的 `source=strategy` 分区；统一读取走 `/api/stocks/{code}/price-levels`。
15. **数据文件 Schema 与强制校验（2026-09-17 新增）** — 所有会被载入的 JSON 文件在 `schemas/` 目录有对应的 `{文件名}.schema.json`（顶层 `data/_xxx.json` ↔ `schemas/_xxx.schema.json`；个股 `data/{code}/xxx.json` ↔ `schemas/xxx.schema.json`）。校验脚本 `scripts/validate_data.py`（纯 stdlib，Windows 用根目录 `validate.bat`），发现 JSON 损坏/字段缺失/枚举越界会非零退出。**凡是改了读写数据文件的代码、新增数据文件种类、或手工/批量修改过 data/ 内容，都必须跑一次 `validate.bat`**；新增数据文件种类时必须同步新增对应 schema（顶层文件缺 schema 直接判失败）。schema 变更时同步更新 `docs/what/stock-schema.md`。
16. **统一价格水位领域模型（2026-10-05 修订）** — 用户面对的统一对象是 `PriceLevel`，按 `family × source × state` 管理：
   - `family=analysis`：市场结构判断（支撑、阻力、筹码密集区、合理估值等），底层兼容存于 `state.json.price_marks`；
   - `family=plan`：交易计划（买入、加仓、减仓、止盈、止损、清仓等），底层存于 `ladder.json`，可带 `side/qty`；网格是批量生成 plan 水位的 strategy 来源；
   - `family=fact`：最后买入、最后卖出、持仓成本等，由 `holdings.json` 动态投影，只读且不重复存储；
   - 来源 `manual/agent/strategy/system`；生命周期 `proposed/active/retired/invalidated/expired`。AI 新分析水位默认 `proposed`，用户接受后转 `active`；
   - 类型必须来自 `_config.json.price_level_types` 注册表。自由说明写 `note`，不得用临时 label 创造系统语义；
   - 统一 CRUD 与读取走 `/api/stocks/{code}/price-levels`，服务层按 family 路由到现有存储。旧 price-marks/ladder API 保留兼容；
   - `PriceLevelManager.vue` 统一管理，`PriceAxis.vue` 仅显示当前有效水位。提醒、统计和执行是引用 level id 的后续能力，不定义 PriceLevel 本身。
17. **Arachne 独立服务集成（2026-10-05 新增）** — `services/arachne` 是 `SleepySoft/Arachne` 的 Git submodule，Arachne 保持独立前后端和 Neo4j/PostgreSQL，不导入 FinanceDashboard 进程。FinanceDashboard 后端通过 `ARACHNE_API_URL` 优先按证券代码精确解析公司，代码未登记时按公司标准名称或别名精确兜底，不做模糊猜测；前端股票面板按需加载 `/arachne/embed.html` 的公司产业上下文。Arachne 未运行或公司尚未完成产业暴露建模时仅降级该卡片，不影响股票详情。更新时先在 Arachne 仓库提交并 push，再单独更新父仓库 gitlink；clone/deploy 必须使用 `git submodule update --init --recursive`，因为 Arachne 还包含 ArachneData 嵌套子模块。
18. **Arachne 服务端视图与权限桥（2026-10-05 新增）** — Arachne 的浏览器本地视图保留，并新增 PostgreSQL 服务端视图：所有用户可读取/载入，FinanceDashboard 登录用户可推送、重命名、删除及按 `industrial`/`company` 设置默认视图。生产 Arachne 使用 `AUTH_MODE=header`；Nginx 对 `/arachne/api/v1/` 发起内部子请求 `GET /api/integrations/arachne/auth-scope`，把响应 `X-Arachne-Scope` 注入上游。该端点未登录返回 `read_only`，已登录返回 `read_write`，不暴露会话内容。Arachne 后端端口不得直接公开。
19. **个股提醒与全局时间轴（2026-10-07 新增，`backend/modules/reminders/`）** — 提醒按股票存入 `reminders.json`，核心字段为未来时间 `remind_at` 与事项 `action`。用户在个股面板创建的提醒立即为 `active`；Agent 只能随任务完成请求提交 `proposed` 建议，用户接受后才生效。顶部「提醒」入口显示到期和待确认数量，`/reminders` 提供跨股票时间轴、列表和状态筛选。提醒是站内持久记录，不会自动执行分析或发送站外通知。
20. **页面优先的模块边界（2026-10-13）** — 前端顶层页面统一放在 `frontend/src/features/<feature>/views/`；分析、回测、异动、指数征兆、持仓、提醒、消息的后端服务统一放在 `backend/modules/<module>/`。看板和股票详情是成熟核心页面，内部重构必须最后进行，子功能留在各自模块目录，不按技术层横向拆散。完整映射见 `docs/what/page-module-boundaries.md`。
21. **文件使用台账（2026-10-13）** — 运行时文件、动态加载文件、运维工具、研究材料和兼容保留文件统一记录在 `docs/what/file-usage-inventory.md`。不参与产品运行的研究脚本与产物放 `research/`，诊断脚本放 `scripts/diagnostics/`；后续清理必须先更新台账并核对动态加载和外部入口。
22. **回测与分析完成边界（2026-10-13）** — 回测执行统一由 `backend/modules/backtest/service.py` 编排，`records.py` 独占 `_backtest_records.json`，缓存使用项目相对目录 `data/_backtest_cache/`。分析完成副作用由 `backend/modules/analysis/completion.py` 编排；股票元数据、报告价格快照、Agent 提醒和报告缓存全部成功后，任务才写为 `completed`，失败时保持原状态供重试。
23. **薄内核 + 共享领域 + 功能模块（2026-10-13）** — 系统采用模块化单体：稳定且无业务语义的数据安全、权限、配置和调度能力进入薄 `core`；股票与行情作为跨页面共享领域；回测、分析、异动、持仓等保持模块自治。`core` 不得导入业务模块，每种数据文件只能有一个写入所有者。看板和股票详情最后迁移。完整规则见 `docs/what/kernel-and-feature-architecture.md`。

24. **异动观察（2026-12-17）** — 新版主流程在 `backend/modules/anomaly/{market,events,observation}.py`，分别负责按日行情缓存、统计检测与原子发布。异动扫描优先读取环境变量，仅在 Tushare 返回 40101 时改用本机 `data/_secrets.json` 中不同的 Token 重试，不更改系统环境。日线缓存 `data/_anomaly_cache/YYYYMMDD.csv` 可重建，日频事件 `data/_anomaly_events/YYYY-MM-DD.json` 按版本 2 保存，旧评分 `data/_anomalies.json` 单独读取。使用完整市场截面计算行业指标，价格、成交额和同行超额分开呈现。事件研究只读取此前已完成的新版记录，允许零事件日。详见 `docs/what/stock-schema.md`。
25. **趋势初现（2026-12-18）** — 异动观察新增默认页签；平静基准、前三日延续和强度抑制由 `backend/modules/anomaly/trend.py` 独立计算。快照兼容旧格式，不另起任务、不接入 Clio、不改原单日规则。5/10 日仅对照。

26. **指数信号（2026-12-18）** — 「市场 → 指数信号」以服务端同日行情和覆盖状态为准；首屏显示最新观察、历史研究下沉，六种触发规则不变。不得把旧缓存、补录或未到期窗口当成实时命中。见 docs/what/index-signals.md。

## 登录与权限（2026-08-11 新增）

- 认证实现：`backend/auth.py`（纯 stdlib：hashlib.pbkdf2_hmac + hmac + secrets），无新增依赖。
- 登录会话：`data/_sessions.json` + HttpOnly Cookie `fd_session`（SameSite=Lax，默认 7 天）。
- 用户角色（`_users.json` 的 `role` 字段）：
  - `admin`：全部权限，含用户管理、权限/分类/Tushare/定时任务配置、密钥重新生成；
  - `readonly`：只读账号（分享给朋友用），可浏览全部数据，所有写操作被中间件拦截返回 403
    （`/api/auth/*` 除外：可改自己的密码、登出）；老数据无 `role` 字段一律按 `admin` 兼容；
  - 前端 `useAuth.canWrite` = 仅 admin，只读账号登录后所有写操作按钮自动隐藏；
  - 用户管理接口（仅 admin）：`GET/POST /api/auth/users`、`DELETE /api/auth/users/{name}`、
    `POST /api/auth/users/{name}/password`（重置后吊销该用户全部会话）；不能删除自己或最后一个 admin。
  - 只读写白名单：`/api/pow`、`/api/messages`、`/api/stocks/*/feedback`（只读账号可发消息/投票，
    其余写操作仍 403）。

## 消息箱与股票反馈（POW 防刷屏）

- 协议与复用指南：`docs/what/powbox-design.md`；模块 `backend/powbox/` + `frontend/src/powbox/`（均自包含可拷走）。
- POW 绑定提交内容（消息=正文；反馈=`{code}|{vote}|{comment}`），challenge 自包含签名、10 分钟有效、
  不记历史：反馈 upsert 幂等，消息按「10 分钟内同用户同内容」去重。
- 消息箱 `data/_messages.json`：用户 → 站主单向信箱；admin 看全部/可删，用户只看自己；`/messages` 页。
- 股票反馈 `data/{code}/feedback.json`：每人一票（赞同/反对 + 必填评论，upsert 覆盖，不记历史），
  可撤回自己的；admin 可删任意条目。StockPanel 仅在已有反馈时向 admin 显示
  反馈卡，并隐藏提交表单；普通用户正常显示发送/更新表单。
- `comments_visibility`（默认 `public`）控制反馈可见性：`admin` 时普通用户不显示投票数和评论列表，
  仍可提交并更新/撤回自己的反馈；admin 始终可见。admin 可单条删除或清空当前股票反馈。
- 发消息/提交反馈需完成 POW（`PowPanel` 组件含说明、难度滑块、耗时预估、进度条）。
- `comments_require_login`（默认 `true`）只控制股票反馈：开启时必须登录；关闭时未登录访客
  仍必须完成 POW，身份绑定 HttpOnly Cookie `fd_guest`（10 年），可更新和撤回自己的唯一反馈。
  消息箱始终需要登录。只读账号可发消息和反馈。
- 首次运行：访问 `/api/auth/config` 时自动创建管理员账号。
  - 用户名：环境变量 `FD_ADMIN_USERNAME`（默认 `admin`）
  - 密码：环境变量 `FD_ADMIN_PASSWORD`；未设置则使用默认密码
    取自环境变量 `FD_ADMIN_PASSWORD`；未设置则首次启动随机生成并打印到日志
- 未登录权限配置（`data/_config.json`，可在前端「设置」页修改）：
  - `allow_anonymous_read: false`（默认）= 完全锁定，未登录看不到任何数据
  - `allow_anonymous_read: true` = 未登录只读，可浏览但所有写操作返回 401
- 配置拆分（2026 起）：普通配置存 `data/_config.json`（**已纳入 git**）；敏感项 `api_key` / `tushare_token`
  存 `data/_secrets.json`（git 忽略）。读取时两文件合并（secrets 优先），写盘时自动拆分；
  旧版写在 `_config.json` 里的敏感项首次读取时自动迁移到 `_secrets.json`。
- 其他配置项（「设置」页可修改）：
  - `tushare_token`：Tushare Pro token（优先级：环境变量 `TUSHARE_TOKEN` → `data/_secrets.json` → 项目 `.env`），接口不回显明文
  - `price_refresh_interval_min`：价格自动刷新间隔（分钟，默认 5，0=关闭）
  - `anomaly_scan_interval_min`：兼容旧配置，0 关闭，正值启用交易日北京时间 16:10 后的日频扫描，失败每 30 分钟重试。需先配置 Tushare token。
  - `stale_view_days`：浏览提醒阈值（天，默认 7，0=关闭；超过该天数未打开的股票卡片「👁 最后浏览」闪烁）
  - `status_categories`：股票分类标签（投资状态）有序列表 `[{key, label, desc}]`，「设置」页可改名/新增/删除/拖动排序，
    `desc` 为分类说明（可选，≤200 字），鼠标悬停在卡片徽章/分组标题/下拉选项上时悬浮显示；
    首页分组与状态下拉顺序均按此列表；内置兜底分类 `none`（无分类）不可删除、不出现在下拉中，
    删除有股票的分类时其股票 `status` 自动改写为 `none`，看板仅在有股票时于最后显示「无分类」组
    （status 不在配置列表中的股票也归入此组）。key 规则 `^[a-z0-9_]{1,32}$` 且不能为 `none`。
  - `price_level_types`：价格水位类型注册表 `[{key, label, family, side?}]`，「设置」页可改名/新增/删除/拖动排序；plan 类型必须指定 `side=buy/sell`，系统事实类型不可删除。旧 `price_mark_labels` 仅用于未迁移配置的显示名称兼容。
  - `pow_difficulty`：POW 最低难度（bit，8~64，默认 20），「设置 → 防刷屏验证」可改，立即生效；
  - `pow_max_difficulty`：POW 滑块可选的最高难度（bit，8~64，默认 32），且最低难度不能高于它；
    提交面板的难度滑块默认 0 bit，必须手动拖到最低难度及以上才能发消息/提交反馈
- 写操作定义：所有非 GET/HEAD，以及 `GET /api/prices/refresh`、`GET /api/dashboard/refresh`（会改动数据）。
- Agent 访问：请求头 `X-API-Key`。密钥只落盘在本机：
  - 首次启动未设置 `FD_API_KEY` 时自动生成，写入 `data/_secrets.json`，
    并同步写入项目根目录 `agent_token.txt`（本地 Agent 直接读取该文件）；
  - 前端「设置 → Agent 访问密钥」可重新生成（`POST /api/auth/token/regenerate`，
    旧密钥立即失效，接口不返回明文，避免远程暴露）；
  - 也可在部署时用环境变量 `FD_API_KEY` 固定（优先级最高）。
  带 Key 的请求可访问全部接口（含 `/api/agent/*`，该前缀不参与"未登录只读"）。
- 修改密码：`POST /api/auth/change-password`，修改后会吊销该用户其他会话（当前会话保留）。

## API Endpoints (Human-facing)

| Endpoint | Method | Purpose |
|----------|--------|---------|
| `/api/auth/config` | GET | 公开：权限配置 + Tushare/定时任务配置状态（登录页/前端引导用） |
| `/api/auth/me` | GET | 当前登录状态 |
| `/api/auth/login` | POST | 登录（设置 HttpOnly Cookie） |
| `/api/auth/logout` | POST | 登出 |
| `/api/auth/change-password` | POST | 修改密码（需登录） |
| `/api/auth/users` | GET/POST | 用户管理：列表 / 创建账号（仅 admin，role: admin/readonly） |
| `/api/auth/users/{name}` | DELETE | 删除账号并吊销其会话（仅 admin，不能删自己/最后一个 admin） |
| `/api/auth/users/{name}/password` | POST | 重置指定用户密码并吊销其会话（仅 admin） |
| `/api/auth/config` | PATCH | 修改权限/Tushare token/定时任务间隔（需登录） |
| `/api/dashboard` | GET | All stocks with prices and mark diffs |
| `/api/dashboard/order` | PUT | Save homepage card order (admin only; same-group drag in UI) |
| `/api/prices/refresh` | GET | Fetch live prices from Sina, update `_dashboard.json` |
| `/api/scheduler/status` | GET | 定时任务运行状态（间隔、上次/下次运行、结果/错误） |
| `/api/tushare/test` | POST | 测试 Tushare token 连通性（需登录，不保存） |
| `/api/anomalies/dates` | GET | 新版与旧版记录日期，分别为 current 和 legacy |
| `/api/anomalies/{date}` | GET | 日频事件，latest 包含零事件日，legacy=true 可读旧档案 |
| `/api/anomalies/scan` | POST | 管理员扫描，可传 date 和 background=true |
| `/api/anomalies/scan/status` | GET | 扫描进度、错误与结果摘要 |
| `/api/requests` | GET/POST/DELETE | Request pool (pending analysis tasks) |
| `/api/stocks` | GET | List all analyzed stocks |
| `/api/stocks/{code}` | GET | Stock detail (meta + injected price) |
| `/api/stocks/{code}/tags` | PATCH | Update overall/watchlist/unread tags |
| `/api/stocks/{code}/price-marks` | POST | Add price mark（仅单个关注价位；「价格网格/阶梯」用 ladder 接口，见决策 14） |
| `/api/stocks/{code}/price-levels` | GET/POST | 统一列出全部价格水位 / 新增 analysis 或 plan 水位 |
| `/api/stocks/{code}/price-levels/{id}` | PATCH/DELETE | 修改生命周期、内容或删除可写水位；fact 水位只读 |
| `/api/stocks/{code}/notes` | GET/POST | Notes（POST 仅限用户在前端使用；AI 严禁写笔记，见决策 13） |
| `/api/stocks/{code}/notes/{time}` | DELETE | Delete note(s) by timestamp |
| `/api/stocks/{code}/reports/{id}` | GET | Report content (Markdown) |
| `/api/holdings` | GET | List all holdings summaries |
| `/api/holdings/{code}` | GET | Holdings detail (position + T-trades) |
| `/api/holdings/{code}/trades` | POST | Record a trade (buy/sell) |
| `/api/holdings/{code}/trades/{id}` | DELETE | Remove a trade and rebuild |
| `/api/holdings/{code}/adjust` | POST | Corporate action (split/bonus/dividend) |
| `/api/providers` | GET | 交易数据网站列表（含默认网站） |
| `/api/providers/links/{code}` | GET | 指定股票在各网站的跳转链接 |
| `/api/providers/default` | PATCH | 设置默认跳转网站（写入 `_providers.json`） |
| `/api/pow/challenge` | POST | 签发 POW challenge（需登录；匿名股票反馈开启时游客可用 feedback scope） |
| `/api/pow/config` | GET | POW 当前最低难度与参考计算量（需登录；匿名股票反馈开启时未登录也可读） |
| `/api/messages` | GET/POST | 消息箱：列表（admin 全部/用户看自己）/ 发消息（需 POW） |
| `/api/messages/{id}` | DELETE | 删除消息（仅 admin） |
| `/api/stocks/{code}/feedback` | GET/POST/DELETE | 股票反馈：汇总+评论 / 投票（需 POW；`comments_require_login=false` 时游客可提交/撤回）/ 撤回自己的 |
| `/api/stocks/{code}/feedback/all` | DELETE | 清空当前股票全部反馈（仅 admin） |
| `/api/stocks/{code}/feedback/{name}` | DELETE | 删除指定用户反馈（仅 admin） |
| `/api/stocks/{code}/ladder` | GET/PUT | 价格阶梯：读取（含当前价/距离/状态）/ 设阈值或整体替换 manual 档 |
| `/api/stocks/{code}/ladder/levels` | POST | 加一条 manual 档位 |
| `/api/stocks/{code}/ladder/levels/{id}` | PATCH/DELETE | 改/删 manual 档位 |
| `/api/stocks/{code}/ladder/strategy` | POST/DELETE | 应用策略（如 grid）重算策略档 / 清除策略档 |
| `/api/stocks/{code}/viewed` | POST | 记录管理员最后浏览时间（仅 admin） |
| `/api/stocks/{code}/reminders` | GET/POST | 查看个股提醒 / 手工创建 active 提醒 |
| `/api/stocks/{code}/reminders/{id}` | PATCH/DELETE | 编辑、改期、接受、完成、取消或删除提醒 |
| `/api/reminders` | GET | 全局聚合；`scope=all/due/upcoming/proposed/history` |
| `/api/integrations/arachne/stocks/{code}` | GET | 按证券代码解析 Arachne 公司；可传 `name` 做精确名称兜底，并返回产业链 embed URL |

## API Endpoints (Agent-facing)

> Agent 请求需携带 `X-API-Key: <api_key>`（见「登录与权限」），否则返回 401。

| Endpoint | Method | Purpose |
|----------|--------|---------|
| `/api/agent/tasks` | GET | List pending tasks |
| `/api/agent/tasks/{id}/claim` | POST | Claim a task |
| `/api/agent/tasks/{id}/complete` | POST | Submit completed report and optional proposed reminders |
| `/api/agent/tasks/{id}/fail` | POST | Mark task failed |
| `/api/agent/stocks/{code}/ladder` | GET/PUT/DELETE | 读取 / 整体替换带买卖方向的 agent 计划水位 / 清空 agent 计划水位 |
| `/api/agent/stocks/{code}/price-marks` | PUT | 整体替换 AI 分析水位（source=agent、state=proposed；手工水位不受影响，空数组=清空） |

## External Credentials

- **登录账号**：首次启动自动创建，见上文「登录与权限」。可用 `FD_ADMIN_USERNAME` / `FD_ADMIN_PASSWORD` / `FD_API_KEY` 环境变量初始化。
- **Tushare Token:** 存于 `data/_secrets.json`（git 忽略）；备份见本机 `/root/.secrets/tushare_token.txt`
  - 配置位置：`data/_secrets.json` 的 `tushare_token`（优先级：环境变量 `TUSHARE_TOKEN` → `_secrets.json` → 项目 `.env`）
  - 使用点：异动扫描（`backend/modules/anomaly/market.py` Market）、回测数据源（`backend/subsystems/backtest/backtest/data_provider.py`）
  - Legacy: `/root/.openclaw/workspace/stock-analyst/.env`
- **Sina API:** No auth needed. Used for real-time price snapshots.

## Development Workflow

### Starting Services

#### Linux / macOS
```bash
cd /root/data/FinanceDashboard
sudo ./scripts/install_systemd_service.sh
```
- systemd 单元：`financedashboard.service`，默认监听 `127.0.0.1:8010`
- 生产启动脚本：`backend/start_production.sh`（无 `--reload`，避免文件监控高 CPU）
- 运维：`systemctl restart financedashboard`；日志：`journalctl -u financedashboard -f`
- Nginx 的 `/api/` 上游必须指向 `http://127.0.0.1:8010`
- 前端改动后需要 `npm run build` 重新构建

#### Windows
项目根目录提供一键脚本（自动创建虚拟环境、安装依赖并启动前后端）：
```cmd
start_all.bat      :: 启动后端(8010) + 前端(默认80，可传端口参数)
stop_all.bat       :: 停止前后端（含 --reload 派生的 worker 进程）
restart_all.bat    :: 重启（可传前端端口参数，如 restart_all.bat 5173）
```
> 说明：本机 8000 端口曾被其他项目占用，开发和生产后端统一使用 8010；生产入口 80 端口由 Nginx 监听。
单独启动：
```cmd
cd backend && start.bat
cd frontend && start.bat
```
生产部署：
```cmd
cd frontend && build.bat
cd backend && start_production.bat
```
详见 [docs/how/windows-setup.md](docs/how/windows-setup.md)。

Linux 生产拓扑、发布和故障排查详见 [docs/how/linux-deployment.md](docs/how/linux-deployment.md)。

### Dependency Files
- 后端：`backend/requirements.txt`（FastAPI + Uvicorn + Pydantic）
- 前端：`frontend/package.json`（Vue 3 + Vite + Axios + Vue Router）
- 产业图谱：`services/arachne`（独立仓库子模块；使用自己的 Python/Node 依赖和数据库）

### Arachne 子模块与本地联调

```cmd
git submodule update --init --recursive
cd services\arachne
powershell -ExecutionPolicy Bypass -File scripts\start-all.ps1
```

本地 FinanceDashboard Vite 会把 `/arachne/*` 转发到 Arachne 前端 `localhost:3000`；FinanceDashboard 后端默认访问 `http://127.0.0.1:16060/api/v1`。可用环境变量覆盖：

- `ARACHNE_API_URL`：服务端 API 根地址，默认 `http://127.0.0.1:16060/api/v1`
- `ARACHNE_PUBLIC_BASE`：浏览器访问前缀；本地默认 `/arachne`，当前生产必须设为 `/dashboard/arachne`（公网入口会在转发到应用机时去掉 `/dashboard`）
- `ARACHNE_TIMEOUT_SECONDS`：解析公司的请求超时，默认 3 秒

Arachne 上游更新流程：在独立 `C:\D\code\Arachne` 工作区完成测试、提交并 push；然后在本仓库执行 `git -C services/arachne fetch origin main`、checkout 已 push 的 commit，并把子模块指针作为独立提交保存。禁止直接留下未 push 的 submodule commit。

### Code Quality Gates (frontend/)
```cmd
cd frontend
npm run lint    # ESLint (flat config, no-undef=error)。autoTimer 事故后引入
npm run smoke   # 冒烟测试：自动拉起前后端 → 无头 Chrome 验证股票卡片渲染 + 视图切换 + 无 JS 错误
```
根目录也提供一键脚本：`lint.bat`、`smoke.bat`（注意：必须在 frontend/ 目录或用这两个 bat，项目根目录没有 package.json）
- 冒烟测试脚本：`frontend/tests/smoke.mjs`（playwright-core + 系统 Chrome，无需下载浏览器）
- 修改任何 `.vue`/`.js` 后、提交前，务必跑这两个命令

### Data Validation Gate（项目根目录）
```cmd
validate.bat    # 等价于 backend\venv\Scripts\python.exe scripts\validate_data.py
```
- 用 `schemas/*.schema.json` 校验 `data/` 下所有会被载入的 JSON 文件（顶层 + 个股），失败时非零退出
- **改了任何读写数据文件的代码、新增数据文件种类、或手工/批量改过 `data/` 后、提交前，务必跑一次**

### Mobile State Persistence (2026-08-02)

- 页面上下文同步到 URL query（`?view=` `?group=` `?watchlist=` `?holdings=`），详情页阅读位置同步到 `?open=<timeline key>`，手机切后台被浏览器刷新/分享链接后均可恢复。
- 草稿与 UI 状态存 sessionStorage（key 前缀 `fd:`）：笔记/价格标记草稿、交易录入表单、折叠分组、展开条目、滚动位置、异动观察日期与筛选。
- 统一封装在 `frontend/src/composables/useSession.js`（`usePersistentRef` / `usePersistentSet` / `useScrollRestore` / `readState` / `writeState` / `removeState`）。
- 路由容器按 `$route.path` 加 key，避免切换股票时复用旧组件；`main.js` 在跨页跳转时回顶。

### Adding a New Stock for Analysis
1. User asks the agent directly. The website only displays the resulting reports.
2. Agent calls `POST /api/requests` with code/name/sector/type
3. Agent polls `GET /api/agent/tasks`（带 `X-API-Key`）, claims task
4. Agent runs analysis (kimi_finance/Tushare)
5. Agent writes report to `data/{code}/reports/`
6. Agent calls `POST /api/agent/tasks/{id}/complete`

### Refreshing Prices
- Backend endpoint `GET /api/prices/refresh` fetches from Sina
- Frontend auto-polls Dashboard every 30 seconds
- Manual refresh button also available

## Environment

- **OS:** Ubuntu 22.04, Linux 6.8.0-71-generic
- **Host:** VM-47-161-ubuntu (Tencent Cloud)
- **Public IP:** 82.156.5.238
- **Tailscale IP:** 100.105.210.96
- **Node:** v24.16.0
- **Python:** 3.12 (venv in backend/venv/)
- **RAM:** 7.5GB

## SSH Access

- Root login: **enabled** (user explicitly requested)
- Key auth: available at `~/.ssh/id_rsa.pub`
- Password: 见本机 `/root/.secrets/`（不进版本库）

## Known Issues

- **Tencent Cloud firewall** may block port 80 from public internet. ufw rules are set, but security group needs manual config in Tencent console.
- **Nginx removed**: 2025-07-21 起，前端静态文件由 FastAPI `StaticFiles` 直接 serve，不再使用 Nginx 或 Vite dev server。

## Open TODOs

- [x] **Separate fundamental/technical reports** — Backend API now supports `reports` array in complete endpoint. Agent MUST generate two files for `full` analysis.
- [x] **Holdings & T-trade tracking** — Smart FIFO + intraday LIFO matching, trade entry modal, holdings display on cards
- [x] Tushare token 迁入 `data/_config.json`（`tushare_token`），代码统一从配置读取
- [x] Windows startup scripts (`start_all.bat`, `backend/start.bat`, `frontend/start.bat`) and dependency docs (`docs/how/windows-setup.md`)
- [ ] Frontend Markdown rendering: add marked.js for proper tables/code blocks
- [ ] Add stock code validation/normalization (A-share format auto-correction)
- [x] 价格自动刷新定时任务（后台 asyncio 调度器 + 设置页可配置间隔，2026-08-16）
- [ ] Test end-to-end: web submit request → agent claim → analysis → report display
- [ ] Add search/filter to Dashboard
- [ ] OCR trade entry from screenshots (user uploads screenshot → auto-recognize price/qty)

## How to Update This File

When you make a significant change (architecture, new endpoint, credential rotation, deployment change), update this file. Future agents read this first.
