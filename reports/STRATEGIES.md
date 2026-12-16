# 论文策略：ETF、板块、跨资产、杠杆 ETF 择时

更新 2026-12-16。代码 `quantlab/strategies.py`。只做模拟盘。

门槛只看训练期 2010–2022（扣 5bp 单边成本）：年化和夏普都超过 SPY、最大回撤不超过 60%、分块自助法里夏普超过 SPY 的概率 ≥ 0.94（累计测过 164 个变体，测得越多门槛越高）、同一族参数里 ≥ 60% 的变体夏普也超过 SPY。验证期 2023–2026 只定状态：也跑赢 SPY 为 validated，否则 probation。

SPY 训练期：年化 12.1%，夏普 0.74，回撤 -33.7%；验证期：年化 17.1%，夏普 1.10，回撤 -18.8%。

## 通过的

没有。

## 每一族最好的变体（按训练夏普）和没过的原因

| 族 | 来源 | 最好的变体 | 训练年化 | 训练夏普 | 训练回撤 | 验证年化 | 验证夏普 | P | 族内过 SPY 比例 | 结果 |
|---|---|---|---|---|---|---|---|---|---|---|
| autocorr | Hsieh, Chang & Chen 2025, arXiv 2504.20116 | `autocorr(t=QQQ,n=20)` | 17.0% | 0.68 | -41.0% | 61.5% | 1.75 | 0.40 | 0% | 没跑赢 SPY、显著性不够、参数不稳 |
| beta_rotation | Gayed 2014 (Dow Award), utilities beta rotation | `beta_rotation(t=SPY,L=3,lb=20,defensive=IEF)` | 26.1% | 0.88 | -39.4% | 25.3% | 0.95 | 0.67 | 50% | 显著性不够、参数不稳 |
| breadth | Zweig 1986; Alpha Architect 2014, sector breadth | `breadth(t=QQQ,L=2,mode=gate)` | 16.7% | 0.69 | -45.6% | 26.5% | 0.95 | 0.45 | 0% | 没跑赢 SPY、显著性不够、参数不稳 |
| corr_stress | Quantpedia 2026, correlation acceleration of ETFs | `corr_stress(t=QQQ,thr=0.05,L=3)` | 33.8% | 0.85 | -57.3% | 76.1% | 1.50 | 0.69 | 100% | 显著性不够 |
| credit_gate | Credit relief gate (Xiong 2026, arXiv 2607.06117) | `credit_gate(t=QQQ,n=50,trend_n=None)` | 22.6% | 0.69 | -83.2% | 50.6% | 1.18 | 0.41 | 0% | 没跑赢 SPY、回撤太大、显著性不够、参数不稳 |
| dualmom | Antonacci 2014 | `dualmom(lb=252,L=1)` | 11.3% | 0.63 | -28.6% | 9.6% | 0.58 | 0.23 | 0% | 没跑赢 SPY、显著性不够、参数不稳 |
| ensemble | Signal diversification of trend, VRP and vol management | `ensemble(t=QQQ,L=2)` | 20.4% | 0.85 | -33.7% | 35.6% | 1.26 | 0.73 | 75% | 显著性不够 |
| halloween | Bouman & Jacobsen 2002 (AER), Sell in May | `halloween(t=QQQ,L=2,summer=1.0)` | 20.0% | 0.71 | -55.9% | 26.4% | 0.84 | 0.47 | 0% | 没跑赢 SPY、显著性不够、参数不稳 |
| hfea | Bogleheads HFEA 2019 (UPRO/TMF risk parity) | `hfea(eq=0.55,trend_n=None)` | 22.9% | 0.87 | -65.9% | 13.0% | 0.53 | 0.74 | 75% | 回撤太大、显著性不够 |
| overnight | Cliff, Cooper & Gulen 2008; Lou, Polk & Skouras 2019 | `overnight(t=IWM)` | -12.8% | -0.96 | -86.1% | -14.7% | -1.13 | 0.00 | 0% | 没跑赢 SPY、回撤太大、显著性不够、参数不稳 |
| sector_intramonth | Quantpedia 2026, sectoral intramonth momentum cycle | `sector_intramonth(top=3,lb=252)` | 3.0% | 0.31 | -28.1% | -0.6% | -0.02 | 0.03 | 0% | 没跑赢 SPY、显著性不够、参数不稳 |
| sector_mom | Moskowitz & Grinblatt 1999; Faber 2010 | `sector_mom(top=3,lb=126,trend_n=None,L=1)` | 12.9% | 0.78 | -31.4% | 5.0% | 0.41 | 0.60 | 12% | 显著性不够、参数不稳 |
| tom | Lakonishok & Smidt 1988; McConnell & Xu 2008 | `tom(t=QQQ,L=3,before=2,after=4)` | 18.1% | 0.66 | -36.6% | -5.5% | 0.02 | 0.42 | 0% | 没跑赢 SPY、显著性不够、参数不稳 |
| trend | Faber 2007; Gayed & Bilello 2016 (leverage for the long run) | `trend(t=QQQ,L=2,n=150)` | 21.4% | 0.80 | -40.5% | 37.7% | 1.22 | 0.62 | 33% | 显著性不够、参数不稳 |
| tsmom | Moskowitz, Ooi & Pedersen 2012 | `tsmom(lb=252,target=0.1,L=1)` | 4.7% | 0.83 | -13.5% | 6.9% | 1.07 | 0.66 | 50% | 没跑赢 SPY、显著性不够、参数不稳 |
| vix_spike | Connors & Alvarez 2009; Whaley 2000, VIX spike mean reversion | `vix_spike(t=QQQ,k=1.4,hold=5)` | 15.3% | 0.62 | -59.1% | 31.1% | 0.99 | 0.30 | 0% | 没跑赢 SPY、显著性不够、参数不稳 |
| vixband | VIX regime filter (common practitioner rule) | `vixband(t=SPY,vmax=25)` | 19.5% | 0.72 | -41.1% | 28.6% | 0.93 | 0.45 | 0% | 没跑赢 SPY、显著性不够、参数不稳 |
| volmanaged | Moreira & Muir 2017, volatility-managed portfolios | `volmanaged(t=QQQ,target=0.3,trend_n=None)` | 24.9% | 0.85 | -41.3% | 32.1% | 1.01 | 0.75 | 25% | 显著性不够、参数不稳 |
| vrp | Quantpedia 2025, leveraged ETFs in low-volatility environments | `vrp(t=SPY,L=3,rv_n=10,iv_n=10,trend_n=None)` | 36.9% | 0.98 | -43.9% | 30.0% | 0.89 | 0.92 | 67% | 显著性不够 |
| vrp_vm | VRP gate + Moreira & Muir 2017 | `vrp_vm(t=QQQ,target=0.45,rv_n=20,iv_n=10)` | 25.8% | 0.85 | -43.3% | 25.0% | 0.89 | 0.68 | 25% | 显著性不够、参数不稳 |
| xasset | Pitkajarvi, Suominen & Vaittinen 2020 (JFE), cross-asset TSMOM | `xasset(t=QQQ,bond=TLT,lb=252,L=1)` | 12.3% | 0.80 | -28.6% | 7.8% | 1.06 | 0.68 | 19% | 显著性不够、参数不稳 |

## 记录

- 2026-12-16 下午：跨资产动量、ETF 相关性加速、VIX 恐慌反弹、Sell in May 4 族 40 个变体都没过。相关性加速最稳：训练期 8 个变体全部夏普高于 SPY，验证期也全部跑赢（2 倍 QQQ、门槛 0.05：训练 24.5% / 0.85 / −42%，验证 51% / 1.54），只卡在显著性（P≈0.69–0.76）。列为观察。
- 2026-12-16 晚：板块广度（Zweig）和公用事业 beta 轮动（Gayed 2014）16 个变体都没过。beta 轮动 3 倍 SPY 训练 26% / 0.88 / −39%，验证 25% / 0.95，P 0.67。
