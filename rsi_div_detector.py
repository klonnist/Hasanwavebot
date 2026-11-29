"""RSI uyumsuzluk (divergence) sinyali.

RSI Uyumsuzluk Radari sitesinin (klonnist/rsi-divergence-signals) js/indicators.js,
js/divergence.js ve js/signals.js dosyalarinin BIREBIR Python portu. Kurallar:

  - RSI Wilder 14, ATR Wilder 14, EMA 200 (SMA tohumlu; yalnizca guc skoru icin).
  - Pivot: solda 5 mumdan KESIN uc, sagda 5 mumdan uc-veya-esit. Pivot ancak sagdaki
    5 mum kapaninca onaylanir (confirm = pivot + 5) -> gelecege bakma yok.
  - Ardisik iki pivot, aralarinda 5-60 mum.
    BUY : fiyat daha dusuk dip, RSI daha yuksek dip, RSI2 < 40
    SELL: fiyat daha yuksek tepe, RSI daha dusuk tepe, RSI2 > 60
  - RSI tepesi/dibi: fiyat pivotunun +-2 mum cevresindeki en uc RSI (onay mumunu gecmez).
  - SL: son swing -/+ 0.5 x ATR(onay mumu). TP1 = 1.5R, TP2 = 3R.

Esdegerlik tests/test_rsi_div.py ile JS ciktisina karsi test edilir; bir kurali
degistirirseniz iki tarafi birlikte degistirin.
"""
import math
from dataclasses import dataclass
from typing import List, Optional


@dataclass
class RsiDivParams:
    rsi_period: int = 14
    pivot_left: int = 5
    pivot_right: int = 5
    min_bars: int = 5
    max_bars: int = 60
    bull_rsi_max: float = 40.0
    bear_rsi_min: float = 60.0
    rsi_window: int = 2
    use_hidden: bool = False
    use_ema_filter: bool = False
    ema_period: int = 200
    atr_period: int = 14
    atr_mult: float = 0.5
    tp1_r: float = 1.5
    tp_mult: float = 3.0      # TP2 (R cinsinden); learner/panel "tp_x" olarak gosterir

    def key(self):
        # ogrenen ajanin anahtari (3'lu): TP2 R, TP1 R, ATR carpani
        return (round(self.tp_mult, 3), round(self.tp1_r, 3), round(self.atr_mult, 3))


# ----------------------------------------------------------------- gostergeler
def ema(values: List[float], period: int) -> List[Optional[float]]:
    out: List[Optional[float]] = [None] * len(values)
    if period <= 0 or len(values) < period:
        return out
    k = 2 / (period + 1)
    prev = sum(values[:period]) / period
    out[period - 1] = prev
    for i in range(period, len(values)):
        prev = values[i] * k + prev * (1 - k)
        out[i] = prev
    return out


def rma(values: List[float], period: int) -> List[Optional[float]]:
    out: List[Optional[float]] = [None] * len(values)
    if period <= 0 or len(values) < period:
        return out
    prev = sum(values[:period]) / period
    out[period - 1] = prev
    for i in range(period, len(values)):
        prev = (prev * (period - 1) + values[i]) / period
        out[i] = prev
    return out


def _rsi_from(avg_gain: float, avg_loss: float) -> float:
    if avg_loss == 0:
        return 50.0 if avg_gain == 0 else 100.0
    return 100 - 100 / (1 + avg_gain / avg_loss)


def rsi(closes: List[float], period: int = 14) -> List[Optional[float]]:
    n = len(closes)
    out: List[Optional[float]] = [None] * n
    if period <= 0 or n <= period:
        return out
    gain = loss = 0.0
    for i in range(1, period + 1):
        ch = closes[i] - closes[i - 1]
        if ch > 0:
            gain += ch
        else:
            loss -= ch
    avg_gain, avg_loss = gain / period, loss / period
    out[period] = _rsi_from(avg_gain, avg_loss)
    for i in range(period + 1, n):
        ch = closes[i] - closes[i - 1]
        avg_gain = (avg_gain * (period - 1) + (ch if ch > 0 else 0)) / period
        avg_loss = (avg_loss * (period - 1) + (-ch if ch < 0 else 0)) / period
        out[i] = _rsi_from(avg_gain, avg_loss)
    return out


def atr(high, low, close, period: int = 14) -> List[Optional[float]]:
    tr = []
    for i in range(len(high)):
        hl = high[i] - low[i]
        if i == 0:
            tr.append(hl)
        else:
            pc = close[i - 1]
            tr.append(max(hl, abs(high[i] - pc), abs(low[i] - pc)))
    return rma(tr, period)


# ----------------------------------------------------------------- pivot / uyumsuzluk
def find_pivots(values, left: int, right: int, kind: str):
    pivots = []
    n = len(values)
    is_low = kind == "low"
    for i in range(left, n - right):
        v = values[i]
        ok = all((v < values[j]) if is_low else (v > values[j]) for j in range(i - left, i))
        if ok:
            ok = all((v <= values[j]) if is_low else (v >= values[j]) for j in range(i + 1, i + right + 1))
        if ok:
            pivots.append({"index": i, "confirm": i + right, "price": v})
    return pivots


def rsi_extreme(rsi_vals, i: int, window: int, right: int, is_high: bool):
    lo = max(0, i - window)
    hi = min(len(rsi_vals) - 1, i + min(window, right))
    value, index = None, -1
    for j in range(lo, hi + 1):
        v = rsi_vals[j]
        if v is None:
            continue
        if value is None or (v > value if is_high else v < value):
            value, index = v, j
    return value, index


def detect_divergences(high, low, rsi_vals, p: RsiDivParams):
    divs = []
    for bullish, pivots in ((True, find_pivots(low, p.pivot_left, p.pivot_right, "low")),
                            (False, find_pivots(high, p.pivot_left, p.pivot_right, "high"))):
        for k in range(1, len(pivots)):
            p1, p2 = pivots[k - 1], pivots[k]
            dist = p2["index"] - p1["index"]
            if dist < p.min_bars or dist > p.max_bars:
                continue
            if rsi_vals[p1["index"]] is None or rsi_vals[p2["index"]] is None:
                continue
            r1, ri1 = rsi_extreme(rsi_vals, p1["index"], p.rsi_window, p.pivot_right, not bullish)
            r2, ri2 = rsi_extreme(rsi_vals, p2["index"], p.rsi_window, p.pivot_right, not bullish)
            kind = None
            if bullish:
                if p2["price"] < p1["price"] and r2 > r1 and r2 < p.bull_rsi_max:
                    kind = "regular"
                elif p.use_hidden and p2["price"] > p1["price"] and r2 < r1:
                    kind = "hidden"
            else:
                if p2["price"] > p1["price"] and r2 < r1 and r2 > p.bear_rsi_min:
                    kind = "regular"
                elif p.use_hidden and p2["price"] < p1["price"] and r2 > r1:
                    kind = "hidden"
            if kind is None:
                continue
            divs.append({"type": "BUY" if bullish else "SELL", "kind": kind,
                         "i1": p1["index"], "i2": p2["index"], "price1": p1["price"], "price2": p2["price"],
                         "rsi1": r1, "rsi2": r2, "rsi_index1": ri1, "rsi_index2": ri2,
                         "confirm": p2["confirm"]})
    divs.sort(key=lambda d: (d["confirm"], 0 if d["type"] == "BUY" else 1))
    return divs


def _js_round(x: float) -> int:
    return int(math.floor(x + 0.5))   # JS Math.round (Python round bankaci yuvarlamasi yapar)


def run_strategy(candles, p: RsiDivParams):
    """candles: [{"time","open","high","low","close"}] YALNIZCA kapanmis mumlar, eskiden yeniye.
    signals.js -> Strategy.run ile ayni sinyal listesini dondurur."""
    n = len(candles)
    o = [c["open"] for c in candles]
    h = [c["high"] for c in candles]
    l = [c["low"] for c in candles]
    c_ = [c["close"] for c in candles]
    rsi_vals = rsi(c_, p.rsi_period)
    atr_vals = atr(h, l, c_, p.atr_period)
    ema_vals = ema(c_, p.ema_period)
    signals = []
    for d in detect_divergences(h, l, rsi_vals, p):
        ci = d["confirm"]
        ei = ci + 1
        a = atr_vals[ci]
        if a is None or not a > 0:
            continue
        is_buy = d["type"] == "BUY"
        e = ema_vals[ci]
        trend_up = None if e is None else c_[ci] > e
        if p.use_ema_filter and (trend_up is None or is_buy != trend_up):
            continue
        sl = d["price2"] - p.atr_mult * a if is_buy else d["price2"] + p.atr_mult * a
        rsi_diff = abs(d["rsi2"] - d["rsi1"])
        price_diff_atr = abs(d["price2"] - d["price1"]) / a
        aligned = None if trend_up is None else (is_buy == trend_up)
        score = _js_round(min(rsi_diff / 10, 1) * 40 + min(price_diff_atr / 2, 1) * 30
                          + (15 if aligned is None else 30 if aligned else 0))
        sig = dict(d)
        sig.update({"confirm_time": candles[ci]["time"], "atr": a, "sl": sl, "score": score,
                    "entry_index": ei, "pending": ei >= n, "entry": None, "tp1": None, "tp2": None})
        if ei < n:
            set_entry(sig, o[ei], p)
        signals.append(sig)
    return signals


def set_entry(sig, entry: float, p: RsiDivParams):
    is_buy = sig["type"] == "BUY"
    risk = entry - sig["sl"] if is_buy else sig["sl"] - entry
    sig["entry"] = entry
    sig["risk"] = risk
    sig["valid"] = risk > 0
    if risk > 0:
        sgn = 1 if is_buy else -1
        sig["tp1"] = entry + sgn * p.tp1_r * risk
        sig["tp2"] = entry + sgn * p.tp_mult * risk
    return sig


# ----------------------------------------------------------------- canli bot icin
def detect_rsi_div_signal(df, params: RsiDivParams, timeframe_ms: int, now_ms: int) -> Optional[dict]:
    """Canli tarama: ONAYI SON KAPANMIS MUMDA olan (taze) sinyali dondurur, yoksa None.

    df: ccxt mumlari (timestamp, open, high, low, close); son satir hala olusmakta olan
    mum olabilir -- o mum sinyal hesabina katilmaz, giris fiyati olarak onun son fiyati
    (= anlik fiyat) kullanilir. TP2 ve kismi kar (TP1) gercek giris fiyatina gore
    yeniden hesaplanir (site: setEntry)."""
    if len(df) < 50:
        return None
    rows = []
    for r in df.itertuples():
        t = int(r.timestamp.timestamp() * 1000)
        rows.append({"time": t, "open": float(r.open), "high": float(r.high), "low": float(r.low), "close": float(r.close)})
    live_price = rows[-1]["close"]
    closed = [r for r in rows if r["time"] + timeframe_ms <= now_ms]
    if len(closed) < 50:
        return None
    sigs = [s for s in run_strategy(closed, params) if s["confirm"] == len(closed) - 1]
    if not sigs:
        return None
    sig = max(sigs, key=lambda s: s["score"])
    set_entry(sig, live_price, params)
    if not sig["valid"]:
        return None
    sig["direction"] = sig["type"]
    sig["tp"] = sig["tp2"]
    return sig
