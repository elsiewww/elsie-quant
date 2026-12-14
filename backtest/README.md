# backtest/ 均线交叉 & RSI 背离回测

- 样本内 2020–2022 选参（全标的统一参数，按平均夏普），验证期 2023–至今 参数冻结。
- 策略：MA 交叉；RSI 看涨背离；三个改进版（MA+ATR 吊灯止损、背离+200 日线过滤、趋势+背离组合）。
- 指标：胜率、盈利因子、年化、最大回撤、夏普、对比买入持有。

运行（需要能访问 Yahoo Finance 的环境，例如 GitHub Actions）：

    pip install pandas numpy yfinance tabulate
    python backtest/backtest.py                               # 自己下载数据
    python backtest/backtest.py --prices-csv data/prices.csv  # 复用 quantlab 的长表数据

输出在 backtest/results/：RESULTS.md（中文汇总表）、summary.csv、results_by_ticker.csv、grid_*.csv、meta.json。
