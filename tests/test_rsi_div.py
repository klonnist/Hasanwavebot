"""rsi_div_detector.py, RSI Uyumsuzluk Radari sitesinin JS stratejisiyle ayni sinyalleri uretiyor mu?

fixtures/rsi_div_js.json: gercek OKX mumlari (BTC/TRX/DOT 4H, WLD 1D, ETH 15m) ve sitenin
js/signals.js -> Strategy.run ciktisi (varsayilan ayarlar + gizli/EMA filtresi acik).
Calistirma: python -m unittest discover -s tests
"""
import json
import os
import sys
import unittest

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from rsi_div_detector import RsiDivParams, run_strategy, detect_rsi_div_signal, rsi  # noqa: E402

FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "rsi_div_js.json")
FLOAT_FIELDS = ("rsi1", "rsi2", "sl", "entry", "tp1", "tp2")


def params_from(js: dict) -> RsiDivParams:
    return RsiDivParams(use_hidden=bool(js.get("useHidden")), use_ema_filter=bool(js.get("useEmaFilter")))


class TestJsParity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(FIXTURE) as f:
            cls.cases = json.load(f)

    def test_signals_match_js(self):
        total = 0
        for case in self.cases:
            with self.subTest(inst=case["inst"], tf=case["tf"], params=case["params"]):
                got = run_strategy(case["candles"], params_from(case["params"]))
                exp = case["signals"]
                self.assertEqual(len(got), len(exp))
                for g, e in zip(got, exp):
                    for k in ("type", "kind", "i1", "i2", "score", "pending"):
                        self.assertEqual(g[k if k != "confirm" else "confirm"], e[k], k)
                    self.assertEqual(g["confirm"], e["confirm"])
                    for k in FLOAT_FIELDS:
                        if e[k] is None:
                            self.assertIsNone(g[k], k)
                        else:
                            self.assertAlmostEqual(g[k], e[k], delta=abs(e[k]) * 1e-9 + 1e-12, msg=k)
                total += len(exp)
        self.assertGreater(total, 100)

    def test_rsi_reference_table(self):
        closes = [44.3389, 44.0902, 44.1497, 43.6124, 44.3278, 44.8264, 45.0955, 45.4245, 45.8433, 46.0826,
                  45.8931, 46.0328, 45.614, 46.282, 46.282, 46.0028, 46.0328, 46.4116, 46.2222]
        r = rsi(closes, 14)
        self.assertIsNone(r[13])
        for i, v in zip(range(14, 19), [70.53, 66.32, 66.55, 69.41, 66.36]):
            self.assertAlmostEqual(r[i], v, delta=0.01)


class TestLiveSignal(unittest.TestCase):
    """Canli bot yalnizca onayi SON KAPANMIS mumda olan sinyali acar; olusan mum hesaba katilmaz."""

    def setUp(self):
        with open(FIXTURE) as f:
            self.case = next(c for c in json.load(f) if c["inst"] == "BTC-USDT" and not c["params"])
        self.tf_ms = 4 * 3600 * 1000

    def frame(self, candles):
        return pd.DataFrame({
            "timestamp": pd.to_datetime([c["time"] for c in candles], unit="ms", utc=True),
            "open": [c["open"] for c in candles], "high": [c["high"] for c in candles],
            "low": [c["low"] for c in candles], "close": [c["close"] for c in candles],
            "volume": [1.0] * len(candles),
        })

    def test_fresh_signal_only(self):
        candles = self.case["candles"]
        sig = self.case["signals"][-3]
        ci = sig["confirm"]
        window = candles[max(0, ci - 299): ci + 2]           # son satir = olusan (giris) mumu
        now_ms = window[-1]["time"] + 60_000                  # giris mumu acilali 1 dk
        got = detect_rsi_div_signal(self.frame(window), RsiDivParams(), self.tf_ms, now_ms)
        self.assertIsNotNone(got)
        self.assertEqual(got["direction"], sig["type"])
        self.assertEqual(got["confirm_time"], candles[ci]["time"])
        self.assertEqual(got["entry"], window[-1]["close"])
        risk = abs(got["entry"] - got["sl"])
        self.assertAlmostEqual(abs(got["tp"] - got["entry"]), 3 * risk, delta=risk * 1e-9)
        # Bir mum sonra sinyal artik taze degil
        later = candles[max(0, ci - 298): ci + 3]
        stale = detect_rsi_div_signal(self.frame(later), RsiDivParams(), self.tf_ms, later[-1]["time"] + 60_000)
        self.assertTrue(stale is None or stale["confirm_time"] != candles[ci]["time"])


if __name__ == "__main__":
    unittest.main()
