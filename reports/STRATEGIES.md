# 论文策略：ETF、板块、跨资产、杠杆 ETF 择时

更新 2027-01-02。代码 `quantlab/strategies.py`。只做模拟盘。

门槛只看训练期 2010–2022（扣 5bp 单边成本）：年化和夏普都超过 SPY、最大回撤不超过 60%、分块自助法里夏普超过 SPY 的概率 ≥ 0.95（累计测过 482 个变体，测得越多门槛越高）、同一族参数里 ≥ 60% 的变体夏普也超过 SPY。验证期 2023–2026 只定状态：也跑赢 SPY 为 validated，否则 probation。

SPY 训练期：年化 12.1%，夏普 0.74，回撤 -33.7%；验证期：年化 18.9%，夏普 1.19，回撤 -18.8%。

## 通过的

| 策略 | 状态 | 训练年化 | 训练夏普 | 训练回撤 | 验证年化 | 验证夏普 | 验证回撤 | P(夏普>SPY) |
|---|---|---|---|---|---|---|---|---|
| `lowvol_sector(top=3,L=1.5,n=252)` | probation | 19.9% | 0.94 | -42.0% | 9.3% | 0.59 | -18.9% | 0.96 |
| `lowvol_sector(top=3,L=2.0,n=252)` | probation | 25.9% | 0.94 | -53.0% | 10.2% | 0.53 | -25.1% | 0.95 |

## 每一族最好的变体（按训练夏普）和没过的原因

| 族 | 来源 | 最好的变体 | 训练年化 | 训练夏普 | 训练回撤 | 验证年化 | 验证夏普 | P | 族内过 SPY 比例 | 结果 |
|---|---|---|---|---|---|---|---|---|---|---|
| autocorr | Hsieh, Chang & Chen 2025, arXiv 2504.20116 | `autocorr(t=QQQ,n=20)` | 17.0% | 0.68 | -41.0% | 48.5% | 1.34 | 0.40 | 0% | 没跑赢 SPY、显著性不够、参数不稳 |
| bab_sector | Frazzini & Pedersen 2014 JFE 'Betting against beta', sector level, levered to beta 1 | `bab_sector(top=3,n=252,cap=2.0)` | 16.8% | 0.78 | -48.0% | 7.7% | 0.45 | 0.66 | 25% | 显著性不够、参数不稳 |
| beta_rotation | Gayed 2014 (Dow Award), utilities beta rotation | `beta_rotation(t=SPY,L=3,lb=20,defensive=IEF)` | 26.1% | 0.88 | -39.4% | 24.0% | 0.91 | 0.67 | 50% | 显著性不够、参数不稳 |
| bond_vol | Bekaert & Hoerova 2014 JoE (variance risk premium & uncertainty); MOVE-leads-VIX practitioner studies; TLT realized vol as proxy | `bond_vol(t=SPY,L=2,n=63)` | 12.4% | 0.70 | -42.4% | 12.7% | 0.59 | 0.45 | 0% | 没跑赢 SPY、显著性不够、参数不稳 |
| breadth | Zweig 1986; Alpha Architect 2014, sector breadth | `breadth(t=QQQ,L=2,mode=gate)` | 16.7% | 0.69 | -45.6% | 16.8% | 0.62 | 0.45 | 0% | 没跑赢 SPY、显著性不够、参数不稳 |
| conservative_sector | Van Vliet & Blitz 2018 JPM 'The Conservative Formula' (low vol + momentum), sector level | `conservative_sector(top=3,L=1.5,n=126)` | 16.2% | 0.74 | -44.5% | 5.3% | 0.36 | 0.53 | 25% | 显著性不够、参数不稳 |
| corr_stress | Quantpedia 2026, correlation acceleration of ETFs | `corr_stress(t=QQQ,thr=0.05,L=3)` | 33.8% | 0.85 | -57.3% | 65.8% | 1.26 | 0.69 | 100% | 显著性不够 |
| credit_gate | Credit relief gate (Xiong 2026, arXiv 2607.06117) | `credit_gate(t=QQQ,n=50,trend_n=None)` | 22.6% | 0.69 | -83.2% | 47.7% | 1.08 | 0.41 | 0% | 没跑赢 SPY、回撤太大、显著性不够、参数不稳 |
| daa | Keller & Keuning 2018, Defensive Asset Allocation (canary EEM/AGG) | `daa(top=6,L=1)` | 6.6% | 0.74 | -17.4% | 7.5% | 0.73 | 0.49 | 25% | 没跑赢 SPY、显著性不够、参数不稳 |
| dd_control | Grossman & Zhou 1993, optimal investment with drawdown control | `dd_control(t=QQQ,L=2,dd=0.12)` | 23.9% | 0.81 | -44.2% | 35.2% | 1.02 | 0.67 | 38% | 显著性不够、参数不稳 |
| dip_lever | Asness, Ilmanen & Maloney 2017 JOIM 'Market Timing: Sin a Little' (drawdown as cheapness proxy) | `dip_lever(a=QQQ,d=0.1,L=2.0)` | 21.0% | 0.76 | -54.3% | 36.5% | 1.16 | 0.59 | 25% | 显著性不够、参数不稳 |
| dispersion | Garcia, Mantilla-Garcia & Martellini 2014 JFQA; Stivers 2003 (cross-sectional dispersion) | `dispersion(t=SPY,L=3,n=21)` | 25.0% | 0.91 | -46.3% | 21.2% | 0.80 | 0.72 | 50% | 显著性不够、参数不稳 |
| dollar_gate | Avdjiev, Du, Koch & Shin 2019 AER:Insights; Lustig, Roussanov & Verdelhan 2014 dollar factor | `dollar_gate(t=QQQ,L=2,n=100,base=1.0)` | 20.7% | 0.77 | -42.1% | 35.5% | 1.13 | 0.61 | 38% | 显著性不够、参数不稳 |
| dualmom | Antonacci 2014 | `dualmom(lb=252,L=1)` | 11.3% | 0.63 | -28.6% | 10.9% | 0.64 | 0.23 | 0% | 没跑赢 SPY、显著性不够、参数不稳 |
| ensemble | Signal diversification of trend, VRP and vol management | `ensemble(t=QQQ,L=2)` | 20.4% | 0.85 | -33.7% | 33.3% | 1.19 | 0.73 | 75% | 显著性不够 |
| factor_mom | Gupta & Kelly 2019; Arnott, Kalesnik & Linnainmaa 2023, factor momentum | `factor_mom(top=2,lb=252,L=1)` | 8.5% | 0.77 | -18.7% | 15.7% | 0.95 | 0.56 | 25% | 没跑赢 SPY、显著性不够、参数不稳 |
| fip_sector | Da, Gurun & Warachka 2014 RFS 'Frog in the Pan' (information discreteness), sector level | `fip_sector(top=3,L=1.5,keep=5)` | 15.1% | 0.67 | -44.5% | 18.1% | 0.84 | 0.26 | 0% | 没跑赢 SPY、显著性不够、参数不稳 |
| halloween | Bouman & Jacobsen 2002 (AER), Sell in May | `halloween(t=QQQ,L=2,summer=1.0)` | 20.0% | 0.71 | -55.9% | 31.9% | 0.95 | 0.47 | 0% | 没跑赢 SPY、显著性不够、参数不稳 |
| hfea | Bogleheads HFEA 2019 (UPRO/TMF risk parity) | `hfea(eq=0.55,trend_n=None)` | 22.9% | 0.87 | -65.9% | 13.6% | 0.55 | 0.74 | 75% | 回撤太大、显著性不够 |
| high52_sector | George & Hwang 2004 JF '52-Week High and Momentum Investing', sector level | `high52_sector(top=3,L=1.5,n=252)` | 17.3% | 0.78 | -42.5% | 9.7% | 0.56 | 0.67 | 25% | 显著性不够、参数不稳 |
| industry_lead | Hong, Torous & Valkanov 2007 (JFE), industries lead stock markets | `industry_lead(t=QQQ,L=2,lead=SMH,lb=63)` | 24.6% | 0.87 | -52.0% | 44.1% | 1.37 | 0.76 | 50% | 显著性不够、参数不稳 |
| kelly | Merton 1969; Rotando & Thorp 1992 'The Kelly criterion and the stock market' | `kelly(t=QQQ,frac=1.0,lb=252)` | 25.1% | 0.70 | -69.8% | 30.4% | 0.78 | 0.43 | 0% | 没跑赢 SPY、回撤太大、显著性不够、参数不稳 |
| lead_ratio | Gayed & Bilello 2015-16 intermarket risk-on/off ratios; Hong, Torous & Valkanov 2007 JFE | `lead_ratio(t=QQQ,L=2,lead=EEM,n=100)` | 19.7% | 0.90 | -25.4% | 22.6% | 0.85 | 0.74 | 33% | 显著性不够、参数不稳 |
| lowvol_sector | Baker, Bradley & Wurgler 2011 FAJ; Frazzini & Pedersen 2014 JFE betting against beta (sector level, levered) | `lowvol_sector(top=3,L=1.5,n=252)` | 19.9% | 0.94 | -42.0% | 9.3% | 0.59 | 0.96 | 100% | 通过 |
| macd | Appel 1979 MACD crossover; open-source repos | `macd(t=QQQ,L=3)` | 19.6% | 0.68 | -60.8% | 25.1% | 0.80 | 0.42 | 0% | 没跑赢 SPY、回撤太大、显著性不够、参数不稳 |
| macro_vote | Grinold 1989 fundamental law (breadth); votes from lead_ratio, dollar_gate, risk_appetite, trend families | `macro_vote(t=QQQ,L=2,mode=prop)` | 16.1% | 0.80 | -35.7% | 30.1% | 1.28 | 0.64 | 38% | 显著性不够、参数不稳 |
| max_sector | Bali, Cakici & Whitelaw 2011 JFE 'Maxing out' (MAX effect), sector level | `max_sector(top=2,L=1.5,n=63)` | 19.6% | 0.92 | -43.3% | -1.0% | 0.05 | 0.91 | 75% | 显著性不够 |
| metal_gold | Copper/gold growth gauge (Gundlach); Erb & Harvey 2013 'The golden dilemma' | `metal_gold(t=QQQ,L=3,n=50,base=0.0)` | 21.0% | 0.70 | -74.7% | 35.1% | 1.02 | 0.45 | 0% | 没跑赢 SPY、回撤太大、显著性不够、参数不稳 |
| minvar_sector | Clarke, de Silva & Thorley 2006 JPM minimum-variance; Ledoit & Wolf 2004 shrinkage | `minvar_sector(n=126,target=0.12,shrink=0.0)` | 11.4% | 0.78 | -35.3% | 9.5% | 0.71 | 0.64 | 75% | 没跑赢 SPY、显著性不够 |
| mom_vm | Barroso & Santa-Clara 2015; Feng, Huang & Su (Alpha Architect 2026-12-18) | `mom_vm(t=QQQ,target=0.2,n=63)` | 17.5% | 0.80 | -37.7% | 24.8% | 1.09 | 0.69 | 50% | 显著性不够、参数不稳 |
| mtsmom | Moskowitz, Ooi & Pedersen 2012; Pitkajarvi et al. 2020, on 26 ETFs | `mtsmom(lb=126,target=0.1,L=1)` | 8.7% | 0.77 | -29.2% | 5.3% | 0.51 | 0.56 | 25% | 没跑赢 SPY、显著性不够、参数不稳 |
| opex | Stivers & Sun 2013, option-expiration week effect | `opex(t=QQQ,L=2,base=1.0)` | 12.1% | 0.56 | -51.0% | 22.3% | 0.89 | 0.08 | 0% | 没跑赢 SPY、显著性不够、参数不稳 |
| overnight | Cliff, Cooper & Gulen 2008; Lou, Polk & Skouras 2019 | `overnight(t=IWM)` | -12.8% | -0.96 | -86.1% | -14.4% | -1.09 | 0.00 | 0% | 没跑赢 SPY、回撤太大、显著性不够、参数不稳 |
| pre_holiday | Ariel 1990 JF 'High stock returns before holidays'; Kim & Park 1994 | `pre_holiday(t=QQQ,L=3,base=1.0)` | 14.9% | 0.73 | -35.4% | 27.4% | 1.18 | 0.51 | 0% | 没跑赢 SPY、显著性不够、参数不稳 |
| quarter_month | Quantpedia 2026-12-04, earnings-calendar seasonality in SPY | `quarter_month(t=QQQ,L=2,comp=2)` | 24.3% | 0.88 | -42.2% | 19.9% | 0.73 | 0.77 | 100% | 显著性不够 |
| risk_appetite | Gayed & Bilello 2015 intermarket ratios; risk-appetite vote of 3 ratios | `risk_appetite(t=QQQ,L=3,n=50,need=2)` | 11.0% | 0.46 | -84.1% | 30.4% | 0.82 | 0.16 | 0% | 没跑赢 SPY、回撤太大、显著性不够、参数不稳 |
| risk_parity | Asness, Frazzini & Pedersen 2012 FAJ 'Leverage aversion and risk parity' | `risk_parity(eq=QQQ,target=0.12,trend_n=200)` | 13.2% | 0.96 | -22.1% | 14.8% | 1.07 | 0.78 | 100% | 显著性不够 |
| risk_parity4 | Asness, Frazzini & Pedersen 2012 FAJ, with commodities (DBC) as the fourth asset class | `risk_parity4(eq=QQQ,target=0.12,trend_n=200)` | 11.9% | 0.86 | -22.8% | 12.5% | 0.95 | 0.68 | 25% | 没跑赢 SPY、显著性不够、参数不稳 |
| rp_tsmom | Clare, Seaton, Smith & Thomas 2016 JBEF 'The trend is our friend: risk parity, momentum and trend following' | `rp_tsmom(eq=QQQ,target=0.12,lb=126)` | 12.3% | 0.88 | -22.0% | 14.4% | 1.01 | 0.69 | 100% | 显著性不够 |
| rsi2 | Connors & Alvarez 2009 RSI(2); open-source repos (je-suis-tm/quant-trading) | `rsi2(t=SPY,L=3,lo=10)` | 7.2% | 0.44 | -40.4% | 26.0% | 1.33 | 0.14 | 0% | 没跑赢 SPY、显著性不够、参数不稳 |
| sb_corr | Brixton et al. (AQR 2023), a changing stock-bond correlation | `sb_corr(L=2,n=126,eq=0.55)` | 16.6% | 0.93 | -45.6% | 7.3% | 0.40 | 0.83 | 100% | 显著性不够 |
| sector_intramonth | Quantpedia 2026, sectoral intramonth momentum cycle | `sector_intramonth(top=3,lb=252)` | 3.0% | 0.31 | -28.1% | -0.4% | 0.01 | 0.03 | 0% | 没跑赢 SPY、显著性不够、参数不稳 |
| sector_mom | Moskowitz & Grinblatt 1999; Faber 2010 | `sector_mom(top=3,lb=126,trend_n=None,L=1)` | 12.9% | 0.78 | -31.4% | 5.0% | 0.40 | 0.60 | 12% | 显著性不够、参数不稳 |
| sector_reversal | Jegadeesh 1990 JF / Lehmann 1990 QJE short-term reversal; Da, Liu & Schaumburg 2014 MS, weekly sector level | `sector_reversal(top=3,L=1.5,n=21)` | 11.5% | 0.51 | -63.8% | 24.4% | 1.01 | 0.02 | 0% | 没跑赢 SPY、回撤太大、显著性不够、参数不稳 |
| sector_season | Heston & Sadka 2008 JFE return seasonality, applied to sectors (Quantpedia) | `sector_season(top=2,L=1)` | 7.0% | 0.49 | -33.7% | 6.0% | 0.42 | 0.07 | 0% | 没跑赢 SPY、显著性不够、参数不稳 |
| sector_trend | Faber 2007 JWM 'A Quantitative Approach to Tactical Asset Allocation', per-sector 10-month SMA | `sector_trend(L=1.5,n=210,full=True)` | 12.4% | 0.80 | -22.8% | 9.2% | 0.71 | 0.65 | 25% | 显著性不够、参数不稳 |
| skew_sector | Amaya, Christoffersen, Jacobs & Vasquez 2015 JFE realized skewness, sector level | `skew_sector(top=3,L=1.5,n=252)` | 21.6% | 0.87 | -44.5% | 11.6% | 0.60 | 0.90 | 100% | 显著性不够 |
| timing_ens | Combination of 4 timing signals; Out-of-Sample Alphas (ASU 2025) on combining | `timing_ens(t=QQQ,L=3)` | 30.5% | 0.90 | -42.4% | 45.3% | 1.13 | 0.79 | 100% | 显著性不够 |
| tom | Lakonishok & Smidt 1988; McConnell & Xu 2008 | `tom(t=QQQ,L=3,before=2,after=4)` | 18.1% | 0.66 | -36.6% | -3.3% | 0.08 | 0.42 | 0% | 没跑赢 SPY、显著性不够、参数不稳 |
| trend | Faber 2007; Gayed & Bilello 2016 (leverage for the long run) | `trend(t=QQQ,L=2,n=150)` | 21.4% | 0.80 | -40.5% | 32.9% | 1.02 | 0.62 | 33% | 显著性不够、参数不稳 |
| tsmom | Moskowitz, Ooi & Pedersen 2012 | `tsmom(lb=252,target=0.1,L=1)` | 4.7% | 0.83 | -13.5% | 6.9% | 1.06 | 0.66 | 50% | 没跑赢 SPY、显著性不够、参数不稳 |
| turn_of_year | Keim 1983; Reinganum 1983, turn-of-the-year small-cap effect | `turn_of_year(L=2,base=QQQ,base_L=2)` | 26.5% | 0.77 | -62.8% | 35.9% | 0.94 | 0.65 | 33% | 回撤太大、显著性不够、参数不稳 |
| ulcer | Martin & McCann 1989 Ulcer Index (downside-only risk) used for position sizing | `ulcer(t=QQQ,target=0.05,n=126)` | 19.8% | 0.75 | -49.2% | 14.3% | 0.63 | 0.56 | 25% | 显著性不够、参数不稳 |
| vaa | Keller & Keuning 2017, Vigilant Asset Allocation (G12) | `vaa(top=3,B=1,L=1)` | 5.1% | 0.80 | -16.1% | 1.1% | 0.20 | 0.55 | 25% | 没跑赢 SPY、显著性不够、参数不稳 |
| vix_spike | Connors & Alvarez 2009; Whaley 2000, VIX spike mean reversion | `vix_spike(t=QQQ,k=1.4,hold=5)` | 15.3% | 0.62 | -59.1% | 36.6% | 1.11 | 0.30 | 0% | 没跑赢 SPY、显著性不够、参数不稳 |
| vixband | VIX regime filter (common practitioner rule) | `vixband(t=SPY,vmax=25)` | 19.5% | 0.72 | -41.1% | 19.1% | 0.67 | 0.45 | 0% | 没跑赢 SPY、显著性不够、参数不稳 |
| vixm_rsi | Quantpedia 2026-12-16, timing volatility with RSI (VIXM) | `vixm_rsi(t=SPY,L=1,n=5,thr=85,w=0.5)` | 11.4% | 0.71 | -31.8% | 22.8% | 1.38 | 0.22 | 0% | 没跑赢 SPY、显著性不够、参数不稳 |
| vol_of_vol | Park 2015 RFS; Huang, Schlag, Shaliastovich & Thimme 2019 RFS (vol-of-vol), VIX-change std as VVIX proxy | `vol_of_vol(t=QQQ,L=2,n=63)` | 10.3% | 0.52 | -58.7% | -9.8% | -0.26 | 0.19 | 0% | 没跑赢 SPY、显著性不够、参数不稳 |
| volmanaged | Moreira & Muir 2017, volatility-managed portfolios | `volmanaged(t=QQQ,target=0.3,trend_n=None)` | 24.9% | 0.85 | -41.3% | 33.8% | 1.06 | 0.75 | 25% | 显著性不够、参数不稳 |
| vrp | Quantpedia 2025, leveraged ETFs in low-volatility environments | `vrp(t=SPY,L=3,rv_n=10,iv_n=10,trend_n=None)` | 36.9% | 0.98 | -43.9% | 30.0% | 0.88 | 0.92 | 67% | 显著性不够 |
| vrp_vm | VRP gate + Moreira & Muir 2017 | `vrp_vm(t=QQQ,target=0.45,rv_n=20,iv_n=10)` | 25.8% | 0.85 | -43.3% | 25.7% | 0.88 | 0.68 | 25% | 显著性不够、参数不稳 |
| xasset | Pitkajarvi, Suominen & Vaittinen 2020 (JFE), cross-asset TSMOM | `xasset(t=QQQ,bond=TLT,lb=252,L=1)` | 12.3% | 0.80 | -28.6% | 7.8% | 1.07 | 0.68 | 19% | 显著性不够、参数不稳 |

## 记录

- 2026-12-16 下午：跨资产动量、ETF 相关性加速、VIX 恐慌反弹、Sell in May 4 族 40 个变体都没过。相关性加速最稳：训练期 8 个变体全部夏普高于 SPY，验证期也全部跑赢（2 倍 QQQ、门槛 0.05：训练 24.5% / 0.85 / −42%，验证 51% / 1.54），只卡在显著性（P≈0.69–0.76）。列为观察。
- 2026-12-16 晚：板块广度（Zweig）和公用事业 beta 轮动（Gayed 2014）16 个变体都没过。beta 轮动 3 倍 SPY 训练 26% / 0.88 / −39%，验证 25% / 0.95，P 0.67。

### 2026-12-16 晚：能过门槛的策略长什么样（Elsie 问）
- 门槛的含义：13 年训练期，要以 ≥0.945 的把握说明夏普高于 SPY（0.74）。模拟：训练夏普要到约 1.2 才稳过；0.9–1.0 只有 P≈0.55–0.88。
- 文献：ASU《Out-of-Sample Alphas》(2025) 177 个异象，发表后样本外 alpha 平均只剩约 1.1%（衰减约 89%），只有 10.7% 样本外 t>1.64；能活下来的是很多弱信号的组合。Alpha Architect 自己做的 VIX 择时样本外夏普 1.03 vs 0.81，但 p=0.17 不显著。Keller VAA/DAA、Pitkäjärvi 跨资产动量靠的是 12–20 个资产的广度。
- 共同点：(1) 广度：很多互相不太相关的资产或市场；(2) 多个信号组合，而不是单一指数择时；(3) 持有期按月，换手低；(4) 样本外检验时间长、是作者之外的人做的。
- timing_ens（事先定好的 4 信号组合：趋势 200 日、VRP 10/60、相关性压力 0.10、公用事业轮动）：训练夏普 0.90、P 0.78–0.83，6/6 变体夏普高于 SPY，验证期 1.14–1.43。还是没过 0.945，但比任何单一信号都近。
- 下一步：papers.yml 已加 data/research_etfs.csv.gz（约 35 个国际、商品、外汇、债券、行业 ETF，和实盘名单分开），之后做多资产 TSMOM、VAA/DAA 和这些资产上的组合。
- 宽资产池到了（data/research_etfs.csv.gz）。mtsmom（26 个 ETF 的时间序列动量，8 变体）、vaa（Keller VAA-G12，8 变体）、daa（Keller DAA，4 变体）全部没过，训练夏普 0.53–0.80，都没超过买入持有 SPY 的收益。2010–2022 是美股一枝独秀的 13 年，分散到国际股、商品、债券反而拖累；论文里 VAA 的好成绩主要来自 2008 年前后。广度本身不够，广度要配上在这段时间有效的信号。共 190 个变体，0 过。
- 开源策略库（GitHub 188 个仓库）大多是框架、数据接口和加密货币机器人，能直接回测的规则主要是技术指标。按最常见的两个测了：rsi2（Connors RSI(2) 均值回归，8 变体）训练夏普 0.26–0.44；macd（4 变体）0.61–0.68。全部没过，共 202 个变体。技术指标在 2010–2022 的美股指数上没有稳定的超额。

### 2026-12-17 早
- quarter_month（Quantpedia 12-04 财报季节性：季度第 1 个月持有，第 2 个月看第 1 个月涨跌，第 3 个月空仓；组合 2 和 4，8 变体）：训练夏普 0.78–0.88，P 0.58–0.77，没过；验证期 0.66–0.77，不如 SPY。
- vixm_rsi（Quantpedia 12-16，VIXM 的 RSI 上穿阈值时加一天 VIXM）：研究池加了 VIXM、VIXY，下一次 Actions 下载后自动跑。论文里的阈值是作者在全样本上挑的最好两组，只用这两组，不再调。
- vixm_rsi（8 变体）跑完：训练夏普 0.60–0.71，比 SPY 还低；3 倍时回撤 −75%，超过 −60% 的上限。没过。一天的 VIXM 买入抵不过 VIX 期货的展期损耗。共 218 个变体，0 过。

### 2026-12-17 下午
- factor_mom（因子 ETF 动量：MTUM、VLUE、QUAL、USMV、SIZE、SPY 里过去 6 或 12 个月最强的 1–2 个，加 200 日趋势过滤，8 变体）：训练夏普 0.63–0.77，P 0.29–0.56，没过。验证期夏普 1.03–1.59 很好看（2023 年以来动量因子强），但训练期不过就不算。共 226 个变体，0 过。

### 2026-12-18 早
- sb_corr（AQR 2023 股债相关性：SPY 和 TLT 过去 63/126 日相关性为负时持有杠杆股债组合，否则只在 200 日线之上持有杠杆 SPY，8 变体）：训练夏普 0.83–0.93，P 0.77–0.85，8/8 夏普高于 SPY，但没过 0.946；3 倍回撤 −60% 到 −68%。验证期只有 0.41–0.62（2022 年以后股债同涨同跌，信号失灵）。共 234 个变体，0 过。

### 2026-12-18 下午
- opex（Stivers & Sun 2013 期权到期周效应：到期周持有 2–3 倍，其余时间空仓或 1 倍，8 变体）：训练夏普 −0.02 到 0.56，P ≤ 0.08。这个效应在 2010–2022 已经没有了。共 242 个变体，0 过。

### 2026-12-19 早
- risk_appetite（3 个跨市场比值 HYG/IEF、XLY/XLP、SPY/TLT 有 2 个在均线之上才持有杠杆，按周，8 变体）：训练夏普 0.38–0.46，回撤 −57% 到 −89%，没过。比值信号太慢，跌下来时还开着。共 250 个变体，0 过。

### 2026-12-19 下午
- turn_of_year（Keim 1983 年末年初小盘股效应：12/15 到 1/31 持有 2–3 倍 IWM，其余时间空仓、SPY 或 2 倍 QQQ，6 变体）：只在年末持有时训练夏普 0.28–0.29；和 SPY / QQQ 搭配的版本夏普 0.64–0.78 也没超过只拿 QQQ。效应已经很弱。共 256 个变体，0 过。

### 2026-12-20 早
- industry_lead（Hong, Torous & Valkanov 2007 行业领先：SMH 或 XLF 过去 63 日跑赢 SPY 才持有杠杆，8 变体）：用半导体（SMH）领先的训练夏普 0.86–0.87、P 0.76，但 3 倍回撤 −70% 到 −76%；用金融（XLF）的只有 0.50–0.54。家族里一半夏普高于 SPY，不到 60%。没过。共 264 个变体，0 过。

### 2026-12-20 下午
- dd_control（Grossman & Zhou 1993 回撤控制：离一年高点跌超 7% 或 12% 就从 2–3 倍降到 1 倍，回到一半以内再加回去，8 变体）：训练夏普 0.66–0.81，P ≤ 0.67，没过。降杠杆后反弹时又追不回来。共 272 个变体，0 过。

### 2026-12-21 早
- mom_vm（Barroso & Santa-Clara 2015 波动率管理动量，Alpha Architect 12-18 讨论：MTUM 或 QQQ 按 63/126 日实际波动缩放到 20%/30% 目标波动，最多 3 倍，8 变体）：MTUM 版训练夏普 0.52–0.62；QQQ 版 0.79–0.80、P 0.65–0.72。没过。共 280 个变体，0 过。

### 2026-12-21 下午：美元闸门、金属/黄金比
- dollar_gate（UUP 低于 n 日均线时持有 L 倍，否则 1 倍；Avdjiev 等 2019、Lustig 等 2014）：8 个变体，训练期 Sharpe 0.63–0.77，P ≤ 0.61，0 个通过。验证期很好看（QQQ 3 倍 Sharpe 1.63），但按规则不看验证期。
- metal_gold（XME/GLD 比值在均线上方持有 L 倍，否则持现金；铜金比思路）：8 个变体，训练期 Sharpe 0.63–0.70，3 倍时回撤 −70% 到 −84%，0 个通过。
- 累计 296 个变体，0 个通过。宏观闸门单独用都只有 SPY 水平的 Sharpe。

### 2026-12-22 上午：跨市场相对强弱闸门（lead_ratio）
- 领先指标 KRE（地区银行）、IWM（小盘）、EEM（新兴市场）相对 SPY 的比值在 100 日均线上方时持有 L 倍 SPY/QQQ，否则持现金。12 个变体，0 个通过。
- EEM 版最好：QQQ 2 倍训练期 Sharpe 0.90、最大回撤 −25%、P=0.74（门槛 0.95）；验证期 0.94。KRE 0.61、IWM 0.72，IWM 在验证期 0.13–0.36 明显失效。
- EEM 闸门回撤小，可以放进观察名单，作为组合信号（timing_ens 那种）里的一票。累计 308 个变体，0 个通过。
- 今天的 arXiv 摘要（12-21）没有能用 ETF 数据测的想法（BSDE、期权对冲、LOB 深度学习）。

### 2026-12-22 下午：四个宏观闸门投票（macro_vote）
- 四票：EEM/SPY 在 100 日均线上方、UUP 在 200 日均线下方、HYG/IEF 在 50 日均线上方、SPY 在 200 日均线上方。prop 按票数比例持有 L 倍，need3 至少 3 票才持有。8 个变体，0 个通过。
- 最好的是 QQQ 2 倍按比例：训练期 Sharpe 0.80、回撤 −36%、P 0.64；验证期 1.54。合并后不如单独的 EEM 闸门（训练期 0.90），说明这几票高度相关，没有带来真正的“广度”。
- 累计 316 个变体，0 个通过。

### 2026-12-23 上午：节前效应（pre_holiday）
- 交易所休市前一个交易日持有 L 倍 SPY/QQQ，平时持有 base 倍（0 或 1）。休市日从交易日历自动识别（下一个交易日隔了不止一个工作日）。8 个变体，0 个通过。
- 效应还在，但很小：2010–22 年每年约 9 个节前日，SPY 节前日平均涨 8.9bp，平时 5.1bp，多出约 3.7bp。每多加一倍杠杆，一年多赚约 0.3%，但进出两次的成本约 0.9%，净亏。base=1 的版本训练期 Sharpe 0.65–0.73，P ≤ 0.51。只在节前持有（base=0）一年只在市场里待 9 天，收益太少。
- 结论：日历效应扣掉成本后都不够用（前面的 tom、opex、halloween、turn_of_year 也一样）。累计 324 个变体，0 个通过。

### 2026-12-23 下午：债券波动率闸门（bond_vol）
- 用 TLT 的 n 日实际波动率代替 MOVE 指数（免费数据里没有 MOVE）：低于过去一年中位数时持有 L 倍 SPY/QQQ，否则持现金。8 个变体，0 个通过。
- 训练期 Sharpe 0.48–0.71，P ≤ 0.45。利率波动不能领先股票风险，单独用不如 200 日均线。
- 注：HFEA（3 倍股债 55/45）以前测过（hfea 族，训练期 Sharpe 0.87，没过）。累计 332 个变体，0 个通过。

### 2026-12-24 上午：加杠杆的风险平价（risk_parity）
- 股票（SPY 或 QQQ）、长期国债 TLT、黄金 GLD 按 63 日波动率倒数分权重，再把整体杠杆调到目标年化波动 12% 或 18%（总仓位最多 3 倍，按现金利率借钱），每月调仓；可选 200 日均线过滤。来源 Asness, Frazzini & Pedersen 2012。8 个变体，0 个通过。
- 这是目前最稳的一族：8 个变体训练期 Sharpe 全部高于 SPY（0.77–0.96），回撤 −22% 到 −43%。最好的 QQQ、目标 12%、带均线：训练期 Sharpe 0.96、年化 13.2%、回撤 −22%，P 0.78（门槛 0.95）；验证期 Sharpe 1.37。目标 18% 的版本训练期年化 19% 左右。
- 要注意：按现金利率借钱比实际券商融资便宜，现实里会更差一点。放进观察名单，和 timing_ens（P 0.83）、corr_stress 一起，作为以后组合信号的候选。累计 340 个变体，0 个通过。

### 2026-12-24 下午：风险平价加商品（risk_parity4）
- 在 risk_parity 的股票、TLT、GLD 之外加第四类资产 DBC（大宗商品），和 Asness 等 2012 的原文一样。8 个变体，0 个通过。
- 加商品反而变差：训练期 Sharpe 0.58–0.86（三资产版 0.77–0.96），只有 2 个高于 SPY。2010–22 商品长期下跌，按波动率给它的权重拖累了组合；加 200 日均线后好一些（QQQ 版 0.86）。
- 三资产的 risk_parity 仍在观察名单里。累计 348 个变体，0 个通过。

### 2026-12-25：风险平价加绝对动量（rp_tsmom）
- 股票、TLT、GLD 按波动率倒数配权；某资产过去 126 或 252 日跑输现金就清零，再加杠杆到目标波动。来源 Clare, Seaton, Smith & Thomas 2016。8 个变体，0 个通过。
- 8 个变体训练期 Sharpe 都高于 SPY（0.74–0.88），回撤 −22% 到 −42%，但不如不加动量过滤的 risk_parity（0.77–0.96）；最好 P 0.69。2010–22 股债黄金都长期上涨，动量过滤更多是在错过反弹。
- 累计 356 个变体，0 个通过。

### 2026-12-25 下午：板块收益分散度闸门（dispersion）
- 9 个老牌 SPDR 板块 ETF 的 n 日收益横截面标准差低于过去一年中位数时持有 L 倍，否则持现金。来源 Garcia, Mantilla-Garcia & Martellini 2014；Stivers 2003。8 个变体，0 个通过。
- 21 日版不错：SPY 3 倍训练期年化 25%、Sharpe 0.91、P 0.72；验证期 0.85。63 日版很差（0.46–0.49），对窗口很敏感，所以家族里只有一半跑赢 SPY。按规则不挑窗口。
- 累计 364 个变体，0 个通过。

### 2026-12-26 上午：凯利公式定杠杆（kelly）
- 杠杆 = 系数 ×（过去 126 或 252 日平均超额收益）÷（63 日方差），限制在 0 到 3 倍，每月调整。来源 Merton 1969；Rotando & Thorp 1992。系数 0.5（半凯利）和 1。8 个变体，0 个通过。
- 训练期 Sharpe 0.56–0.70，回撤 −56% 到 −73%。过去的平均收益几乎不能预测下个月，所以凯利公式经常在涨了很多之后才把杠杆加满，跌的时候正好在 3 倍。这也说明 Elsie 的“3 倍杠杆”不能靠简单按历史收益放大。
- 累计 372 个变体，0 个通过。

### 2026-12-26 下午：板块季节性（sector_season）
- 每个月底，看 9 个老牌 SPDR 板块过去所有年份在下个月的平均收益，持有最好的 1–3 个，1 倍或 2 倍。来源 Heston & Sadka 2008（收益的季节性），Quantpedia 的板块版。6 个变体，0 个通过。
- 很差：训练期 Sharpe 0.31–0.50，P ≤ 0.08，比 SPY 低得多。板块层面的同月季节性在 2010–22 年基本没有，和前面其他日历效应一样。
- 累计 378 个变体，0 个通过。

### 2026-12-27 上午：波动率的波动率（vol_of_vol）
- 用 VIX 日变化的 n 日标准差代替 VVIX（免费数据里没有）：低于过去一年中位数时持有 L 倍，否则持现金。来源 Park 2015；Huang 等 2019。8 个变体，0 个通过。
- 很差：训练期 Sharpe 0.32–0.52，63 日版验证期是负的。“VIX 平稳时加杠杆”反而错过了恐慌后的大反弹。
- 反过来做（VIX 波动大时持有）在训练期可能更好，但那是看了训练结果再翻方向，属于数据挖掘，这里不做。累计 386 个变体，0 个通过。

### 2026-12-27 下午：按溃疡指数定仓位（ulcer）
- 溃疡指数是过去 n 日回撤的均方根，只算下跌风险。杠杆 = 目标 ÷ 溃疡指数，最多 3 倍，每月调整。来源 Martin & McCann 1989。8 个变体，0 个通过。
- 训练期 Sharpe 0.57–0.75，回撤 −32% 到 −64%。刚涨完、回撤很小时杠杆直接到 3 倍，一下跌就重仓挨打，问题和凯利公式一样。不如按波动率调仓的 volmanaged。
- 累计 394 个变体，0 个通过。

### 2026-12-28 上午：低波动板块加杠杆（lowvol_sector）——第一个过训练门槛的
- 每月底持有 9 个老牌 SPDR 板块里过去 n 日波动最低的 top 个，等权，加到 L 倍（按现金利率借钱）。来源 Baker, Bradley & Wurgler 2011；Frazzini & Pedersen 2014（低波动 / 押注低 beta，用在板块层面）。8 个变体。
- 通过 2 个（top=3、n=252）：
  - L=1.5：训练期 2010–22 年化 19.9%、Sharpe 0.94、回撤 −42%，bootstrap P 0.958（门槛 0.952）；验证期 2023–26 年化 10.2%、Sharpe 0.64，跑输 SPY（17.1% / 1.10），状态 probation。
  - L=2.0：训练期 25.9% / 0.94 / −53%，P 0.955；验证期 11.3% / 0.58，probation。
  - 整族 8 个变体训练期 Sharpe 都高于 SPY（0.76–0.95）。
- 要小心的地方：P 刚刚超过门槛，而且已经试了 402 个变体；2010–22 利率一路往下，公用事业、必需消费、医疗这些防御板块特别好；2023 年以后科技股领涨，这个策略每年都跑输 SPY（2023 年少 23 个百分点）。很可能是那个时代的现象，不是稳定的超额收益。
- 同时修了一个数据问题：^VIX 在部分休市日也有报价，使 2026 年有 3 个休市日混进交易日，休市日和第二天的收益变成空值，按滚动波动率算权重的策略（风险平价、低波动板块等）在 2026 年被错误地变成空仓。现在去掉没有 SPY 收盘价的日子，并重跑了全部策略。训练期结果不变，只影响 2026 年的验证期数字。
- 累计 402 个变体，通过 2 个（都是 probation）。

### 2026-12-28 下午：板块版押注低 beta（bab_sector）
- 9 个老牌板块里选相对 SPY beta 最低的 2 或 3 个，等权，再加杠杆让整体 beta 等于 1（最多 2 或 3 倍）。来源 Frazzini & Pedersen 2014。8 个变体，0 个通过。
- 训练期 Sharpe 0.63–0.78，P ≤ 0.66，比按波动率挑的 lowvol_sector（0.76–0.95）差。用 beta 挑选会选中能源这种 beta 低但自身波动大的板块。这也说明上午过门槛的 lowvol_sector 对“怎么定义低风险”很敏感，进一步说明它更可能是 2010–22 年的现象。
- 今天的论文任务到 15:41 还没跑，已手动触发。累计 410 个变体，通过 2 个（都是 probation）。

### 2026-12-29 上午：板块最小方差组合（minvar_sector）
- 9 个老牌板块用 126 或 252 日协方差算只做多的最小方差权重（可选向对角线收缩 50%），再加杠杆到目标波动 12% 或 18%（最多 3 倍），每月调仓。来源 Clarke, de Silva & Thorley 2006；Ledoit & Wolf 2004。8 个变体，0 个通过。
- 训练期 Sharpe 0.72–0.78，6 个高于 SPY，但 P ≤ 0.64，回撤 −35% 到 −63%。比只按波动率挑 3 个板块的 lowvol_sector（0.94）差：最小方差会把仓位压到一两个板块上。验证期 0.64–0.81，同样跑输 SPY。
- 低风险板块这条线（lowvol_sector、bab_sector、minvar_sector）合起来看：训练期都不错、验证期都跑输，和 lowvol_sector 是那个时代的现象这一判断一致。累计 418 个变体，通过 2 个（probation）。

### 2026-12-29 下午：板块“保守公式”（conservative_sector）
- 9 个老牌板块按低波动和 12-1 月动量各排一次名，平均名次最好的 2 或 3 个等权，1.5 或 2 倍。来源 Van Vliet & Blitz 2018（ETF 没有派息率，只用前两项）。8 个变体，0 个通过。
- 训练期 Sharpe 0.62–0.74，P ≤ 0.53，比只看低波动的 lowvol_sector 差。板块动量在 2010–22 年没有帮助（和 sector_mom 的结论一样），加进来反而稀释了低波动的效果。
- 累计 426 个变体，通过 2 个（lowvol_sector，probation，已作为观察账户 12-29 起实跑）。

### 2026-12-30 上午：板块“温水煮青蛙”动量（fip_sector）
- 先按 12-1 月收益取前 5 或全部 9 个板块，再挑信息离散度（ID = sign(收益) × (下跌天数占比 − 上涨天数占比)）最低、也就是靠很多小涨累积起来的 2 或 3 个，1.5 或 2 倍。来源 Da, Gurun & Warachka 2014 RFS。8 个变体，0 个通过。
- 训练期 Sharpe 0.56–0.67，P ≤ 0.26；验证期（2023–）倒是有几个 Sharpe 1.1–1.2、年化 29–42%，但训练期没过就不算，也不按验证期调。板块动量这一类在 2010–22 年一直不行。
- 累计 434 个变体，通过 2 个（lowvol_sector，probation）。

### 2026-12-30 下午：板块离 52 周高点的距离（high52_sector）
- 9 个老牌板块按“收盘价 / 过去 126 或 252 天最高价”排名，持有最接近高点的 2 或 3 个，1.5 或 2 倍。来源 George & Hwang 2004 JF。8 个变体，0 个通过。
- 训练期 Sharpe 0.66–0.78，P ≤ 0.67；验证期 Sharpe 0.38–0.58。比普通板块动量好一点，仍远不到门槛。
- 累计 442 个变体，通过 2 个（lowvol_sector，probation）。

### 2026-12-31 上午：板块已实现偏度（skew_sector）
- 9 个老牌板块按过去 63 或 252 天日收益的偏度排名，持有偏度最低（最不像彩票）的 2 或 3 个，1.5 或 2 倍。来源 Amaya, Christoffersen, Jacobs & Vasquez 2015 JFE。8 个变体，0 个通过。
- 8 个变体训练期全部跑赢 SPY 的 Sharpe（0.78–0.87），最好的是 top=3、n=252：1.5 倍 21.6% / 0.87，P 0.902；2 倍 27.6% / 0.86，P 0.895，离 0.952 还差。验证期 Sharpe 0.02–0.61，都跑输 SPY。
- 和 lowvol_sector 一样是“低风险板块”一类，训练期好、2023 年以后差。列入观察名单，不调参数。
- 累计 450 个变体，通过 2 个（lowvol_sector，probation）。

### 2026-12-31 下午：板块 MAX 效应（max_sector）
- 9 个老牌板块按过去 21 或 63 天里最大 5 个日涨幅的平均值排名，持有最低的 2 或 3 个，1.5 或 2 倍。来源 Bali, Cakici & Whitelaw 2011 JFE。8 个变体，0 个通过。
- n=63 的 4 个训练期 Sharpe 0.91–0.92，最好 top=3、1.5 倍：19.3%、Sharpe 0.92、P 0.940，仍差 0.952；n=21 的 2 倍那一个最大回撤 −60.5%，超过 −60%。验证期 Sharpe 0.01–0.44，全部跑输 SPY。
- 低波动、低偏度、低 MAX 三种“低风险板块”结果一致：2010–22 年好，2023 年以后差。不再继续加这一类的变体，避免在同一个想法上反复试到碰巧通过。
- 累计 458 个变体，通过 2 个（lowvol_sector，probation）。

### 2027-01-01 上午：板块短期反转（sector_reversal）
- 每周五买过去 5 或 21 天跌得最多的 2 或 3 个老牌板块，1.5 或 2 倍，拿一周。来源 Jegadeesh 1990 JF、Lehmann 1990 QJE、Da, Liu & Schaumburg 2014 MS。8 个变体，0 个通过。
- 训练期 Sharpe 0.37–0.51，回撤 −62% 到 −79%，P ≤ 0.02。板块层面没有短期反转（和 Moskowitz & Grinblatt 1999 说的行业动量一致），每周换手的成本也吃掉一部分。
- 累计 466 个变体，通过 2 个（lowvol_sector，probation）。

### 2027-01-01 下午：回撤时加杠杆（dip_lever）
- 平时 1 倍 SPY 或 QQQ；离 252 天高点跌超过 10% 或 20% 时加到 2 或 3 倍。来源 Asness, Ilmanen & Maloney 2017 JOIM（小幅按便宜程度择时），这里用回撤代替估值。8 个变体，0 个通过。
- 训练期 Sharpe 0.59–0.76，P ≤ 0.60；3 倍 SPY 跌 10% 就加的那一个回撤 −67%、QQQ 的 −72%，超过 −60%。2020 年和 2022 年在下跌中途加杠杆，回撤更深。验证期（2023 年以后一路涨）倒是 Sharpe 1.0–1.4，不算数。
- 累计 474 个变体，通过 2 个（lowvol_sector，probation）。

### 2027-01-02 上午：每个板块各自看趋势（sector_trend）
- 9 个老牌板块每个月底各自看收盘价在不在 105 或 210 天均线上面：在上面的拿 L/9（不在的那份放现金），或者把 L 倍平分给在上面的几个。L 取 1.5 或 2。来源 Faber 2007 JWM。8 个变体，0 个通过。
- 训练期 Sharpe 0.66–0.80，P ≤ 0.65。“不在趋势的放现金”那一种回撤很小（−20% 到 −30%），但年化只有 9–16%；平分的年化高一些，Sharpe 反而低。验证期 Sharpe 0.50–0.74，全部跑输 SPY。
- 累计 482 个变体，通过 2 个（lowvol_sector，probation）。
