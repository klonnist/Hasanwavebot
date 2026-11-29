"""Sanal (paper trading) hesap yonetimi.
Hicbir gercek emir gondermez -- sadece sanal bakiye uzerinde simulasyon yapar.
Birden fazla coin ayni anda, ORTAK tek bir bakiyeden islem acabilir
(her sembol icin en fazla 1 acik pozisyon).
"""
import json
import os
from dataclasses import dataclass, asdict
from datetime import datetime, timezone, timedelta
from typing import Optional, List, Dict

FUNDING_INTERVAL_HOURS = 8  # OKX perpetual funding periyodu


@dataclass
class Position:
    symbol: str
    side: str          # BUY / SELL
    entry: float
    tp: float
    sl: float
    risk_amount: float  # bu islemde riske edilen sanal USDT
    size: float          # pozisyon buyuklugu (birim)
    param_key: tuple      # ogrenen ajanin hangi parametreyi kullandigi
    open_time: str
    leverage: float = 1.0    # bu hesabin kullandigi kaldirac
    notional: float = 0.0    # pozisyonun kaldiracli toplam degeri (entry * size)
    margin: float = 0.0      # kaldirac sonrasi baglanan sanal teminat (notional / leverage)
    last_funding_time: str = ""  # son funding kesintisinin uygulandigi zaman
    funding_paid: float = 0.0    # simdiye kadar odenen/alinan toplam funding (USDT, pozitif=maliyet)
    last_price: float = 0.0      # en son gorulen anlik fiyat (mark-to-market)
    unrealized_pnl: float = 0.0  # anlik gerceklesmemis kar/zarar (USDT)
    unrealized_r: float = 0.0    # anlik gerceklesmemis R multiple
    initial_sl: float = 0.0            # acilistaki ORIJINAL stop (R hesaplari icin sabit referans)
    initial_risk_amount: float = 0.0   # acilistaki ORIJINAL risk tutari (blended R icin sabit referans)
    breakeven_done: bool = False       # SL basabasa cekildi mi
    partial_tp_done: bool = False      # kismi kar alindi mi
    partial_pnl_realized: float = 0.0  # kismi kar alimindan simdiye kadar gerceklesen toplam USDT
    last_check_time: str = ""          # fiyat hareketinin en son islendigi zaman (bos = open_time); bot seyrek calisinca kacirilan mumlari telafi icin
    signal_id: str = ""                # sinyal kimligi (rsidiv: sembol|onay mumu); ayni sinyale iki kez girmemek icin


def initial_sl_for_record(pos: "Position") -> float:
    """Acilistaki orijinal stop (yoksa guncel sl) -- history kayitlarina yazilir."""
    return pos.initial_sl if pos.initial_sl else pos.sl


class PaperAccount:
    def __init__(self, state_path: str, starting_balance: float = 10000.0,
                 trade_margin: float = 500.0, max_open_positions: int = 5,
                 leverage: float = 1.0, max_portfolio_risk_pct: float = 8.0,
                 max_same_direction: int = 3,
                 breakeven_r: float = 1.0, partial_tp_r: float = 1.5,
                 partial_tp_fraction: float = 0.5, trail_giveback_pct: float = 0.5,
                 persist: bool = True, risk_per_trade: float = 0.0, min_sl_pct: float = 0.0,
                 max_sl_pct: float = 0.0, partial_at_level: bool = False,
                 after_partial_stop: str = "fill", trail: bool = True):
        # partial_at_level (YALNIZ BACKTEST icin, canli bot varsayilan False): mum ucu (high/low) ile
        # calisan backtest'te kismi kar, mumun EN UC fiyatindan degil tam partial_tp_r (1.5R) SEVIYESINDEN
        # alinir (limit emri gibi); ayrica TP 1.5R'den yakinsa fiyat once TP'ye degecegi icin kismi kar
        # hic tetiklenmez (TP once dolar) ve kismi kardan sonra ayni mumda TP/SL kontrolu atlanmaz.
        # Aksi halde backtest, kismi kar alan islemleri mumun en iyi fiyatindan tamamen kapatmis gibi
        # hesaplar ve sonuclari sisirir.
        self.partial_at_level = partial_at_level
        # Kismi kardan sonra stop nereye: "fill" (varsayilan, kismi kar fiyatina) ya da "entry"
        # (giris fiyatina -- RSI Uyumsuzluk sitesinin kurali). trail=False: kismi sonrasi iz suren
        # stop kapali, kalan pozisyon TP'yi ya da stopu bekler. Varsayilanlar eski davranisi korur.
        self.after_partial_stop = after_partial_stop
        self.trail = trail
        # risk_per_trade > 0: SABIT RISK modu ("1R" = bu tutar, USDT). Pozisyon
        # buyuklugu sabit teminat x kaldirac yerine stop mesafesine gore ayarlanir
        # (size = risk_per_trade / stop mesafesi), boylece SL'e carpan her islem
        # tam -1R kaybettirir ve r_multiple dogrudan pnl / risk_per_trade olur.
        # min_sl_pct: bu modda stop mesafesi (girisin yuzdesi olarak) bundan darsa
        # sinyal reddedilir -- dar stop, devasa notional ve (modellenmeyen) komisyon
        # nedeniyle sahte "edge" uretir.
        # max_sl_pct (0 = kapali): stop mesafesi bundan genisse reddet -- genis
        # evrende volatil kucuk coinlerde dalga-1 fiyatin buyuk kismi olabiliyor
        # (ornegin stop girisin %69 otesinde); bu durumda 1R'lik pozisyon
        # anlamsiz derecede kucuk olur ve TP/SL fiilen hic tetiklenmez.
        self.risk_per_trade = risk_per_trade
        self.min_sl_pct = min_sl_pct
        self.max_sl_pct = max_sl_pct
        # persist=False: _save() cagrilarini diske yazmadan atlar (backtest.py'nin
        # tarih araligi replay'i icin). check_and_close() ACIK bir pozisyon HENUZ
        # kapanmamis olsa bile (sadece anlik kar/zarar guncellemesi icin) her
        # cagrida _save() cagiriyor -- canli botta bu sorun degil (15 dakikada bir
        # cagriliyor) ama backtest'te mum basina 2-3 kez cagrilinca, buyuyen
        # history listesini binlerce kez diske yazmak islemi katlanarak
        # yavaslatiyor (10 binlerce mumluk bir backtest dakikalar surebiliyor).
        # Backtest replay'i sirasinda ara durum hic onemli degil, sadece son
        # durum (bkz. save()) -- bu yuzden orada persist=False kullaniliyor.
        self.persist = persist
        self.state_path = state_path
        self.trade_margin = trade_margin
        self.max_open_positions = max_open_positions
        self.leverage = leverage
        self.max_portfolio_risk_pct = max_portfolio_risk_pct
        # Ayni anda ayni yonde (hepsi BUY veya hepsi SELL) acik olabilecek en
        # fazla pozisyon sayisi -- portfoy risk tavani TOPLAM riski sinirlar
        # ama yon korelasyonunu sinirlamaz: piyasa geneli tek yonde hareket
        # ettiginde (ozellikle VWAP gibi coklu coin'in ayni anda tetiklendigi
        # stratejilerde) tum acik pozisyonlar ayni yonde birikip piyasa ters
        # gittiginde hep birlikte vurabilir.
        self.max_same_direction = max_same_direction
        # Kademeli kar alma / trailing stop ayarlari:
        self.breakeven_r = breakeven_r            # bu R'a ulasinca SL basabasa cekilir
        self.partial_tp_r = partial_tp_r           # bu R'a ulasinca pozisyonun bir kismi kapatilir
        self.partial_tp_fraction = partial_tp_fraction  # kapatilacak kisim (0.5 = yarisi)
        self.trail_giveback_pct = trail_giveback_pct     # kismi sonrasi, gelecek kazancin en fazla bu oranini SL'e "geri verir"
        self.starting_balance = starting_balance
        self.balance: float = starting_balance
        self.open_positions: Dict[str, Position] = {}
        self.history: List[Dict] = []
        # Zaman kaynagi: canli modda gercek saat. Backtest bunu simule edilen
        # mum zamaniyla degistirir, boylece islem zaman damgalari gercek saati
        # degil test edilen tarihi gosterir.
        self.now_fn = lambda: datetime.now(timezone.utc)
        self._load()

    def _now_iso(self) -> str:
        return self.now_fn().isoformat(timespec="seconds")

    # ---------------- persistence ----------------
    def _load(self):
        if os.path.exists(self.state_path):
            with open(self.state_path, "r") as f:
                data = json.load(f)
            self.balance = data.get("balance", self.balance)
            self.starting_balance = data.get("starting_balance", self.starting_balance)
            self.history = data.get("history", [])
            raw_positions = data.get("open_positions", {})
            self.open_positions = {sym: Position(**p) for sym, p in raw_positions.items()}

    def _save(self):
        if not self.persist:
            return
        self.save()

    @staticmethod
    def _pos_dict(p: Position) -> dict:
        d = asdict(p)
        if not d.get("signal_id"):
            d.pop("signal_id", None)   # sinyal kimligi kullanmayan profillerin durum dosyasi degismesin
        return d

    def save(self):
        """persist=False olsa bile diske yazmayi ZORLAR -- backtest.py replay
        bittikten sonra son durumu bir kez kaydetmek icin (bkz. __init__)."""
        os.makedirs(os.path.dirname(self.state_path), exist_ok=True)
        data = {
            "balance": self.balance,
            "starting_balance": self.starting_balance,
            "history": self.history,
            "open_positions": {sym: self._pos_dict(p) for sym, p in self.open_positions.items()},
        }
        with open(self.state_path, "w") as f:
            json.dump(data, f, indent=2, default=str)

    # ---------------- risk helpers ----------------
    def has_open_position(self, symbol: str) -> bool:
        return symbol in self.open_positions

    def can_open_new(self) -> bool:
        return len(self.open_positions) < self.max_open_positions

    def open_risk_total(self) -> float:
        return sum(p.risk_amount for p in self.open_positions.values())

    def used_margin(self) -> float:
        return sum(p.margin for p in self.open_positions.values())

    def same_direction_count(self, side: str) -> int:
        return sum(1 for p in self.open_positions.values() if p.side == side)

    # ---------------- trading ----------------
    def open_trade(self, symbol: str, side: str, entry: float, tp: float, sl: float, param_key: tuple,
                   signal_id: str = ""):
        if symbol in self.open_positions or not self.can_open_new():
            return None
        risk_per_unit = abs(entry - sl)
        if risk_per_unit <= 0:
            return None
        # Negatif/sifir fiyat hedefi (orn. SELL'de TP = p2 - dalga1 x 1.618 fiyati
        # asarsa) hicbir zaman gerceklesemez -- gecersiz kurulum.
        if tp <= 0 or sl <= 0:
            return None

        # Yon konsantrasyonu tavani: acik pozisyonlarin hepsi ayni yonde
        # (hepsi BUY veya hepsi SELL) birikemez -- piyasa genelinin tek yonlu
        # hareketinde (ozellikle korelasyonlu coinlerde) toplu vurulma riskini
        # sinirlar. Portfoy risk tavanindan BAGIMSIZ bir kontroldur.
        if self.same_direction_count(side) >= self.max_same_direction:
            return None

        # Pozisyon buyuklugu artik bakiyenin yuzdesi degil, SABIT bir teminat
        # (trade_margin) ile kaldiracin carpimindan geliyor -- her islem ayni
        # miktarda "sermaye" kullanir, riske edilen tutar ise stop mesafesine
        # gore degisir (asagida hesaplanan risk_amount, sadece bilgi/rapor
        # ve portfoy risk tavani icin kullanilir).
        if self.risk_per_trade > 0:
            # Sabit risk modu: pozisyon, stop mesafesine gore boyutlanir.
            sl_pct = risk_per_unit / entry * 100
            if sl_pct < self.min_sl_pct or (self.max_sl_pct > 0 and sl_pct > self.max_sl_pct):
                return None
            risk_amount = self.risk_per_trade
            size = risk_amount / risk_per_unit
            notional = size * entry
            margin = notional / self.leverage  # leverage burada sadece teminat muhasebesi icin
        else:
            margin = self.trade_margin
            notional = margin * self.leverage
            size = notional / entry
            risk_amount = size * risk_per_unit

        # Yetersiz teminat kontrolu: gercek bir borsada oldugu gibi, acik pozisyonlarin
        # toplam margin'i mevcut bakiyeyi asamaz.
        if self.used_margin() + margin > self.balance:
            return None

        # Portfoy bazli risk tavani: korelasyonlu (ayni anda birlikte hareket eden)
        # coinlerde bile toplam risk her zaman bakiyenin belirli bir yuzdesini asamaz.
        if self.open_risk_total() + risk_amount > self.balance * (self.max_portfolio_risk_pct / 100):
            return None

        open_time = self._now_iso()
        pos = Position(
            symbol=symbol, side=side, entry=entry, tp=tp, sl=sl,
            risk_amount=risk_amount, size=size, param_key=param_key,
            open_time=open_time, leverage=self.leverage, notional=notional, margin=margin,
            last_funding_time=open_time, last_price=entry,
            initial_sl=sl, initial_risk_amount=risk_amount, signal_id=signal_id,
        )
        self.open_positions[symbol] = pos
        self._save()
        return pos

    def accrue_funding(self, symbol: str, funding_rate: float):
        """OKX perpetual funding maliyetini/gelirini simule eder.

        Gercek borsada funding her FUNDING_INTERVAL_HOURS saatte bir sabit
        saatlerde kesilir; burada basitlik icin son kontrolden bu yana gecen
        sureyi periyotlara bolup oranli uyguluyoruz.
        """
        pos = self.open_positions.get(symbol)
        if pos is None or not funding_rate:
            return
        if not pos.last_funding_time:
            pos.last_funding_time = pos.open_time

        last = datetime.fromisoformat(pos.last_funding_time)
        now = self.now_fn()
        periods = int((now - last).total_seconds() // (FUNDING_INTERVAL_HOURS * 3600))
        if periods <= 0:
            return

        side_sign = 1 if pos.side == "BUY" else -1
        funding_cost = side_sign * pos.notional * funding_rate * periods
        self.balance -= funding_cost
        pos.funding_paid += funding_cost
        pos.last_funding_time = (last + timedelta(hours=FUNDING_INTERVAL_HOURS * periods)).isoformat(timespec="seconds")

    def _manage_position(self, pos: Position, last_price: float) -> Optional[dict]:
        """Basabasa cekme, kismi kar alma ve trailing stop -- pozisyon acikken
        her taramada calisir, pos.sl/size'i yerinde gunceller. Kismi kar
        alindiysa bilgi dondurur (check_and_close bunu history'e ekler)."""
        initial_sl = pos.initial_sl if pos.initial_sl else pos.sl
        initial_risk = pos.initial_risk_amount if pos.initial_risk_amount else pos.risk_amount
        risk_per_unit = abs(pos.entry - initial_sl)
        if risk_per_unit <= 0 or initial_risk <= 0:
            return None

        r = ((last_price - pos.entry) if pos.side == "BUY" else (pos.entry - last_price)) / risk_per_unit

        # 1) Basabasa (breakeven): belirli bir R'a ulasinca SL'i giris fiyatina cek --
        # boylece pozisyon en kotu ihtimalle "notr" kapanir, tekrar zarara donmez.
        if not pos.breakeven_done and r >= self.breakeven_r:
            pos.sl = max(pos.sl, pos.entry) if pos.side == "BUY" else min(pos.sl, pos.entry)
            pos.breakeven_done = True

        partial_event = None
        # 2) Kismi kar alma: belirli bir R'a ulasinca pozisyonun bir kismini
        # hemen nakde cevir, kalanini kosturmaya devam et.
        fill_price = last_price
        skip_partial = False
        if self.partial_at_level:
            sgn = 1 if pos.side == "BUY" else -1
            fill_price = pos.entry + sgn * self.partial_tp_r * risk_per_unit      # tam 1.5R seviyesi
            # TP bu seviyeden once geliyorsa (TP <= 1.5R) fiyat once TP'ye degdi: kismi kar yok, TP tum pozisyonu kapatir.
            skip_partial = abs(pos.tp - pos.entry) <= self.partial_tp_r * risk_per_unit + 1e-12
        if not pos.partial_tp_done and r >= self.partial_tp_r and not skip_partial:
            partial_size = pos.size * self.partial_tp_fraction
            partial_pnl = ((fill_price - pos.entry) if pos.side == "BUY" else (pos.entry - fill_price)) * partial_size
            self.balance += partial_pnl
            pos.partial_pnl_realized += partial_pnl
            pos.size -= partial_size
            pos.risk_amount = pos.size * risk_per_unit
            pos.notional = pos.entry * pos.size
            pos.margin = pos.notional / pos.leverage if pos.leverage else pos.notional
            pos.partial_tp_done = True
            # SL'i DOGRUDAN kismi kar alinan fiyata cek (halihazirdaki entry-sl
            # arasinin ortasina degil) -- boylece kalan pozisyon en kotu ihtimalle
            # de kismi ile AYNI seviyeden kapanir, yani islem toplamda en az
            # "2 x kismi kar" kadar guvence altina alinmis olur ("risksiz kalan
            # pozisyon" / risk-free runner). Asagidaki (3) adim buradan itibaren
            # devam eder, sadece bu tabanin USTUNE cikan ek kazanci geri verir.
            stop_level = pos.entry if self.after_partial_stop == "entry" else fill_price
            pos.sl = max(pos.sl, stop_level) if pos.side == "BUY" else min(pos.sl, stop_level)
            partial_event = {"price": fill_price, "pnl": partial_pnl}

        # 3) Trailing stop: kismi alindiktan sonra, fiyat ilerledikce SL'i
        # kazancin en fazla trail_giveback_pct kadarini geri verecek sekilde
        # yukari (BUY) / asagi (SELL) cek -- orijinal TP'yi hic asmaz (sinir/cati).
        if pos.partial_tp_done and self.trail:
            if pos.side == "BUY":
                candidate = min(pos.entry + (last_price - pos.entry) * (1 - self.trail_giveback_pct), pos.tp)
                pos.sl = max(pos.sl, candidate)
            else:
                candidate = max(pos.entry - (pos.entry - last_price) * (1 - self.trail_giveback_pct), pos.tp)
                pos.sl = min(pos.sl, candidate)

        return partial_event

    def check_and_close(self, symbol: str, last_price: float) -> Optional[dict]:
        pos = self.open_positions.get(symbol)
        if pos is None:
            return None

        partial_event = self._manage_position(pos, last_price)
        partial_record = None
        if partial_event:
            record = {
                "symbol": pos.symbol, "side": pos.side, "result": "PARTIAL_TP",
                "entry": pos.entry, "exit": partial_event["price"],
                "tp": pos.tp, "initial_sl": initial_sl_for_record(pos),
                "pnl": round(partial_event["pnl"], 4), "r_multiple": round(self.partial_tp_r, 3),
                "param_key": pos.param_key, "leverage": pos.leverage, "funding_paid": 0.0,
                "open_time": pos.open_time, "close_time": self._now_iso(),
                "balance_after": round(self.balance, 4),
            }
            if pos.signal_id:
                record["signal_id"] = pos.signal_id
            self.history.append(record)
            self._save()
            if not self.partial_at_level:
                return record  # bu tur sadece kismi kar alindi -- TP/SL kontrolu bir sonraki taramada
            partial_record = record  # backtest modu: ayni fiyatla TP/SL kontrolune devam (mum icinde TP de gelmis olabilir)

        # Mark-to-market: pozisyon kapanmasa bile anlik kar/zarari her taramada guncelle
        # (kismi alindiysa KALAN boyut uzerinden).
        if pos.side == "BUY":
            upnl = (last_price - pos.entry) * pos.size
        else:
            upnl = (pos.entry - last_price) * pos.size
        pos.last_price = last_price
        pos.unrealized_pnl = round(upnl, 4)
        pos.unrealized_r = round(upnl / pos.risk_amount, 3) if pos.risk_amount > 0 else 0.0

        hit_tp = (pos.side == "BUY" and last_price >= pos.tp) or (pos.side == "SELL" and last_price <= pos.tp)
        hit_sl = (pos.side == "BUY" and last_price <= pos.sl) or (pos.side == "SELL" and last_price >= pos.sl)

        if not hit_tp and not hit_sl:
            self._save()
            return partial_record

        exit_price = pos.tp if hit_tp else pos.sl
        if pos.side == "BUY":
            final_leg_pnl = (exit_price - pos.entry) * pos.size
        else:
            final_leg_pnl = (pos.entry - exit_price) * pos.size

        self.balance += final_leg_pnl
        # pnl/r_multiple, kismi kar alimi + son bacagi birlikte yansitir --
        # "bu islem toplamda ne kazandirdi" sorusunun cevabi budur.
        total_pnl = pos.partial_pnl_realized + final_leg_pnl
        initial_risk = pos.initial_risk_amount if pos.initial_risk_amount else pos.risk_amount
        total_r = total_pnl / initial_risk if initial_risk > 0 else 0.0
        initial_sl = pos.initial_sl if pos.initial_sl else pos.sl

        result = {
            "symbol": pos.symbol,
            "side": pos.side,
            "entry": pos.entry,
            "exit": exit_price,
            # Grafik icin: islemin hedefi ve ACILISTAKI orijinal stopu (pos.sl basabas/trailing ile oynayabilir).
            "tp": pos.tp,
            "initial_sl": initial_sl,
            "result": "TP" if hit_tp else "SL",
            "pnl": round(total_pnl, 4),
            "final_leg_pnl": round(final_leg_pnl, 4),
            "partial_taken": pos.partial_tp_done,
            # Acilistaki pozisyon buyuklugu (kismi kardan once). Sabit risk modunda
            # kaldirac anlamsiz (sadece teminat muhasebesi), asil bilgi budur.
            "notional": round(initial_risk / abs(pos.entry - initial_sl) * pos.entry, 2)
                        if initial_sl and abs(pos.entry - initial_sl) > 0 else None,
            "r_multiple": round(total_r, 3),
            "param_key": pos.param_key,
            "leverage": pos.leverage,
            "funding_paid": round(pos.funding_paid, 4),
            "open_time": pos.open_time,
            "close_time": self._now_iso(),
            "balance_after": round(self.balance, 4),
        }
        if pos.signal_id:
            result["signal_id"] = pos.signal_id
        self.history.append(result)
        del self.open_positions[symbol]
        self._save()
        return result

    def signal_used(self, signal_id: str) -> bool:
        """Bu sinyalle daha once (acik ya da kapanmis) islem acildi mi?"""
        if not signal_id:
            return False
        return (any(p.signal_id == signal_id for p in self.open_positions.values())
                or any(t.get("signal_id") == signal_id for t in self.history))

    def stats(self) -> dict:
        unrealized_pnl = round(sum(p.unrealized_pnl for p in self.open_positions.values()), 2)
        funding_total = round(
            sum(t.get("funding_paid", 0.0) for t in self.history)
            + sum(p.funding_paid for p in self.open_positions.values()), 2
        )
        realized_pnl = round(self.balance - self.starting_balance, 2)
        # PARTIAL_TP kayitlari tamamlanmis bir islem degil (pozisyon hala acik),
        # bu yuzden islem sayisi / kazanma oranindan haric tutuluyor.
        completed = [t for t in self.history if t["result"] in ("TP", "SL")]
        if not completed:
            return {
                "trades": 0, "win_rate": 0.0, "breakeven": 0, "total_pnl": realized_pnl,
                "total_r": 0.0, "avg_r": 0.0,
                "balance": round(self.balance, 2), "open_positions": len(self.open_positions),
                "unrealized_pnl": unrealized_pnl, "funding_total": funding_total,
            }
        # Kazanma/kayip/basabas GERCEK pnl isaretine gore belirlenir: pnl>0 kazanc,
        # pnl==0 basabas (SL basabasa cekilip tam o seviyeden vurulmus -- ne kazandirdi
        # ne kaybettirdi, "kazanc" sayilmasi kazanma oranini yaniltici sekilde sisirir),
        # pnl<0 kayip. "SL" etiketi sadece hangi fiyat seviyesine carptigini gosterir.
        wins = sum(1 for t in completed if t["pnl"] > 0)
        breakeven = sum(1 for t in completed if t["pnl"] == 0)
        total_r = sum(t["r_multiple"] for t in completed)
        return {
            "trades": len(completed),
            "win_rate": round(100 * wins / len(completed), 1),
            "breakeven": breakeven,
            "total_r": round(total_r, 2),
            "avg_r": round(total_r / len(completed), 3),
            "total_pnl": realized_pnl,
            "balance": round(self.balance, 2),
            "open_positions": len(self.open_positions),
            "unrealized_pnl": unrealized_pnl,
            "funding_total": funding_total,
        }
