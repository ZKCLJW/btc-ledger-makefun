# STRATEGY.md — How the BTC Ledger bot decides

## The game

The bot starts with 1 BTC of paper money and trades ETH, SOL and RAY against BTC on
15-minute candles. Every decision is a percent of **total holdings E** (BTC balance +
positions at their latest closes): a buy spends that percent of E, a sell liquidates
that percent, each trade at least 20% of E and each fill paying a 0.3% fee at the
asset's **next** candle open. At the end every position is sold at its latest close.
The score is `final BTC × (1 − worst drawdown)`, so a deep drawdown costs exactly as
much as the gains needed to undo it. There is no shorting: "bearish" means holding
BTC. The final window (Dec 11–14) is recorded after entries close, so nothing here
is fitted to it — every parameter was chosen for robustness across the practice
window, its halves, and synthetic stress windows (time-reversed, return-inverted,
block-shuffled).

## Decision rules (per asset, independent)

The bot keeps each asset's close history and mirrors the replay's ledger itself: its
own BTC balance, position quantities and pending orders, applying fills at the next
candle's open with the 0.3% fee, exactly as the replay does. It never issues an order
the replay would reject for insufficient BTC, and never has two orders pending on one
asset. All price comparisons are exact integer arithmetic (basis points); there is no
randomness, no clock and no network, so two runs decide identically.

**Enter** (only when not holding the asset, no order pending, and no guard/cooldown
block): buy when the short momentum — close vs 6 candles (1.5 h) ago — is above
+0.8% **and** the long momentum — close vs 32 candles (8 h) ago — is positive. Size
is 40% of total holdings, 50% when the signal is strong (short momentum ≥ +1.2% and
long momentum ≥ +1.5%), clipped down to what the BTC balance can afford after
pending buys, never below the 20% minimum.

**Pyramid** (while holding): when the short momentum is ≥ +2.0% and the long
momentum is positive, add one 20% tranche, as long as that asset stays under 60% of
total holdings.

**Exit** (while holding, sell 100%): when the long momentum falls below −2.0% (the
uptrend is confirmed broken on the 8-hour view), when the close falls 6% below its
peak since entry (trailing stop), or while the drawdown guard is active. After an
exit the asset is blocked from re-entering for 4 steps (1 h) to avoid whipsawing on
the same move.

**Drawdown guard**: when the bot's own equity (BTC balance + positions at latest
closes) falls 3% below its running peak, it sells every position and blocks new
entries for 24 steps (6 h). The guard latches per episode and re-arms only after
equity recovers half the guard distance, so a flat BTC balance after a sale cannot
keep it tripped forever.

**Deliberately absent — short-momentum exits.** An early version sold when the
1.5-hour momentum turned negative. In backtesting that churned on 15-minute noise:
440-trade behaviour like the kit momentum baseline, which scores 0.62 on the practice
window. Exits run only on the slow (8-hour) view, the trailing stop and the guard.

## Why this shape

- **Few, smooth parameters.** Six numbers do the work (two lookbacks, one entry
  threshold, one exit threshold, one stop, one guard). Neighbouring values score
  within ~0.5% of each other on the practice window, so the bot is not balanced on
  a fitted edge.
- **Trade-size discipline.** The 20% minimum forces chunky trades, so the bot
  trades rarely (7 fills on the practice window) and only on confirmed trends;
  each round trip costs 0.6% in fees, which noise trading cannot repay.
- **Drawdown is half the score.** The guard and the trailing stop exist because a
  3% drawdown costs 3% of the score no matter how good the final BTC is. In a
  synthetic mirror-image crash window (practice returns negated) the bot keeps a
  0.94 score where buy-and-hold would score ~0.83.

## Practice-window backtest (local replay, house rules, exact integers)

| Bot | Score | Final BTC | Worst drawdown | Trades |
| --- | --- | --- | --- | --- |
| This bot | 1.053224 BTC | 1.081017 BTC | 2.57% | 7 |
| Kit momentum baseline | 0.620892 BTC | 0.787967 BTC | 21.20% | 440 |
| Kit hold baseline | 1.000000 BTC | 1.000000 BTC | 0.00% | 0 (no prize) |

First half of the practice window (flat/choppy): 0.981 score, 3 trades. Second half
(the +8–9% rally): 1.066 score, 3 trades. Stress windows: time-reversed 1.010,
return-inverted (crash) 0.945, block-shuffled (chop) 1.044.
