# Elliott Wave Dalga-3 Öğrenen Ajan (OKX, Çoklu-Coin)

### 🔴 [Canlı Panel: klonnist.github.io/Hasanwavebot](https://klonnist.github.io/Hasanwavebot/)

OKX'ten (varsayılan: **USDT-M Perpetual Futures / swap**) canlı veri okuyan,
**birden fazla popüler coini aynı anda tarayan**, her birinde bir kurulum
(Elliott Wave Dalga 1-2-3 veya VWAP'a dönüş — bkz. aşağı) arayan ve
bulduğunda **sanal (paper trading) bir hesap üzerinden** BUY/SELL
pozisyonu açıp kademeli kâr alma/trailing stop ile yöneten bir ajan. Her
kapanan işlemden sonra hangi parametre kombinasyonunun daha iyi sonuç
verdiğini öğrenir ve zamanla kazandıran kombinasyonları daha sık,
kaybettirenleri daha az kullanır.

## Varsayılan izlenen coinler

BTC, ETH, SOL, XRP, BNB, DOGE, ADA, AVAX, LINK, ETHFI, NEAR
(`main.py` içinde `POPULAR_COINS` listesi, `--symbols` ile değiştirilebilir).

> Not: PENGU/USDT 2026-09-19'da listeden çıkarıldı — VWAP (ortalamaya dönüş)
> stratejisinde tutarlı şekilde zarar ettirdiği görüldü (o profilin toplam
> kârını yaklaşık yarı yarıya azaltmıştı), trend takip eden stratejilerde
> (wave) ise net katkısı pozitifti. Yani PENGU'nun kendisi kötü değildi —
> ortalamaya dönüş stratejisiyle uyuşmuyordu; basitlik için tüm profillerden
> birlikte kaldırıldı.

> Not: XAUT/USDT (Tether Gold) OKX'te sadece spot piyasada işlem görüyor,
> USDT-M perpetual futures (swap) karşılığı yok — bu yüzden listeye
> eklenmedi.

## GitHub Actions ile 7/24 çoklu profil taraması

[`.github/workflows/run-bot.yml`](.github/workflows/run-bot.yml) her 15
dakikada bir **altı ayrı profili birbirinden bağımsız** tarar; her biri
kendi ayrı sanal 10.000 USDT hesabına ve kendi öğrenen ajanına sahiptir,
böylece sonuçları birbirinden bağımsız karşılaştırabilirsiniz:

| Profil  | Strateji | Zaman dilimi | Klasör       | Boyutlandırma |
|---------|----------|--------------|--------------|----------|
| `15m`   | Elliott Wave (`--strategy wave`) | 15dk | `data/15m/`  | 500 USDT teminat x 10x |
| `4h`    | Elliott Wave (`--strategy wave`) | 4 saat | `data/4h/`   | 500 USDT teminat x 5x  |
| `1d`    | Elliott Wave (`--strategy wave`) | 1 gün | `data/1d/`   | 500 USDT teminat x 3x  |
| `vwap`  | VWAP ortalamaya dönüş (`--strategy vwap`) | 15dk | `data/vwap/` | 500 USDT teminat x 10x |
| `r50-15m` | Elliott Wave, **hacme göre ilk 50 kripto** | 15dk | `data/r50-15m/` | sabit risk, 1R = 100 USDT |
| `r50-4h`  | Elliott Wave, **hacme göre ilk 50 kripto** | 4 saat | `data/r50-4h/` | sabit risk, 1R = 100 USDT |
| `r50-1d`  | Elliott Wave, **hacme göre ilk 50 kripto** | 1 gün | `data/r50-1d/` | sabit risk, 1R = 100 USDT |
| `r50u-15m` | Elliott Wave, ilk 50 kripto, **limitsiz** | 15dk | `data/r50u-15m/` | sabit risk, 1R = 100 USDT |
| `r50u-4h`  | Elliott Wave, ilk 50 kripto, **limitsiz** | 4 saat | `data/r50u-4h/` | sabit risk, 1R = 100 USDT |
| `r50u-1d`  | Elliott Wave, ilk 50 kripto, **limitsiz** | 1 gün | `data/r50u-1d/` | sabit risk, 1R = 100 USDT |

Sonuçlar [klonnist.github.io/Hasanwavebot](https://klonnist.github.io/Hasanwavebot/)
adresindeki panelde sekmeler halinde canlı gösterilir.

> **Limitsiz ölçüm profilleri (`r50u-15m`, `r50u-4h`, `r50u-1d`):** Top50 ile aynı evren ve kurallar, ama açık pozisyon / aynı yön / portföy risk tavanı yok (coin başına tek pozisyon). Limitler tarama sırasına göre iyi sinyalleri kesip örneklemi yarıya indiriyordu (4h backtest, 6 rejim × 3 tohum: limitli +8R / 576 işlem / maxDD %19, limitsiz +56R / 1150 işlem / maxDD %32 / en fazla 31 açık). Bu hesaplar gerçekçi risk göstermek için değil, sinyal kalitesini daha hızlı ölçmek içindir; komisyon/slipaj yok.

### R bazlı "Top50" profilleri (`r50-15m`, `r50-4h`)

Mevcut profiller 11 sabit coinde, sabit teminat x kaldıraçla çalışır; bu
yüzden bir işlemin riski stop mesafesine göre 45 ile 400 USDT arasında
değişir ve sonuçlar R cinsinden temiz okunmaz. Bu iki profil aynı Elliott
Wave sinyalini (aynı üç aşamalı doğrulama ve aynı kısmi kâr/trailing
yönetimi) **daha geniş bir evrende ve sabit riskle** izler:

- **Evren:** OKX USDT-M swap'ları arasında 24 saatlik USDT hacmine göre ilk 50
  **kripto** (`data_feed.fetch_top_crypto_symbols`). OKX'te hisse/ETF
  (instCategory 3) ve emtia (4) perp'leri de listelendiğinden (NVDA, SOXL, XAU...)
  yalnızca kripto kategorisi alınır; listelenmesinden 60 günden az geçmiş
  coinler (4h için gereken 300 mum yok) ve stablecoin tabanlı kontratlar elenir.
  Liste günde bir yenilenir ve `data/universe_top50.json` dosyasında iki profil
  arasında paylaşılır. Evrenden düşen bir coinin açık pozisyonu kapanana kadar
  izlenmeye devam eder.
- **Sabit risk:** her işlem tam **1R = 100 USDT** (başlangıç bakiyesinin %1'i,
  bileşik değil) riskler; pozisyon büyüklüğü `100 / stop mesafesi` olarak
  ayarlanır. SL'e çarpan işlem tam -1R'dir, kazançlar mevcut yönetimle (1R'de
  başabaş, 1,5R'de %50 kısmi kâr, sonra trailing) gerçekleşen R'dir. Panelde
  Toplam R, ortalama R/işlem, profit factor ve coin bazlı R görünür.
- **Limitler:** en fazla 10 açık pozisyon, aynı yönde en fazla 6, toplam açık risk
  %11. Stop mesafesi girişin %0,4-30'u (15m) / %0,5-30'u (4h) aralığında olmayan
  veya hedef fiyatı sıfırın altına düşen kurulumlar atlanır (çok dar stop devasa
  notional ve gerçekte komisyonla yok olacak bir "edge", çok geniş stop ise
  anlamsız küçük bir pozisyon üretir).
- **Öğrenme havuzlu:** 50 coin x 12 kombinasyonu ayrı ayrı öğrenmek anlamsız olduğundan
  tüm coinlerin sonuçları tek istatistikte toplanır (`PooledLearner`).
- **"Kaldıraç" yerine pozisyon büyüklüğü:** bu profillerde `--leverage 100` yalnızca
  teminat muhasebesi içindir (pozisyonu stop mesafesi boyutlar, kaldıraç değil), bu yüzden
  panelde "Kaldıraç/Margin" gösterilmez; yerine her işlemin **pozisyon büyüklüğü (notional)**
  ve genel **efektif kaldıraç** (açık pozisyonların toplamı / bakiye) görünür.
- **Backtest sekmesinde de çalıştırabilirsin:** panelde Backtest → "Mod: Hacim evreni (R)" seçilince
  evren olarak OKX'te 24 saatlik hacme göre **ilk 10 / 25 / 50 / 100 kripto** seçilebilir (liste çalıştırma
  anında OKX'in herkese açık API'sinden hesaplanır, canlı profillerin Python mantığıyla aynıdır: 10/25/50/100
  için aynı coinler, aynı sırada). Risk **sabit** (USDT) ya da **bakiyenin %'si** (bileşik) seçilebilir.
  Canlı profillerle aynı kurallarla (havuzlu öğrenme, coinler zaman sırasıyla birlikte, üst zaman dilimi
  filtresi ileriye bakmadan) tarayıcıda geçmiş veride koşturulur ve sonuç R cinsinden gösterilir. Not:
  liste bugünün hacim sıralamasıdır (geçmiş dönemin değil), bu hafif bir geriye dönük yanlılık yaratır. Tarayıcı motoru, aynı
  pencerede Python'daki canlı mantıkla işlem işlem karşılaştırıldı (40/40 işlem birebir aynı).
  4h + birkaç ay önerilir; 15m veya çok uzun aralıklar dakikalarca sürer.
- **Backtestte kısmi kâr dolumu (2026-11-20 düzeltmesi):** Backtest, mumun yüksek/düşük değerlerine baktığı
  için eskiden 1,5R'deki kısmi kârı mumun **en uç fiyatından** alıyor, stopu da o fiyata çekip aynı mumda
  kalan yarıyı da aynı fiyattan kapatıyordu (her kısmi kâr alan işlem mumun en iyi fiyatından tamamen
  kapanmış gibi sayılıyordu; sonuçlar fazla iyimserdi). Artık (`partial_at_level`) kısmi kâr tam 1,5R
  seviyesinden alınır, TP 1,5R'den yakınsa TP önce dolar ve kısmi kârdan sonra aynı mumda TP/stop
  kontrolü sürer. 4h Top50 testinde toplam R yaklaşık dörtte birine indi. Bu düzeltmeden önce üretilmiş
  backtest raporları ("mum ucu · iyimser" etiketi) fazla iyimserdir. **Canlı bot da aynı şekilde
  düzeltildi** (2026-11-20; eski davranış için `--no-partial-at-level`): bir pozisyon, fiyat TP'yi geçmiş
  olsa bile önce "1,5R'de kısmi kâr" yazıp o uzak fiyattan satmış sayılabiliyordu (PIEVERSE: +1,78R yazıldı,
  gerçekçi +0,63R).
- **Kaçırılan zamanı telafi (canlı bot):** GitHub'ın zamanlanmış çalışmaları 15 dakikada bir değil, günde
  ancak 4-5 kez (saatler arayla) çalışıyor. Bot eskiden yalnızca son 20 dakikalık mumlara baktığı için
  çalışmalar arasındaki TP/stop dokunuşlarını hiç görmüyordu. Artık her pozisyon `last_check_time`
  taşır ve her çalışmada o zamandan beri geçen tüm 5 dakikalık (20 saatten uzun boşlukta 15 dakikalık)
  mumlar sırayla işlenir; kapanış kaydına dokunuşun gerçek mum zamanı yazılır. İlk çalışmada, bu alanı
  olmayan açık pozisyonlar açılışlarından itibaren yeniden oynatılır (kaçırılmış kapanışlar telafi edilir).
- **İşlem grafikleri:** panelde her açık pozisyonun, geçmiş işlemin ve backtest işleminin yanındaki
  **Grafik** düğmesi, işlemi mumların üzerinde gösterir: giriş oku, **TP**, **stop**, 1R (başabaş) ve
  1.5R (kısmi kâr) seviyeleri, kısmi kâr ve çıkış işaretleri. Mumlar tarayıcıdan OKX'in herkese açık
  API'sinden çekilir; grafik kütüphanesi (TradingView `lightweight-charts`) ilk tıklamada jsDelivr'den
  yüklenir. Kapanan işlem kayıtlarına artık `tp` ve `initial_sl` (açılıştaki orijinal stop) yazılır;
  bu alanlar eklenmeden önceki eski kayıtlarda eksik seviyeler giriş/çıkış ve R değerinden geri hesaplanır
  (hesaplanamıyorsa grafikte "kayıt yok" yazar).
  **4 saatlik işlemlerde** grafiğin altında ayrıca **"Karar gerekçesi"** çıkar: dalga 1 / dalga 2 (geri çekilme %),
  iç yapı, üst zaman dilimi trendi, girişin neden o fiyat olduğu, stop ve TP'nin formülü (gerçek sayılarla),
  risk:ödül, boyut, yönetim ve seçilen parametre seti; dalga noktaları (0→1→2) grafikte altın çizgiyle çizilir.
  İşlem kaydında kurulum ayrıntısı saklanmadığı için gerekçe, işlemin açıldığı andaki mumlarda aynı dedektör
  kodu yeniden çalıştırılarak üretilir ve kayıtlı TP/stop ile karşılaştırılır ("✔ kayıtla doğrulandı"; eski
  kayıtlarda TP/stop yoksa "yeniden üretildi", bulunamazsa "formülden türetildi").
- **Dikkat:** komisyon ve slipaj modellenmez (özellikle 15m'de dar stoplarla
  sonuçları iyimser gösterir) ve hacim sıralamasının alt ucundaki coinlerde
  (~10M USDT/gün) gerçek dolum zor olurdu. `--top-n 100` ile evren genişletilebilir.

## Telegram bildirimleri (şu an KAPALI)

> Not: 2026-09-20'de hem VWAP işlem bildirimleri hem de 6 saatlik sağlık
> kontrolü bildirimleri CI'da devre dışı bırakıldı (`run-bot.yml` ve
> `health-check.yml`'deki `TELEGRAM_BOT_TOKEN`/`TELEGRAM_CHAT_ID`
> `env:` girdileri kaldırıldı). Kod hâlâ yerinde duruyor, tekrar açmak
> için aşağıdaki `env:` bloklarını ilgili workflow adımlarına geri
> eklemek yeterli.

`vwap` profili, her sinyal açılışında/kapanışında/kısmi kâr alımında
[Telegram Bot API](https://core.telegram.org/bots/api) üzerinden bildirim
gönderebilir (`telegram_notify.py`, `main.py --telegram-notify`). Diğer
profiller (`15m`, `4h`, `1d`) şu an bildirim göndermiyor — istenirse
`run-bot.yml`'deki ilgili adıma aynı `env:`/`--telegram-notify` eklenerek
açılabilir.

**Kurulum:**
1. Telegram'da [@BotFather](https://t.me/BotFather)'a `/newbot` yazıp yeni
   bir bot oluşturun; size verdiği **token**'ı not edin.
2. Botunuzla bir kere konuşma başlatın (herhangi bir mesaj gönderin), sonra
   tarayıcıda `https://api.telegram.org/bot<TOKEN>/getUpdates` adresini açıp
   yanıttaki `"chat":{"id": ...}` değerini (**chat_id**) not edin — grup
   sohbetine göndermek isterseniz botu gruba ekleyip aynı yöntemle grubun
   (negatif) id'sini bulabilirsiniz.
3. Repo ayarlarında **Settings → Secrets and variables → Actions → New
   repository secret** ile iki secret ekleyin: `TELEGRAM_BOT_TOKEN` ve
   `TELEGRAM_CHAT_ID`.

Secret'lar tanımlı değilse bot hiçbir hata vermeden, bildirim göndermeden
çalışmaya devam eder (yalnızca bir uyarı loglar) — yani bu özellik
opsiyoneldir, kurulmadan da sistem normal çalışır.

**Birden fazla kişiye göndermek:** `TELEGRAM_CHAT_ID` **virgülle ayrılmış
birden fazla id** kabul eder (`111111111,222222222`) — her biri botla
KENDİ özel sohbetinde bildirim alır (grup kurmaya gerek yok). Yeni bir
kişi eklemek için: o kişi bota Telegram'dan bir mesaj göndersin (örn.
"merhaba"), siz `getUpdates` linkini açıp o kişinin chat_id'sini bulun,
sonra `TELEGRAM_CHAT_ID` secret'ını mevcut değerin sonuna virgülle
ekleyerek güncelleyin.

## Sağlık kontrolü — "sistem doğru çalışıyor mu?"

[`health_check.py`](health_check.py), [`.github/workflows/health-check.yml`](.github/workflows/health-check.yml)
üzerinden **her 6 saatte bir** otomatik çalışır ve üç şeyi denetler:

1. **Hesap tutarlılığı** — negatif bakiye, bakiyeyi aşan margin, bozuk
   TP/SL sıralaması gibi olmaması gereken durumlar.
2. **İşlem doğrulaması** — son 48 saatte kapanan her işlemin `exit`
   fiyatının, o zaman aralığında **gerçekten** OKX'te görülüp
   görülmediğini geçmiş mum verisiyle tekrar kontrol eder. Bu, ETHFI/USDT
   pozisyonunda elle bulunan bir hatayı (bkz. `main.py`'deki intrabar
   TP/SL düzeltmesi) tam olarak nasıl fark ettiysek onun otomatik ve
   sürekli hâlidir.
3. **GitHub Actions sağlığı** — taramalar beklenen sıklıkta (~15dk)
   çalışıyor mu, son çalıştırmalar başarılı mı.

Sorun bulunursa Telegram'a bildirim gönderir (kurulu ise) ve iş (job)
Actions sekmesinde **kırmızı/başarısız** görünür — yani hiçbir ek adıma
gerek kalmadan sorunlar hem bildirimde hem de Actions listesinde görünür
olur. Sorun yoksa "her şey yolunda" bildirimi gönderir. Sonuç ayrıca
`data/health/latest.json`'a da kaydedilir.

```bash
# yerelde manuel calistirmak icin
python health_check.py --hours 24
```

## İki farklı strateji

`--strategy` bayrağıyla seçilir; ikisi de aynı altyapıyı (veri çekme,
sanal hesap, risk yönetimi, öğrenen ajan, kademeli kâr alma) paylaşır,
sadece "ne zaman işlem açılır" mantığı farklıdır:

- **`wave` (varsayılan)** — Elliott Wave Dalga-3: **trend takip eden**
  bir yaklaşım. Dalga-2 düzeltmesi bitince Dalga-3'ün geleceğine bahis
  oynar (`wave_detector.py`).
- **`vwap`** — VWAP'a dönüş: **ortalamaya dönüş (mean-reversion)**
  yaklaşımı, gün içi kurumsal işlemcilerin sık kullandığı bir yöntem.
  Fiyat VWAP'tan (hacim ağırlıklı ortalama fiyat) istatistiksel olarak
  anlamlı şekilde uzaklaşıp (`band_mult` × standart sapma) geri dönmeye
  başladığında, VWAP'a doğru bir hareket bekleyerek işlem açar
  (`vwap_detector.py`). Karakteri `wave`'in tam tersi: `wave` "trend
  devam edecek" der, `vwap` "aşırı hareket geri çekilecek" der — ikisini
  aynı anda çalıştırmak, botun tek bir piyasa görüşüne bağımlı kalmasını
  önler.

**Pozisyon büyüklüğü — sabit teminat × kaldıraç:** Her işlem, bakiyenin
yüzdesi yerine **sabit `--trade-margin` (varsayılan 500 USDT)** teminat
kullanır; pozisyon büyüklüğü (`notional`) bu teminat çarpı kaldıraçtır
(`notional = trade_margin × leverage`, `size = notional / entry`). Yani
15m profilinde her işlem 500 USDT × 10x = 5.000 USDT'lik pozisyon açar,
1d profilinde 500 USDT × 3x = 1.500 USDT'lik. Riske edilen tutar
(`risk_amount`) artık sabit değil, stop mesafesine göre değişir — bu da
R multiple (kazanç/risk) hesaplamasında ve öğrenen ajanın ödül
fonksiyonunda kullanılıyor.

Ajan her taramada listedeki **her coin için ayrı ayrı** kurulum arar; aynı
anda birden fazla coinde pozisyon açık olabilir (varsayılan sınır: **5**,
`--max-open` ile ayarlanır). Tüm pozisyonlar **tek ortak 10.000 USDT'lik
sanal bakiyeden** risk alır.

**Portföy bazlı risk tavanı:** Kripto piyasasında çoğu coin birlikte hareket
ettiği için (korelasyon), "5 pozisyon = %10 risk" varsayımı gerçekte
yanıltıcı olabilir — piyasa geneli düşerken 5 pozisyon aynı anda vurabilir.
Bunu sınırlamak için `--max-portfolio-risk-pct` (varsayılan **%8**) tüm açık
pozisyonların **toplam** riskine üst sınır koyar; pozisyon sayısı sınırına
ulaşılmasa bile bu tavan aşılacaksa yeni işlem açılmaz.

**Yön konsantrasyonu tavanı:** Portföy risk tavanı toplam riski
sınırlar ama açık pozisyonların hepsinin **aynı yönde** (hepsi BUY veya
hepsi SELL) birikmesini engellemez — özellikle VWAP gibi çoklu coin'in
aynı anda tetiklendiği stratejilerde, piyasa genelinin tek yönlü
hareketinde bu birikme gerçekleşiyor (gözlemlendi: bazı taramalarda
5 pozisyonun hepsi aynı yönde açılmıştı). `--max-same-direction`
(varsayılan **3**) aynı anda aynı yönde açık olabilecek pozisyon
sayısına ayrı bir üst sınır koyar; panelde her profilde "Yön Bazlı
Performans" tablosuyla BUY/SELL ayrımını da canlı takip edebilirsiniz.

**Teminat (margin) kontrolü:** Gerçek bir borsada olduğu gibi, açık
pozisyonların toplam margin'i (`notional / kaldıraç`) mevcut bakiyeyi
aşacaksa yeni işlem reddedilir — yani simülasyon, gerçekte imkansız
olacak büyüklükte pozisyon açamaz.

**Funding ücreti:** Perpetual futures'ta pozisyon her 8 saatte bir funding
ücreti öder/alır. Ajan her taramada OKX'in güncel funding oranını çekip
(`ccxt.fetch_funding_rate`) açık pozisyonlara oranlı olarak işler ve
bakiyeden düşer/ekler — özellikle **1 Gün** profili gibi günlerce açık
kalan pozisyonlarda bu maliyet artık gerçekçi şekilde hesaba katılıyor.

**Intrabar TP/SL kontrolü:** Taramalar arası 15 dakika var; sadece "o anki"
fiyata bakılsaydı, fiyat bu sürede TP/SL'e değip **geri dönmüş** olsa bile
(kısa süreli bir "iğne") bu hiç görülmezdi — gerçek bir borsadaki stop
emri ise o an tetiklenirdi. Bunu önlemek için her taramada son 1 dakikalık
mumların TAMAMININ yüksek/düşük değerleri sırayla kontrol ediliyor, sadece
son fiyat değil (`main.py:try_close_position`).

**Anlık kâr/zarar (mark-to-market):** Bir pozisyon henüz TP/SL'e çarpmasa
bile, her taramada güncel fiyata göre gerçekleşmemiş kâr/zararı hesaplanıp
`account_state.json`'a kaydediliyor (`unrealized_pnl`, `unrealized_r`).
Panelde açık pozisyonlar tablosunda ve kart özetinde canlı olarak görünür.

**Kademeli kâr alma + trailing stop:** Sabit tek bir TP hedefi yerine,
pozisyon kâra geçtikçe üç aşamalı bir yönetim uygulanır:

1. **Başabaş (breakeven)** — `--breakeven-r` R'a ulaşınca (varsayılan **1R**)
   SL, giriş fiyatına çekilir. Pozisyon artık en kötü ihtimalle nötr kapanır.
2. **Kısmi kâr alma** — `--partial-tp-r` R'a ulaşınca (varsayılan **1.5R**)
   pozisyonun `--partial-tp-fraction` kadarı (varsayılan **%50**) hemen
   nakde çevrilir; SL de AYNI ANDA kısmi alınan fiyata çekilir. Böylece
   kalan kısım en kötü ihtimalle de kısmi ile aynı seviyeden kapanır —
   işlem toplamda en az **"2 × kısmi kâr"** kadar güvence altına alınmış
   olur ("risksiz kalan pozisyon" / risk-free runner).
3. **Trailing stop** — bu noktadan sonra SL, fiyat ilerledikçe kazancın
   en fazla `--trail-giveback-pct` kadarını (varsayılan **%50**) geri
   verecek şekilde takip eder — orijinal TP seviyesini asla aşmaz (bir
   tavan/çatı olarak kalır).

Böylece bir pozisyon "SL'e çarptı" görünse bile, trailing stop kâr
durumundayken tetiklenmişse **gerçekte kazançlı** kapanmış olabilir —
panelde bu durum "KAZANÇ (trailing)" olarak, kazanma oranı da gerçek
kâr/zarar işaretine göre (sadece TP/SL etiketine göre değil) hesaplanır.
Kısmi kâr alma anları, işlem geçmişinde ayrı "KISMİ AL" satırı olarak
görünür (istatistiklere dahil edilmez, tamamlanmış bir işlem sayılmaz).

## RSI Uyumsuzluk profili (`rsidiv-4h`) — ayrı ekran

[RSI Uyumsuzluk Radarı](https://klonnist.github.io/rsi-divergence-signals/) stratejisi burada kendi
10.000 USDT sanal hesabıyla çalışır. Panel ekranı: **`docs/rsi.html`** (ana panelin üstündeki bağlantı).
Ekranda canlı hesap (bakiye, toplam R, açık pozisyonlar, işlem geçmişi) ve tarayıcıda çalışan bir
**al-sat simülasyonu** (aynı strateji, aynı hesap kuralları, seçilen tarih aralığında) vardır.

- **Sinyal (`rsi_div_detector.py`):** sitenin JS kodunun birebir portu — RSI(14) Wilder, pivot 5/5,
  ardışık iki pivot 5–60 mum, BUY: fiyat düşük dip + RSI yüksek dip (RSI2 < 40), SELL: tersi (RSI2 > 60),
  RSI tepesi pivotun ±2 mumundan, SL = swing ∓ 0,5×ATR. Yalnızca **son kapanan 4H mumda onaylanan**
  taze sinyalde, anlık fiyattan girilir; aynı sinyale iki kez girilmez (`signal_id`).
  Eşdeğerlik `tests/test_rsi_div.py` ile gerçek OKX mumları üzerinde JS çıktısına karşı test edilir.
- **Hesap:** sabit risk 1R = 100 USDT, OKX USDT vadeli, en çok 10 açık / aynı yönde 6 / toplam risk %11.
  İki profil, iki ayrı 10.000 USDT hesap: **`rsidiv-4h`** (sitenin sabit 18 coini) ve **`rsidiv-top50-4h`**
  (24s hacme göre ilk 50 kripto; r50 profilleriyle aynı `data/universe_top50.json`, günlük yenilenir).
  Ekranda ikisi arasında geçiş yapılır; simülasyon da iki evreni de çalıştırabilir (Top50'de bugünün
  listesi geçmişe uygulanır — hayatta kalma yanlılığı).
- **Çıkış (sitenin kuralı):** 1,5R'de yarısı kapanır ve stop girişe çekilir (`--after-partial-stop entry`),
  kalan 3R hedefte; iz süren stop yok (`--no-trail`), ayrı başa baş adımı yok (`--breakeven-r 99`).
  Bu iki bayrağın varsayılanları eski davranıştır; diğer profiller değişmez (wave/vwap backtest'i
  eski ve yeni kodla byte byte aynı çıktı verdi).
- Simülasyon motoru `docs/rsi/` altındaki dosyalardır (sitenin `js/` klasöründen değiştirilmeden
  kopyalanır). Kural değişecekse önce sitede değiştirip buraya yeniden kopyalayın, Python portunu da güncelleyin.
- Canlı hesapta komisyon kesilmez (diğer profiller gibi); simülasyonda komisyon girilebilir.

## ⚠️ Uyarı (Disclaimer)

- **Bu ajan gerçek para kullanmaz, hiçbir gerçek emir göndermez.** Tamamen
  sanal bir hesap üzerinde simülasyon yapar. Gerçek kâr/zarar oluşturmaz.
- Yatırım tavsiyesi değildir. Elliott Wave analizi sübjektiftir, doğru dalga
  sayımını garanti edemez.
- Amacı: bir stratejiyi risksiz şekilde canlı piyasa verisiyle test etmek ve
  hangi parametrelerin işe yaradığını gözlemlemek.

## Mimari

| Dosya               | Görev                                                             |
|----------------------|--------------------------------------------------------------------|
| `data_feed.py`       | OKX'ten `ccxt` ile mum/fiyat/funding verisi çeker                  |
| `wave_detector.py`   | Zigzag pivot tespiti + Elliott Wave Dalga 1-2-3 kurulum tespiti (strateji: `wave`) |
| `vwap_detector.py`   | VWAP hesabı + ortalamaya dönüş kurulum tespiti (strateji: `vwap`)  |
| `paper_account.py`   | Sanal bakiye, pozisyon açma/kapama, kademeli kâr alma, işlem geçmişi (JSON'a kaydeder) |
| `learner.py`         | Parametre kombinasyonlarını deneyen öğrenen ajan (bandit)          |
| `main.py`            | Canlı tarama: tüm parçaları birleştiren ana döngü                   |
| `backtest.py`        | Geçmiş veride "bu strateji ne kazandırırdı?" testi                  |
| `telegram_notify.py` | Sinyal bildirimlerini Telegram Bot API'ye gönderir (opsiyonel)       |
| `health_check.py`    | Hesap tutarlılığını ve son işlemleri gerçek piyasa verisiyle doğrular |

## Nasıl öğreniyor?

Ajan; zigzag hassasiyeti (ATR çarpanı) ve TP hedefi (`tp_mult`) için
**12 farklı kombinasyon** (4 ATR çarpanı × 3 TP çarpanı) dener:

- Önce hiç denenmemiş kombinasyonları sırayla dener (keşif).
- Sonra çoğunlukla (**%75 varsayılan**) şimdiye kadar en iyi ortalama getiri
  (R multiple = kazanç / riske edilen tutar) veren kombinasyonu kullanır
  (**exploit**).
- Arada (**%25**, `--epsilon` ile ayarlanabilir) rastgele başka bir
  kombinasyonu dener (**explore**) — böylece piyasa koşulları değişirse
  ajan kör kalmaz.
- Bir kombinasyon sürekli **SL'e** çarpıyorsa ortalama ödülü düşer ve ajan
  onu gitgide daha az seçer — yani **hatalarından ders çıkarır**.

**ATR bazlı (volatiliteye duyarlı) hassasiyet:** Zigzag hassasiyeti artık
sabit bir yüzde değil, o coinin son 14 mumdaki ATR%'sinin bir katsayısı
(`wave_detector.atr_pct`). Böylece aynı katsayı, BTC gibi düşük oynaklıklı
bir coin için de DOGE gibi çok oynak bir coin için de o coinin kendi
hareketine göre adil bir eşik üretir — sabit yüzdeyle BTC'de hiç sinyal
üretmeyecek bir ayar, DOGE'da sadece gürültüden sinyal üretmiyor.

**Coin bazlı öğrenme (global fallback'li):** Öğrenen ajan artık her sembol
için ayrı istatistik tutuyor — BTC'de iyi çalışan kombinasyon DOGE'yu
etkilemiyor. Bir sembol için yeterli veri (`MIN_SYMBOL_SAMPLES = 3`)
birikene kadar, o kombinasyonun **tüm semboller genelindeki** ortalaması
fallback olarak kullanılır, böylece 11 coin × 12 kombinasyon için ayrı ayrı
sıfırdan keşif dönemi yaşanmaz.

Öğrenilen istatistikler ve işlem geçmişi her zaman dilimi klasöründe
(`data/<tf>/`) `learner_state.json` (genel), `learner_state_by_symbol.json`
(coin bazlı) ve `account_state.json` olarak saklanır; ajanı durdurup
tekrar başlattığınızda hafızası kaybolmaz.

## Backtest -- "bu tarih aralığında ne kazandırırdı?"

[`backtest.py`](backtest.py) aynı tespit mantığını, aynı sanal hesabı
(margin/portföy risk kontrolleri, kademeli kâr alma/trailing stop dahil)
ve aynı öğrenen ajanı kullanarak **geçmiş veride** çalıştırır:

```bash
# BTC ve ETH'de, Elliott Wave stratejisiyle, 4 saatlik mumlarla,
# 2026-05-01 ile 2026-09-01 arasinda ne kazandirirdi?
python backtest.py --symbols BTC/USDT,ETH/USDT --strategy wave \
    --timeframe 4h --from 2026-05-01 --to 2026-09-01

# VWAP stratejisiyle, sonuclari bir klasore de kaydet
python backtest.py --strategy vwap --timeframe 1h \
    --from 2026-06-01 --to 2026-09-01 --out-dir ./backtest_out
```

Çıktı olarak toplam kâr/zarar, kazanma oranı, **maksimum drawdown** ve
öğrenen ajanın hangi parametre kombinasyonunu en iyi bulduğunu gösteren
bir özet basar.

**Python kurmadan, GitHub üzerinden çalıştırmak:** Yerelde Python
kurulu olmasa bile [Actions → "Backtest calistir" → "Run workflow"](../../actions/workflows/backtest.yml)
üzerinden bir form doldurup (strateji, zaman dilimi, tarih aralığı...)
tetikleyebilirsiniz.

**Sonuçları panelde görmek:** Her çalıştırma, sonucu
`data/backtests/<id>.json` olarak repoya kaydeder ve `index.json`'a
ekler; [canlı panelin](https://klonnist.github.io/Hasanwavebot/)
**Backtest** sekmesinde geçmiş tüm çalıştırmalar listelenir —
"Detay" ile bakiye eğrisi, öğrenilen parametreler, işlem listesi ve
kullanılan ayarlar görülebilir. (`--report-dir` bayrağı bunu yerelde
de üretir.)

**Sınırlamalar** (canlı bottan farkı):
- TP/SL artık backtest'te de mumun **yüksek/düşük** değerlerine göre
  kontrol ediliyor (canlı bottaki intrabar kontrolle aynı mantık —
  aşağıya bakın), sadece kapanışa değil. Ama gerçek fiyatın o mum
  içinde hangi sırayla hareket ettiğini (önce mi yukarı sonra mı aşağı
  gitti) bilemeyiz, kötümser varsayımla önce SL yönü kontrol edilir.
  Canlı bot 1 dakikalık mumlarla kontrol ederken backtest yalnızca
  seçilen zaman diliminin (örn. 4 saatlik) kendi mumunu kullanır — bu
  da daha geniş zaman dilimlerinde intrabar hareketin daha kaba bir
  yaklaşıklıkla temsil edildiği anlamına gelir.
- **Funding ücreti simüle edilmez** (sadece fiyat bazlı kâr/zarar).
- `--window` (varsayılan 150 mum), her karar anında dedektöre verilen
  pencere boyutudur — canlı moddaki `--limit` ile aynı role sahiptir.

## Kurulum

```bash
pip install -r requirements.txt
```

## Kullanım

```bash
# Varsayilan: 10 populer coin, 10.000 USDT sanal bakiye, futures
python main.py

# Kendi coin listeni belirle
python main.py --symbols BTC/USDT,ETH/USDT,SOL/USDT

# Tek tarama (debug / test icin)
python main.py --once

# Spot piyasa, farkli islem basina teminat ve kesif orani, daha az coin
python main.py --symbols BTC/USDT,ETH/USDT --market spot --trade-margin 250 --epsilon 0.15

# VWAP (ortalamaya donus) stratejisiyle calistir
python main.py --strategy vwap --timeframe 15m
```

### Parametreler

| Parametre        | Açıklama                                                        | Varsayılan               |
|-------------------|---------------------------------------------------------------------|---------------------------|
| `--symbols`       | Virgülle ayrılmış coin listesi                                       | 11 popüler coin (BTC..NEAR)|
| `--strategy`      | `wave` (Elliott Wave, trend takip) veya `vwap` (VWAP'a dönüş, mean-reversion) | `wave`      |
| `--timeframe`      | Mum aralığı (`1m,5m,15m,1h,4h,1d`)                                    | `1h`                       |
| `--market`         | `swap` (futures) veya `spot`                                          | `swap`                     |
| `--limit`          | Çekilecek mum sayısı                                                  | `300`                       |
| `--interval`       | Sürekli modda tam tarama sıklığı (saniye)                             | `60`                       |
| `--balance`        | Başlangıç sanal bakiye (USDT, **tüm coinler için ortak**)             | `10000`                     |
| `--trade-margin`   | İşlem başına kullanılacak SABİT teminat (USDT); `notional = bu × kaldıraç` | `500.0`                 |
| `--leverage`       | Pozisyonlarda kullanılacak kaldıraç                                    | `1.0`                       |
| `--max-open`       | Aynı anda açık olabilecek en fazla pozisyon sayısı                     | `5`                         |
| `--max-portfolio-risk-pct` | Tüm açık pozisyonların toplam riskinin bakiyeye oranı üst sınırı | `8.0`                 |
| `--max-same-direction` | Aynı anda aynı yönde (hepsi BUY/SELL) açık olabilecek en fazla pozisyon | `3`                |
| `--breakeven-r`    | Bu R'a ulaşınca SL başabaşa (giriş fiyatına) çekilir                    | `1.0`                       |
| `--partial-tp-r`   | Bu R'a ulaşınca pozisyonun bir kısmı kapatılır (kısmi kâr alma)          | `1.5`                       |
| `--partial-tp-fraction` | Kısmi kâr alırken kapatılacak oran (0.5 = pozisyonun yarısı)        | `0.5`                       |
| `--trail-giveback-pct` | Kısmi sonrası SL'in kazancın en fazla ne kadarını geri vereceği       | `0.5`                       |
| `--epsilon`        | Öğrenen ajanın keşif (explore) oranı                                   | `0.25`                     |
| `--data-dir`       | Öğrenme/işlem geçmişi kayıt klasörü                                     | `./data`                     |
| `--report-every`   | Kaç taramada bir özet rapor yazdırılsın                                 | `10`                         |
| `--once`           | Tek tarama yap ve çık                                                   | kapalı                       |
| `--telegram-notify` | Sinyal açılış/kapanış/kısmi kâr bildirimlerini Telegram'a gönder (bkz. yukarı) | kapalı            |
| `--top-n`          | > 0 ise `--symbols` yerine hacme göre ilk N kripto taranır (sadece swap) | `0` (kapalı) |
| `--universe-file`  | `--top-n` evreninin günlük yenilenen önbellek dosyası                   | `./data/universe_top50.json` |
| `--risk-per-trade` | > 0 ise sabit risk modu: 1R = bu kadar USDT, pozisyon stop mesafesine göre boyutlanır | `0` (kapalı) |
| `--min-sl-pct` / `--max-sl-pct` | Sabit risk modunda izin verilen stop mesafesi aralığı (girişin %'si) | `0` / `0` (sınırsız) |
| `--pooled-learning` | Öğrenen ajan tüm coinlerin sonuçlarını tek istatistikte toplar         | kapalı            |

### Örnek çıktı

```
[2026-09-08T05:00:00+00:00] >>> SANAL ISLEM ACILDI: BUY BTC/USDT:USDT | entry=64230.500000
tp=65890.120000 sl=63510.800000 | kaldirac=10.0x margin=500.00 | param(atr_x=2.5, tp_x=1.618) | dalga2 retrace=%54.2
[2026-09-08T05:00:01+00:00] SOL/USDT:USDT 15m | atr_x=1.8 (atr%=0.64 -> esik%=1.14) tp_x=2.0 -> gecerli kurulum yok.
[2026-09-08T05:15:00+00:00] Pozisyon acik: BUY BTC/USDT:USDT | entry=64230.500000 guncel=64890.000000
| anlik_kz=+412.50 USDT (R=2.06) | tp=65890.120000 sl=63510.800000

[2026-09-08T06:00:00+00:00] <<< SANAL ISLEM KAPANDI: KAZANC (TP) | BUY BTC/USDT:USDT
| pnl=324.0 USDT | funding=-1.2 USDT | R=1.62 | yeni bakiye=10322.8 USDT
----------------------------------------------------------------------
SANAL HESAP OZETI  | izlenen_coin=13 acik_pozisyon=1 islem=14 kazanma_orani=%57.1
toplam_pnl=1183.4 anlik_kz=45.2 funding_maliyeti=8.6 bakiye=11183.4 USDT
Acik pozisyonlar: SOL/USDT:USDT(SELL)
Ogrenilen en iyi parametre kombinasyonlari:
 atr_x   tp_x    n  winrate    avgR
   1.8  1.618    9    77.8%    1.24
   2.5  2.000    6    50.0%    0.31
   0.8  1.272    4    25.0%   -0.42
----------------------------------------------------------------------
```

## Notlar / Geliştirme fikirleri

- `--max-open` ve `--max-portfolio-risk-pct` ile eşzamanlı pozisyon
  sayısını ve toplam riski sınırlayabilirsiniz (örn. 11 coin izlerken
  `--max-open 3 --max-portfolio-risk-pct 5` daha temkinli bir yaklaşımdır).
- Gerçek emir göndermeye geçmek isterseniz `paper_account.py`'yi referans
  alıp `ccxt`'in `create_order` fonksiyonunu kullanan ayrı bir "live"
  hesap sınıfı yazmanız gerekir — bu repo bilinçli olarak **sadece
  simülasyon** yapacak şekilde tasarlandı.
- Bandit'in ödül fonksiyonu şu an sadece R multiple. İsterseniz Sharpe
  oranı / maksimum drawdown gibi risk-ayarlı metrikler de eklenebilir.
- İşlem açılıp kapandığında Telegram/Discord bildirimi göndermek isterseniz
  `main.py`'deki `log()` çağrılarının yanına bir webhook isteği eklemek
  yeterli.
