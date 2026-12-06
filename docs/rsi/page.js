/**
 * rsi.html — RSI Uyumsuzluk ekranı.
 *  1) Canlı sanal hesap: botun data/<profil>/account_state.json dosyası (60 sn'de bir yenilenir);
 *     iki profil: rsidiv-4h (sabit 18 coin) ve rsidiv-top50-4h (hacme göre ilk 50 kripto)
 *  2) Al-sat simülasyonu: aynı strateji + aynı hesap kuralları ile geçmiş 4H mumları üzerinde
 */
(function () {
  'use strict';

  const CONFIG = window.CONFIG;
  const OKX = window.OKX;
  const Backtest = window.Backtest;
  const RAW = 'https://raw.githubusercontent.com/klonnist/Hasanwavebot/main/data';
  // İki evren: sabit 18 coin ve botun Top50 listesi (data/universe_top50.json, r50 profilleriyle ortak)
  const UNIVERSES = {
    fixed: { profile: 'rsidiv-4h', label: '18 coin' },
    top50: { profile: 'rsidiv-top50-4h', label: 'Top50 (hacim)' },
  };
  let liveUni = 'fixed';
  try {
    if (localStorage.getItem('rsi-live-uni') === 'top50') liveUni = 'top50';
  } catch (_) { /* depolama kapalı */ }
  let top50 = null; // ['BTC', 'ETH', ...]
  async function loadTop50() {
    if (top50) return top50;
    const res = await fetch(`${RAW}/universe_top50.json?t=${Date.now()}`, { cache: 'no-store' });
    if (!res.ok) throw new Error('Top50 listesi alınamadı (HTTP ' + res.status + ')');
    const d = await res.json();
    top50 = (d.symbols || []).map((x) => String(x).split('/')[0]);
    top50.updatedAt = d.updated_at;
    return top50;
  }
  const TF = CONFIG.TIMEFRAMES[0];
  const DAY = 86400000;
  const $ = (id) => document.getElementById(id);

  // ------------------------------------------------------------------ yardımcılar
  function h(tag, props, ...children) {
    const el = document.createElement(tag);
    for (const [k, v] of Object.entries(props || {})) {
      if (v == null || v === false) continue;
      if (k === 'class') el.className = v;
      else el.setAttribute(k, v === true ? '' : String(v));
    }
    for (const c of children.flat()) if (c != null && c !== false) el.append(c instanceof Node ? c : String(c));
    return el;
  }
  const isNum = (v) => typeof v === 'number' && Number.isFinite(v);
  const nfc = new Map();
  const nf = (d) => {
    if (!nfc.has(d)) nfc.set(d, new Intl.NumberFormat('tr-TR', { minimumFractionDigits: d, maximumFractionDigits: d }));
    return nfc.get(d);
  };
  const fmt = (v, d = 2) => (isNum(v) ? nf(d).format(v).replace('-', '−') : '—');
  const signed = (v, d = 2, suf = '') => (isNum(v) ? (v > 0 ? '+' : v < 0 ? '−' : '') + nf(d).format(Math.abs(v)) + suf : '—');
  // Giriş fiyatından % uzaklık (lehe + / aleyhe −): stop ve hedef hücrelerinin yanına küçük gri etiket.
  const pctTag = (side, entry, level) => {
    if (!isNum(entry) || !isNum(level) || entry === 0) return null;
    const p = ((level - entry) / entry) * 100 * (side === 'BUY' ? 1 : -1);
    return h('span', { class: 'muted small' }, ' (' + (p > 0 ? '+' : p < 0 ? '−' : '') + '%' + nf(2).format(Math.abs(p)) + ')');
  };
  const pnlCls = (v) => (v > 0 ? 'pos' : v < 0 ? 'neg' : '');
  function priceFmt(v) {
    if (!isNum(v)) return '—';
    const a = Math.abs(v);
    if (a === 0) return fmt(0, 2);
    // küçük fiyatlı coinler (PEPE vb.) için 4 anlamlı basamak
    return fmt(v, a >= 1000 ? 1 : a >= 10 ? 2 : a >= 1 ? 3 : Math.min(10, 3 - Math.floor(Math.log10(a))));
  }
  const DT = new Intl.DateTimeFormat('tr-TR', { day: '2-digit', month: '2-digit', year: '2-digit', hour: '2-digit', minute: '2-digit' });
  const fmtTime = (t) => {
    const d = typeof t === 'string' ? new Date(t) : new Date(t);
    return isNaN(d) ? '—' : DT.format(d);
  };
  const coinOf = (sym) => String(sym).split('/')[0].replace(/-USDT(-SWAP)?$/, '');
  const sideTag = (s) => h('span', { class: 'tag ' + (s === 'BUY' ? 'buy' : 'sell') }, (s === 'BUY' ? '▲ ' : '▼ ') + s);
  const card = (k, v, s, cls) => h('div', { class: 'card' }, h('div', { class: 'k' }, k), h('div', { class: 'v ' + (cls || '') }, v), s ? h('div', { class: 's' }, s) : null);
  const emptyRow = (cols, text) => h('tr', null, h('td', { colspan: String(cols), class: 'empty' }, text));

  /** Kapanmış işlemlerin özeti. Yalnızca TP/SL satırları sayılır: KISMİ AL satırları aynı işlemin parçasıdır. */
  function summarize(rows, rKey) {
    const done = rows;
    let win = 0, gw = 0, gl = 0, sumR = 0, streak = 0, maxStreak = 0;
    for (const t of done) {
      const p = t.pnl;
      if (p > 0) { win++; gw += p; streak = 0; } else { gl -= p; if (p < 0) { streak++; maxStreak = Math.max(maxStreak, streak); } else streak = 0; }
      sumR += t[rKey];
    }
    return {
      n: done.length, win, winRate: done.length ? (win / done.length) * 100 : null,
      pf: gl > 0 ? gw / gl : gw > 0 ? Infinity : null, sumR, avgR: done.length ? sumR / done.length : null, maxStreak,
    };
  }

  // ================================================================== CANLI HESAP
  async function loadLive() {
    try {
      const uni = liveUni;
      const res = await fetch(`${RAW}/${UNIVERSES[uni].profile}/account_state.json?t=${Date.now()}`, { cache: 'no-store' });
      if (uni !== liveUni) return; // bu arada seçim değişti
      if (res.status === 404) {
        $('live-status').textContent = 'Profil henüz ilk taramasını yapmadı (bot 15 dakikada bir çalışır).';
        renderLive({ balance: 10000, starting_balance: 10000, history: [], open_positions: {} });
        return;
      }
      if (!res.ok) throw new Error('HTTP ' + res.status);
      const acc = await res.json();
      renderLive(acc);
      $('live-status').textContent = 'Güncellendi: ' + DT.format(new Date()) + ' · sayfa 60 sn\'de bir yenilenir';
    } catch (err) {
      $('live-status').textContent = 'Hesap verisi alınamadı: ' + err.message + ' (tekrar denenecek)';
    }
  }

  function renderLive(acc) {
    const hist = acc.history || [];
    const open = Object.values(acc.open_positions || {});
    const done = hist.filter((t) => t.result === 'TP' || t.result === 'SL');
    const s = summarize(done, 'r_multiple');
    const start = acc.starting_balance || 10000;
    const unreal = open.reduce((a, p) => a + (p.unrealized_pnl || 0), 0);
    const funding = hist.reduce((a, t) => a + (t.funding_paid || 0), 0) + open.reduce((a, p) => a + (p.funding_paid || 0), 0);
    $('live-cards').replaceChildren(
      card('Bakiye', fmt(acc.balance, 2), 'Başlangıç ' + fmt(start, 0) + ' USDT'),
      card('Gerçekleşen K/Z', signed(acc.balance - start, 2), 'USDT (kısmi kârlar dahil)', pnlCls(acc.balance - start)),
      card('Anlık K/Z', signed(unreal, 2), open.length + ' açık pozisyon', pnlCls(unreal)),
      card('Toplam R', signed(s.sumR, 2, 'R'), s.avgR == null ? 'Henüz kapanan işlem yok' : 'Ortalama ' + signed(s.avgR, 2, 'R')),
      card('İşlem', String(s.n), s.n ? s.win + ' kazanç' : '—'),
      card('Kazanma oranı', s.winRate == null ? '—' : fmt(s.winRate, 1) + '%', 'K/Z > 0 olan işlemler'),
      card('Profit factor', s.pf == null ? '—' : s.pf === Infinity ? '∞' : fmt(s.pf, 2), 'Brüt kâr / brüt zarar'),
      card('Funding', signed(-funding, 2), 'USDT (+ alınan, − ödenen)')
    );

    $('live-open').replaceChildren(
      ...(open.length
        ? open.map((p) => {
            const sigTime = p.signal_id ? Number(String(p.signal_id).split('|')[1]) : null;
            return h('tr', null,
              h('td', null, h('b', null, coinOf(p.symbol))),
              h('td', null, sideTag(p.side)),
              h('td', null, isNum(sigTime) ? fmtTime(sigTime) : '—'),
              h('td', null, fmtTime(p.open_time)),
              h('td', { class: 'num' }, priceFmt(p.entry)),
              h('td', { class: 'num' }, priceFmt(p.sl), pctTag(p.side, p.entry, p.sl)),
              h('td', { class: 'num' }, priceFmt(p.tp), pctTag(p.side, p.entry, p.tp)),
              h('td', { class: 'num' }, priceFmt(p.last_price)),
              h('td', { class: 'num ' + pnlCls(p.unrealized_pnl) }, signed(p.unrealized_pnl, 2) + ' (' + signed(p.unrealized_r, 2, 'R') + ')'),
              h('td', null, p.partial_tp_done ? h('span', { class: 'tag part' }, 'TP1 alındı · stop girişte') : 'Pozisyonda')
            );
          })
        : [emptyRow(10, 'Açık pozisyon yok.')])
    );

    const rows = hist.slice().reverse();
    $('live-history').replaceChildren(
      ...(rows.length
        ? rows.map((t) => {
            const partial = t.result === 'PARTIAL_TP';
            const label = partial ? 'TP1 · yarısı' : t.result === 'TP' ? 'TP2 hedefi' : t.pnl > 0 ? 'Stop (kârda)' : t.pnl === 0 ? 'Başa baş' : 'Stop';
            return h('tr', { style: partial ? 'opacity:.7' : null },
              h('td', null, fmtTime(t.close_time)),
              h('td', null, h('b', null, coinOf(t.symbol))),
              h('td', null, sideTag(t.side)),
              h('td', { class: 'num' }, priceFmt(t.entry)),
              h('td', { class: 'num' }, priceFmt(t.exit)),
              h('td', null, partial ? h('span', { class: 'tag part' }, label) : label + (t.partial_taken && !partial ? ' (kısmi sonrası)' : '')),
              h('td', { class: 'num ' + pnlCls(t.pnl) }, signed(t.pnl, 2)),
              h('td', { class: 'num' }, partial ? '(1,5R × ½)' : signed(t.r_multiple, 2)),
              h('td', { class: 'num' }, fmt(t.balance_after, 2))
            );
          })
        : [emptyRow(9, 'Henüz işlem yok. Bot yalnızca son kapanan 4H mumda onaylanan taze uyumsuzluklarda işlem açar.')])
    );
  }

  // ================================================================== SİMÜLASYON
  const isoDate = (ms) => new Date(ms).toISOString().slice(0, 10);
  const dateMs = (s) => {
    const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(s || '');
    return m ? Date.UTC(+m[1], +m[2] - 1, +m[3]) : NaN;
  };

  function setSeg(id, value) {
    $(id).querySelectorAll('button').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.v === value)));
  }

  let simUni = 'fixed';
  async function setSimUniverse(uni) {
    simUni = uni;
    setSeg('sim-uni', uni);
    let coins = CONFIG.COINS;
    $('sim-uni-note').textContent = '';
    if (uni === 'top50') {
      try {
        coins = await loadTop50();
        $('sim-uni-note').textContent =
          'Botun güncel Top50 listesi (' + fmtTime(coins.updatedAt) + '). Dikkat: bugünün hacim liderleri geçmişe uygulanır; ' +
          'geçmişte listede olmayan coinler de test edilir. Yeni listelenen coinlerde veri listeleme tarihinden başlar.';
      } catch (err) {
        $('sim-error').textContent = err.message;
        return setSimUniverse('fixed');
      }
    }
    $('sim-coins').replaceChildren(
      ...coins.map((c) => h('label', { class: 'chip' }, h('input', { type: 'checkbox', value: c, checked: true }), h('span', null, c)))
    );
    estimate();
  }

  function initForm() {
    $('sim-uni').addEventListener('click', (e) => {
      const b = e.target.closest('button[data-v]');
      if (b && !running) setSimUniverse(b.dataset.v);
    });
    $('sim-all').addEventListener('click', () => { $('sim-coins').querySelectorAll('input').forEach((x) => (x.checked = true)); estimate(); });
    $('sim-none').addEventListener('click', () => { $('sim-coins').querySelectorAll('input').forEach((x) => (x.checked = false)); estimate(); });
    setSimUniverse('fixed');
    $('sim-start').value = isoDate(Date.now() - 365 * DAY);
    $('sim-end').value = isoDate(Date.now());
    $('sim-capital').value = CONFIG.BOT.initialCapital;
    $('sim-risk').value = CONFIG.BOT.riskAmount;
    $('sim-comm').value = 0;
    $('sim-form').addEventListener('input', estimate);
    estimate();
  }

  function readForm() {
    const coins = Array.from($('sim-coins').querySelectorAll('input:checked')).map((x) => x.value);
    const v = {
      coins,
      start: dateMs($('sim-start').value),
      end: dateMs($('sim-end').value),
      capital: Number($('sim-capital').value),
      risk: Number($('sim-risk').value),
      comm: Number($('sim-comm').value),
      limits: $('sim-limits').checked,
    };
    let err = '';
    if (!coins.length) err = 'En az bir coin seçin.';
    else if (!isNum(v.start) || !isNum(v.end) || v.start >= v.end) err = 'Başlangıç tarihi bitişten önce olmalı.';
    else if (!(v.capital > 0) || !(v.risk > 0)) err = 'Bakiye ve risk sıfırdan büyük olmalı.';
    else if (!(v.comm >= 0 && v.comm <= 1)) err = 'Komisyon %0 ile %1 arasında olmalı.';
    return { v, err };
  }

  function estimate() {
    const { v, err } = readForm();
    if (err) {
      $('sim-estimate').textContent = '';
      return;
    }
    const warm = v.start - CONFIG.BOT.warmupBars * TF.ms;
    const pages = v.coins.length * OKX.estimatePages(TF, warm, Math.min(v.end + DAY - 1, Date.now()));
    $('sim-estimate').textContent = '≈ ' + pages + ' OKX isteği · ~' + Math.max(1, Math.round((pages * 0.7) / 60)) + ' dk (aynı oturumda indirilen veri tekrar indirilmez)';
  }

  let running = null;
  let last = null;

  async function run(e) {
    e.preventDefault();
    if (running) return;
    const { v, err } = readForm();
    $('sim-error').textContent = err;
    if (err) return;
    const endMs = Math.min(v.end + DAY - 1, Date.now());
    const warm = v.start - CONFIG.BOT.warmupBars * TF.ms;
    const insts = v.coins.map(OKX.instId);
    const est = insts.map(() => OKX.estimatePages(TF, warm, endMs));
    const total = est.reduce((a, b) => a + b, 0);
    let before = 0;
    const series = {};
    const notes = [];
    running = new AbortController();
    $('sim-run').disabled = true;
    $('sim-cancel').disabled = false;
    $('sim-progress').hidden = false;
    try {
      for (let k = 0; k < insts.length; k++) {
        const candles = await OKX.getHistory(insts[k], TF, warm, endMs, {
          signal: running.signal,
          onProgress: ({ done, total: t }) => {
            const pct = ((before + (t ? done / t : 1) * est[k]) / total) * 100;
            $('sim-bar').style.width = pct.toFixed(1) + '%';
            $('sim-progress-text').textContent = coinOf(insts[k]) + ' indiriliyor (' + (k + 1) + '/' + insts.length + ') · ' + done + '/' + t + ' istek';
          },
        });
        before += est[k];
        if (candles.filter((c) => c.time >= v.start).length < 10) notes.push(coinOf(insts[k]) + ': bu aralıkta veri yok');
        else series[insts[k]] = candles;
      }
      if (!Object.keys(series).length) throw new Error('Seçilen aralıkta veri bulunamadı.');
      $('sim-progress-text').textContent = 'Hesaplanıyor…';
      await new Promise((r) => setTimeout(r, 20));
      const result = Backtest.run({
        series,
        startTime: v.start,
        endTime: endMs,
        strategy: CONFIG.STRATEGY,
        settings: {
          initialCapital: v.capital,
          riskAmount: v.risk,
          commissionPct: v.comm,
          slippagePct: 0,
          maxLeverage: 1e9, // bot: --leverage 100 yalnız teminat muhasebesi; pozisyonu risk belirler
          exitMode: CONFIG.BOT.exitMode,
          direction: 'both',
          maxOpen: v.limits ? CONFIG.BOT.maxOpen : 0,
          maxSameDirection: v.limits ? CONFIG.BOT.maxSameDirection : 0,
          maxPortfolioRiskPct: v.limits ? CONFIG.BOT.maxPortfolioRiskPct : 0,
        },
      });
      last = { v, result, endMs };
      render(notes);
    } catch (ex) {
      $('sim-error').textContent = ex.name === 'AbortError' ? 'İptal edildi (indirilen kısım önbellekte).' : 'Simülasyon çalışmadı: ' + ex.message;
    } finally {
      running = null;
      $('sim-run').disabled = false;
      $('sim-cancel').disabled = true;
      $('sim-progress').hidden = true;
    }
  }

  const RESULT = { SL: 'Stop', BE: 'Başa baş', TP1: 'TP1', TP2: 'TP2', END: 'Test sonu' };
  const resultText = (r) => r.split('+').map((x) => RESULT[x] || x).join(' + ');

  function render(notes) {
    const { v, result, endMs } = last;
    const m = result.metrics;
    const s = summarize(result.trades, 'r');
    $('sim-results').hidden = false;
    $('sim-error').textContent = notes.length ? 'Not: ' + notes.join(' · ') : '';
    $('sim-cards').replaceChildren(
      card('Son bakiye', fmt(m.finalEquity, 2), DT.format(new Date(v.start)).slice(0, 8) + ' – ' + DT.format(new Date(endMs)).slice(0, 8)),
      card('Net K/Z', signed(m.netProfit, 2), signed(m.totalReturnPct, 2, '%'), pnlCls(m.netProfit)),
      card('Toplam R', signed(s.sumR, 2, 'R'), 'Ortalama ' + signed(s.avgR, 3, 'R'), pnlCls(s.sumR)),
      card('İşlem', String(m.trades), m.signalCount + ' sinyal · ' + m.skippedCount + ' atlandı'),
      card('Kazanma oranı', m.winRate == null ? '—' : fmt(m.winRate, 1) + '%', m.wins + ' kazanç'),
      card('Profit factor', m.profitFactor == null ? '—' : m.profitFactor === Infinity ? '∞' : fmt(m.profitFactor, 2), '1\'in altı = zarar'),
      card('Max drawdown', '−' + fmt(m.maxDrawdownPct, 2) + '%', 'Tepeden en büyük düşüş'),
      card('En uzun kayıp serisi', String(m.maxLosingStreak), 'Ardışık zararlı işlem'),
      card('Komisyon', fmt(m.totalFees, 2), v.comm ? '%' + fmt(v.comm, 2) + ' her dolumda' : 'Bot gibi komisyonsuz')
    );
    drawEquity(result);
    // Coin bazında
    const per = new Map();
    for (const t of result.trades) {
      const x = per.get(t.inst) || { n: 0, w: 0, pnl: 0, r: 0 };
      x.n++; if (t.pnl > 0) x.w++; x.pnl += t.pnl; x.r += t.r;
      per.set(t.inst, x);
    }
    const rows = Array.from(per.entries()).sort((a, b) => b[1].r - a[1].r);
    $('sim-coins-table').replaceChildren(
      ...(rows.length
        ? rows.map(([inst, x]) => h('tr', null,
            h('td', null, h('b', null, coinOf(inst))),
            h('td', { class: 'num' }, String(x.n)),
            h('td', { class: 'num' }, fmt((x.w / x.n) * 100, 1) + '%'),
            h('td', { class: 'num ' + pnlCls(x.pnl) }, signed(x.pnl, 2)),
            h('td', { class: 'num ' + pnlCls(x.r) }, signed(x.r, 2, 'R'))))
        : [emptyRow(5, 'İşlem yok.')])
    );
    // İşlemler (yeniden eskiye)
    const MAX = 500;
    const list = result.trades.slice().reverse().slice(0, MAX);
    $('sim-trades').replaceChildren(
      ...(list.length
        ? list.map((t) => h('tr', null,
            h('td', { class: 'num' }, String(t.no)),
            h('td', null, h('b', null, coinOf(t.inst))),
            h('td', null, sideTag(t.side)),
            h('td', null, fmtTime(t.entryTime)),
            h('td', { class: 'num' }, priceFmt(t.entryPrice)),
            h('td', { class: 'num' }, priceFmt(t.sl), pctTag(t.side, t.entryPrice, t.sl)),
            h('td', { class: 'num' }, priceFmt(t.tp2), pctTag(t.side, t.entryPrice, t.tp2)),
            h('td', null, fmtTime(t.exitTime)),
            h('td', { class: 'num' }, priceFmt(t.exitPrice)),
            h('td', null, resultText(t.result)),
            h('td', { class: 'num ' + pnlCls(t.pnl) }, signed(t.pnl, 2)),
            h('td', { class: 'num' }, signed(t.r, 2)),
            h('td', { class: 'num' }, fmt(t.balanceAfter, 2))))
        : [emptyRow(13, 'Bu aralıkta işlem oluşmadı.')])
    );
    $('sim-trades-foot').textContent =
      (result.trades.length > MAX ? 'İlk ' + MAX + ' işlem gösteriliyor, tamamı CSV\'de. ' : '') +
      'Zamanlar yerel saat · "Bakiye" işlem kapandıktan sonraki gerçekleşmiş bakiyedir (eş zamanlı açık pozisyonların sonucu hariç).';
  }

  let chart = null;
  function drawEquity(result) {
    const box = $('sim-chart');
    if (chart) chart.remove();
    chart = null;
    box.replaceChildren();
    const LW = window.LightweightCharts;
    if (!LW) {
      box.append(h('div', { class: 'empty' }, 'Grafik kütüphanesi yüklenemedi.'));
      return;
    }
    chart = LW.createChart(box, {
      width: box.clientWidth,
      height: box.clientHeight,
      layout: { background: { type: 'solid', color: '#121821' }, textColor: '#8b98a5' },
      grid: { vertLines: { color: '#1b2330' }, horzLines: { color: '#1b2330' } },
      rightPriceScale: { borderColor: '#212a37' },
      timeScale: { borderColor: '#212a37', timeVisible: true },
      localization: { locale: 'tr-TR', timeFormatter: (t) => DT.format(new Date(t * 1000)) },
    });
    const s = chart.addSeries(LW.AreaSeries, { lineColor: '#58a6ff', topColor: 'rgba(88,166,255,.3)', bottomColor: 'rgba(88,166,255,.02)', lineWidth: 2, priceLineVisible: false });
    s.setData(result.equity.map((p) => ({ time: Math.floor(p.time / 1000), value: p.value })));
    s.createPriceLine({ price: last.v.capital, color: '#8b98a5', lineWidth: 1, lineStyle: LW.LineStyle.Dashed, axisLabelVisible: true, title: 'Başlangıç' });
    chart.timeScale().fitContent();
    new ResizeObserver((en) => {
      const r = en[0].contentRect;
      if (chart && r.width > 0) chart.resize(Math.floor(r.width), Math.floor(r.height));
    }).observe(box);
  }

  function downloadCsv() {
    if (!last) return;
    const iso = (ms) => new Date(ms).toISOString().replace('T', ' ').slice(0, 16);
    const cell = (x) => (x == null ? '' : typeof x === 'number' ? String(Number(x.toPrecision(12))) : /[",\n]/.test(String(x)) ? '"' + String(x).replace(/"/g, '""') + '"' : String(x));
    const head = ['No', 'Coin', 'Yön', 'Giriş (UTC)', 'Giriş', 'SL', 'TP1', 'TP2', 'Çıkış (UTC)', 'Ort. çıkış', 'Sonuç', 'K/Z (USDT)', 'R', 'Komisyon', 'Bakiye'];
    const rows = last.result.trades.map((t) => [t.no, coinOf(t.inst), t.side, iso(t.entryTime), t.entryPrice, t.sl, t.tp1, t.tp2, iso(t.exitTime), t.exitPrice, t.result, t.pnl, t.r, t.fees, t.balanceAfter]);
    const csv = '﻿' + [head].concat(rows).map((r) => r.map(cell).join(',')).join('\r\n');
    const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8' }));
    const a = h('a', { href: url, download: 'rsi-simulasyon_' + isoDate(last.v.start) + '_' + isoDate(last.endMs) + '.csv' });
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 2000);
  }

  // ------------------------------------------------------------------ başlat
  function setLiveUniverse(uni) {
    liveUni = uni;
    try { localStorage.setItem('rsi-live-uni', uni); } catch (_) { /* yok say */ }
    setSeg('live-uni', uni);
    $('live-desc').textContent = uni === 'top50'
      ? 'Evren: OKX’te 24 saatlik hacme göre ilk 50 kripto vadeli (r50 profilleriyle aynı liste, günlük yenilenir).'
      : 'Evren: RSI Uyumsuzluk Radarı’ndaki sabit ' + CONFIG.COINS.length + ' coin (OKX USDT vadeli).';
    $('live-status').textContent = 'Yükleniyor…';
    loadLive();
  }

  function boot() {
    OKX.setSource('direct');
    initForm();
    $('live-uni').addEventListener('click', (e) => {
      const b = e.target.closest('button[data-v]');
      if (b) setLiveUniverse(b.dataset.v);
    });
    setLiveUniverse(liveUni);
    $('sim-form').addEventListener('submit', run);
    $('sim-cancel').addEventListener('click', () => running && running.abort());
    $('sim-csv').addEventListener('click', downloadCsv);
    setInterval(() => {
      if (!document.hidden) loadLive();
    }, 60000);
    window.RSIPAGE = { get last() { return last; } };
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();
})();
