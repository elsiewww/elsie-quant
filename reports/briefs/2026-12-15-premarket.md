# 开盘前简报 · 2026-12-15（周二）7:55 ET

> 模拟盘，一般信息，不是投资建议，不下真实订单。

**一句话结论**：偏多开盘、观望追高。Oracle 财报超预期，美股期货反弹约 0.4–0.5%；但亚洲芯片股昨夜大跌（AI 数据中心花钱太多的担忧），今天的反弹先看能不能站稳，不急着追。

## 隔夜亚洲
- **日本**：日经 -0.83%，收 58,198；Advantest -3.2%，Lasertec -3.2%。
- **韩国**：KOSPI -2.36%，收 5,010，盘中一度跌破 5,000；SK 海力士 -3.0%，三星 -2.2%。
- **台湾**：加权 -2.5%；台积电 -2.4%，收 2000。
- **中国**：上证 -0.14%，创业板 +0.26%，科创 50 +0.86%（寒武纪 +1.3%）；恒指 -0.92%，恒生科技 -1.0%，阿里 -1.7%，腾讯 -1.7%，中芯 +0.5%。
- **AI 链原因**：Oracle 云收入大增，但资本开支（308 亿美元）远超经营现金流（64 亿美元）。市场担心 AI 数据中心的投入回不了本，于是卖了存储和设备股。另有报道说 Nvidia 暂停向中国交付几款芯片（原因未披露）。

## 日元套息
- 美元/日元 162.0：1 日 +0.37%，5 日 +1.05%。日元在走弱，不是走强。指标：**平静**，没有套息平仓的迹象。

## 伦敦和欧洲
- FTSE -0.78%，DAX -0.59%，Stoxx50 -0.67%；ASML -1.1%，SAP +0.2%。今天要留意英国央行和欧洲央行的议息消息。

## 美股期货、VIX、盘前
- 新闻口径（5:30 ET）：标普期货 +0.45%，纳指期货 +0.42%，道指期货 +0.46%。快照里 ES 只有 +0.04%，可能是 12 月合约临近换月，以新闻为准。
- VIX 23.5（-4.4%）；10 年美债 4.86%；原油 77.2（-0.4%）；黄金 +1.0%。
- 盘前（`pre`）：SPY +0.87%（703.5），QQQ +1.09%，IWM +0.26%，SMH +1.28%。
  - **ORCL +4.9%**（103.4）：EPS 2.04（预期 1.89），营收 220.9 亿美元，云收入 +80%，积压订单 6,380 亿美元。
  - AVGO +2.3%（356），META +1.8%（671），MU +2.9%，NVDA +0.8%，TSLA +2.3%。
- 昨天（周一）收盘：标普、纳指各 -1.2%，道指 -1.0%。

## 今天的日历（ET）
- 11 月 PPI：预期月率 -0.2%，年率 5.9%（前值月率 +0.3%）。通常 8:30 公布，时间请以官方日程为准。
- 财报：Lennar 的发布日期待确认（有消息源写的是明天）。

## 今天的交易计划（按交易配置文档）
- **多 AVGO / META / ORCL**：盘前已经高开，不追第一根。等开盘 30 分钟后回踩不破昨天收盘价（AVGO 约 348，META 约 659，ORCL 约 98.6）、并重新站上开盘价，才考虑入场。止损放在昨天收盘价下方。单笔风险 0.5–1%，三只合计的 AI 集群不超过 1.5%。
- **空 SPX / RUT 反弹**：标普已经两周下跌（SPY 5 日 -2.5%）。如果 SPY 冲到 705–708 一带后量能衰减、又跌回 703 以下，就是做空反弹的观察点。IWM 盘前偏弱（+0.26%）的话，优先看它。风险同样 0.5–1%。
- **模拟盘今天开盘的挂单**（来自昨天的目标：regime `bear_volatile`，SPY 21% / BIL 79%）：
  - BUY BIL 858 股，限价 92.44
  - BUY SPY 30 股，限价 704.4：SPY 盘前 703.5，开盘大概率能成交。

## 风险：什么情况下取消计划
- PPI 明显高于预期，10 年美债升破 4.95%：取消做多 AI 的计划。
- 美元/日元一天跌超 1%（日元急升）：减少高贝塔仓位。
- 高开后很快跌回昨收，SMH 转跌：AI 多单全部不做，空反弹的计划优先。

## 来源
- [TipRanks：Markets gain ahead of November PPI](https://www.tipranks.com/news/stock-market-today-dec-15-markets-gain-ahead-of-november-ppi-report)
- [Antigua News / Reuters：Asian stocks hit three-week low](https://antigua.news/2026/12/15/asian-stocks-taiwan-kospi-nikkei-chipmakers-wall-street-oracle)
- [investingLive：KOSPI slides below 5,000](https://investinglive.com/stock-market-update/kospi-slides-more-than-4-below-5-000-as-chip-stocks-lead-asian-markets-lower/)
- [Yahoo Finance live](https://finance.yahoo.com/markets/live/stock-market-today-tuesday-december-15-dow-sp-500-nasdaq-093033322.html)
- [mlq.ai：Kospi falls 2.4%… weak China data](https://mlq.ai/news/kospi-falls-24-and-nikkei-08-as-ai-worries-and-weak-china-data-hit-asia/)
- 行情：reports/market/snapshot.json（Yahoo，经 GitHub Actions）

模拟盘，不是投资建议。
