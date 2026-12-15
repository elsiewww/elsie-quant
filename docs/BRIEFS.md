> 2026-12-15 起停用：Elsie 不再需要每日简报，改成每天自动跑的模拟交易员（见 README“Paper trader and dashboard”）。

# 每日简报流程（定时任务按这个做）

所有时间是美东时间，只在美股交易日（周一至周五，NYSE 休市日只写一行“今天休市”和下一次开盘时间）。
模拟盘，不是投资建议，不下任何真实订单。简报用中文。

| 名称 | 时间 | 文件 |
|---|---|---|
| premarket 开盘前简报 | 约 7:50 | `reports/briefs/YYYY-MM-DD-premarket.md` |
| preclose 收盘前提醒 | 约 15:30 | `reports/briefs/YYYY-MM-DD-preclose.md` |
| postclose 收盘后复盘 | 约 17:45（在 daily-paper-trading 跑完之后） | `reports/briefs/YYYY-MM-DD-postclose.md` |
| evening 晚间 / 夜盘提醒 | 约 20:15 | `reports/briefs/YYYY-MM-DD-evening.md` |

## 每次都做

1. `cd ~/elsie-quant`（没有就 `git clone https://github.com/elsiewww/elsie-quant`），`git checkout main && git pull`。
2. 新的市场快照：`gh api -X POST repos/elsiewww/elsie-quant/actions/workflows/market.yml/dispatches -f ref=main`，
   然后每 30 秒查一次 `gh api "repos/elsiewww/elsie-quant/actions/workflows/market.yml/runs?per_page=1"`，完成后 `git pull`（最多等 5 分钟，等不到就用现有快照并在简报里写快照时间）。
   postclose 不用新快照，改为等今天的 `daily.yml` 跑完（`workflows/daily.yml/runs?per_page=1`，没跑就 dispatch 它）。
3. 读 `reports/market/snapshot.json`（价格、涨跌、日元套息 `carry.flag`、VIX）、`dashboard/data.json` 里的模拟盘、
   最新 `reports/daily_*.md`，以及交易配置文档 https://claude.ai/artifact/WELk76zmBarn6PNTawQwwe
   （做多 AVGO/META/ORCL，反弹做空 SPX、RUT；单笔风险 0.5–1%，AI 合计 1.5% 上限）。有 `state/small_account.json` 也读。
4. 用 WebSearch（standard，几条一起发）查当天新闻，只写查到的、带链接，数字以快照为准。
5. 写简报文件（下面的结构），`python dashboard/build.py`，`git add reports/briefs dashboard/data.json`，
   commit（结尾带 Co-Authored-By 行），`git pull --rebase -X theirs origin main && git push origin HEAD:main`。
6. 重新发布看板：`get_artifact` 取 slug `6c8ca18b-0887-4dd3-a503-9b6a4d3dcc06` 的 version，
   `publish_files`（mode patch）发 `dashboard/index.html` 和 `dashboard/data.json`。
7. 在项目线程里发一条不超过 80 字的消息：结论一句、今天最要紧的一两件事、看板链接 https://claude.ai/artifact/EQSWe9K77T7ECCn6xzhDQq 。

## premarket 开盘前简报

查：中国 A 股和港股收盘（尤其 AI、半导体、互联网平台）、日本（日经、日元、日本央行、日债收益率）、
韩国台湾（SK 海力士、三星、台积电）、伦敦 FTSE 和欧洲（ASML、SAP）、美股期货和盘前异动、今天的经济数据和财报、AI 产业新闻。

结构：
- **一句话结论**：今天偏多 / 偏空 / 观望，为什么。
- **隔夜亚洲**：中国、日本、韩台，每个市场一行涨跌加原因；AI 产业链单独几行。
- **日元套息**：美元/日元水平和 1 日、5 日变化，`carry.flag`；日元急升（套息平仓）时写明对美股高贝塔和 AI 股的风险。
- **伦敦和欧洲**。
- **美股期货、VIX、盘前异动**（快照里 `session: pre` 的是盘前价）。
- **今天的日历**：几点公布什么数据、谁发财报。
- **今天的交易计划**：按交易配置文档逐个 setup 写触发条件、观察价位、止损和仓位上限；模拟盘今天开盘要成交的订单。
- **风险**：什么情况下取消计划。
- **来源**：链接。
- 结尾一行：模拟盘，不是投资建议。

## preclose 收盘前提醒

当天到现在的指数、AI 龙头、VIX、日元；和早上计划对照：哪些触发了、哪些没触发；收盘前要不要减仓 / 平仓（按计划规则，不加新想法）；
今天盘后财报；提醒 Robinhood 24 小时交易和盘后时段（16:00–20:00）流动性差、价差大，挂限价单。

## postclose 收盘后复盘

模拟盘：今天成交、净值、对 SPY 的超额、回撤、熔断距离；明天开盘要成交的订单；市场状态和因子库有没有变化；
早上计划的每个 setup 结果（按收盘价算，写清楚是假设结果）；盘后异动和财报；明天要关注的事。

## evening 晚间 / 夜盘提醒

盘后和夜盘（Robinhood 24 Hour Market、期货）异动；亚洲开盘（东京 19:00 ET 冬令时 / 20:00 夏令时）早段走势、日元；
收盘后的新闻；明天开盘前要看的价位。没什么事就写短一点。
