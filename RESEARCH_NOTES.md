# 因子论文整理（2026-12）

数字均为论文自报，市场/区间不同，不能直接横向比较。“本库实现”指 `quantlab/factors.py` 里的候选名。

## 经典因子论文（教科书级，均可用日线量价复现）

| 论文 | 因子 | 论文报告的超额收益 | 本库实现 |
|---|---|---|---|
| Jegadeesh & Titman (1993, JF) | 3–12 月动量 | 赢家减输家约 1%/月（美股 1965–1989） | mom_12_1, mom_6_1, mom_3_0 |
| Carhart (1997, JF) | UMD 动量因子 | 约 0.8%/月 | mom_12_1 |
| Lehmann (1990, QJE); Jegadeesh (1990, JF) | 短期反转 | 周/月反转显著，换手高 | rev_5d, rev_21d |
| George & Hwang (2004, JF) | 52 周新高 | 约 0.45–0.65%/月，强于传统动量 | high_52w |
| Brock, Lakonishok & LeBaron (1992, JF) | 均线规则 | 买入信号日均收益显著高于卖出信号（道指 1897–1986） | ma_gap_50, ma_gap_200 |
| Han, Zhou & Zhu (2016, JFE) | 多周期均线趋势因子 | 约 1.6%/月，夏普高于动量 | trend_hzz |
| Ang, Hodrick, Xing & Zhang (2006, JF) | 低特质波动 | 高低组差约 -1%/月 | low_ivol_63, lowvol_60 |
| Frazzini & Pedersen (2014, JFE) | BAB 低贝塔 | 美股 BAB 夏普约 0.78 | low_beta_252 |
| Amihud (2002, JFM) | 非流动性溢价 | 非流动性与预期收益正相关 | amihud_21 |
| Bali, Cakici & Whitelaw (2011, JFE) | MAX 彩票效应 | 高低 MAX 组差约 -1%/月 | max_21 |
| Boyer, Mitton & Vorkink (2010, RFS) | 预期偏度 | 高偏度组跑输 | neg_skew_63 |
| Gervais, Kaniel & Mingelgrin (2001, JF) | 异常成交量 | 放量后跑赢 | vol_shock_5_60 |
| Blitz, Huij & Martens (2011, JEF) | 残差动量 | 夏普约为传统动量两倍 | resid_mom |
| Da, Gurun & Warachka (2014, RFS) | 温水煮青蛙 / 信息离散度 | 连续小幅上涨的动量更持久 | frog_in_pan |
| Lou, Polk & Skouras (2019, JFE) | 隔夜 vs 日内 | 隔夜动量、日内反转 | overnight_mom_21, intraday_rev_5 |
| Moskowitz, Ooi & Pedersen (2012, JFE) | 时序动量 | 58 个期货全部正夏普 | 规则回测 ma_cross |
| Hou, Xue & Zhang (2020, RFS) | 复现 452 个异象 | 约 65% 在控制微盘股后不显著 | 门槛设计的依据 |
| McLean & Pontiff (2016, JF) | 发表后衰减 | 发表后收益下降约 58% | 验证期单独打分的依据 |

## 近期 arXiv（2024–2026）

| 论文 | 做法 | 报告结果 | 对本项目的用处 |
|---|---|---|---|
| [AlphaAgent (2502.16789)](https://arxiv.org/abs/2502.16789) | LLM 挖因子 + 原创性(AST 相似度)/复杂度/假设一致性正则 | 2021–2024：CSI500 年化超额 11.0%，IR 1.49；S&P500 年化超额 8.74%，IR 1.05，IC 仅 0.0056 | miner 的“与库相关性”门槛 + screener 语义去重 |
| [R&D-Agent-Quant (2505.15155, NeurIPS 2025)](https://arxiv.org/abs/2505.15155) | 多智能体因子与模型联合优化 | CSI300 2017–2020：ARR 14.2%，IR 1.74（Alpha158 仅 5.7%）；NASDAQ100 2024–25 IR 1.77 | 训练/验证/测试三段式 |
| [QuantaAlpha (2602.07085)](https://arxiv.org/abs/2602.07085) | 轨迹级进化挖因子 | CSI300 IC 0.047，ARR 4.68%；迁移到 S&P500 四年累计超额约 19% | 美股超额远小于 A 股，预期要保守 |
| [Beyond Prompting (2603.14288)](https://arxiv.org/abs/2603.14288) | 自主 agent 闭环挖因子 + LightGBM | 美股多空夏普 3.11，年化 59.5%（未说明是否扣费，存疑） | 只借鉴“样本外只用于最终验证”的流程 |
| [Dynamic Factor Allocation (2410.14841)](https://arxiv.org/abs/2410.14841) | 稀疏跳跃模型判 regime，特征含 RSI/MACD/%K | 2007–2024：多因子 IR 0.40–0.49，夏普 0.57–0.65（市场 0.52） | screener 的 regime 思路 |
| [Industry Trends (2412.14361)](https://arxiv.org/abs/2412.14361) | Donchian/Keltner 行业趋势 | 原文 18.2% 年化、夏普 1.39；作者 2023–24 样本外跑输基准 | 反面教材：样本外会失效 |
| [Increase Alpha (2509.16707)](https://arxiv.org/abs/2509.16707) | 神经网络日频信号 | 夏普 >2.5，回撤约 3%（模型与特征未公开） | 无法复现，仅参考 |

## 结论
- 用免费日线能复现的是量价类因子（动量、反转、低波、均线、RSI/MACD、成交量）。价值、质量、盈利类需要财报数据，免费源质量差，暂不做。
- LLM 挖因子论文的美股超额普遍只有年化 5–9%，IC 在 0.005–0.02；本库门槛定在 |IC|≥0.015、t≥1.5、hit≥52%、换手≤60%。
