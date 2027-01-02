# 改进记录

每条：日期、做了什么、证据、上没上线。

## 2027-01-01 (pm)
- papers: dip_lever (lever up after a drawdown, 8 variants), 0 pass; total 474.

## 2027-01-01
- papers: sector_reversal (weekly short-term reversal across sectors, 8 variants), 0 pass; total 466.

## 2026-12-31 (pm)
- papers: max_sector (MAX effect sectors, 8 variants), 0 pass (best P 0.94); total 458. Stop adding low-risk sector variants.

## 2026-12-31
- papers: skew_sector (low realized skewness sectors, 8 variants), 0 pass, all 8 beat SPY Sharpe in train (best P 0.90); total 450.

## 2026-12-30 (pm)
- papers: high52_sector (52-week-high sector momentum, 8 variants), 0 pass; total 442.

## 2026-12-30
- papers: fip_sector (frog-in-the-pan sector momentum, 8 variants), 0 pass; total 434.

## 2026-12-29 (pm)
- papers: conservative_sector (low vol + momentum sector ranks, 8 variants), 0 pass; total 426.

## 2026-12-29

- 看板的 SPY 对照改用 data/etf_prices.csv.gz 里今天的复权价，不再用各账户 hist 里记账当天的 SPY（除息会改复权历史，老账户算出 2026 年 +8.6%，新账户 +9.0%）。现在所有账户都是 +9.0%。只改展示，不改策略和账本。
- 新加两个影子账户（期权线程交来，registry 里 vrp(t=SPY,L=3,rv_n=10,iv_n=10) 没过门槛，不算进上真钱的候选，go_live.backtest_ok 不含它们）：
  - `vix_switch`：每天收盘 ^VIX 10 日均值 > SPY 10 日实现波动（日对数收益 std × √252 × 100）就下一个开盘满仓 UPRO，否则 BIL。$5,000，12-30 起实跑，01-02 起重放。
  - `vix_switch_late`：同一规则，信号晚一天，用来量期权线程回测里“晚一天夏普从 0.88 掉到 0.72”的差距。
  - 每笔成交的备注写信号是哪天收盘、VIX10 和 RV10，成交价是下一开盘 +5bp 滑点 +1bp 佣金；账户里 `signal` 字段存最新信号。回撤上限 0.70。

## 2026-12-29 (am)
- papers: minvar_sector (long-only min-variance sectors levered to target vol, 8 variants), 0 pass; total 418.

## 2026-12-28 (pm)
- papers: bab_sector (Frazzini-Pedersen BAB on sectors, 8 variants), 0 pass; worse than lowvol_sector; total 410. Dispatched papers.yml (not run by 20:41 UTC).

## 2026-12-28 (pm)
- 新观察账户 lowvol（$5,000，12-29 起实跑）：论文线程交来的 lowvol_sector(top=3, L=1.5, n=252)，每月最后一个交易日选 9 个行业 ETF 里 252 日波动最低的 3 个，等权 1.5 倍。验证期跑输 SPY，按 PRD 不上线，只当 probation 观察：不从其他账户挪钱，不在 backtest_ok 里，所以不会成为上真钱的候选。books.py 加了 `borrow`（允许借到 0.5 倍净值，借款按 BIL+0.5%/年计息）；selfcheck 允许 lowvol 毛敞口 1.6 倍；回撤上限 45%。本地回放 01-02→12-14：+4.3%。
- 核对 ^VIX 休市日问题：data.load_panel 早已去掉没有 SPY 收盘价的日子（books、selfcheck 都走它），账户不受影响。

## 2026-12-28 (am)
- papers: lowvol_sector (levered low-vol sector rotation, 8 variants): 2 pass training gates (top3, n252, L1.5/2.0; train Sharpe 0.94, P 0.958/0.955), status probation (validation Sharpe 0.64/0.58 < SPY 1.10). Handed to the trading thread as a paper-only candidate.
- fix: Mkt drops days with no SPY close (^VIX holiday quotes made 2026 holiday rows; rolling-vol strategies went to cash for 2026). Train unchanged; all families rerun.

## 2026-12-27 (pm)
- papers: ulcer (Ulcer-index leverage sizing, 8 variants), 0 pass; total 394.

## 2026-12-27 (am)
- papers: vol_of_vol (VIX-change std gate, 8 variants), 0 pass, train Sharpe ≤ 0.52; total 386.

## 2026-12-26 (pm)
- papers: sector_season (Heston-Sadka seasonality on sectors, 6 variants), 0 pass, train Sharpe ≤ 0.50; total 378.

## 2026-12-26 (am)
- papers: kelly family (trailing mean/variance leverage, 8 variants), 0 pass, drawdowns −56% to −73%; total 372.

## 2026-12-25 (pm)
- papers: dispersion family (sector return dispersion gate, 8 variants), 0 pass; 21d SPY 3x train Sharpe 0.91 P 0.72, 63d poor; total 364.

## 2026-12-25
- papers: rp_tsmom (risk parity + absolute momentum, 8 variants), 0 pass, 8/8 beat SPY train Sharpe, best P 0.69; total 356.

## 2026-12-24 (pm)
- papers: risk_parity4 (adds DBC commodities, 8 variants), 0 pass; worse than 3-asset version; total 348.

## 2026-12-24 (am)
- papers: risk_parity family (inverse-vol SPY|QQQ/TLT/GLD levered to target vol, 8 variants), 0 pass but 8/8 beat SPY train Sharpe; best P 0.78; total 340.

## 2026-12-23 (pm)
- papers: bond_vol family (TLT realized-vol gate as MOVE proxy, 8 variants), 0 pass; total 332.

## 2026-12-23 (am)
- papers: pre_holiday family (Ariel 1990, 8 variants), 0 pass; ~3.7bp extra per pre-holiday day, eaten by switching costs; total 324.

## 2026-12-23

- daily.yml 加 22:07 UTC 备用定时：12-22、12-23 的 21:30 和 23:45 定时都没在收盘任务前跑，靠收盘任务手动触发。重复运行是安全的（只补新日子）。自检在新 TQQQ 规则下 0 个问题（21 天 −2.7%、63 天 −1.2%）。

## 2026-12-22

- 自检的 TQQQ 跟踪检查误报：12-22 报“合成 3 倍 QQQ 比真实 TQQQ 高 2.7%（21 天）”。逐日看，差距几乎全来自 11-20 / 11-23 一对收盘时点错位（+1.1% 后 −1.8%），21 天窗口正好只包含后一天。2010 年以来 21 天对数差在 ±2% 内的窗口占 99.8%；过去 63 天 −0.7%、252 天 −0.9%，和回测校准一致。改成对数差，63 天超过 ±2% 或 21 天超过 ±4% 才报警（quantlab/selfcheck.py）。不影响任何账户和策略。

## 2026-12-22 (pm)
- papers: macro_vote family (4 macro gates, 8 variants), 0 pass; best QQQ 2x prop train Sharpe 0.80, P 0.64; total 316.

## 2026-12-22 (am)
- papers: lead_ratio family (KRE/IWM/EEM vs SPY gate, 12 variants), 0 pass; best EEM-gated QQQ 2x train Sharpe 0.90, P 0.74; total 308.

## 2026-12-21 (pm)
- papers: dollar_gate + metal_gold families (16 variants), 0 pass; total 296.

## 2026-12-21
- events.yml 加 `workflow_run`：每次 daily-paper-trading 成功跑完，马上接着跑事件账户。原因：GitHub 定时经常晚几个小时，12-17、12-18、12-21 事件账户都比每日运行晚一天，自检报“events: marked to …”，收盘任务只能手动补。原来的定时保留，重复跑时事件账户按日期幂等。

## 2026-12-15
- 三个规则账户（交易计划、小资金、趋势）从 01-02 回放，12-15 起每天实跑。上线。
- 每日因子生成器 `quantlab/gen.py`：每天测 40 个机器生成的因子，门槛 |t| ≥ 3。第一批 40 个全部没通过（最高 t = 2.61，g.std.vol.126）。上线。
- 交易计划账户加回撤保护：回撤超过 10% 停止开新仓，回到 5% 以内再开。回放期最大回撤 6.1%，没有触发，回放结果不变。上线。
- 因子复盘（reports/FACTOR_RESEARCH.md 最后一节）：换手门槛改为“扣 10bp 成本后多空夏普 ≥ 0.5 才放行高换手”。重跑 miner：高换手因子扣费后夏普只有 0.15–0.25，仍然不过；因子库不变。上线（规则更准确，结果不变）。
- 激进 3 倍回测（backtest/leverage/REPORT.md）：2008–2026 合成，选中“QQQ 在 200 日线上方持有 TQQQ，否则 BIL”（年化 +27%（按真实 TQQQ 校准后），最大回撤 −58%）。新账户 aggr（$5,000）和对照 aggr_vt（控波动，$5,000），等 TQQQ 数据下载后从 01-02 回放，12-16 起实跑。上线。
- 修 bug：新加的杠杆 ETF（TQQQ、SOXL 等）一开始被当成股票，进了 12-15 的因子选股名单（targets_2026-12-15.json）。今天不是调仓日，没有下单。已加进 ETF 名单。每日运行另存一份小的 ETF 价格快照 data/etf_prices.csv.gz，方便离线核对。
- 基本面（BACKLOG #1，代码完成，数据没下载到）：`data/download_fundamentals.py` 从 SEC EDGAR companyfacts 取净利润、营收、成本、毛利、经营现金流、总资产、股东权益、股数，每个数字只保留第一次申报的日期（按申报日的下一个交易日才可用，不偷看未来）；股数按 Yahoo 拆股记录换成今天的单位再乘复权价得到市值。`quantlab/fundamentals.py` 8 个因子（盈利收益率、账面市值比、现金流收益率、毛利/资产、ROA、应计、资产增长、申报后漂移）加行业中性版本，有数据时自动进 miner 的候选（`zoo()`）；`python -m quantlab.fundamentals` 出门槛报告 reports/FUNDAMENTALS.md。用合成数据测过时间对齐和拆股换算。GitHub Actions 上 SEC 对我们的 User-Agent 回 403，需要一个真实联系人（仓库 secret `SEC_USER_AGENT`），等 Elsie 给。没上线（没有数据，没有训练期和验证期数字）。
- 基本面数据下载成功（503 只股票，29.8 万条，拆股 1,504 条）。16 个候选（8 个加行业中性）在 2010–2022 训练期全部没过门槛（reports/FUNDAMENTALS.md）。最接近的：应计 IC 0.013、t 1.56（IC 差一点），账面市值比 IC 0.020、t 1.29，毛利/资产 IC 0.016、t 1.39。价值类的方向是反的（训练期便宜股跑输，成长股赢），验证期也一样弱。因子库不变，没上线。

## 2026-12-16 事件驱动研究（线程“发现新闻驱动的交易机会”）
- 2026-12-18 激进账户防来回切换（2026 年亏损主要来自 03 月和 11 月的来回切换）：测带宽 1/2/3/5% 和连续 2/3/5 天确认。前半段（2008-07..2017）夏普现行 0.92 最高（1% 带宽 0.87、3 天确认 0.76），不换。1% 带宽在 2026 年 +10% vs 现行约 0%，但按规则不能事后挑（backtest/leverage/BAND.md）。另：TQQQ 今年 +3.5%，QQQ +10.9%，3 倍在震荡市里的损耗本身就大。
- 2026-12-18 按年滚动重选因子（BACKLOG #10 完成）：生成器测过的全部规格，每年按之前窗口取 |t| 最高的 10 个，看下一年 IC。2023–26 平均：固定 2010–22 0.0077、扩张 0.0078、滚动 8 年 −0.0004、滚动 5 年 −0.0127。滚动更差，不改（backtest/rolling/REPORT.md）。
- 2026-12-18 因子搜索空间第二次扩大（BACKLOG #4）：`gen.py` 加字段 sret（收益减所在行业当天平均）和 vxr（收益 × 异常成交量），136 个新规格，空间 1,224 → 1,360，未测 1,000；三块各自打乱后轮流排。抽查 4 个能正常算出。
- 2026-12-18 下载：整批失败的代码（12-18 是 TLT）单独取全部历史再试一次（`retry_failed`），见 docs/BUGS.md。Actions 缓存只补新日子的想法不做：复权价每次分红都会改历史，拼接会出错。
- 2026-12-18 基本面按 8-K 财报发布日（BACKLOG #2）：`fundamentals._to_8k` 把 TTM 数字的可用日从 10-Q/10-K 申报日提前到 8-K 2.02（71% 的记录，中位数早 9 天）。新因子 f_ttm_ey_8k（训练 t 1.16，验证 IC −0.017）、f_ttm_cfp_8k（0.69）、f_ni_growth_8k（0.43）、f_earn_drift_8k（0.38）和行业中性版都没过门槛，不上线（reports/FUNDAMENTALS_8K.md）。
- 2026-12-18 因子搜索空间扩大（BACKLOG #4）：`quantlab/gen.py` 加字段 xret（当天收益减全市场平均）、vret（收益除以过去 63 天波动率）和算子 tsrank（在自己历史里的分位）。新 248 个规格，空间 976 → 1,224，未测 616 → 864；新规格单独打乱后和原队列交替，原来的顺序不变，名字照样能重建。抽查 4 个能正常算出（训练 IC t 在 −1.6 到 0.4 之间），从明天的每日 40 个开始测。
- 2026-12-18 选因子的 IC 历史长度（BACKLOG #10 的一半）：screener 加 `ic_lookback_years`。全部历史 训练夏普 0.78 / 验证 1.06；3 年 0.79 / 1.12；5 年 0.83 / 1.03；8 年 0.81 / 1.00。训练期最优是 5 年但验证变差，不上线，保持全部历史（backtest/rolling/REPORT.md）。

- 新增 `quantlab/events.py`（事件研究）、`quantlab/event_book.py`（每日扫描 + $5,000 事件模拟账户）、`data/download_events.py`（SEC 8-K 2.02 财报日 34,030 条、FOMC 149 次、CPI 238 次、日元/美债/原油/英伟达/中概等 11 个跨资产价格）、`.github/workflows/events.yml`（工作日 22:15 UTC 扫描和记账，周日重跑研究）。
- 420 条规则 × 持有 1/5/10/20 天，训练 2010–2022 定生死，验证 2023–2026。扣 10bp 成本、大盘规则扣掉同期平均漂移后：0 条通过。
- 训练期最强的是“财报前埋伏”（按上次财报日 +55 个交易日买入，持有 20 天）：t=4.5，超额 +34bp/笔，但 2023–2026 变成 −31bp，验证失败，不上线。
- 一开始“利率大跌后买 QQQ”显示通过，后来发现是把 QQQ 自身上涨算成了超额；扣掉漂移后 t=1.5，不通过。
- 事件账户只交易状态为“已验证”的规则，现在 0 条，所以全仓 BIL 等待；每天的事件和后续 1/5/20 天超额记在 `state/events/live_log.csv`，作为实跑样本外追踪。

## 2026-12-18 里程碑核对（线程“整理目标和里程碑并执行”）
- M2 要 01-31 前累计测 1,500 个因子。核对：搜索空间只有 1,360（上限就到不了），每天 40 个、到 01-31 约 27 个交易日（圣诞、元旦、马丁路德金日休市），最多到约 1,440。
- 改：`quantlab/gen.py` 加第三批（MAX/MIN 效应、相对市场和相对行业的波动率和偏度、离 52 周高点的距离 hi52），空间 1,360 → 1,584，原来没测的顺序不变、和新的交替排；每日运行改成每天 50 个（daily.yml、milestones.json，周目标 250）。预计 01-31 前到约 1,700。
- 证据：新加的 44 个基础规格在 2026-12-14 的数据上都能算出来，没有出错，最后一天大部分股票有值。这只是能跑，过不过门槛照旧由每日运行在训练期定。上线。
- 目标和里程碑的汇总写在 `docs/GOALS.md`。

## 2026-12-16 论文策略门槛（ETF、板块、跨资产、杠杆 ETF 择时）
- 新增 `quantlab/strategies.py`：15 族论文策略、108 个参数变体，门槛在 `config/settings.json` 的 `strategy_gates`（训练期年化和夏普都超过 SPY、回撤 ≤ 60%、分块自助法 P(夏普>SPY) 随测试次数上调、同族 ≥ 60% 变体也过 SPY）。结果 `reports/STRATEGIES.md`，登记 `state/strategies/registry.csv`。
- 结果：0 个通过。最接近：VRP 门控 3 倍 SPY（Quantpedia 2025）训练年化 36.9%、夏普 0.98、P=0.92（要 0.94），验证期夏普 0.89 不如 SPY 1.10；三信号合成 2 倍 QQQ 训练 20.4%/0.85/回撤 −34%，验证 35.6%/1.26，P=0.73。
- 现有激进账户规则（QQQ 200 日线 3 倍）在同一门槛下 P=0.35，没过；只是记录，不改实盘账户。
- 新增 `quantlab/papers.py` + `.github/workflows/papers.yml`：每天抓 arXiv q-fin 新论文打分，写 `reports/papers/`，并重跑策略门槛。

## 2026-12-16
- 交易成本敏感性：因子账户成本从 6bp 提到 20bp / 40bp，验证年化 12.6% → 11.4% / 9.9%，夏普 1.06 → 0.98 / 0.86；不改实跑（backtest/costs/REPORT.md）。
- 下载价格：批量下载后最新一天缺的股票逐个用 yf.Ticker.history 重取（最多 600 个，覆盖全部），减少晚上 Yahoo 空值造成的整天等待。逻辑用假数据测过，线上效果看下一次运行的 data/download_log.txt。
- 合成 3 倍 QQQ 对照真实 TQQQ：2010 年起日收益相关 0.998+，合成每年略保守 0.1–1.7 个百分点；自检每天查最近 21 天，差超过 2 个百分点报问题（backtest/leverage/TQQQ_CHECK.md）。
- 事件运行加数据源检查：数据落后时不重写自检和看板（docs/BUGS.md 12-18）。
- 小资金期权按 VIX 下限开仓（18/20/22）都不比现行好；不做期权训练夏普 0.729 vs 0.688、验证 1.159 vs 1.156。没上线，周复盘请 Elsie 决定（backtest/books/OPT_VIX.md）。
- 事件运行之后再跑一次自检和看板数据，去掉每天“事件账户落后一天”的误报（docs/BUGS.md）。
- 控波动 3 倍账户（aggr_vt）也改用 150 日线（12-18 起）：前半段夏普 0.92 vs 0.83，后半段 0.84 vs 0.75，后半段最大回撤 −34% vs −44%。见 backtest/leverage/VARIANTS.md。
- 激进 3 倍账户改用 150 日线（12-18 起，之前的日子不变）。网格 2/3 倍 × QQQ/SPY × 150/200 日线：前半段 2008–17 夏普 0.92（现行 200 日线 0.81），后半段 2018 起 0.84（现行 0.71），年化 +35% vs +26%，最大回撤 −56% vs −57%。125–225 日线敏感性：150–175 是平台。见 backtest/leverage/VARIANTS.md。
- 因子组合 IC 加权 vs 等权：加了 `screener.combine` 选项（默认 ic_t 不变）。训练 2010–22 夏普 0.78 vs 0.74，验证 2023–26 1.06 vs 0.96，保留 IC 加权。见 backtest/combine/REPORT.md。
- 小资金期权“亏一半就停”改成每年重置（backtest/books/OPT_RESET.md）：训练期期权多做 117 笔、多亏 $680，账户夏普 0.688 → 0.628，验证期 1.156 → 1.078。不上线，books.py 加了开关 OPT_RESET_YEARLY，默认关。
- 交易计划做多名单加 MSFT（backtest/books/AI_LONGS.md）：每只单独判断，训练期夏普 −0.16 → 0.15，验证期 1.30 → 1.44，回撤更小，12-17 起实跑生效。NVDA 训练期好但验证期变差（1.03），AMD 训练期没变好，三只都加验证期变差，都不加。TSM 不在数据里。
- 小资金期权参数（backtest/books/OPT_PARAMS.md）：0.15/0.20/0.30 delta × 30/35/45 天，2010–2026。训练期账户夏普 0.673–0.689，实跑的 0.20/35 是 0.688，不换。发现：期权累计亏到预算一半就停的规则让 8 组在早年就永久停了，只有 0.30/45 一直在做（训练 +$295、验证 +$97，但账户夏普更低）。delta 和天数改成 books.py 里的常量 OPT_DELTA、OPT_DTE，值不变。
- 做空反弹加 VIX 过滤（backtest/books/SHORT_VIX.md）：训练期 82 笔每笔 −$146、胜率 22%；只在 VIX≥20/25/30 或 <20/25 时做空，每笔仍是 −$132 到 −$226。没有一个门槛让训练期变正，不上线。这条做空规则在训练期就是亏的，留给周复盘和“砍不砍交易计划账户”一起给 Elsie。
- 趋势账户换规则比较（backtest/trend/）：7 种规则，训练期 2010–2022 按夏普选，10/200 仍然最好（0.71；50/200 0.55，20/100 0.45，双动量 0.60，收盘站上 200 日 0.62）；验证期 10/200 是 1.07。不换。所有规则在训练期年化都低于 SPY 买入持有（8.3% 对 12.1%），它的好处只是回撤小（−18.9% 对 −33.7%）。
- 自检加事件账户（state/events/book.json）：日期顺序、漏跑日、现金加持仓对账、回撤超过 25% 报警。看板修了一个还没触发的问题：事件账户的持仓是列表，原来按字典读，有持仓的那天看板构建会出错；现在也算浮动盈亏。
- 看板账户表加平仓胜率和盈亏比（2026-01-02 起回放加实跑）：激进 3 倍 40%/0.62（5 笔）、波动率目标 44%/1.13（41 笔）、交易计划 14%/2.26（28 笔，合计 −$4,248）、小资金 62%/0.32（24 笔）、趋势 67%/0.45（3 笔）。交易计划胜率太低，周复盘时和“砍不砍”一起给 Elsie 看。
- 每日运行加“数据落后”判断（quantlab/feedguard.py）：备用运行下载到的数据比账户旧时，不再重跑交易、自检和看板；同一天定时重跑不重复挖因子。起因见 BUGS 12-17。
- 所有工作流的提交和推送改用 .github/scripts/commit_push.sh：缺的文件跳过不报错、推送被抢先时重新 rebase 再推、最多试 6 次并逐次等更久。原来 12-14、12-15 的 7 次失败是：有未暂存的改动时 pull --rebase 报错（daily 2 次）、rebase 冲突（research 3 次）、git add 一个还没生成的文件（fundamentals 2 次）；backtest.yml 还没有 autostash。
- 自检：因子账户也查漏跑的日子和日期顺序；账户比数据新时记为“数据源落后”，不算故障。trader.py 重跑旧日子后按日期排序历史（12-15 那行原来排在 12-14 前面，已改正）。
- 2026-12-16（Elsie：按月、按年看哪个策略最赚，分激进和稳健）：新增 `backtest/ranking/ranking.py`，把现有回测曲线（激进 3 倍的 10 种、小资金、趋势、交易计划、SPY、QQQ）从 2010-01 月末到 2026-11 月末，按年化、最大回撤、赚钱月份和年份、跑赢 SPY 的年份、12 个月翻倍的比例排名，加每年和每月收益表。看板最上面是这张表。
- 2026-12-16（20:10，Elsie 让继续）：季度滚动 12 个月（TTM）基本面：上一年报 + 今年累计 − 去年同期累计，按申报日才可用，比只用年报新 3–9 个月。4 个新因子（TTM 盈利收益率、TTM ROA、TTM 现金流收益率、盈利同比增长）加板块中性版，全部没过门槛（最好的 TTM 盈利收益率训练 IC 0.014、t 1.09，方向还是反的：贵的跑赢）。结论：2010–2022 的标普 500 大盘股里，价值和质量信号都弱，这和“价值失落的十年”一致；基本面这条线先停，因子挖掘转向别的数据。
- 2026-12-16（16:15 检查）：基本面组合因子（BACKLOG #2）：质量组合（毛利/资产、ROA、低应计、低资产增长的排名平均，Asness 等 2019）训练 IC 0.012、t 1.24，验证 IC −0.013；便宜加赚钱组合 IC 0.000。都没过门槛，比单个信号还弱，因子库不变。结果在 reports/FUNDAMENTALS.md。
- 2026-12-16（12:15/14:15 检查）：期权成交更接近真实：卖、平 SPY 看跌价差时让出的价差从固定 5 美分改成 5 美分 × max(1, VIX/20)，VIX 40 时 10 美分。小资金账户回测：训练 8.7%/夏普 0.68 → 8.7%/0.69（成交 373 → 356，收不到 0.30 的不开），验证 15.2%/1.16 不变。上线，只影响以后的成交。
- 2026-12-16（10:15 检查）：补跑发现 Yahoo 先给 ETF、后给个股，半天的数据让账户拿空价格对账。下载改成一天要 95% 代码齐了才收；自检把“数据源落后”和账户问题分开。
- 2026-12-16（2 小时检查）：自检发现数据源问题（见 BUGS.md）：Yahoo 空的一天覆盖了 ETF 快照。下载和快照改成不收空值和未收盘的当天；恢复 12-15 收盘；每日运行加两个备用时间。
- 上真钱标准第 4 条（回测验证期跑赢 SPY）按 backtest/REPORT.md 重新核对：趋势 10/200 验证期年化 17.2%，SPY 25.6%（优势是回撤小，不是收益高）；小资金的 SPY 档位验证期夏普只和持有持平、收益更低；因子组合验证期年化 7.8%，SPY 18.1%。所以 `backtest_ok` 只剩激进 3 倍和控波动（两个半段都跑赢 SPY）。昨天把趋势也算进去是我核对不严，已改。交易计划账户还没有完整回测，排进 BACKLOG。
- 查“因子组合只持 SPY 和 BIL”：不是 bug。12-14 第一次建仓时因子库是空的，目标只有 SPY 21% + BIL 79%；12-15 因子入库后目标里有 15 只股票（合计约 8%），按规则每月第一个交易日调仓，2027-01-04 才会买入。
- 三个规则账户用实跑的同一套代码从 2010 年回测（backtest/books/REPORT.md）。交易计划：训练期年化 −0.3%、验证期 +1.9%（SPY +11.9% / +18.1%），1,482 笔成交，规则本身看不出优势。小资金：训练 +8.7%、验证 +15.2%，验证期夏普 1.16 和 SPY 1.15 持平、回撤小 4 个点。趋势：训练 +8.1%、验证 +13.4%，回撤小 7 个点。三个都没在收益上跑赢 SPY，不进上真钱的名单。交易计划账户的规则要重做或砍掉，排进 BACKLOG 第 1 条，周复盘定。
- 修 bug：回撤停手后永远不恢复（见 docs/BUGS.md）。上线（只影响以后）。
- 交易计划账户拆开看（2010–2026 同一套代码）：做多 AI 回踩 训练期 493 笔 +$4,150、验证期 147 笔 +$6,383（AVGO 贡献大部分，META 接近 0，ORCL 训练期亏）；做空反弹 训练期 85 笔 −$7,491、验证期 15 笔 +$757。只看训练期，去掉做空：训练期年化 −0.30% → +0.33%，但验证期 +1.91% → +1.54%、夏普 0.47 → 0.39，变差，按规则不上线，规则不变。
- 交易计划账户的闲置现金按券商现金利息算（BIL 日收益减 0.5%/年）：这是成交模型更真实，不是调参。回测验证期年化 +1.9% → +5.2%（去掉做空的版本上测的），训练期利率低几乎没影响。12-16 起对实跑生效，以前的历史不改。
- 结论：这套交易计划在 2010–2026 没有可见的优势（每笔风险只有 0.5%，大部分时间是现金）。要不要砍掉、把资金给别的规则，留给周复盘和 Elsie 决定。

## 2026-12-16 论文策略第二批
- `quantlab/strategies.py` 加 xasset、corr_stress、vix_spike、halloween 4 族 40 个变体（累计 148）。0 个通过。corr_stress（ETF 相关性加速→空仓）训练期 8/8 变体夏普高于 SPY、验证期也全部跑赢，但自助法 P 只有 0.69–0.76；见 `reports/STRATEGIES.md`。

## 2026-12-16 论文策略第三批
- 加 breadth（板块广度）、beta_rotation（Gayed 2014）2 族 16 个变体（累计 164），0 个通过；beta 轮动训练夏普 0.88 但 P 只有 0.67。
- 2026-12-16 晚：timing_ens 家族（4 信号组合，6 变体，共 170 个）0 过，最近 P 0.83；新增 data/download_research_etfs.py（研究用宽 ETF 池，papers.yml 每天下载）。
- 2026-12-16 晚：宽资产池家族 mtsmom、vaa、daa（20 变体，共 190 个）0 过；Mkt 读取时合并 data/research_etfs.csv.gz。
- 2026-12-16 晚：论文库和策略库 quantlab/library.py（arXiv、OpenAlex、Semantic Scholar、Quantpedia 和 Alpha Architect 的 RSS、GitHub 开源策略仓库），每天随 papers.yml 更新，library/*.jsonl，报告 reports/LIBRARY.md。只存开放许可论文的全文。
- 2026-12-16 晚：rsi2、macd 两个开源库常见规则（12 变体，共 202 个）0 过；论文库排序加封顶和来源加权。
- 2026-12-17：quarter_month（8 变体）0 过；vixm_rsi 已写，等 VIXM 数据；研究池加 VIXM、VIXY；缺数据的家族跳过不报错；论文全文只存分数 ≥15 的。
- 2026-12-17：vixm_rsi（8 变体）0 过，训练夏普低于 SPY。
- 2026-12-17 下午：factor_mom（8 变体）0 过。
- 2026-12-18：sb_corr（8 变体）0 过，训练 P 最高 0.85。
- 2026-12-18 下午：opex（8 变体）0 过。
- 2026-12-19：risk_appetite（8 变体）0 过。
- 2026-12-19 下午：turn_of_year（6 变体）0 过。
- 2026-12-20：industry_lead（8 变体）0 过。
- 2026-12-20 下午：dd_control（8 变体）0 过。
- 2026-12-21：mom_vm（8 变体）0 过。
