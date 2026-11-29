"""rsidiv profilinin hesap kurallari: TP1 1.5R'de yarisi + stop girise, iz suren stop yok, TP2 3R;
ayni sinyale iki kez girilmez; varsayilan ayarlar (diger profiller) eski davranisi korur."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from paper_account import PaperAccount  # noqa: E402



def account(**kw):
    d = tempfile.mkdtemp()
    base = dict(state_path=os.path.join(d, "s.json"), risk_per_trade=100, leverage=100, max_open_positions=10,
                max_portfolio_risk_pct=11, max_same_direction=6, partial_at_level=True, persist=False)
    base.update(kw)
    return PaperAccount(**base)


def rsi_account():
    return account(breakeven_r=99, partial_tp_r=1.5, partial_tp_fraction=0.5, after_partial_stop="entry", trail=False)


class TestRsiExits(unittest.TestCase):
    def test_tp1_then_tp2(self):
        a = rsi_account()
        a.open_trade("X", "BUY", entry=100, tp=115, sl=95, param_key=(3, 1.5, 0.5), signal_id="X|1")
        r = a.check_and_close("X", 108)          # 1.6R: yarisi 1.5R'den
        self.assertEqual(r["result"], "PARTIAL_TP")
        self.assertAlmostEqual(r["pnl"], 10 * 7.5)
        self.assertEqual(a.open_positions["X"].sl, 100)  # stop girise
        a.check_and_close("X", 112)                       # iz suren stop yok: stop girişte kalir
        self.assertEqual(a.open_positions["X"].sl, 100)
        r = a.check_and_close("X", 115)
        self.assertEqual(r["result"], "TP")
        self.assertAlmostEqual(r["r_multiple"], 2.25)
        self.assertEqual(r["signal_id"], "X|1")

    def test_tp1_then_breakeven(self):
        a = rsi_account()
        a.open_trade("X", "SELL", entry=100, tp=85, sl=105, param_key=(3, 1.5, 0.5))
        a.check_and_close("X", 92)
        r = a.check_and_close("X", 100)
        self.assertEqual(r["result"], "SL")
        self.assertAlmostEqual(r["r_multiple"], 0.75)
        self.assertNotIn("signal_id", r)          # bos kimlik kayda yazilmaz

    def test_stop_full_loss(self):
        a = rsi_account()
        a.open_trade("X", "BUY", entry=100, tp=115, sl=95, param_key=(3, 1.5, 0.5))
        r = a.check_and_close("X", 95)
        self.assertAlmostEqual(r["r_multiple"], -1.0)

    def test_signal_used(self):
        a = rsi_account()
        a.open_trade("X", "BUY", entry=100, tp=115, sl=95, param_key=(3, 1.5, 0.5), signal_id="X|1")
        self.assertTrue(a.signal_used("X|1"))
        a.check_and_close("X", 95)
        self.assertTrue(a.signal_used("X|1"))     # kapandiktan sonra da
        self.assertFalse(a.signal_used("X|2"))
        self.assertFalse(a.signal_used(""))

    def test_defaults_keep_old_behaviour(self):
        a = account()                               # varsayilan: stop kismi fiyatina, iz suren stop acik
        a.open_trade("X", "BUY", entry=100, tp=130, sl=95, param_key=(1, 2, 3))
        a.check_and_close("X", 108)
        self.assertEqual(a.open_positions["X"].sl, 107.5)
        a.check_and_close("X", 125)                 # iz suren stop: 100 + 25 x 0.5 = 112.5
        self.assertGreater(a.open_positions["X"].sl, 107.5)


if __name__ == "__main__":
    unittest.main()
