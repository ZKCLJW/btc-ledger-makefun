# BTC Ledger Bot

An entry for the make.fun competition **BTC Ledger: Trade 14 Assets, Keep the Most BTC**
(`u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4`): a trading bot that starts with
1 BTC of paper money and trades ETH, SOL and RAY against BTC on 15-minute candles,
judged on the BTC it finishes with times one minus its worst drawdown.

## The bot

`main.py` (Python 3.13 standard library only, no network, deterministic) reads one JSON
candle line per asset per 15-minute step from stdin and answers each with exactly one
JSON decision — `{"action":"hold"}` or `{"action":"buy","pct":N}` /
`{"action":"sell","pct":N}` — flushed before the next line, exiting at EOF.

It is a per-asset multi-lookback trend follower: it buys when the 1.5-hour momentum
is above +0.8% while the 8-hour momentum is positive, sizes 40% of total holdings
(50% on a strong signal), and exits on a confirmed long-momentum reversal, a 6%
trailing stop, or a 3% equity-drawdown guard. See `STRATEGY.md` for the full rules.

## Practice-window backtest

Local replay of the kit's practice window (Dec 1–4 2026, 288 steps), implementing the
house fill rules exactly (fill at next candle open, 0.3% fee, exact integer math):

| Bot | Score | Final BTC | Worst drawdown | Trades |
| --- | --- | --- | --- | --- |
| This bot | **1.053224 BTC** | 1.081017 BTC | 2.57% | 7 |
| Kit momentum baseline | 0.620892 BTC | 0.787967 BTC | 21.20% | 440 |
| Kit hold baseline | 1.000000 BTC | 1.000000 BTC | 0.00% | 0 (no prize) |

## Run it

```sh
python3 -P -s main.py < candles.jsonl   # one decision line per input line
```

## License

MIT

[![make.fun · u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![rank](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/ZKCLJW/btc-ledger-makefun/rank.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![reward](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/ZKCLJW/btc-ledger-makefun/reward.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
