# AI Capex Lab · AI资本开支沙盒

回答一个问题：**美国AI投资的累计资本开支，什么时候能被累计AI收入追上？**

独立服务，可挂在 FinanceDashboard nginx 下（`/aicapex/`）。

## 架构

```
backend/
  main.py     FastAPI: /api/health /api/dataset /api/presets /api/simulate + 静态文件
  engine.py   年度模拟引擎 2023-2035，纯Python，无状态
data/
  dataset.json  人工整理的数据集，每条带来源标注（这是核心资产）
frontend/
  index.html / app.js / style.css / vendor/echarts.min.js   无构建步骤
```

## 运行

```bash
systemctl enable --now ai-capex-lab   # 127.0.0.1:16070
# nginx 挂载（已配置）：
#   location ^~ /aicapex/ { proxy_pass http://127.0.0.1:16070/; }
```

访问 `http://<host>/aicapex/`

## 模型

- 资本开支：2023-2025实际（Big-4合计 $154B/$250B/$413B），2026=指引中值 $732.5B；
  2027增速、峰值年份、峰值后衰减均为滑块。可选纳入Oracle。
- AI占比：默认65%（Alphabet披露60%服务器+40%数据中心；Axis Intelligence估计60-70%）。
- 折旧：直线法，年限3-10年可调。2023+采购的全部AI capex进入折旧墙。
- AI收入：窄口径=OpenAI+Anthropic+others（2026年化~$120B）；
  可选叠加"云厂AI归因收入"（无人披露，滑块估计）。
- 交点=累计收入首次≥累计AI capex的年份。

## 三个预设（values are opinions, sliders are the point）

| | 熊市 | 基准 | 牛市 |
|---|---|---|---|
| 交点 | 2035年内不闭合 | 2032 | 2030 |
| 收入增速 | +10% | +60% | +110% |
| 资本开支 | 2027起-20%/年 | 2028峰值后-8% | 2029才见顶 |

## 设计参照

- 视觉：Financial Times graphics desk（John Burn-Murdoch 风格）——暖纸底、墨、克制的强调色
- 交互：Nicky Case 的 explorable explanations——每个假设都是滑块，出区间不出点估计

## 已知局限 / 下一步

- [ ] 季度粒度（当前年度步长；2026H1实际$301B已有数据可插值）
- [ ] 一块钱桑基图（capex→GPU/土建/电力→算力→token→收入）
- [ ] 四层利润瀑布（英伟达→云厂→模型实验室→应用层）
- [ ] 云AI收入与Anthropic共销重叠的去重处理
- [ ] 大中华区对照组（阿里/字节/腾讯资本开支）
- [ ] "会计旋钮"专题：折旧年限政策变更对利润的瞬时影响（微软4→6年案例）

## 免责声明

所有投影均为情景假设。资本开支为公司整体口径，非纯AI口径。不构成投资建议。
