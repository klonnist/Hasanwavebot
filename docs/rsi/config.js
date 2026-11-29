/**
 * Hasanwavebot "RSI Uyumsuzluk" ekranının ayarları.
 *
 * Bu klasördeki indicators.js, divergence.js, signals.js, backtest.js ve okx.js dosyaları
 * RSI Uyumsuzluk Radarı sitesinden (github.com/klonnist/rsi-divergence-signals) DEĞİŞTİRİLMEDEN
 * kopyalanmıştır; strateji kuralı değişecekse önce orada değiştirip buraya yeniden kopyalayın.
 * Python botu (rsi_div_detector.py) aynı kuralları uygular (tests/test_rsi_div.py).
 */
(function (root) {
  'use strict';
  const MIN = 60 * 1000;
  const HOUR = 60 * MIN;

  root.CONFIG = {
    DATA_SOURCE: 'direct',
    OKX_BASE_URL: 'https://www.okx.com',
    INST_TYPE: 'SWAP', // bot gibi OKX USDT vadeli (perpetual)
    QUOTE: 'USDT',
    // run-bot.yml'deki rsidiv-4h adımıyla aynı liste
    COINS: ['BTC', 'ETH', 'XRP', 'AVAX', 'SOL', 'BNB', 'DOGE', 'ADA', 'LINK', 'DOT', 'LTC', 'TRX', 'NEAR', 'SUI', 'CRV', 'AAVE', 'ATOM', 'WLD'],
    TIMEFRAMES: [{ id: '4H', label: '4H', okxBar: '4H', ms: 4 * HOUR }],
    CANDLES_LIMIT: 300,
    HISTORY_LIMIT: 100,
    RATE_LIMIT_MS: { candles: 70, history: 120, other: 110 },
    MAX_RETRIES: 4,
    REQUEST_TIMEOUT_MS: 15000,

    // Botla aynı strateji (sitenin varsayılanları)
    STRATEGY: {
      rsiPeriod: 14, pivotLeft: 5, pivotRight: 5, minBars: 5, maxBars: 60,
      bullRsiMax: 40, bearRsiMin: 60, rsiWindow: 2, useHidden: false, useEmaFilter: false,
      emaPeriod: 200, atrPeriod: 14, atrMult: 0.5, tp1R: 1.5, tp2R: 3,
    },

    // Botla aynı hesap: 10.000 USDT, 1R = 100 USDT, limitler run-bot.yml'deki gibi
    BOT: {
      initialCapital: 10000,
      riskAmount: 100,
      maxOpen: 10,
      maxSameDirection: 6,
      maxPortfolioRiskPct: 11,
      exitMode: 'partial', // TP1 1,5R'de yarısı + stop girişe, kalan TP2 3R
      warmupBars: 600,
    },
  };
})(typeof globalThis !== 'undefined' ? globalThis : this);
