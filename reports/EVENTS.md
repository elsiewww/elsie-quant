# 事件驱动研究

自动生成（`python -m quantlab.events`）。只是模拟研究，不是投资建议。

每笔：信号日收盘后决定，次日开盘进，持有 N 天收盘出，扣 10bp。股票规则看相对 SPY 的超额，大盘规则看绝对收益。t 值按日期聚类（同一天多只股票算一次）。训练 2010–2022 定生死（股票 t≥3.0、≥200 笔；大盘 t≥2.5、≥30 次），验证 2023–2026 定状态。

财报标签（SEC 8-K 2.02）：还没有，等 GitHub Actions 下载。

## 通过的规则

| rule   | side   | hold   | tr_n   | tr_mean_excess_bp   | tr_hit   | tr_t_by_day   | va_n   | va_mean_excess_bp   | va_hit   | va_t_by_day   | status   |
|--------|--------|--------|--------|---------------------|----------|---------------|--------|---------------------|----------|---------------|----------|

## 训练期 t 最高的 25 条（含没通过的）

| rule                         | side   |   hold |   tr_n |   tr_mean_excess_bp |   tr_hit |   tr_t_by_day |   va_n |   va_mean_excess_bp |   va_hit |   va_t_by_day | status     |
|:-----------------------------|:-------|-------:|-------:|--------------------:|---------:|--------------:|-------:|--------------------:|---------:|--------------:|:-----------|
| spy_rip_fade:SMH             | short  |      5 |     36 |               196.9 |    0.556 |          2.51 |     12 |              -120.7 |    0.417 |         -0.62 | fail_valid |
| gapup_any                    | long   |     20 |   2107 |                44.3 |    0.536 |          2.15 |   1155 |               -19   |    0.464 |          0.03 | fail       |
| spy_rip_follow_downtrend:QQQ | long   |     20 |      8 |               541.4 |    0.5   |          2.09 |      2 |               nan   |  nan     |        nan    | fail       |
| gapup_strong                 | long   |     10 |    606 |                39.3 |    0.54  |          2.02 |    391 |                -1.2 |    0.504 |         -0.05 | fail       |
| spy_crash_buy_any:SMH        | long   |     20 |     75 |               177.4 |    0.587 |          1.97 |     14 |               429.9 |    0.643 |          1.34 | fail       |
| spy_rip_follow_downtrend:SMH | long   |     20 |      8 |               551.6 |    0.75  |          1.81 |      2 |               nan   |  nan     |        nan    | fail       |
| spy_crash_buy_uptrend:SMH    | long   |     20 |     53 |               176.9 |    0.642 |          1.72 |     11 |               300.6 |    0.636 |          1.02 | fail       |
| spy_crash_buy_any:QQQ        | long   |     20 |     75 |               123.8 |    0.613 |          1.71 |     14 |               324.8 |    0.643 |          1.64 | fail       |
| spy_crash_buy_uptrend:QQQ    | long   |     20 |     53 |               135.1 |    0.698 |          1.69 |     11 |               231.4 |    0.636 |          1.66 | fail       |
| gapup_strong                 | long   |      5 |    606 |                17   |    0.515 |          1.68 |    391 |               -35.2 |    0.445 |         -1.88 | fail       |
| loud_drop                    | long   |     20 |   5584 |                 2.7 |    0.492 |          1.68 |   2444 |               -47.2 |    0.459 |         -3.43 | fail       |
| gapup_strong_uptrend         | long   |     10 |    553 |                25.2 |    0.533 |          1.68 |    341 |                -2.2 |    0.504 |         -0.08 | fail       |
| spy_rip_fade:QQQ             | short  |      5 |     36 |                98.9 |    0.611 |          1.63 |     12 |               -89.5 |    0.417 |         -0.79 | fail       |
| spy_crash_buy_uptrend:QQQ    | long   |     10 |     53 |                91.8 |    0.642 |          1.62 |     11 |               229.1 |    0.636 |          1.44 | fail       |
| spy_rip_fade:SMH             | short  |      1 |     36 |                48.2 |    0.694 |          1.58 |     12 |                98.5 |    0.417 |          1.16 | fail       |
| gapup_strong_uptrend         | long   |      5 |    553 |                15   |    0.517 |          1.56 |    341 |               -40.4 |    0.446 |         -2.15 | fail       |
| spy_rip_fade:SPY             | short  |      5 |     36 |                92.8 |    0.528 |          1.52 |     12 |               -53.1 |    0.5   |         -0.62 | fail       |
| gapup_big                    | long   |      5 |    223 |                25.1 |    0.493 |          1.5  |    134 |                -7.6 |    0.463 |          0.34 | fail       |
| spy_rip_follow_downtrend:SPY | long   |     20 |      8 |               410.3 |    0.5   |          1.5  |      2 |               nan   |  nan     |        nan    | fail       |
| gapup_any                    | long   |     10 |   2107 |                25.4 |    0.519 |          1.49 |   1158 |               -32.9 |    0.486 |         -0.59 | fail       |
| spy_rip_fade:SMH             | short  |     10 |     36 |               179.9 |    0.444 |          1.43 |     12 |              -293.9 |    0.417 |         -1.33 | fail       |
| spy_crash_buy_uptrend:SPY    | long   |     10 |     53 |                66.9 |    0.623 |          1.26 |     11 |               173.7 |    0.727 |          1.49 | fail       |
| gapdn_any                    | long   |     20 |   2538 |                -5.4 |    0.481 |          1.23 |   1261 |               -64.6 |    0.458 |         -2.98 | fail       |
| gapup_big                    | long   |     20 |    223 |                74.3 |    0.552 |          1.21 |    134 |                32.9 |    0.507 |          0.93 | fail       |
| gapup_strong                 | long   |     20 |    606 |                43.8 |    0.543 |          1.18 |    391 |                22.9 |    0.499 |          1.56 | fail       |

## 训练期 t 最低的 15 条（反向信号）

| rule                 | side   |   hold |   tr_n |   tr_mean_excess_bp |   tr_hit |   tr_t_by_day |   va_n |   va_mean_excess_bp |   va_hit |   va_t_by_day | status   |
|:---------------------|:-------|-------:|-------:|--------------------:|---------:|--------------:|-------:|--------------------:|---------:|--------------:|:---------|
| gapup_strong_uptrend | short  |      5 |    553 |               -35   |    0.454 |         -2.8  |    341 |                20.4 |    0.525 |          1.28 | fail     |
| gapup_strong         | short  |      5 |    606 |               -37   |    0.457 |         -2.93 |    391 |                15.2 |    0.529 |          1.01 | fail     |
| gapup_strong         | short  |     10 |    606 |               -59.3 |    0.441 |         -2.96 |    391 |               -18.8 |    0.486 |         -0.55 | fail     |
| loud_drop_downtrend  | long   |      1 |   2904 |               -25.4 |    0.454 |         -3.03 |   1468 |               -15.7 |    0.46  |         -2.15 | fail     |
| gapup_any            | short  |      5 |   2107 |               -28.6 |    0.476 |         -3.06 |   1158 |                10.7 |    0.511 |          0.52 | fail     |
| gapup_strong_uptrend | short  |      1 |    553 |               -25.2 |    0.458 |         -3.09 |    341 |                19   |    0.537 |         -0.06 | fail     |
| gapup_strong         | short  |      1 |    606 |               -23.2 |    0.462 |         -3.1  |    391 |                19.7 |    0.537 |          0.1  | fail     |
| gapup_any            | short  |     10 |   2107 |               -45.4 |    0.462 |         -3.23 |   1158 |                12.9 |    0.498 |         -0.29 | fail     |
| loud_drop            | short  |     20 |   5584 |               -22.7 |    0.495 |         -3.27 |   2444 |                27.2 |    0.53  |          2.66 | fail     |
| loud_rip             | short  |      1 |   4363 |               -15.1 |    0.472 |         -3.32 |   2041 |                 5.8 |    0.509 |         -0.42 | fail     |
| intraday_news_dn     | long   |      1 |   1690 |               -17.1 |    0.472 |         -3.42 |    646 |               -22.5 |    0.443 |         -1.57 | fail     |
| gapup_any            | short  |     20 |   2107 |               -64.3 |    0.447 |         -3.42 |   1155 |                -1   |    0.525 |         -0.63 | fail     |
| loud_drop_uptrend    | long   |      1 |   2674 |               -12.9 |    0.473 |         -3.52 |    992 |               -12.2 |    0.476 |         -0.84 | fail     |
| gapup_any            | short  |      1 |   2107 |               -21.3 |    0.455 |         -3.85 |   1158 |                19.9 |    0.542 |          0.11 | fail     |
| loud_drop            | long   |      1 |   5584 |               -19.4 |    0.463 |         -4.17 |   2464 |               -14.1 |    0.466 |         -1.46 | fail     |
