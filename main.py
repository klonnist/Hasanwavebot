"""
Elliott Wave Dalga-3 Ogrenen Ajan (OKX) -- SANAL (paper trading), COKLU-COIN
==============================================================================
Bu ajan GERCEK PARA KULLANMAZ. OKX'ten canli veri okur, populer coin
listesindeki HER coin icin ayri ayri Elliott Wave Dalga 1-2-3 kurulumu
arar, ORTAK bir sanal hesap uzerinden (varsayilan 10.000 USDT) BUY/SELL
pozisyonu "acar", TP/SL'e carpinca kapatir ve sonuca gore hangi parametre
kombinasyonunun daha iyi calistigini ogrenir.

Kurulum
-------
    pip install -r requirements.txt

Kullanim
--------
    # Varsayilan populer coin listesiyle, 10.000 USDT sanal bakiye
    python main.py

    # Kendi coin listeni belirle
    python main.py --symbols BTC/USDT,ETH/USDT,SOL/USDT

    # Tek dongu (test / debug icin)
    python main.py --once

Ogrenilen veriler ve islem gecmisi ./data/ klasorunde JSON olarak saklanir,
boylece ajani durdurup tekrar baslattiginda hafizasi kaybolmaz.

ONEMLI: Bu script hicbir zaman gercek emir gondermez. Sadece simulasyon
yapar ve sinyal/sonuc yazdirir. Yatirim tavsiyesi degildir.
"""
import argparse
import os
import time
from datetime import datetime, timezone

import ccxt

from data_feed import build_exchange, fetch_ohlcv, fetch_ohlcv_since, fetch_last_price, fetch_funding_rate, load_or_refresh_universe
from wave_detector import (
    zigzag_pivots, detect_wave3_setup, build_signal_levels, atr_pct, WaveParams,
    wave1_has_internal_structure, higher_timeframe_trend,
)
from vwap_detector import detect_vwap_signal, VwapParams
from rsi_div_detector import detect_rsi_div_signal, RsiDivParams

# Her islem zaman diliminin trend teyidi icin baktigi "bir ust derece"
# zaman dilimi -- knowledge_base.md'deki derece hiyerarsisi ilkesinin
# (Grand Supercycle...Minuette gibi) basitlestirilmis, iki-kademeli hali.
HIGHER_TIMEFRAME = {
    "15m": "4h",
    "4h": "1d",
    "1d": "1w",
}
from paper_account import PaperAccount
from learner import Learner, PooledLearner
from telegram_notify import send_telegram, telegram_enabled

# Populer coinler (OKX'te USDT paritesi olan, yuksek islem hacimli basliklar).
# Futures/swap modunda calisirken sembollere otomatik olarak ":USDT" eklenir.
POPULAR_COINS = [
    "BTC/USDT",
    "ETH/USDT",
    "SOL/USDT",
    "XRP/USDT",
    "BNB/USDT",
    "DOGE/USDT",
    "ADA/USDT",
    "AVAX/USDT",
    "LINK/USDT",
    "ETHFI/USDT",
    "NEAR/USDT",
]


def log(msg: str):
    ts = datetime.now(timezone.utc).isoformat(timespec="seconds")
    print(f"[{ts}] {msg}")


def normalize_symbol(symbol: str, market: str) -> str:
    """swap modunda OKX perpetual formatina (BASE/QUOTE:QUOTE) cevirir."""
    if market == "swap" and ":" not in symbol:
        quote = symbol.split("/")[-1]
        return f"{symbol}:{quote}"
    return symbol


def _display_symbol(symbol: str) -> str:
    """Bildirimlerde okunabilirlik icin swap sembolundeki tekrar eden
    kisim atilir (orn. 'PENGU/USDT:USDT' -> 'PENGU/USDT')."""
    return symbol.split(":")[0]


def _leveraged_pct(entry: float, price: float, direction: str, leverage: float) -> float:
    """Fiyat bu seviyeye ulasirsa, kaldirac sonrasi marjin uzerinden
    kazanc/kayip yuzdesini dondurur (isaretli: + kazanc, - kayip)."""
    raw = (price - entry) / entry if direction == "BUY" else (entry - price) / entry
    return raw * 100 * leverage


def _find_wave_setup(df, params: WaveParams, symbol, timeframe, exchange=None):
    """Elliott Wave Dalga-3 kurulumu arar (trend takip eden strateji).

    Uc asamali dogrulama yapar (eskiden sadece 1. asama vardi):
      1) Pivot bazli 0-1-2 kurulumu + retrace araligi (detect_wave3_setup)
      2) Dalga 1'in gercekten ic yapisi olan (impulsif) bir hareket olup
         olmadigi (wave1_has_internal_structure) -- rastgele tek bacakli
         sicramalarin "dalga 1" sanilmasini engeller.
      3) Ust zaman diliminde trend, sinyal yonuyle celisiyor mu
         (higher_timeframe_trend) -- knowledge_base.md'nin "once buyuk
         resim" ilkesi.
    """
    vol_pct = atr_pct(df)
    effective_dev_pct = max(params.deviation_pct * vol_pct, 0.05)
    pivots = zigzag_pivots(df, deviation_pct=effective_dev_pct)
    setup = detect_wave3_setup(pivots, params)

    if setup is None:
        log(f"{symbol} {timeframe} | atr_x={params.deviation_pct} (atr%={vol_pct:.2f} -> "
            f"esik%={effective_dev_pct:.2f}) tp_x={params.tp_mult} -> gecerli kurulum yok.")
        return None

    if not wave1_has_internal_structure(df, setup["p0"], setup["p1"], effective_dev_pct):
        log(f"{symbol} {timeframe} | dalga 1 adayinin ic yapisi yetersiz (tek bacakli sicrayis "
            f"olabilir) -> atlaniyor.")
        return None

    higher_tf = HIGHER_TIMEFRAME.get(timeframe)
    if exchange is not None and higher_tf is not None:
        try:
            df_htf = fetch_ohlcv(exchange, symbol, higher_tf, limit=60)
            trend = higher_timeframe_trend(df_htf)
        except Exception as e:
            log(f"{symbol} {timeframe} | ust zaman dilimi ({higher_tf}) verisi alinamadi, "
                f"trend filtresi atlaniyor: {e}")
            trend = None
        if trend is not None:
            if setup["direction"] == "BUY" and trend == "down":
                log(f"{symbol} {timeframe} | BUY sinyali ama ust zaman dilimi ({higher_tf}) "
                    f"trendi asagi -> atlaniyor.")
                return None
            if setup["direction"] == "SELL" and trend == "up":
                log(f"{symbol} {timeframe} | SELL sinyali ama ust zaman dilimi ({higher_tf}) "
                    f"trendi yukari -> atlaniyor.")
                return None

    last_close = float(df["close"].iloc[-1])
    entry, tp, sl = build_signal_levels(setup, params, last_close)
    extra = f"param(atr_x={params.deviation_pct}, tp_x={params.tp_mult}) | dalga2 retrace=%{setup['retrace_pct']:.1f}"
    return setup["direction"], entry, tp, sl, extra


def _find_vwap_setup(df, params: VwapParams, symbol, timeframe, exchange=None):
    """VWAP'tan asiri sapip geri donen fiyat arar (ortalamaya donus stratejisi)."""
    sig = detect_vwap_signal(df, params)
    if sig is None:
        log(f"{symbol} {timeframe} | band_x={params.band_mult} tp_x={params.tp_mult} -> gecerli VWAP kurulumu yok.")
        return None
    extra = f"param(band_x={params.band_mult}, tp_x={params.tp_mult}) | vwap_z={sig['z']:.2f} vwap={sig['vwap']:.6f}"
    return sig["direction"], sig["entry"], sig["tp"], sig["sl"], extra


_TF_MS_ALL = {"1m": 60_000, "5m": 300_000, "15m": 900_000, "1h": 3_600_000, "4h": 14_400_000, "1d": 86_400_000}


def _find_rsidiv_setup(df, params: RsiDivParams, symbol, timeframe, exchange=None):
    """RSI uyumsuzlugu (RSI Uyumsuzluk Radari sitesiyle ayni kurallar). Yalnizca onayi SON KAPANMIS
    mumda olan sinyal; giris anlik fiyattan, TP = 3R (kismi kar 1.5R'de profil ayarlarindan)."""
    now_ms = int(time.time() * 1000)
    sig = detect_rsi_div_signal(df, params, _TF_MS_ALL[timeframe], now_ms)
    if sig is None:
        log(f"{symbol} {timeframe} | taze RSI uyumsuzlugu yok.")
        return None
    sig_id = f"{symbol}|{sig['confirm_time']}"
    extra = (f"rsi {sig['rsi1']:.1f}->{sig['rsi2']:.1f} | fiyat {sig['price1']:.6g}->{sig['price2']:.6g} "
             f"| skor={sig['score']} | sinyal={sig_id}")
    return sig["direction"], sig["entry"], sig["tp"], sig["sl"], extra, sig_id


STRATEGY_FINDERS = {
    "wave": _find_wave_setup,
    "vwap": _find_vwap_setup,
    "rsidiv": _find_rsidiv_setup,
}


def try_open_position(exchange, symbol, timeframe, limit, learner: Learner, account: PaperAccount, strategy: str,
                       notify: bool = False):
    """Bu sembolde acik pozisyon yoksa secilen stratejiye gore yeni bir kurulum arar ve sanal islem acar."""
    if account.has_open_position(symbol) or not account.can_open_new():
        return

    params = learner.select(symbol)
    df = fetch_ohlcv(exchange, symbol, timeframe, limit=limit)

    finder = STRATEGY_FINDERS[strategy]
    found = finder(df, params, symbol, timeframe, exchange=exchange)
    if found is None:
        return
    direction, entry, tp, sl, extra = found[:5]
    signal_id = found[5] if len(found) > 5 else ""
    if signal_id and account.signal_used(signal_id):
        log(f"{symbol} {timeframe} | bu sinyalle zaten islem acildi ({signal_id}) -> atlaniyor.")
        return

    # TP/SL seviyeleri bir pivot/referans noktasina gore hesaplaniyor ama entry,
    # o anki (daha guncel) son kapanis fiyati -- fiyat referanstan bu yana TP
    # seviyesini zaten gecmis/asmissa entry, TP'nin "yanlis" tarafinda kalabilir
    # (orn. BUY'da tp < entry). Boyle bir kurulumu acarsak, fiyat bir tik bile
    # hareket etmeden "TP'ye carpti" diye kapanir ama gercekte zararla kapanir.
    # Bu tutarsiz etiketlemeyi onlemek icin gecersiz kurulumlari eliyoruz.
    valid = (sl < entry < tp) if direction == "BUY" else (tp < entry < sl)
    if not valid:
        log(f"{symbol} {timeframe} | gecersiz kurulum (entry TP/SL disinda: "
            f"entry={entry:.6f} tp={tp:.6f} sl={sl:.6f}) -> atlaniyor.")
        return

    pos = account.open_trade(
        symbol=symbol, side=direction, entry=entry, tp=tp, sl=sl,
        param_key=params.key(), signal_id=signal_id,
    )
    if pos:
        # Sabit risk modunda "kaldirac/margin" sadece teminat muhasebesi icin (anlamsiz ve
        # yaniltici, orn. 100x); asil bilgi pozisyon buyuklugu ve riskidir.
        size_str = (f"pozisyon={pos.notional:.0f} USDT risk={pos.risk_amount:.0f} USDT" if account.risk_per_trade > 0
                    else f"kaldirac={pos.leverage}x margin={pos.margin:.2f}")
        log(f">>> SANAL ISLEM ACILDI ({strategy}): {direction} {symbol} | entry={entry:.6f} "
            f"tp={tp:.6f} sl={sl:.6f} | {size_str} | {extra}")
        if notify:
            emoji = "📈" if direction == "BUY" else "📉"
            # Sabit risk modunda bookkeeping kaldiraci (orn. 100x) ile yuzde hesaplamak anlamsiz:
            # sadece fiyat hareketi yuzdesi (kaldirac 1x) gosterilir.
            pct_lev = 1.0 if account.risk_per_trade > 0 else pos.leverage
            tp_pct = _leveraged_pct(entry, tp, direction, pct_lev)
            sl_pct = _leveraged_pct(entry, sl, direction, pct_lev)
            send_telegram(
                f"{emoji} <b>{direction} {_display_symbol(symbol)}</b>  ({strategy.upper()})\n\n"
                f"Giriş  <code>{entry:.6f}</code>\n"
                f"Hedef  <code>{tp:.6f}</code>   ({tp_pct:+.1f}%)\n"
                f"Stop   <code>{sl:.6f}</code>   ({sl_pct:+.1f}%)\n\n"
                + (f"Pozisyon {pos.notional:.0f} USDT · risk {pos.risk_amount:.0f} USDT (1R)" if account.risk_per_trade > 0
                   else f"{pos.leverage:g}x kaldıraç · {pos.margin:.0f} USDT marjin")
            )


def _candle_check_order(side, high, low):
    """Bir mum icinde once ALEYHTE (SL'i tetikleyebilecek), sonra LEHTE
    (TP'yi tetikleyebilecek) ucu dondurur -- ayni mumda ikisi de mumkunse
    kotumser (SL once) varsayimla kontrol edilmis olur."""
    return (low, high) if side == "BUY" else (high, low)


def _handle_close_event(result, symbol, strategy, learner: Learner, account: PaperAccount, notify: bool):
    """check_and_close'dan donen tek bir olayi (None / PARTIAL_TP / TP / SL) isler:
    loglar, ogrenen ajani gunceller, Telegram bildirimi gonderir."""
    if result is None:
        return

    if result["result"] == "PARTIAL_TP":
        log(f"~~~ KISMI KAR ALINDI: {result['side']} {symbol} | fiyat={result['exit']:.6f} "
            f"| kismi_pnl={result['pnl']} USDT | yeni bakiye={result['balance_after']} USDT "
            f"| kalan pozisyon trailing stop ile devam ediyor")
        if notify:
            send_telegram(
                f"💰 <b>{result['side']} {_display_symbol(symbol)}</b> — kısmi kâr  ({strategy.upper()})\n\n"
                f"Fiyat  <code>{result['exit']:.6f}</code>\n"
                f"Kısmi K/Z  {result['pnl']:+.2f} USDT\n\n"
                f"Kalan pozisyon trailing stop ile devam ediyor"
            )
        return

    # Kazanma/kayip/basabas GERCEK pnl isaretine gore: trailing stop kar
    # durumundayken tetiklenirse (result=="SL" olsa bile) bu bir kazanctir; ama
    # SL tam basabas seviyesinden (pnl==0) tetiklenirse bu ne kazanc ne kayiptir --
    # "kazanc" sayilirsa kazanma orani yaniltici sekilde sisirilmis olur.
    if result["pnl"] > 0:
        outcome = "win"
    elif result["pnl"] == 0:
        outcome = "breakeven"
    else:
        outcome = "loss"
    learner.update(result["symbol"], tuple(result["param_key"]), reward=result["r_multiple"], outcome=outcome)

    sonuc_str = {"win": "KAZANC", "breakeven": "BASABAS", "loss": "KAYIP"}[outcome]
    sonuc_str += f" ({result['result']})"
    partial_str = " (kismi kar alinmisti)" if result.get("partial_taken") else ""
    log(f"<<< SANAL ISLEM KAPANDI: {sonuc_str}{partial_str} | {result['side']} {result['symbol']} "
        f"| toplam_pnl={result['pnl']} USDT | funding={result['funding_paid']} USDT | R={result['r_multiple']} "
        f"| yeni bakiye={result['balance_after']} USDT")
    if notify:
        emoji = {"win": "✅", "breakeven": "➖", "loss": "❌"}[outcome]
        partial_note = " · kısmi kâr sonrası" if result.get("partial_taken") else ""
        pnl_pct = (result["pnl"] / account.trade_margin * 100) if account.trade_margin else 0.0
        send_telegram(
            f"{emoji} <b>{result['side']} {_display_symbol(result['symbol'])}</b>{partial_note}  ({strategy.upper()})\n\n"
            f"Giriş  <code>{result['entry']:.6f}</code>\n"
            f"Çıkış  <code>{result['exit']:.6f}</code>\n"
            f"Sonuç  {result['pnl']:+.2f} USDT  ({pnl_pct:+.1f}%)\n\n"
            f"Yeni bakiye: {result['balance_after']:.2f} USDT"
        )


def try_close_position(exchange, symbol, learner: Learner, account: PaperAccount, strategy: str,
                        notify: bool = False):
    """Bu sembolde acik pozisyon varsa funding'i isler, TP/SL kontrolu yapar.

    Taramalar arasi 15 dakika var; sadece "su anki" fiyata bakarsak, fiyat
    bu surede TP/SL'e degip GERI DONMUS olsa bile (kisa surели bir "igne")
    bunu hic gormeyiz -- gercek bir borsada stop emri o an tetiklenirdi.
    Bunu onlemek icin son taramadan bu yana olusan 1 dakikalik mumlarin
    HEPSININ yuksek/dusuk degerlerini sirayla kontrol ediyoruz, sadece son
    kapanisi degil.
    """
    if not account.has_open_position(symbol):
        return

    try:
        funding_rate = fetch_funding_rate(exchange, symbol)
        account.accrue_funding(symbol, funding_rate)
    except Exception as e:
        log(f"{symbol}: funding orani alinamadi (atlaniyor): {e}")

    pos0 = account.open_positions[symbol]
    side = pos0.side
    # --- Kacirilan zamani telafi: son kontrolden (ilk seferde acilistan) beri gecen TUM 5 dakikalik mumlari
    # sirayla isle. GitHub'in zamanlanmis calismalari saatlerce gecikebildigi icin yalniz son 20 dakikaya
    # bakmak, aradaki TP/stop dokunuslarini hic gormuyordu (ve bot sonunda fiyat cok uzaktayken kapatiyordu).
    # Giris aninda hala oluşmakta olan mum atlanir (giristen ONCEKI fiyat hareketi stopu tetiklememeli).
    # resume_ms: 1dk mumlar bu andan itibaren islenir (acilis/son kontrolden sonraki ilk TAM dakika; asagidaki
    # bosluk telafisi ilerledikce o da ilerler -- ayni fiyat hareketi, sonradan tasinan stopla tekrar islenmesin).
    resume_dt = datetime.fromisoformat(pos0.last_check_time or pos0.open_time)
    resume_ms = (int(resume_dt.timestamp() * 1000) // 60_000 + 1) * 60_000
    try:
        since_dt = datetime.fromisoformat(pos0.last_check_time or pos0.open_time)
        gap_s = (datetime.now(timezone.utc) - since_dt).total_seconds()
        if gap_s > 20 * 60:
            tf_c = "5m" if gap_s <= 20 * 3600 else "15m"
            step_ms = {"5m": 300_000, "15m": 900_000}[tf_c]
            since_ms = int(since_dt.timestamp() * 1000)
            first_full = (since_ms // step_ms + 1) * step_ms          # since'ten sonraki ilk TAM mum
            gap_candles = fetch_ohlcv_since(exchange, symbol, tf_c, first_full)
            log(f"{symbol}: {gap_s/3600:.1f} saatlik bosluk telafi ediliyor ({len(gap_candles)} adet {tf_c} mum)")
            for row in gap_candles.itertuples():
                if not account.has_open_position(symbol):
                    break
                # tamamlanmamis (hala olusmakta olan) mumu atla; son 1dk'lik mumlar zaten asagida islenecek
                if row.timestamp.timestamp() * 1000 + step_ms > time.time() * 1000:
                    continue
                adv, fav = _candle_check_order(side, row.high, row.low)
                real_now = account.now_fn
                account.now_fn = lambda t=row.timestamp: t.to_pydatetime()   # kayitlara mumun (gercek) zamani yazilsin
                try:
                    for p in (adv, fav):
                        if not account.has_open_position(symbol):
                            break
                        rr = account.check_and_close(symbol, p)
                        if rr is not None:
                            _handle_close_event(rr, symbol, strategy, learner, account, notify)
                finally:
                    account.now_fn = real_now
                resume_ms = max(resume_ms, int(row.timestamp.timestamp() * 1000) + step_ms)
            if not account.has_open_position(symbol):
                return
    except Exception as e:
        log(f"{symbol}: gecmis mumlar telafi edilemedi (sadece son mumlara bakilacak): {e}")

    try:
        candles = fetch_ohlcv(exchange, symbol, "1m", limit=30)
        # Son N dakikanin tamami degil: yalniz henuz islenmemis mumlar. Aksi halde 15 dk'da bir calisirken
        # giristen ONCEKI fiyat hareketi yeni pozisyonu stopa/hedefe dusuruyordu.
        candles = candles[candles["timestamp"] >= datetime.fromtimestamp(resume_ms / 1000, timezone.utc)]
    except Exception as e:
        log(f"{symbol}: 1dk mum verisi alinamadi, sadece anlik fiyat kontrol edilecek: {e}")
        candles = None

    last_result = None
    if candles is not None and len(candles) > 0:
        for row in candles.itertuples():
            if not account.has_open_position(symbol):
                break
            adverse, favorable = _candle_check_order(side, row.high, row.low)

            r = account.check_and_close(symbol, adverse)
            if r is not None:
                _handle_close_event(r, symbol, strategy, learner, account, notify)
                last_result = r
            if r is not None and r["result"] in ("TP", "SL"):
                continue  # pozisyon tamamen kapandi, bu mumda baska kontrole gerek yok

            if account.has_open_position(symbol):
                r2 = account.check_and_close(symbol, favorable)
                if r2 is not None:
                    _handle_close_event(r2, symbol, strategy, learner, account, notify)
                    last_result = r2

        if account.has_open_position(symbol):
            last_close = float(candles["close"].iloc[-1])
            r3 = account.check_and_close(symbol, last_close)
            if r3 is not None:
                _handle_close_event(r3, symbol, strategy, learner, account, notify)
                last_result = r3
    else:
        last_price = fetch_last_price(exchange, symbol)
        last_result = account.check_and_close(symbol, last_price)
        _handle_close_event(last_result, symbol, strategy, learner, account, notify)

    if account.has_open_position(symbol):
        pos = account.open_positions[symbol]
        pos.last_check_time = datetime.now(timezone.utc).isoformat(timespec="seconds")   # sonraki calisma buradan devam eder
        account.save()
        sign = "+" if pos.unrealized_pnl >= 0 else ""
        durum = []
        if pos.breakeven_done:
            durum.append("basabas")
        if pos.partial_tp_done:
            durum.append("kismi-alindi+trailing")
        durum_str = f" [{', '.join(durum)}]" if durum else ""
        log(f"Pozisyon acik: {pos.side} {symbol} | entry={pos.entry:.6f} "
            f"guncel={pos.last_price:.6f} | anlik_kz={sign}{pos.unrealized_pnl:.2f} USDT (R={pos.unrealized_r:.2f}) "
            f"| tp={pos.tp:.6f} sl={pos.sl:.6f}{durum_str}")


def print_report(account: PaperAccount, learner: Learner, symbols):
    s = account.stats()
    print("-" * 70)
    print(f"SANAL HESAP OZETI  | izlenen_coin={len(symbols)} acik_pozisyon={s['open_positions']} "
          f"islem={s['trades']} kazanma_orani=%{s['win_rate']} basabas={s['breakeven']} toplam_pnl={s['total_pnl']} "
          f"anlik_kz={s['unrealized_pnl']} funding_maliyeti={s['funding_total']} "
          f"bakiye={s['balance']} USDT")
    if account.open_positions:
        print("Acik pozisyonlar: " + ", ".join(
            f"{sym}({p.side})" for sym, p in account.open_positions.items()))
    print("Ogrenilen en iyi parametre kombinasyonlari:")
    print(learner.leaderboard())
    print("-" * 70)


def run_cycle(exchange, symbols, timeframe, limit, learner, account, strategy, notify=False):
    # Acik pozisyonu olan ama --symbols listesinden sonradan cikarilmis bir coin
    # (orn. kotu performans yuzunden listeden kaldirilan bir coin) hic
    # izlenmeden SONSUZA KADAR acik kalmasin diye, tarama listesine acik
    # pozisyonlari da ekliyoruz -- YENI pozisyon yine de sadece asil
    # `symbols` listesindeki coinler icin acilir (asagidaki `elif`).
    scan_symbols = list(dict.fromkeys(list(symbols) + list(account.open_positions.keys())))
    for symbol in scan_symbols:
        try:
            if account.has_open_position(symbol):
                try_close_position(exchange, symbol, learner, account, strategy, notify=notify)
            elif symbol in symbols:
                try_open_position(exchange, symbol, timeframe, limit, learner, account, strategy, notify=notify)
        except ccxt.NetworkError as e:
            log(f"{symbol}: ag hatasi, tekrar denenecek: {e}")
        except ccxt.ExchangeError as e:
            log(f"{symbol}: borsa hatasi: {e}")
        except Exception as e:
            log(f"{symbol}: beklenmeyen hata: {e}")


def main():
    parser = argparse.ArgumentParser(description="Elliott Wave Dalga-3 Ogrenen Ajan (OKX, SANAL/paper trading, coklu-coin)")
    parser.add_argument("--symbols", default=",".join(POPULAR_COINS),
                         help="Virgulle ayrilmis coin listesi, orn: BTC/USDT,ETH/USDT,SOL/USDT")
    parser.add_argument("--strategy", default="wave", choices=["wave", "vwap", "rsidiv"],
                         help="wave = Elliott Wave dalga-3 (trend takip), vwap = VWAP'a donus (mean-reversion), "
                              "rsidiv = RSI uyumsuzlugu (RSI Uyumsuzluk Radari kurallari)")
    parser.add_argument("--timeframe", default="1h")
    parser.add_argument("--market", default="swap", choices=["swap", "spot"])
    parser.add_argument("--limit", type=int, default=300)
    parser.add_argument("--interval", type=int, default=60, help="Her tam tarama arasi bekleme (saniye)")
    parser.add_argument("--balance", type=float, default=10000.0, help="Baslangic sanal bakiye (USDT, TUM coinler icin ORTAK)")
    parser.add_argument("--trade-margin", type=float, default=500.0,
                         help="Her islemde kullanilacak SABIT teminat (USDT); pozisyon buyuklugu "
                              "bu tutar x kaldirac olarak hesaplanir (bakiye yuzdesi degil)")
    parser.add_argument("--leverage", type=float, default=1.0, help="Sanal pozisyonlarda kullanilacak kaldirac (orn. 10 = 10x)")
    parser.add_argument("--max-open", type=int, default=5, help="Ayni anda acik olabilecek en fazla pozisyon sayisi")
    parser.add_argument("--max-portfolio-risk-pct", type=float, default=8.0,
                         help="Tum acik pozisyonlarin TOPLAM riskinin bakiyeye orani ust siniri "
                              "(korelasyonlu coinlerin ayni anda vurmasina karsi)")
    parser.add_argument("--max-same-direction", type=int, default=3,
                         help="Ayni anda ayni yonde (hepsi BUY veya hepsi SELL) acik olabilecek en fazla pozisyon "
                              "sayisi (piyasa genelinin tek yonlu hareketinde toplu vurulma riskine karsi)")
    parser.add_argument("--no-partial-at-level", action="store_true",
                         help="ESKI davranis: kismi kar gozlenen fiyattan (mum ucu) alinir ve TP once kontrol edilmez. "
                              "Varsayilan: kismi kar tam partial-tp-r seviyesinden, TP o seviyeden yakinsa TP once dolar.")
    parser.add_argument("--breakeven-r", type=float, default=1.0,
                         help="Bu R'a ulasinca SL basabasa (giris fiyatina) cekilir")
    parser.add_argument("--partial-tp-r", type=float, default=1.5,
                         help="Bu R'a ulasinca pozisyonun bir kismi kapatilir (kismi kar alma)")
    parser.add_argument("--partial-tp-fraction", type=float, default=0.5,
                         help="Kismi kar alirken kapatilacak oran (0.5 = pozisyonun yarisi)")
    parser.add_argument("--trail-giveback-pct", type=float, default=0.5,
                         help="Kismi alindiktan sonra, SL kazancin en fazla bu oranini geri verecek sekilde takip eder")
    parser.add_argument("--after-partial-stop", default="fill", choices=["fill", "entry"],
                         help="Kismi kardan sonra stop: fill = kismi kar fiyatina (varsayilan), entry = giris fiyatina")
    parser.add_argument("--no-trail", action="store_true",
                         help="Kismi kardan sonra iz suren stop kapali (kalan pozisyon TP'yi ya da stopu bekler)")
    parser.add_argument("--epsilon", type=float, default=0.25, help="Ogrenen ajanin kesif (explore) orani")
    parser.add_argument("--data-dir", default="./data", help="Ogrenme/islem gecmisi kayit klasoru")
    parser.add_argument("--once", action="store_true", help="Tek tam tarama yap ve cik (debug icin)")
    parser.add_argument("--report-every", type=int, default=10, help="Kac taramada bir ozet rapor yazdirilsin")
    parser.add_argument("--telegram-notify", action="store_true",
                         help="Islem acilis/kapanis/kismi-kar sinyallerini Telegram'a gonder "
                              "(TELEGRAM_BOT_TOKEN ve TELEGRAM_CHAT_ID ortam degiskenleri gerekir)")
    parser.add_argument("--top-n", type=int, default=0,
                         help="> 0 ise --symbols yerine OKX USDT-M swap'larindan 24s hacme gore ilk N KRIPTO "
                              "coin taranir (hisse/ETF/emtia perp'leri ve yeni listelemeler haric); sadece swap")
    parser.add_argument("--universe-file", default="./data/universe_top50.json",
                         help="--top-n evreninin onbellek dosyasi (profiller ayni listeyi paylasir, gunluk yenilenir)")
    parser.add_argument("--risk-per-trade", type=float, default=0.0,
                         help="> 0 ise SABIT RISK modu: her islem 1R = bu kadar USDT riskler, pozisyon stop "
                              "mesafesine gore boyutlanir (--trade-margin kullanilmaz); SL tam -1R'dir")
    parser.add_argument("--min-sl-pct", type=float, default=0.0,
                         help="Sabit risk modunda stop mesafesi (giris fiyatinin %%'si) bundan darsa sinyal atlanir")
    parser.add_argument("--max-sl-pct", type=float, default=0.0,
                         help="Sabit risk modunda stop mesafesi (giris fiyatinin %%'si) bundan genisse sinyal atlanir "
                              "(0 = kapali)")
    parser.add_argument("--pooled-learning", action="store_true",
                         help="Ogrenen ajan tum coinlerin sonuclarini tek istatistikte toplar (genis evrenler icin)")
    args = parser.parse_args()

    if args.top_n > 0 and args.market != "swap":
        parser.error("--top-n sadece --market swap ile kullanilabilir")

    exchange = build_exchange(args.market)
    if args.top_n > 0:
        symbols = load_or_refresh_universe(exchange, args.universe_file, n=args.top_n)
    else:
        symbols = [normalize_symbol(s.strip(), args.market) for s in args.symbols.split(",") if s.strip()]

    account = PaperAccount(
        state_path=f"{args.data_dir}/account_state.json",
        starting_balance=args.balance,
        trade_margin=args.trade_margin,
        max_open_positions=args.max_open,
        leverage=args.leverage,
        max_portfolio_risk_pct=args.max_portfolio_risk_pct,
        max_same_direction=args.max_same_direction,
        breakeven_r=args.breakeven_r,
        partial_tp_r=args.partial_tp_r,
        partial_tp_fraction=args.partial_tp_fraction,
        trail_giveback_pct=args.trail_giveback_pct,
        partial_at_level=not args.no_partial_at_level,
        risk_per_trade=args.risk_per_trade,
        min_sl_pct=args.min_sl_pct,
        max_sl_pct=args.max_sl_pct,
        after_partial_stop=args.after_partial_stop,
        trail=not args.no_trail,
    )
    learner_cls = PooledLearner if args.pooled_learning else Learner
    learner = learner_cls(state_path=f"{args.data_dir}/learner_state.json", epsilon=args.epsilon, strategy=args.strategy)

    log(f"Ajan baslatildi | strateji={args.strategy} | market={args.market} | {len(symbols)} coin izleniyor: {', '.join(symbols)}")
    sizing = (f"sabit_risk_1R={args.risk_per_trade} USDT (stop araligi=%{args.min_sl_pct}-%{args.max_sl_pct or 'sinirsiz'})"
              if args.risk_per_trade > 0
              else f"islem_basina_teminat={args.trade_margin} USDT")
    log(f"Sanal bakiye={account.balance} USDT | {sizing} | kaldirac={args.leverage}x "
        f"| max_ayni_anda_pozisyon={args.max_open} | max_portfoy_riski=%{args.max_portfolio_risk_pct} "
        f"| max_ayni_yon={args.max_same_direction}")

    if args.telegram_notify and not telegram_enabled():
        log("UYARI: --telegram-notify verildi ama TELEGRAM_BOT_TOKEN/TELEGRAM_CHAT_ID tanimli degil, "
            "bildirimler gonderilmeyecek.")

    if args.once:
        run_cycle(exchange, symbols, args.timeframe, args.limit, learner, account, args.strategy, notify=args.telegram_notify)
        if not os.path.exists(account.state_path):
            account.save()   # yeni profil henuz islem acmadiysa da panel/saglik kontrolu bos hesabi gorsun
        print_report(account, learner, symbols)
        return

    cycle = 0
    while True:
        run_cycle(exchange, symbols, args.timeframe, args.limit, learner, account, args.strategy, notify=args.telegram_notify)
        cycle += 1
        if cycle % args.report_every == 0:
            print_report(account, learner, symbols)
        time.sleep(args.interval)


if __name__ == "__main__":
    main()
