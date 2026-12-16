# 改进记录

每条：日期、做了什么、证据、上没上线。

## 2026-12-15
- 三个规则账户（交易计划、小资金、趋势）从 01-02 回放，12-15 起每天实跑。上线。
- 每日因子生成器 `quantlab/gen.py`：每天测 40 个机器生成的因子，门槛 |t| ≥ 3。第一批 40 个全部没通过（最高 t = 2.61，g.std.vol.126）。上线。
- 交易计划账户加回撤保护：回撤超过 10% 停止开新仓，回到 5% 以内再开。回放期最大回撤 6.1%，没有触发，回放结果不变。上线。
- 因子复盘（reports/FACTOR_RESEARCH.md 最后一节）：换手门槛改为“扣 10bp 成本后多空夏普 ≥ 0.5 才放行高换手”。重跑 miner：高换手因子扣费后夏普只有 0.15–0.25，仍然不过；因子库不变。上线（规则更准确，结果不变）。
- 激进 3 倍回测（backtest/leverage/REPORT.md）：2008–2026 合成，选中“QQQ 在 200 日线上方持有 TQQQ，否则 BIL”（年化 +27%（按真实 TQQQ 校准后），最大回撤 −58%）。新账户 aggr（$5,000）和对照 aggr_vt（控波动，$5,000），等 TQQQ 数据下载后从 01-02 回放，12-16 起实跑。上线。
- 修 bug：新加的杠杆 ETF（TQQQ、SOXL 等）一开始被当成股票，进了 12-15 的因子选股名单（targets_2026-12-15.json）。今天不是调仓日，没有下单。已加进 ETF 名单。每日运行另存一份小的 ETF 价格快照 data/etf_prices.csv.gz，方便离线核对。
- 基本面（BACKLOG #1，代码完成，数据没下载到）：`data/download_fundamentals.py` 从 SEC EDGAR companyfacts 取净利润、营收、成本、毛利、经营现金流、总资产、股东权益、股数，每个数字只保留第一次申报的日期（按申报日的下一个交易日才可用，不偷看未来）；股数按 Yahoo 拆股记录换成今天的单位再乘复权价得到市值。`quantlab/fundamentals.py` 8 个因子（盈利收益率、账面市值比、现金流收益率、毛利/资产、ROA、应计、资产增长、申报后漂移）加行业中性版本，有数据时自动进 miner 的候选（`zoo()`）；`python -m quantlab.fundamentals` 出门槛报告 reports/FUNDAMENTALS.md。用合成数据测过时间对齐和拆股换算。GitHub Actions 上 SEC 对我们的 User-Agent 回 403，需要一个真实联系人（仓库 secret `SEC_USER_AGENT`），等 Elsie 给。没上线（没有数据，没有训练期和验证期数字）。
- 基本面数据下载成功（503 只股票，29.8 万条，拆股 1,504 条）。16 个候选（8 个加行业中性）在 2010–2022 训练期全部没过门槛（reports/FUNDAMENTALS.md）。最接近的：应计 IC 0.013、t 1.56（IC 差一点），账面市值比 IC 0.020、t 1.29，毛利/资产 IC 0.016、t 1.39。价值类的方向是反的（训练期便宜股跑输，成长股赢），验证期也一样弱。因子库不变，没上线。

## 2026-12-16 论文策略门槛（ETF、板块、跨资产、杠杆 ETF 择时）
- 新增 `quantlab/strategies.py`：15 族论文策略、108 个参数变体，门槛在 `config/settings.json` 的 `strategy_gates`（训练期年化和夏普都超过 SPY、回撤 ≤ 60%、分块自助法 P(夏普>SPY) 随测试次数上调、同族 ≥ 60% 变体也过 SPY）。结果 `reports/STRATEGIES.md`，登记 `state/strategies/registry.csv`。
- 结果：0 个通过。最接近：VRP 门控 3 倍 SPY（Quantpedia 2025）训练年化 36.9%、夏普 0.98、P=0.92（要 0.94），验证期夏普 0.89 不如 SPY 1.10；三信号合成 2 倍 QQQ 训练 20.4%/0.85/回撤 −34%，验证 35.6%/1.26，P=0.73。
- 现有激进账户规则（QQQ 200 日线 3 倍）在同一门槛下 P=0.35，没过；只是记录，不改实盘账户。
- 新增 `quantlab/papers.py` + `.github/workflows/papers.yml`：每天抓 arXiv q-fin 新论文打分，写 `reports/papers/`，并重跑策略门槛。
